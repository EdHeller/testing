# LibreSprite as WebAssembly (work in progress)

Status: all of LibreSprite (785 files) compiles and links with wasi-sdk 34 to a 13 MB wasm32-wasip1 module
(C++ exceptions as exnref, setjmp through libsetjmp) and, run under Node with the `canvas_*` calls stubbed
(`run_in_node.js`), opens its 800x600 window and draws the start screen through the SDL3 canvas driver.

Not done: it blocks in its own event loop (the playground host calls the program once per frame), there is no
mouse/keyboard input from the page into SDL yet, threads (`base::thread`, task manager) are unavailable on
wasm32-wasip1, and nothing is wired to the playground's files or to PNG/ICO opening.

Recipe (the clone is left unmodified; a patched copy is built):
1. `deps.sh` - zlib, libpng, libjpeg-turbo, freetype with wasi-sdk (giflib sources are compiled by hand, see log).
2. Native `gen` tool: cmake 4.1+ with `-DGEN_ONLY=ON` (the repo needs CMake 4.1; `pip install cmake`).
3. `shim/` - headers for what WASI lacks (spawn.h, sys/wait.h, netdb.h, net/if.h, emscripten stand-in, pixman-version.h)
   and a small SDL3_image replacement (PNG via libpng).
4. Patched copy: httplib becomes an empty interface library, pixman is built as a subdirectory, and the files that
   guard process/network code with `__EMSCRIPTEN__` are compiled with it defined (see configure.sh).
