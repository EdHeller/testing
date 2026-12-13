Wasm Clang Playground (Wasmtime): the playground in its own window, with clang, lld and the other tools running natively in
Wasmtime instead of the web view's WebAssembly engine.

Keep the program, WebView2Loader.dll (Windows only) and the "site" folder together in one folder, then start the program:
  Windows : WasmClangPlayground.exe
  macOS   : ./WasmClangPlayground     (one program for Intel and Apple silicon)
  Linux   : ./WasmClangPlayground     (WebKitGTK 4.1: the packages libwebkit2gtk-4.1-0 and libgtk-3-0)

Options:  --site <folder>   another site folder        --port N   the port (default 8765, or the next free one)
          --server          no window: prints the address; open it in any browser (the tools still run in Wasmtime)
          --files <folder>  the folder the tools work in (default: a new one in the temporary folder, removed on exit)

How it works: a small web server on 127.0.0.1 (nothing else can reach it, and it answers only its own pages) serves the site
and lets the page run the tools in Wasmtime, on files in a real folder. The first start compiles clang and lld to machine code
(about a minute); that is kept in the cache (Windows %LOCALAPPDATA%, macOS ~/Library/Caches, Linux ~/.cache; the folder
"wasm-clang-wasmtime"), so later starts are quick.
The LibreSprite image editor and the Ghidra decompiler still run in the web view, and so do the programs you start with Run.
Downloads ask where to save. F12 opens the developer tools. Links to other web pages open in your browser.
macOS: the program is not signed by Apple; if macOS refuses it, run  xattr -dr com.apple.quarantine <folder>  once.

Source: native/ in the playground's repository (Rust: Wasmtime, wry and tao).
