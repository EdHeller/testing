//! What both native programs share: the window with the site in the system's web view (WebView2 on Windows, WKWebView on macOS,
//! WebKitGTK on Linux, through wry and tao), downloads, links that leave the site, and finding the site folder.

use std::borrow::Cow;
use std::path::{Component, Path, PathBuf};

use base64::Engine as _;
use tao::event::{Event, StartCause, WindowEvent};
use tao::event_loop::{ControlFlow, EventLoopBuilder};
use tao::window::WindowBuilder;
use wry::http::{header, Request, Response, StatusCode};
use wry::{NewWindowResponse, RequestAsyncResponder, WebViewBuilder, WebViewId};

/// The script that turns the page's downloads into messages to the app (see dl.js).
pub const DOWNLOAD_SCRIPT: &str = include_str!("dl.js");

/// The site folder: `--site <folder>` if given, else `site` next to the program (or in the macOS bundle's Resources), else the program's
/// own folder or the working directory if it holds index.html.
pub fn find_site(arg: Option<PathBuf>) -> Result<PathBuf, String> {
    if let Some(dir) = arg {
        return if dir.join("index.html").is_file() { Ok(dir) } else { Err(format!("{}: no index.html there", dir.display())) };
    }
    let mut candidates = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        let exe = exe.canonicalize().unwrap_or(exe);
        if let Some(dir) = exe.parent() {
            candidates.push(dir.join("site"));
            candidates.push(dir.join("../Resources/site"));
            candidates.push(dir.to_path_buf());
        }
    }
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(cwd.join("site"));
        candidates.push(cwd);
    }
    candidates
        .into_iter()
        .find(|d| d.join("index.html").is_file())
        .ok_or_else(|| "no site folder found: put the site in a folder named site next to the program, or pass --site <folder>".into())
}

/// A path inside `base` for a URL path or a page's file name; None if it would leave `base` (`..`, a drive or a root of its own).
pub fn path_inside(base: &Path, path: &str) -> Option<PathBuf> {
    let mut out = base.to_path_buf();
    for c in Path::new(path.trim_start_matches(['/', '\\'])).components() {
        match c {
            Component::Normal(p) => out.push(p),
            Component::CurDir => {}
            _ => return None,
        }
    }
    Some(out)
}

/// Decodes %XX escapes (the page writes names with encodeURIComponent).
pub fn percent_decode(s: &str) -> String {
    let b = s.as_bytes();
    let mut out = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        if b[i] == b'%' && i + 2 < b.len() {
            if let Ok(v) = u8::from_str_radix(&s[i + 1..i + 3], 16) {
                out.push(v);
                i += 3;
                continue;
            }
        }
        out.push(b[i]);
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

/// The Content-Type the site's files need (workers and modules are refused with the wrong one).
pub fn mime_type(path: &Path) -> &'static str {
    match path.extension().and_then(|e| e.to_str()).map(|e| e.to_ascii_lowercase()).as_deref() {
        Some("html" | "htm") => "text/html; charset=utf-8",
        Some("js" | "mjs") => "text/javascript; charset=utf-8",
        Some("css") => "text/css; charset=utf-8",
        Some("json") => "application/json",
        Some("webmanifest") => "application/manifest+json",
        Some("wasm") => "application/wasm",
        Some("svg") => "image/svg+xml",
        Some("png") => "image/png",
        Some("ico") => "image/x-icon",
        Some("woff2") => "font/woff2",
        Some("txt" | "c" | "cc" | "cpp" | "h" | "hpp" | "md" | "s" | "asm") => "text/plain; charset=utf-8",
        _ => "application/octet-stream",
    }
}

/// The file a request for `url_path` gets from the site (a folder gives its index.html).
pub fn site_file(site: &Path, url_path: &str) -> Option<PathBuf> {
    let mut p = path_inside(site, &percent_decode(url_path))?;
    if p.is_dir() {
        p.push("index.html");
    }
    p.is_file().then_some(p)
}

/// A file name the save dialog accepts (the page may suggest one with / or : in it).
pub fn safe_file_name(name: &str) -> String {
    let n: String = name.chars().map(|c| if "/\\:*?\"<>|".contains(c) || c.is_control() { '_' } else { c }).collect();
    let n = n.trim().trim_matches('.').to_string();
    if n.is_empty() {
        "download".into()
    } else {
        n
    }
}

/// Splits a download message ("name\nbase64") from dl.js.
pub fn parse_download(message: &str) -> Option<(String, Vec<u8>)> {
    let (name, data) = message.split_once('\n')?;
    let bytes = base64::engine::general_purpose::STANDARD.decode(data.trim_end()).ok()?;
    Some((safe_file_name(name), bytes))
}

