//! The local web server: the site's files, and the /_native/* requests with which the page (shared.js: NativeFS, API.runNative, untar)
//! uses the app's file folder and runs tools in Wasmtime. It answers only on 127.0.0.1, and only to pages of its own address.
//!
//!   GET    /_native/info                 {"native":true,...}
//!   POST   /_native/mkdir?path=<p>       makes a folder (and its parents)
//!   PUT    /_native/fs?path=<p>          writes the body to a file (making its folder)
//!   GET    /_native/fs?path=<p>          the file's bytes
//!   DELETE /_native/fs?path=<p>          removes a file (200 if there was one)
//!   POST   /_native/untar?name=<x.tar>   unpacks the site's x.tar.xz (or x.tar) into the folder
//!   POST   /_native/run                  {"module","args","stdin"} -> {"output","exit"}

use std::fs;
use std::io::{Cursor, Read};
use std::path::{Path, PathBuf};
use std::sync::Arc;

use tiny_http::{Header, Method, Request, Response, Server, StatusCode};

use crate::runner::Runner;

pub struct App {
    pub site: PathBuf,
    pub root: PathBuf,
    pub runner: Arc<Runner>,
    pub port: u16,
}

type Reply = Response<Box<dyn Read + Send>>;

fn header(name: &str, value: &str) -> Header {
    Header::from_bytes(name.as_bytes(), value.as_bytes()).unwrap()
}

fn reply(status: u16, content_type: &str, body: Vec<u8>) -> Reply {
    let len = body.len();
    Response::new(
        StatusCode(status),
        vec![header("Content-Type", content_type), header("Cache-Control", "no-store")],
        Box::new(Cursor::new(body)) as Box<dyn Read + Send>,
        Some(len),
        None,
    )
}

fn text(status: u16, message: impl Into<String>) -> Reply {
    reply(status, "text/plain; charset=utf-8", message.into().into_bytes())
}

fn header_value(request: &Request, name: &'static str) -> Option<String> {
    request.headers().iter().find(|h| h.field.equiv(name)).map(|h| h.value.as_str().to_string())
}

fn query(url: &str, key: &str) -> Option<String> {
    let q = url.split_once('?')?.1;
    q.split('&').find_map(|kv| {
        let (k, v) = kv.split_once('=').unwrap_or((kv, ""));
        (k == key).then(|| shell::percent_decode(v))
    })
}

impl App {
    /// Serves requests on `threads` threads until the process ends.
    pub fn serve(self: Arc<Self>, server: Server, threads: usize) {
        let server = Arc::new(server);
        let handles: Vec<_> = (0..threads)
            .map(|_| {
                let (app, server) = (self.clone(), server.clone());
                // (a tool runs on this thread: its WebAssembly stack lives on it, with room left for Wasmtime's own frames)
                std::thread::Builder::new()
                    .stack_size(crate::runner::WASM_STACK * 4)
                    .spawn(move || {
                        while let Ok(request) = server.recv() {
                            app.handle(request);
                        }
                    })
                    .expect("thread")
            })
            .collect();
        for h in handles {
            let _ = h.join();
        }
    }

    fn handle(&self, mut request: Request) {
        let url = request.url().to_string();
        let path = url.split('?').next().unwrap_or("/").to_string();
        let response = if !self.is_ours(&request) {
            text(403, "requests are only answered for this app's own pages")
        } else if let Some(route) = path.strip_prefix("/_native/") {
            self.native(route, &url, &mut request)
        } else {
            self.static_file(&path, request.method())
        };
        let _ = request.respond(response);
    }

    /// Only the app's own address (a page elsewhere that points a request, or a DNS name, at 127.0.0.1 gets nothing).
    fn is_ours(&self, request: &Request) -> bool {
        let ours = [format!("127.0.0.1:{}", self.port), format!("localhost:{}", self.port)];
        let host_ok = header_value(request, "Host").is_some_and(|h| ours.contains(&h));
        let origin_ok = header_value(request, "Origin").is_none_or(|o| ours.iter().any(|h| o == format!("http://{h}")));
        host_ok && origin_ok
    }

    fn static_file(&self, path: &str, method: &Method) -> Reply {
        if !matches!(method, Method::Get | Method::Head) {
            return text(405, "method not allowed");
        }
        let path = if path == "/" { "/index.html" } else { path };
        let Some(file) = shell::site_file(&self.site, path) else { return text(404, "not found") };
        match fs::File::open(&file) {
            Ok(f) => {
                let len = f.metadata().map(|m| m.len() as usize).ok();
                Response::new(
                    StatusCode(200),
                    vec![header("Content-Type", shell::mime_type(&file)), header("Cache-Control", "no-cache")],
                    Box::new(std::io::BufReader::with_capacity(1 << 20, f)) as Box<dyn Read + Send>,
                    len,
                    None,
                )
            }
            Err(e) => text(500, e.to_string()),
        }
    }

