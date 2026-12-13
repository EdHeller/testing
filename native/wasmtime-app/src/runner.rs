//! Runs the site's WASI tools (clang, lld, ...) natively in Wasmtime. Each tool is compiled once to machine code, which is kept in the
//! cache folder (so later starts load it in a moment); each run gets a fresh instance whose `/` is the app's file folder.

use std::collections::HashMap;
use std::fs;
use std::hash::{Hash, Hasher};
use std::io::Read;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::UNIX_EPOCH;

use wasmtime::{Config, Engine, Linker, Module, OptLevel, Store};
use wasmtime_wasi::p1::{self, WasiP1Ctx};
use wasmtime_wasi::p2::pipe::{MemoryInputPipe, MemoryOutputPipe};
use wasmtime_wasi::{FsPerms, I32Exit, WasiCtxBuilder};

/// What a run printed (stdout and stderr together, in order) and its exit status.
pub struct RunResult {
    pub output: Vec<u8>,
    pub exit: i32,
}

/// A tool, compiled once by whichever run asks first.
type ModuleCell = Arc<OnceLock<Result<Module, String>>>;

pub struct Runner {
    engine: Engine,
    linker: Linker<WasiP1Ctx>,
    site: PathBuf,
    root: PathBuf,
    cache: Option<PathBuf>,
    modules: Mutex<HashMap<String, ModuleCell>>,
}

/// Bigger than the browser's stack: clang recurses deeply on some code. The thread that runs a tool needs more than this (see server.rs).
pub const WASM_STACK: usize = 16 << 20;

impl Runner {
    pub fn new(site: PathBuf, root: PathBuf, cache: Option<PathBuf>) -> wasmtime::Result<Runner> {
        let mut config = Config::new();
        config.cranelift_opt_level(OptLevel::Speed).async_stack_size(WASM_STACK + (1 << 20)).max_wasm_stack(WASM_STACK);
        let engine = Engine::new(&config)?;
        let mut linker = Linker::new(&engine);
        p1::add_to_linker_sync(&mut linker, |ctx| ctx)?;
        Ok(Runner { engine, linker, site, root, cache, modules: Mutex::new(HashMap::new()) })
    }

    /// The file a tool comes from: <name>.xz in the site, else <name> or <name>.wasm.
    fn source(&self, name: &str) -> Result<(PathBuf, bool), String> {
        if name.is_empty() || name.contains(['/', '\\']) || name.starts_with('.') {
            return Err(format!("{name:?}: not a tool name"));
        }
        let xz = self.site.join(format!("{name}.xz"));
        if xz.is_file() {
            return Ok((xz, true));
        }
        for p in [self.site.join(name), self.site.join(format!("{name}.wasm"))] {
            if p.is_file() {
                return Ok((p, false));
            }
        }
        Err(format!("{name}: not in the site folder"))
    }

    /// The compiled tool; the first caller compiles it (or loads it from the cache), the others wait for that.
    pub fn module(&self, name: &str) -> Result<Module, String> {
        let cell = self.modules.lock().unwrap().entry(name.to_string()).or_default().clone();
        let result = cell.get_or_init(|| self.load(name)).clone();
        if result.is_err() {
            // (try again next time: the file may be there by then)
            self.modules.lock().unwrap().remove(name);
        }
        result
    }

    fn load(&self, name: &str) -> Result<Module, String> {
        let (path, xz) = self.source(name)?;
        let meta = fs::metadata(&path).map_err(|e| format!("{}: {e}", path.display()))?;
        let mtime = meta.modified().ok().and_then(|t| t.duration_since(UNIX_EPOCH).ok()).map_or(0, |d| d.as_nanos());
        // The machine code is only good for this Wasmtime, this machine's processor features and this exact file.
        let mut hasher = Fnv(0xcbf29ce484222325);
        format!("{name}|{}|{mtime}|{}", meta.len(), crate::WASMTIME_VERSION).hash(&mut hasher);
        self.engine.precompile_compatibility_hash().hash(&mut hasher);
        let key = hasher.finish();
        let cached = self.cache.as_ref().map(|c| c.join(format!("{name}-{key:016x}.cwasm")));
        if let Some(c) = cached.as_ref().filter(|c| c.is_file()) {
            // SAFETY: the file was written by Module::serialize below, in this app's own cache folder; deserialize checks that it was made
            // by this version of Wasmtime with settings this engine accepts, and an error falls back to compiling again.
            match unsafe { Module::deserialize_file(&self.engine, c) } {
                Ok(m) => return Ok(m),
                Err(e) => eprintln!("{}: {e}; compiling again", c.display()),
            }
        }
        let started = std::time::Instant::now();
        eprintln!("Compiling {name} to machine code (once; later starts use the cache)...");
        let wasm = read_tool(&path, xz).map_err(|e| format!("{}: {e}", path.display()))?;
        let module = Module::new(&self.engine, &wasm).map_err(|e| format!("{name}: {e:#}"))?;
        eprintln!("Compiled {name} in {:.1}s", started.elapsed().as_secs_f64());
        if let (Some(c), Some(dir)) = (cached.as_ref(), self.cache.as_ref()) {
            if let Err(e) = save(&module, c, dir, name) {
                eprintln!("could not cache {name}: {e}");
            }
        }
        Ok(module)
    }

