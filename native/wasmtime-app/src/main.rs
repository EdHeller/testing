//! The playground with the compiler running natively: a local web server serves the site and lets the page run clang, lld and the other
//! WASI tools in Wasmtime, on a real folder, instead of in the web view's WebAssembly engine. The page is shown in a window of its own (the
//! system's web view, as in the desktop program), or with --server in any browser.
//!
//! usage: wasm-clang-wasmtime [--site <folder>] [--port <n>] [--server] [--files <folder>]
#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

mod runner;
mod server;
mod tar;

use std::path::PathBuf;
use std::sync::Arc;

const USAGE: &str = "usage: wasm-clang-wasmtime [--site <folder>] [--port <n>] [--server] [--files <folder>]
  --site <folder>   the playground's files (default: site next to the program)
  --port <n>        the port on 127.0.0.1 (default 8765, or the next free one)
  --server          no window: print the address and serve until Ctrl+C (open it in a browser)
  --files <folder>  the folder the tools work in (default: a new one in the temporary folder, removed on exit)";

fn main() {
    #[cfg(windows)]
    unsafe {
        // (a window program has no console of its own: print to the one it was started from, if any)
        windows_sys::Win32::System::Console::AttachConsole(windows_sys::Win32::System::Console::ATTACH_PARENT_PROCESS);
    }
    let (mut site, mut port, mut headless, mut files) = (None, None, false, None);
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        match a.as_str() {
            "--site" => site = args.next().map(PathBuf::from),
            "--port" => port = Some(args.next().and_then(|p| p.parse::<u16>().ok()).unwrap_or_else(|| shell::fail(USAGE))),
            "--server" => {
                headless = true;
                shell::without_windows();
            }
            "--files" => files = args.next().map(PathBuf::from),
            "--version" => {
                println!("wasm-clang-wasmtime {} (Wasmtime {})", env!("CARGO_PKG_VERSION"), WASMTIME_VERSION);
                return;
            }
            "-h" | "--help" => {
                println!("{USAGE}");
                return;
            }
            _ => shell::fail(&format!("unknown argument: {a}\n{USAGE}")),
        }
    }
    let site = shell::find_site(site).unwrap_or_else(|e| shell::fail(&e));
    let (root, temporary) = match files {
        Some(f) => (f, false),
        None => (std::env::temp_dir().join(format!("wasm-clang-files-{}", std::process::id())), true),
    };
    // A run that did not end normally leaves its folder: each run holds a lock on <folder>.lock while it lives, so a folder whose lock
    // can be taken is left over, and goes.
    let _lock = temporary.then(|| {
        remove_left_over_folders();
        let lock = std::fs::File::create(root.with_extension("lock")).ok()?;
        lock.try_lock().ok()?;
        Some(lock)
    });
    std::fs::create_dir_all(&root).unwrap_or_else(|e| shell::fail(&format!("{}: {e}", root.display())));
    let root = root.canonicalize().unwrap_or(root);
    let cache = dirs::cache_dir().map(|d| d.join("wasm-clang-wasmtime"));

    // The port: the one asked for, else 8765 or the next free one
    let (server, port) = match port {
        Some(p) => (tiny_http::Server::http(("127.0.0.1", p)).unwrap_or_else(|e| shell::fail(&format!("port {p}: {e}"))), p),
        None => (8765..8800)
            .find_map(|p| tiny_http::Server::http(("127.0.0.1", p)).ok().map(|s| (s, p)))
            .unwrap_or_else(|| shell::fail("no free port between 8765 and 8799: pass --port")),
    };

    let runner = Arc::new(Runner::new(site.clone(), root.clone(), cache).unwrap_or_else(|e| shell::fail(&format!("Wasmtime: {e:#}"))));
    runner.warm_up(&["clang", "lld"]);
    let app = Arc::new(server::App { site, root: root.clone(), runner, port });

    let cleanup = {
        let root = root.clone();
        move || {
            if temporary {
                let _ = std::fs::remove_dir_all(&root);
                let _ = std::fs::remove_file(root.with_extension("lock"));
            }
        }
    };
    let on_signal = cleanup.clone();
    let _ = ctrlc::set_handler(move || {
        on_signal();
        std::process::exit(0);
    });

    let address = format!("http://127.0.0.1:{port}/");
    println!("Wasm Clang Playground on {address}index.html  (Wasmtime runs the compiler; Ctrl+C stops)");
    if headless {
        app.serve(server, 16);
        cleanup();
        return;
    }
    std::thread::spawn(move || app.serve(server, 16));
    shell::run_window(
        shell::WindowOptions {
            title: "Wasm Clang Playground (Wasmtime)".into(),
            url: format!("{address}index.html"),
            origin: address,
            protocol: None,
            https_scheme: false,
        },
        cleanup,
    )
}

use runner::Runner;

fn remove_left_over_folders() {
    let Ok(entries) = std::fs::read_dir(std::env::temp_dir()) else { return };
    for e in entries.flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        let Some(pid) = name.strip_prefix("wasm-clang-files-").and_then(|n| n.strip_suffix(".lock")) else { continue };
        if !pid.chars().all(|c| c.is_ascii_digit()) {
            continue;
        }
        let taken = std::fs::File::options().write(true).open(e.path()).and_then(|f| f.try_lock().map_err(std::io::Error::other));
        if taken.is_ok() {
            let _ = std::fs::remove_dir_all(std::env::temp_dir().join(format!("wasm-clang-files-{pid}")));
            let _ = std::fs::remove_file(e.path());
        }
    }
}

/// The Wasmtime this was built with (from Cargo.lock, see build.rs).
pub const WASMTIME_VERSION: &str = env!("WASMTIME_VERSION");