    fn file_path(&self, url: &str) -> Result<PathBuf, Reply> {
        let p = query(url, "path").ok_or_else(|| text(400, "no path"))?;
        shell::path_inside(&self.root, &p).ok_or_else(|| text(400, format!("{p}: not a path in the folder")))
    }

    fn native(&self, route: &str, url: &str, request: &mut Request) -> Reply {
        let method = request.method().clone();
        let result: Result<Reply, Reply> = (|| {
            match (route, method) {
            ("info", Method::Get) => Ok(reply(
                200,
                "application/json",
                serde_json::json!({"native": true, "engine": "wasmtime", "version": env!("CARGO_PKG_VERSION"), "wasmtime": crate::WASMTIME_VERSION})
                    .to_string()
                    .into_bytes(),
            )),
            ("mkdir", Method::Post) => {
                let p = self.file_path(url)?;
                fs::create_dir_all(&p).map_err(|e| text(500, e.to_string()))?;
                Ok(text(200, ""))
            }
            ("fs", Method::Put) => {
                let p = self.file_path(url)?;
                let mut body = Vec::new();
                request.as_reader().read_to_end(&mut body).map_err(|e| text(400, e.to_string()))?;
                if let Some(parent) = p.parent() {
                    fs::create_dir_all(parent).map_err(|e| text(500, e.to_string()))?;
                }
                fs::write(&p, body).map_err(|e| text(500, e.to_string()))?;
                Ok(text(200, ""))
            }
            ("fs", Method::Get) => {
                let p = self.file_path(url)?;
                match fs::read(&p) {
                    Ok(bytes) => Ok(reply(200, "application/octet-stream", bytes)),
                    Err(e) => Err(text(404, e.to_string())),
                }
            }
            ("fs", Method::Delete) => {
                let p = self.file_path(url)?;
                if p.is_file() && fs::remove_file(&p).is_ok() { Ok(text(200, "")) } else { Err(text(404, "no such file")) }
            }
            ("untar", Method::Post) => {
                let name = query(url, "name").ok_or_else(|| text(400, "no name"))?;
                self.untar(&name).map(|n| text(200, format!("{n} files"))).map_err(|e| text(500, e))
            }
            ("run", Method::Post) => {
                let mut body = Vec::new();
                request.as_reader().read_to_end(&mut body).map_err(|e| text(400, e.to_string()))?;
                let job: serde_json::Value = serde_json::from_slice(&body).map_err(|e| text(400, format!("bad request: {e}")))?;
                let module = job["module"].as_str().ok_or_else(|| text(400, "no module"))?;
                let args: Vec<String> = job["args"]
                    .as_array()
                    .map(|a| a.iter().map(|v| v.as_str().unwrap_or_default().to_string()).collect())
                    .unwrap_or_else(|| vec![module.to_string()]);
                let stdin = job["stdin"].as_str().unwrap_or_default().as_bytes().to_vec();
                let r = self.runner.run(module, &args, stdin).map_err(|e| text(500, e))?;
                let json = serde_json::json!({"output": String::from_utf8_lossy(&r.output), "exit": r.exit});
                Ok(reply(200, "application/json", json.to_string().into_bytes()))
            }
            _ => Err(text(404, format!("/_native/{route}: no such request"))),
        }
        })();
        result.unwrap_or_else(|e| e)
    }

    /// Unpacks a tar file of the site (compressed with xz, or not) into the folder.
    fn untar(&self, name: &str) -> Result<usize, String> {
        let plain = shell::path_inside(&self.site, name).ok_or_else(|| format!("{name}: not a file of the site"))?;
        let xz = PathBuf::from(format!("{}.xz", plain.display()));
        let open = |p: &Path| fs::File::open(p).map(|f| std::io::BufReader::with_capacity(1 << 20, f));
        let result = if xz.is_file() {
            open(&xz).and_then(|f| crate::tar::untar(liblzma::read::XzDecoder::new_multi_decoder(f), &self.root))
        } else {
            open(&plain).and_then(|f| crate::tar::untar(f, &self.root))
        };
        result.map_err(|e| format!("{name}: {e}"))
    }
}
