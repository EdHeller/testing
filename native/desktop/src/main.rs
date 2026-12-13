//! The playground in a window of its own, with no server: the system's web view (WebView2 on Windows) gets the site's files from a custom
//! protocol that reads the `site` folder. Everything runs in the web view's own WebAssembly engine, as in a browser.
//!
//! usage: wasm-clang-desktop [--site <folder>]
#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

use std::path::PathBuf;

fn main() {
    let mut site = None;
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        match a.as_str() {
            "--site" => site = args.next().map(PathBuf::from),
            "--version" => {
                println!("wasm-clang-desktop {}", env!("CARGO_PKG_VERSION"));
                return;
            }
            "-h" | "--help" => {
                println!("usage: wasm-clang-desktop [--site <folder>]\nShows the Wasm Clang Playground from the site folder (default: site next to the program).");
                return;
            }
            _ => shell::fail(&format!("unknown argument: {a}")),
        }
    }
    let site = shell::find_site(site).unwrap_or_else(|e| shell::fail(&e));
    // WebView2 serves a custom protocol as http(s)://<name>.localhost/; WebKit and WKWebView as <name>://localhost/
    let origin = if cfg!(windows) { "https://app.localhost/" } else { "app://localhost/" };
    shell::run_window(
        shell::WindowOptions {
            title: "Wasm Clang Playground".into(),
            url: format!("{origin}index.html"),
            origin: origin.into(),
            protocol: Some(("app".into(), Box::new(shell::site_protocol(site)))),
            https_scheme: true,
        },
        || {},
    )
}