/// A custom protocol that serves the site from a folder, read on a thread of its own so the window does not wait for large files.
pub fn site_protocol(site: PathBuf) -> impl Fn(WebViewId, Request<Vec<u8>>, RequestAsyncResponder) + Send + Sync + 'static {
    move |_id, request, responder| {
        let site = site.clone();
        std::thread::spawn(move || {
            let path = request.uri().path().to_string();
            let response = match site_file(&site, &path).map(|f| (std::fs::read(&f), f)) {
                Some((Ok(bytes), f)) => Response::builder()
                    .header(header::CONTENT_TYPE, mime_type(&f))
                    .header(header::CACHE_CONTROL, "no-cache")
                    .header(header::ACCESS_CONTROL_ALLOW_ORIGIN, "*")
                    .body(Cow::Owned(bytes)),
                _ => Response::builder()
                    .status(StatusCode::NOT_FOUND)
                    .header(header::CONTENT_TYPE, "text/plain")
                    .body(Cow::Borrowed(&b"not found"[..])),
            };
            responder.respond(response.unwrap());
        });
    }
}

enum UserEvent {
    Save(String, Vec<u8>),
    DevTools,
}

/// Answers the requests of a custom protocol (see `site_protocol`).
pub type ProtocolHandler = Box<dyn Fn(WebViewId, Request<Vec<u8>>, RequestAsyncResponder) + Send + Sync + 'static>;

/// What the window shows and how.
pub struct WindowOptions {
    pub title: String,
    /// The first page.
    pub url: String,
    /// Pages whose address starts with this stay in the window; other links open in the system's browser.
    pub origin: String,
    /// A custom protocol (name, handler) to register, for a site that has no server.
    pub protocol: Option<(String, ProtocolHandler)>,
    /// Windows: serve the custom protocol as https://<name>.localhost/ (else http://).
    pub https_scheme: bool,
}

/// Opens the window and runs until it is closed; then calls `on_exit` and ends the process.
pub fn run_window(options: WindowOptions, on_exit: impl FnOnce() + 'static) -> ! {
    let event_loop = EventLoopBuilder::<UserEvent>::with_user_event().build();
    let window = WindowBuilder::new()
        .with_title(&options.title)
        .with_inner_size(tao::dpi::LogicalSize::new(1280.0, 860.0))
        .build(&event_loop)
        .unwrap_or_else(|e| fail(&format!("cannot open a window: {e}")));

    let proxy = event_loop.create_proxy();
    let origin = options.origin.clone();
    let origin2 = options.origin.clone();
    let mut builder = WebViewBuilder::new()
        .with_url(&options.url)
        .with_devtools(true)
        .with_initialization_script(DOWNLOAD_SCRIPT)
        .with_ipc_handler(move |request: Request<String>| {
            let message = request.body();
            if message == "\u{1}devtools" {
                let _ = proxy.send_event(UserEvent::DevTools);
            } else if let Some((name, bytes)) = parse_download(message) {
                let _ = proxy.send_event(UserEvent::Save(name, bytes));
            } else {
                eprintln!("message from the page: {}", message.chars().take(200).collect::<String>().escape_debug());
            }
        })
        .with_navigation_handler(move |url: String| {
            if stays_in_window(&url, &origin) {
                return true;
            }
            let _ = webbrowser::open(&url);
            false
        })
        .with_new_window_req_handler(move |url: String, _features| {
            // (a page of the site that asks for a window of its own, served over http, opens in the browser too)
            if (url.starts_with("http:") || url.starts_with("https:"))
                && (!url.starts_with(&origin2) || origin2.starts_with("http://127.0.0.1"))
            {
                let _ = webbrowser::open(&url);
            }
            NewWindowResponse::Deny
        });
    if let Some((name, handler)) = options.protocol {
        builder = builder.with_asynchronous_custom_protocol(name, handler);
    }
    #[cfg(windows)]
    {
        use wry::WebViewBuilderExtWindows;
        builder = builder.with_https_scheme(options.https_scheme);
    }
    #[cfg(not(windows))]
    let _ = options.https_scheme;

    #[cfg(any(target_os = "linux", target_os = "dragonfly", target_os = "freebsd", target_os = "netbsd", target_os = "openbsd"))]
    let webview = {
        use tao::platform::unix::WindowExtUnix;
        use wry::WebViewBuilderExtUnix;
        builder.build_gtk(window.default_vbox().expect("a GTK window"))
    };
    #[cfg(not(any(target_os = "linux", target_os = "dragonfly", target_os = "freebsd", target_os = "netbsd", target_os = "openbsd")))]
    let webview = builder.build(&window);
    let webview = webview.unwrap_or_else(|e| fail(&format!("cannot start the web view: {e}")));

    let mut on_exit = Some(on_exit);
    event_loop.run(move |event, _, control_flow| {
        *control_flow = ControlFlow::Wait;
        match event {
            Event::NewEvents(StartCause::Init) => {}
            Event::WindowEvent { event: WindowEvent::CloseRequested, .. } => *control_flow = ControlFlow::Exit,
            Event::UserEvent(UserEvent::DevTools) => webview.open_devtools(),
            Event::UserEvent(UserEvent::Save(name, bytes)) => {
                if let Some(path) = dialogs::save_as(&window, &name) {
                    if let Err(e) = std::fs::write(&path, &bytes) {
                        dialogs::error(Some(&window), "Save failed", &format!("{}: {e}", path.display()));
                    }
                }
            }
            Event::LoopDestroyed => {
                if let Some(f) = on_exit.take() {
                    f();
                }
            }
            _ => {}
        }
    })
}