    /// Runs tool `name`; `args[0]` is the program name it sees.
    pub fn run(&self, name: &str, args: &[String], stdin: Vec<u8>) -> Result<RunResult, String> {
        let module = self.module(name)?;
        let output = MemoryOutputPipe::new(1 << 30);
        let mut wasi = WasiCtxBuilder::new();
        wasi.args(args)
            .stdin(MemoryInputPipe::new(stdin))
            .stdout(output.clone())
            .stderr(output.clone())
            .preopened_dir(&self.root, "/", FsPerms::ReadWrite)
            .map_err(|e| format!("{}: {e}", self.root.display()))?;
        let mut store = Store::new(&self.engine, wasi.build_p1());
        let outcome = self
            .linker
            .instantiate(&mut store, &module)
            .and_then(|instance| instance.get_typed_func::<(), ()>(&mut store, "_start"))
            .and_then(|start| start.call(&mut store, ()));
        drop(store);
        let mut out = output.contents().to_vec();
        let exit = match outcome {
            Ok(()) => 0,
            Err(e) => match e.downcast_ref::<I32Exit>() {
                Some(I32Exit(code)) => *code,
                None => {
                    out.extend_from_slice(format!("\n{name}: {e:?}\n").as_bytes());
                    1
                }
            },
        };
        Ok(RunResult { output: out, exit })
    }

    /// Compiles the big tools in the background, so the first Compile does not wait for them as long.
    pub fn warm_up(self: &Arc<Self>, names: &[&str]) {
        for &name in names {
            let runner = self.clone();
            let name = name.to_string();
            std::thread::spawn(move || {
                if runner.source(&name).is_ok() {
                    if let Err(e) = runner.module(&name) {
                        eprintln!("{e}");
                    }
                }
            });
        }
    }
}

fn read_tool(path: &Path, xz: bool) -> std::io::Result<Vec<u8>> {
    let file = std::io::BufReader::with_capacity(1 << 20, fs::File::open(path)?);
    let mut wasm = Vec::new();
    if xz {
        liblzma::read::XzDecoder::new_multi_decoder(file).read_to_end(&mut wasm)?;
    } else {
        let mut file = file;
        file.read_to_end(&mut wasm)?;
    }
    Ok(wasm)
}

/// Writes the machine code (through a temporary name, so a half-written file is never loaded) and removes older versions of it.
fn save(module: &Module, path: &Path, dir: &Path, name: &str) -> Result<(), String> {
    fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    let bytes = module.serialize().map_err(|e| e.to_string())?;
    let tmp = path.with_extension(format!("tmp{}", std::process::id()));
    fs::write(&tmp, bytes).map_err(|e| e.to_string())?;
    fs::rename(&tmp, path).map_err(|e| e.to_string())?;
    if let Ok(entries) = fs::read_dir(dir) {
        let prefix = format!("{name}-");
        for e in entries.flatten() {
            let n = e.file_name().to_string_lossy().into_owned();
            let rest = n.strip_prefix(&prefix).and_then(|r| r.strip_suffix(".cwasm"));
            if rest.is_some_and(|r| r.len() == 16 && r.chars().all(|c| c.is_ascii_hexdigit())) && e.path() != path {
                let _ = fs::remove_file(e.path());
            }
        }
    }
    Ok(())
}

/// FNV-1a: a hash that stays the same from one build of the app to the next (the cache file names use it).
struct Fnv(u64);
impl Hasher for Fnv {
    fn write(&mut self, bytes: &[u8]) {
        self.0 = bytes.iter().fold(self.0, |h, &b| (h ^ u64::from(b)).wrapping_mul(0x100000001b3));
    }
    fn finish(&self) -> u64 {
        self.0
    }
}
