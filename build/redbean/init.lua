-- wasm-clang playground in one file (redbean, Cosmopolitan): serves the site from this file's own zip on this machine only,
-- and opens it in the browser. clang, lld and the other tools run in the browser as WebAssembly (WASI), as on the website.
-- Port 8766, so the browser's offline copy of the site (its service worker) is the same on every start.
ProgramAddr('127.0.0.1')
ProgramPort(8766)
ProgramCache(0)
HidePath('/usr/share/zoneinfo/')
HidePath('/usr/share/ssl/')
HidePath('/.symtab.amd64')
HidePath('/.symtab.arm64')
print('wasm-clang playground: http://127.0.0.1:8766/index.html  (close this window, or Ctrl+C, to stop)')
LaunchBrowser('/index.html')