/// The Save As dialog and error messages. GTK's own on Linux and the BSDs, on the main thread where tao runs GTK (rfd's GTK dialogs run
/// GTK on a thread of their own, which does not work beside tao); rfd's elsewhere (the system's dialogs on Windows and macOS).
#[cfg(any(target_os = "linux", target_os = "dragonfly", target_os = "freebsd", target_os = "netbsd", target_os = "openbsd"))]
mod dialogs {
    use gtk::prelude::*;
    use std::path::PathBuf;
    use tao::platform::unix::WindowExtUnix;

    pub fn save_as(window: &tao::window::Window, name: &str) -> Option<PathBuf> {
        let dialog = gtk::FileChooserDialog::with_buttons(
            Some("Save"),
            Some(window.gtk_window()),
            gtk::FileChooserAction::Save,
            &[("_Cancel", gtk::ResponseType::Cancel), ("_Save", gtk::ResponseType::Accept)],
        );
        dialog.set_do_overwrite_confirmation(true);
        dialog.set_current_name(name);
        let path = (dialog.run() == gtk::ResponseType::Accept).then(|| dialog.filename()).flatten();
        dialog.close();
        path
    }

    pub fn error(window: Option<&tao::window::Window>, title: &str, message: &str) {
        if !gtk::is_initialized_main_thread() && gtk::init().is_err() {
            return;
        }
        let dialog = gtk::MessageDialog::new(
            window.map(|w| w.gtk_window()),
            gtk::DialogFlags::MODAL,
            gtk::MessageType::Error,
            gtk::ButtonsType::Close,
            message,
        );
        dialog.set_title(title);
        dialog.run();
        dialog.close();
    }
}

#[cfg(not(any(target_os = "linux", target_os = "dragonfly", target_os = "freebsd", target_os = "netbsd", target_os = "openbsd")))]
mod dialogs {
    use std::path::PathBuf;

    pub fn save_as(window: &tao::window::Window, name: &str) -> Option<PathBuf> {
        rfd::FileDialog::new().set_file_name(name).set_parent(window).save_file()
    }

    pub fn error(window: Option<&tao::window::Window>, title: &str, message: &str) {
        let mut dialog = rfd::MessageDialog::new().set_level(rfd::MessageLevel::Error).set_title(title).set_description(message);
        if let Some(w) = window {
            dialog = dialog.set_parent(w);
        }
        dialog.show();
    }
}

fn stays_in_window(url: &str, origin: &str) -> bool {
    url.starts_with(origin) || url.starts_with("about:") || url.starts_with("blob:") || url.starts_with("data:")
}

static NO_WINDOWS: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// Errors are only printed from now on, with no message box (for a program run without a window, as by --server).
pub fn without_windows() {
    NO_WINDOWS.store(true, std::sync::atomic::Ordering::Relaxed);
}

/// Shows an error (a message box too, since a window program may have no terminal) and ends the process.
pub fn fail(message: &str) -> ! {
    eprintln!("{message}");
    if !NO_WINDOWS.load(std::sync::atomic::Ordering::Relaxed) {
        dialogs::error(None, "Wasm Clang Playground", message);
    }
    std::process::exit(1)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn paths() {
        let b = Path::new("/site");
        assert_eq!(path_inside(b, "/a/b.js"), Some(PathBuf::from("/site/a/b.js")));
        assert_eq!(path_inside(b, "./a"), Some(PathBuf::from("/site/a")));
        assert_eq!(path_inside(b, "/a/../../etc"), None);
        assert_eq!(percent_decode("a%20b%2Fc%"), "a b/c%");
        assert_eq!(safe_file_name("a/b:c.tar"), "a_b_c.tar");
        assert_eq!(parse_download("x.txt\naGk="), Some(("x.txt".into(), b"hi".to_vec())));
    }
}
