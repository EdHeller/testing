Wasm Clang Playground: the whole playground in a window of its own. No web server, no browser, no Python, no Node.

Keep the program, WebView2Loader.dll (Windows only) and the "site" folder together in one folder, then start the program:
  Windows : WasmClangPlayground.exe   (Microsoft Edge WebView2, part of Windows 11 and of up-to-date Windows 10)
  macOS   : ./WasmClangPlayground     (WKWebView, part of macOS)
  Linux   : ./WasmClangPlayground     (WebKitGTK 4.1: the packages libwebkit2gtk-4.1-0 and libgtk-3-0)

How it works: the program is a window around the web view the system already has. It answers the page's requests itself from
the "site" folder, so nothing listens on a port. Everything runs in the web view, as in a browser.
Downloads (Save, Download) ask where to save. F12 opens the developer tools. Links to other web pages open in your browser.
Option: --site <folder> uses another site folder.
If the window stays blank on Windows, the WebView2 runtime is missing: https://developer.microsoft.com/microsoft-edge/webview2/
macOS: the program is not signed by Apple; if macOS refuses it, run  xattr -dr com.apple.quarantine <folder>  once.

Source: native/ in the playground's repository (Rust: wry and tao).
