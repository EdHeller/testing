# Native programs (Rust)

Two programs that show the playground in a window of its own, with the web view the system already has (through `wry` and `tao`):
WebView2 on Windows, WKWebView on macOS, WebKitGTK 4.1 on Linux.

| Folder | Program | What runs the compiler |
|---|---|---|
| `desktop/` | `wasm-clang-desktop` | the web view's WebAssembly engine, as in a browser. No server: the page's files come from a custom protocol (`https://app.localhost/` on Windows, `app://localhost/` elsewhere) |
| `wasmtime-app/` | `wasm-clang-wasmtime` | Wasmtime, natively. A server on 127.0.0.1 serves the site and the `/_native/*` requests of `shared.js` (see `wasmtime-app/src/server.rs`) |
| `shell/` | (library) | both: the window, the Save As window for downloads (`shell/src/dl.js` hands the page's downloads to the program), links that open in the browser, F12, finding the `site` folder |

Both read the site from `--site <folder>`, or from a folder named `site` next to the program (or the program's own folder, or the working
directory, if it holds `index.html`).

## Building

Rust 1.97 or newer (Wasmtime 51 needs it) (`cargo`). In this folder:

```bash
cargo build --release
```

The programs are `target/release/wasm-clang-desktop` and `target/release/wasm-clang-wasmtime` (`.exe` on Windows).

- **Linux** needs the WebKitGTK and GTK headers: `sudo apt-get install libwebkit2gtk-4.1-dev libgtk-3-dev` (Debian, Ubuntu).
- **Windows** needs nothing more with the MSVC toolchain. The programs load `WebView2Loader.dll`, which cargo leaves in
  `target/release/build/webview2-com-sys-*/out/x64/` (`arm64/` for ARM64): keep it next to the program.
  From Linux: `rustup target add x86_64-pc-windows-gnu`, install mingw-w64 (`x86_64-w64-mingw32-gcc`), then
  `cargo build --release --target x86_64-pc-windows-gnu`.
- **macOS**: one program for both kinds of Mac: build `--target aarch64-apple-darwin` and `--target x86_64-apple-darwin`, then
  `lipo -create -output <program> <the two>` (as `.github/workflows/native.yml` does).

`cargo test` runs the unit tests (paths, downloads, the tar reader).

## Running

```bash
target/release/wasm-clang-desktop --site ..
```

```bash
target/release/wasm-clang-wasmtime --site ..
```

`wasm-clang-wasmtime --server` opens no window: it prints the address (port 8765, or the next free one; `--port N` to choose) for any
browser. Its first start compiles clang and lld to machine code (about 40 seconds on a fast machine) and keeps it in the cache folder
(`wasm-clang-wasmtime` in `%LOCALAPPDATA%`, `~/Library/Caches` or `~/.cache`). The tools work in a new folder in the temporary folder,
removed on exit (`--files <folder>` to choose one; a folder left by a run that was killed is removed by the next start).

## Testing

With `wasm-clang-wasmtime --server --site .. --port 8765` running:

```bash
python3 tests/smoke_test.py 8765
```

```bash
cd .. && PG_URL=http://127.0.0.1:8765 node tests/playground/pg_cosmo_test.js .
```

The first checks the `/_native` requests and compiles and links a C function with clang and wasm-ld in Wasmtime; the page tests run the
whole page in Chromium against the program. `node tests/desktop_download_script_test.js` (from the repository root) checks `dl.js`.

## Packaging

```bash
python3 ../build/package_native.py wasmtime target/release/wasm-clang-wasmtime '' .. wasm-clang-wasmtime-linux-x86_64.zip
```

The first argument is `desktop` or `wasmtime`; the third is `WebView2Loader.dll` for Windows (`''` elsewhere). The zip holds
`WasmClangPlayground/` with the program, `README.txt` (`README-package-<app>.txt`) and `site/`.
