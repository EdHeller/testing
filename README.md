# Clang/LLD in WebAssembly

This is the demo for my CppCon 2019 talk! You can view the talk on [youtube](https://www.youtube.com/watch?v=5N4b-rU-OAA)

Thing should work, but it's still very much alpha demoware. Go to https://binji.github.io/wasm-clang to see it in action.

Most of the JavaScript code can be found here. If you're interested in the implementation of the in-memory filesystem, take a look at https://github.com/binji/llvm-project/tree/master/binji.

Some notes on how I built this, sorry that they are relatively sparse: https://gist.github.com/binji/b7541f9740c21d7c6dac95cbc9ea6fca

# Directory structure

## Shared utilities

- `clang`: clang compiler, compiled to wasm w/ WASI (preview1)
- `lld`: lld linker, compiled to wasm w/ WASI (preview1)
- `main`.css
- `memfs`: WASI (preview1) implementation of in-memory filesystem; source in `memfs_src/`,
- `shared.js`: shared utilities for all tools (web and d8)
- `shared_web.js`: shared utilities for all web tools (asm.html, index.html, etc.)
- `sysroot.tar`: C++ standard headers and libraries (from wasi-sdk; see `build/make_sysroot.sh`)
- `service_worker.js`: Service worker used by all web pages
- `worker.js`: Dedicated work used to compile/run

## Assemble 6502 code

- `6502.html`
- `6502.js`
- `vasm6502_oldstyle`: [vasm assembler](http://www.compilers.de/vasm.html) (2.0f) compiled to wasm w/ WASI

## Compile C++ code to x86/wasm assembly

- `asm.html`
- `asm.js`

## Compile C++ code in d8 (v8's console shell)

- `d8.js`

## Compile and run C++ code

- `index.html`
- `web.js`

## Playground (`index.html`, the home page)

A VS Code-style page built on the [Monaco editor](https://github.com/microsoft/monaco-editor). Monaco is shipped as
plain static files in `vendor/monaco` (the AMD build of monaco-editor 0.58.0, loaded with its own `loader.js`), so the
site needs **no node and no build step at run time**: serve the folder with any static web server
(for example `python3 -m http.server`) and open `index.html`. Node/npm was only used once to download the Monaco files.
(`playground.html` just redirects here; the original demo is `classic.html`.)

Features:

- Edit C/C++ files in a small project (Explorer with tabs, new/rename/delete, drag and drop,
  download, `.tar` of everything), run them as WebAssembly (output pane, a canvas
for `<canvas.h>` / `<canvas_main.h>` graphics, optional C++ exceptions using the
WebAssembly exnref encoding), or build them for any target in the dropdown and
download the result.

- **SDL3**: `#include <SDL3/SDL.h>` loads an SDL3 add-on automatically. On
  WebAssembly SDL draws to the page's canvas (software surfaces and renderer; use
  `SDL_MAIN_USE_CALLBACKS`, so each `SDL_AppIterate` is one animation frame). It is also
  available for Linux (5 architectures) and Windows (x86-64, ARM64), and for macOS with SDL's
  real Cocoa window driver (x86-64 and Apple silicon). The Mac build is made with a macOS SDK that
  isn't part of this repository (`build/make_sdl3_macos_cocoa.sh <SDL> <MacOSX.sdk> ...`); the result
  contains no Apple code, only empty stub `.tbd` files that tell the linker which system frameworks
  to load when the program starts. A Mac program that starts with `#define WASMCLANG_SDL_HEADLESS`
  gets a build without Cocoa instead (software surfaces only; `build/make_sdl3_macos.sh`).
- **Cosmopolitan libc** targets (`cosmo-x86_64`, `cosmo-aarch64`): x86-64 builds
  an "actually portable executable" (`program.com`) that runs on Linux, macOS,
  Windows and the BSDs; ARM64 builds `program.aarch64.elf`. They are linked with
  Cosmopolitan's `-mtiny` libraries (the default ones need cosmocc's patched GNU ld).
- **DOS 32-bit, DJGPP style** (`dos-i386`): C programs for 32-bit protected-mode DOS. clang compiles (as for `i386-pc-windows-gnu`),
  `cofffix.js` turns the object into what DJGPP's COFF linker expects, and DJGPP's own GNU ld (binutils 2.30, built to WebAssembly
  as `djld.xz`; `build/make_djgpp_ld.sh` rebuilds it from the vanilla binutils 2.30 source, see docs/DOS_IN_APE.md) links it with DJGPP's libc into a DOS `.exe` (go32 stub + COFF). `CWSDPMI.EXE`, the DPMI host, is offered
  next to it. (jart.dev's Cosmopolitan has no DOS target of its own, apart from a BIOS boot mode; this one is separate.) Sysroot:
  `build/make_dos_sysroots.sh`. **SDL3** works too (upstream SDL's own DOS port, main branch 3.5.0-dev, built with DJGPP by `build/make_sdl3_dos.sh` into `sysroot-sdl3-dos-*.tar.xz`, see docs/DOS_IN_APE.md): the software
  renderer draws into a VESA frame buffer, the keyboard and mouse deliver events. The port also has Sound Blaster audio and cooperative threads, which are not tested here. Limits: C only (the C++ names clang makes for `size_t` differ from DJGPP's libstdc++), tested in DOSBox-X
  (`tests/dos/`, `tests/playground/pg_dos_test.js`) and not on real hardware, FreeDOS or Windows. GCC's c-torture suite passes 1611 of 1702 programs at `-O2` (1622 at `-O0`; `tests/wasi/README.md`, "The other targets"). What fails
  because of DJGPP or the 32-bit target and not the playground: no `mmap`, no `__int128`, `printf` ignores the C99 `hh` modifier, the default stack is small (`unsigned _stklen = 0x100000;` in the program makes it bigger), clang's `size_t` is `unsigned int` and DJGPP's is
  `unsigned long` (only a program that declares `malloc` itself notices), and an `abort()` and a crash both end with exit code 255. A source file whose code needs 65535 or more relocations in one section is compiled again with `-ffunction-sections -fdata-sections`
  (DJGPP's linker would leave the rest unrelocated); a single function that is still too big is refused with an error.
- **Cosmopolitan DOS 32-bit, DJGPP style** (`dos-i386`, listed with the Cosmopolitan targets; it uses DJGPP's C library, not Cosmopolitan libc, and makes a separate `.exe`; DOS support in Cosmopolitan itself is [issue 563](https://github.com/jart/cosmopolitan/issues/563), and there is no 64-bit DOS extender here): C programs
  for 32-bit protected-mode DOS. clang compiles (as for `i386-pc-windows-gnu`), `cofffix.js` turns the object into what DJGPP's COFF linker expects, and
  DJGPP's own GNU ld (binutils 2.30, built to WebAssembly: `djld.xz`) links it with DJGPP's libc into a DOS `.exe`. `CWSDSTUB.EXE` (the
  CWSDPMI DPMI host as a stub) is put in front of the program, so the result is one file that needs no `CWSDPMI.EXE`; `build/dos/Makefile` does the same outside
  the page. Sysroot: `build/make_dos_sysroots.sh`. **SDL3** works too (upstream SDL's DOS port: the software renderer draws into a VESA frame buffer, keyboard and
  mouse deliver events; audio and threads are untested). Limits: C only, tested in DOSBox-X (`tests/dos/`, `tests/playground/pg_dos_test.js`), not on real hardware, FreeDOS or Windows.
- **Cosmopolitan fat + DOS** (`cosmo-fat-dos`): the fat build above, plus a 32-bit DOS `program.exe` made from the same C sources. **DOS runs `program.com` by itself**
  (`PROGRAM.COM args`, no loader; FreeDOS 1.3 (reports DOS 7.10) and DOSBox-X tested, real MS-DOS 7 not available) **with the original APE magic `MZqFpD='` kept**: DOS loads the module
  with a 16 bit page count (`0x4470 << 5` wraps, as in MS-DOS's EXEC code), so byte 9 (the second newline, now 0x0f) and the free header fields put the module, a 1 KB real-mode stub, into the zero
  padding of the APE header. The stub unpacks the DJGPP program, which is carried at the end of the file (a 48 byte trailer, `CDOSNAT1`, offset, size), into a temporary `.EXE`, runs it with the
  command line and deletes it. Needs about 508 KB of free conventional memory. Stock APE loaders, `ape`, binfmt_misc and the BIOS boot path are untouched. If the layout is not what is expected the
  plain file is made, which `APEDOS.EXE` (`build/dos/apedos.c`, `APEDOS program.com args`) runs; it is offered in both cases.
  Details, tests and the upstream draft: `docs/DOS_IN_APE.md`, `docs/UPSTREAM_PROPOSAL_APE_DOS.md`; the files are `apestub.js`, `build/dos/apestub.asm` (`build/make_apestub.sh`),
  `tests/playground/pg_cosmo_dos_self_test.js`.
  HX (japheth's DOS extender, HXRT 2.20) loads 32-bit Windows PE files with `DPMILD32` (a freestanding clang `i686-w64-mingw32` KERNEL32 program ran in DOSBox-X; it needs
  `-march=i586 -mno-sse` and has no msvcrt), but cannot host Cosmopolitan's 64-bit PE; what does work is its DPMI host: `HDPMI32.EXE` is offered next to the program
  (`HDPMI32 -r`, then run it). Tests: `tests/playground/pg_cosmo_dos_test.js`, `pg_cosmo_dos_self_test.js`.

## Install as an app (PWA)

The playground is an installable web app: `manifest.webmanifest`, icons in `icons/`, and `service_worker.js`. Browsers that support it (Chrome, Edge, Android) offer **Install** in the address bar and in a small hint at the bottom of the page; on iOS use Share, then Add to Home Screen. The hint also has **Keep offline (about 40 MB)**, which stores the compiler, linker and the default sysroots. Toolchain files (`.xz`, `.tar.xz`, Monaco) are cached on first use anyway; targets you never built need to be downloaded once while online. All URLs are relative, so it works from a sub-path or an mdBook. Details and tests: [docs/PWA.md](docs/PWA.md).

## Running on your own machine (WASI)

`local/wasmcc.js` is the playground's compiler as a command line tool: `node local/wasmcc.js hello.cpp --run`. It needs Node 24 or newer
and nothing else (no xz, no compiler, no network), on Windows, macOS or Linux, and makes plain WASI programs that also run in wasmtime,
wasmer and Node's own WASI. See `local/README.md`; tested by `tests/wasi/wasmcc_test.js` (with no `xz` on the PATH).

The whole site is static: `python3 -m http.server 8000` in its folder is all that is needed (no CDN, no network; the libraries are in `vendor/`).

### Without a web server, and without Node

- **A window of its own (no server):** `desktop-native/` is a small Rust program (`wry`/`tao`: the system's web view, WebView2 on Windows)
  that shows the files of the `site` folder next to it through a private address (`https://app.localhost/` on Windows), so there is no port
  and nothing to start first. Downloads go through one Save As window (a script in the page hands the bytes to the program). `build/package_desktop_native.py`
  zips it with `WebView2Loader.dll` and the site; the Windows x64 program was cross compiled on Linux with llvm-mingw (the recipe is in that
  script). Tried on Windows 11 (opens, downloads work). macOS and Linux builds are the same source but were not built or run.
- **The compiler without Node:** `wasmcc` for Windows with wasmtime instead of Node (`build/gen_wasmcc_cmd.py` writes `wasmcc.cmd`; clang.wasm,
  lld and the sysroot folder go next to `wasmtime.exe`). The command lines were run on Linux through wasmtime's Python bindings; `wasmcc.cmd` and
  `wasmtime.exe` themselves were not tried.
- **The site served by wasmtime:** `local/serve/server.c` is a static web server for WASI (`wasmtime run --tcplisten 127.0.0.1:8000 --dir site::/ server.wasm`).
  Its request handling was tested natively on Linux; the wasmtime side was not run.
- **WSL:** a Cosmopolitan `.com` starts with `MZ`, so WSL's interop can hand it to Windows. Run it with `sh ./program.com` (or turn the
  `WSLInterop` binfmt entry off) and look for `platform Linux` in the SDL tour's output.

## Playground editor features

The playground looks like VS Code: one icon on the left (it shows and hides the whole side bar: Explorer and the Run and Build options), Explorer with folders and subfolders (right-click, drag to move,
drop files onto a folder), tabs, breadcrumbs, minimap, code folding (Ctrl+Shift+[ / ], Ctrl+K Ctrl+0 / Ctrl+K Ctrl+J),
Problems panel, status bar and a command palette (Ctrl+Shift+P; Ctrl+P opens files). Dark mode is the default
(the sun/moon button at the top right switches). Format Document (Shift+Alt+F, or "Format when saving") runs clang-format as WebAssembly
(`clang-format.xz`; a `.clang-format` file in the project overrides the chosen style). "Check Code (Lint)" compiles
every source with `-Wall -Wextra -Wpedantic -Wshadow` without linking; ordinary Runs use `-Wall -Wextra` unless unticked.
Folders named `include` or `inc` are added to the include path. Program output and input are UTF-8 (emoji work).

The play and stop buttons at the top right of the editor (in the row of the file tabs) run and stop the program (F5 or Ctrl+Enter); the Build button in the Run and Build options builds for the chosen system.
**Code help (what Monaco does for TypeScript, JSON and CSS, for C and C++).** The Monaco editor ships language services for those languages; here the same features work for C and C++, from `cppservice.js`, which reads the project with a small scanner (there is no language server: clang runs as a compiler). It gives: suggestions (keywords, snippets such as `for`, `main`, `class`, the project's functions, types, macros and members, the C library, `std::` names, `#include` names; functions are inserted with their parameters as placeholders); hover (declaration, the comment above it, a function's parameters); signature help while you type a call; Go to Definition and Declaration (F12, also into another file), Find All References, Rename Symbol (F2 in the editor; all files, whole names in the code, not in comments or strings), highlight of the same name, outline (Ctrl+Shift+O) and breadcrumbs, folding of blocks, `#if` and comments, expand selection (Shift+Alt+Right), links on `#include "file"`, a `▶ Run` and `✓ Check Code` above `main`, quick fixes (Ctrl+.) made from clang's own fix-it hints (a missing `;`, a misspelled name), and two options that are off by default: parameter name hints (`add(a: 1, b: 2)`) and reference counts above functions. They are in the Run and Build options ("Code help" turns them all off). The scanner alone does not know types (`c.` would offer every member of the project, and a rename changes every use of the name), so **Type info from clang** (on by default) asks clang itself, in the background: after a `.`, `->` or `::` the members clang finds for that very variable, with their types; while you type a call, the overloads of the function (`-code-completion-at`); on hover, the real type of a variable or expression (`v : std::vector<int>`), found by a probe statement `__typeof__(x) *p; p->__vibe` whose error message names the type; and, if "Show types of auto variables" is ticked, the deduced type after each `auto` name. A question takes about a second, is given up after 6 seconds (the scanner's answer stands) and is not asked while a program runs. **Checks while typing** chooses what the squiggles say: Errors only, Normal (the Warnings box: -Wall -Wextra) or Strict (adds -Wpedantic -Wshadow -Wconversion -Wformat=2 -Wnull-dereference -Wcast-qual -Wold-style-cast -Woverloaded-virtual). `cppservice_clang_test.js` tests the parsers of clang's output, `pg_clanghelp_test.js` the page. **Analyze (Static Analyzer)** runs clang's static analyzer (`clang -analyze`, built into the shipped clang when it is built with `build/build_llvm.sh`) over every source file and lists what it finds with the path that leads there ("Memory is allocated", "Taking false branch", "Use of memory after it is released"): leaks, use after free, null dereferences, garbage values, division by zero, array bounds; "Analyzer checks" chooses Standard or Thorough (adds security, nullability, taint, padding, portability). It is slower than Check Code and needs code that compiles. `pg_analyzer_test.js` tests it. **Layout.** The Run and Build options are in four sections that fold (Build and run, Check the code, Editor help, Formatting); which are open is remembered. On a narrow screen (up to 760 px) the side bar is a drawer: the file icon opens it over the editor, a tap outside or picking a file closes it; the controls are bigger for fingers, fields use 16 px text so that iOS does not zoom, there is no minimap, and the panel below the editor scrolls its tabs. `pg_sections_test.js` tests the sections and the phone layout (the other browser tests open all sections first, see `pg2_lib.js`). **libc++ checks** (Run options, default Debug): C++ programs are built with libc++'s hardening in Debug mode, so an out-of-range `std::vector[]`, `front()` of an empty container or a null `unique_ptr` dereference stops the program with a message (`vector.h:414: libc++ Hardening assertion __n < size() failed: vector[] index out of bounds`) instead of a bare `unreachable executed`; Extensive and Fast check as much without the message, None leaves such a mistake as undefined behaviour. A program that traps anyway (abort, a bad pointer, a division by zero, runaway recursion) gets a hint line under the error. `pg_trap_test.js` tests it. **Tidy (clang-tidy)** runs clang-tidy (`clang-tidy.xz`, about 10 MB, fetched the first time it is used; build it with `ninja clang-tidy` after `build/build_llvm.sh`, and pack it with `CLANG_TIDY=<clang-tidy.wasm> build/package_site.sh`) over every source file with the project's compiler options: bug-prone code, modernization, performance, readability and the analyzer's checks, each finding marked with its check name. The list of checks is the "Tidy checks" field (a `-checks=` list; a `.clang-tidy` file in the project replaces it). The fixes it can make are kept, not applied: **Apply tidy fixes** puts them in the editor as one step that Ctrl+Z undoes. `pg_tidy_test.js` tests it. The clang is built with the analyzer, which makes `clang.xz` about 6 MB larger. `tests/playground/cppservice_unit_test.js` tests the scanner, `pg_codehelp_test.js` the page.

**Squiggles while you type.** A moment after you stop typing, the project is checked in the background (the compiler's syntax check, with the warnings of the Run options) and the problems are underlined in the editor like Monaco does for the languages it knows: red for errors, yellow for warnings, with the message on hover and in the Problems panel and the status bar. Every file of the project is checked, not just the open one; nothing is checked while a program runs, is paused or animates, and the check catches up afterwards. The option "Underline problems as you type" in the Run and Build options turns it off (Run and Check Code still underline what they find). `tests/playground/pg_squiggle_test.js` tests it.

**Pause and breakpoints.** Click in the gutter of the editor (or press F9) to set a breakpoint, a red dot. Run stops at it, marks the line, shows what the program has printed so far, and waits: Continue (F5, or the button at the top right) goes on, Pause (F6) stops a running program anywhere in your own code, also in a loop that never ends, and Stop ends it. A breakpoint on a line with no code (a comment, a declaration) is shown as a hollow circle. With breakpoints the program is built with `-O0` (unless the compiler options say `-O`) so that the lines match. The breakpoints are kept in the browser and move with the text. How it works: the program is built with line tables, and `wasmdebug.js` rewrites the finished `.wasm`: a call in front of the machine code of each breakpoint line, and a cheap check at every function and loop of the project's own code (the library's code is left alone); the calls wait with JavaScript Promise Integration, so it needs Chrome or Edge 137 or later (the option "Pause and breakpoints" in the Run and Build options is greyed out elsewhere, and can be unticked for full speed in long loops). `tests/wasi/debug_tests.js` tests the rewriting in Node, `tests/playground/pg_debug_test.js` the page.
The compiler's default language standard is C23 and C++23 with the GNU extensions (`-std=gnu23`, `-std=gnu++23`); a `-std=` in the compiler options changes it (`tests/wasi/std_check.js` prints what is in effect). A plain `inline` function in C (no `static`) needs the optimizer to inline it, as the C standard says; at `-O0` use `static inline`.
C++ exceptions are on by default where the browser supports them (not with Data Saver on; the choice is remembered).
The **Linker** panel (tested in `tests/playground/pg_linker_flags_test.js`, against the real linker for musl, glibc, WebAssembly, Windows, macOS and Cosmopolitan) shows the linker command Run and Build will use, takes extra linker options, and can add a linker script from the
project (`-T`); for WebAssembly only options apply (wasm-ld has no scripts). Options are written as for lld; `-Wl,a,b` and `-Xlinker a` are
accepted, project files and folders can be named as in the Explorer (`--version-script=v.map`, `-L. -lmine` for a `libmine.a` in the project), and a
`-Map=file` is returned with the build. `-pie` (with `-fPIC`) makes a static-pie on musl and a PIE executable on glibc.

The **Compiler** panel (`tests/playground/pg_compiler_flags_test.js`) adds options to the compile command of every source file in Run, Build and Check Code, and shows the resulting `clang -cc1` command. They are written as for a compiler driver (`-fPIC`, `-fPIE`, `-O3`, `-g`, `-DNAME=1`, `-std=c++20`, `-Wall -Werror`, `-Iinc`, `-include config.h`, `-march=...`, `-mavx2`, `-fno-exceptions`) and translated; `-Xclang flag` passes a flag to the compiler itself. A `-std=c++..` applies only to C++ files and a `-std=c..` only to C files, and project files and folders can be named as in the Explorer.

## Running programs that wait for input, and the image editor

A program with its own loop (SDL_WaitEvent, SDL_Delay, `sleep`) runs in the worker with JavaScript Promise Integration
(JSPI): while it waits, the worker is free, so the page can show its canvas, send it mouse and keyboard events and stop it.
SDL3 (the canvas video driver in `build/sdl3-wasi`) gets those events from the page through `canvas_pollEvent`; the keys
reach the program only while the canvas has the focus (click it), so Ctrl+S and friends belong to the program then. Output
of such a program appears as it is printed (standard output looks like a terminal to it). Browsers without JSPI (Chrome
and Edge 137+, Firefox 139+ have it) keep the earlier behaviour: callback programs (`SDL_AppIterate`) run, and a sleep
returns at once. Tested by `tests/playground/pg_interactive_test.js`.

**LibreSprite** ([LibreSprite/LibreSprite](https://github.com/LibreSprite/LibreSprite), GPL-2.0) is built to
WebAssembly by `build/make_libresprite_wasi.sh` (a ~150 line patch: no threads, processes or sockets; SDL3 backend; zlib,
libpng, libjpeg-turbo, giflib and freetype built with wasi-sdk). Opening a `.png`, `.ico`, `.gif`, `.ase` or `.aseprite`
file from the Explorer shows it in the editor area instead of the text editor; its window follows the size of the area;
what it saves (Ctrl+S) goes back into the project's file. Switching to another file, Run or Build closes it.
`tests/playground/pg_imageeditor_test.js` checks opening, mouse input, resizing, drawing, saving and closing in Chrome.
ICO files are read and written completely (`build/libresprite-wasi/src/app/file/ico_format.cpp` replaces LibreSprite's: 1 to 32 bits per pixel, the AND mask, alpha, PNG-compressed images, several sizes (the largest is loaded); saving writes 8-bit palette or 32-bit images with alpha, or PNG for 256x256; checked against Pillow). LibreSprite's own file dialogs only see the project's files, and scripts, the network and background tasks are not available
(background work runs on the UI thread). Package it with `LIBRESPRITE=<dir> build/package_site.sh ...`.

**Image formats.** The editor opens, and "Convert to…" (Explorer context menu, or the command palette) converts between: PNG, JPEG,
WebP (libwebp), GIF, BMP, ICO, TGA, PCX, QOI, Aseprite/LibreSprite and FLI/FLC (read), plus retro formats added in
`build/libresprite-wasi/src/app/file/retro_formats.cpp`: NES `.chr`, Game Boy `.2bpp`, Super Nintendo `.4bpp`, Mega Drive `.md4`
(8x8 tile data, 16 tiles per row when opened), Amiga IFF ILBM (`.iff`, `.lbm`: 1-8 bit palettes, Extra Half-Brite, 24-bit, ByteRun1),
ZX Spectrum `.scr` (256x192, two colours per 8x8 cell) and Commodore 64 Koala (`.koa`, `.kla`: 160x200 multicolour). Saving a picture
with more colours than a retro format has picks the nearest colour of the format's palette (a Spectrum or C64 picture that
breaks the per-cell colour limits loses the extra colours). `convert` runs LibreSprite with `--batch` in the worker, no window.
The NES, 2bpp and SNES 4bpp layouts are also cross-checked against the decoding logic of two open-source tile editors (nestile, M1TE2 and the Genesis Plus GX VDP; `retro_crosscheck.py`). YY-CHR itself (the classic 2012-04-07 build, from archive.org, under Wine and Xvfb: `tests/playground/yychr/`) opens the `.chr`, `.2bpp`, `.4bpp` and `.md4` files as 2BPP NES, 2BPP GB, 4BPP SNES/PCE CG and 4BPP MSX/MD/WSC with the right letters, corner marks and colour order (screenshots in that folder; a wrong format choice looks different). More formats, written from their specifications (`more_formats.cpp`, `tiff_format.cpp`; no extra libraries): **TIFF** (read: uncompressed, PackBits, LZW, Deflate with the predictor, strips, 1-16 bits, gray, palette, RGB(A), CMYK, both byte orders; write: 8-bit gray, palette or RGB(A) with Deflate), **Netpbm** (`.pbm .pgm .ppm .pnm .pam`, the extension decides what is written), **farbfeld** (`.ff`), **X bitmap** and **X pixmap**, **Photoshop `.psd`** (the flattened picture: read raw or RLE, 8/16 bits, RGB(A), gray, indexed, CMYK; write RGB(A)), and **raw pixels** (`.rgb`, `.rgba`, `.gray`, `.raw`: no header, so the size comes from a `_WIDTHxHEIGHT` in the file name; Convert to… adds it). Checked by `tests/playground/more_formats_test.py` against Pillow (45 checks, including TIFF files written by libtiff in six compression/colour variants and a big-endian one) and by `pg_convert_test.js` in the browser. Not supported: tiled or BigTIFF files, floating point TIFF, layers of a PSD (only the flattened picture), Checked by `tests/playground/retro_formats_test.py` (58 checks against Pillow and independent reference encoders and decoders
for each retro format: bytes, round trips, lossless cases) and `pg_convert_test.js` (the menu and every output format in the browser).
JPEG export used an uninitialised quality in batch runs (an upstream bug, fixed in the patch). Not done: Amiga HAM, Spectrum
attribute flash, C64 hires bitmaps and character sets, other platforms' tile layouts. An animated WebP opens as its first frame only. CMYK/YCCK JPEGs (Photoshop, print) are converted to RGB (patched in; upstream refuses them). BMPs with V3/V4/V5 headers (GIMP, Photoshop, Windows) open too (upstream only reads the 40-byte header; their alpha channel and colour profile are ignored). `tests/playground/format_variants2_test.py` builds PNGs and BMPs by hand that Pillow cannot write (Adam7 interlacing, every PNG colour type and bit depth from 1 to 16 with all five filters, tRNS colour keys, RLE4/RLE8, 16-bit 555/565, bitfields, top-down, V4/V5) and compares with Pillow's decoding: all 45 pass (16-bit BMPs may differ by 1 from rounding the 5/6-bit values).
**Robustness tests.** `tests/playground/format_variants_test.py` checks format variants against Pillow (CMYK JPEG, 16-bit TIFF, animated WebP first frame, ...); `tests/playground/damaged_files_test.py` truncates and corrupts 37 sample files (245 variants) and runs each through `--batch`: 178 were refused with an error, 67 loaded something, none crashed or hung. After a failed load LibreSprite can trap while it shuts down (an upstream use-after-free in `~MainWindow`); the test counts that as harmless because nothing is lost. Give each batch run its own HOME (`HOMEDIR` in `libresprite_batch.js`): LibreSprite writes settings there.
**Camera RAW** (read only: CR2, CR3, CRW, NEF, NRW, ARW, SRF, SR2, DNG, RAF, ORF, RW2, RWL, PEF, SRW, 3FR, MEF, MRW, ERF, KDC, DCR, X3F, IIQ, FFF, MOS ...) uses [LibRaw](https://www.libraw.org) (LGPL 2.1 / CDDL 1.0, built to WebAssembly by the script): the sensor data is demosaiced (AHD), white balanced with the camera's own setting and converted to 8-bit sRGB. There is no RAW writer; "Convert to…" turns a RAW file into any other format. `tests/playground/camera_raw_test.py` develops real CC0 sample files from [raw.pixls.us](https://raw.pixls.us) with LibreSprite and with a native LibRaw (rawpy): 14 files from Canon, Nikon, Sony, Fujifilm, Leica, Olympus, Pentax and Adobe (CR2, CRW, DNG, NEF, ARW, RAF, RWL, ORF, PEF) match it exactly (8) or as the same picture with small tone differences between LibRaw versions (2), and the 3 newest cameras (Canon R6 Mark III CR3, Nikon Z5 HE NEF, Sony A7 M5 ARW), which the older native library cannot read or crops differently, open as proper photographs. Large files take seconds to a quarter of a minute in WebAssembly (a 16 MP file: about 17 s). A second batch of 8 samples was also developed and compared the same way: Fujifilm X-Pro2 (X-Trans) and GFX 50S (50 MP), Panasonic GH5 and S1 RW2 (4 match exactly), Hasselblad H3D 3FR, Kodak DCS760 DCR, Samsung NX500 SRW and a 60 MP Phase One P65+ IIQ (the last four are the same picture as native LibRaw with tone differences; the IIQ is the furthest, correlation 0.991). Large files take 30-55 s in Node. GoPro `.gpr` does not open (it needs the separate GoPro VC-5 codec, which is not built; the native LibRaw used for the comparison cannot read it either). Not done: choosing the demosaicing, white balance or bit depth (they are fixed), and Foveon X3F is read but only the 3 samples below were checked: Sigma DP1, DP1 Merrill and SD15 (built with LibRaw's X3F tools) match native LibRaw exactly.

## Decompile (Ghidra)

The **Decompile** tab shows the C that Ghidra's decompiler recovers from the program the last Build made, for any function in it
(the functions your sources mention come first, the library ones after). The decompiler is Ghidra's own C++ code
([mauricelam/ghidra-decompiler](https://github.com/mauricelam/ghidra-decompiler), Apache-2.0) built to WebAssembly by
`build/make_ghidra_decompiler_wasm.sh` (1.2 MB compressed) with the processor specifications for x86-64, x86, ARM64, ARM and
RISC-V (2 MB). `ghidra.js` reads ELF (Linux), PE (Windows) and Mach-O (macOS) programs and makes the image the decompiler takes.
Checked by `tests/playground/pg_ghidra_test.js` on every Linux target (musl and glibc: x86-64, i386, ARM64, ARM, RISC-V),
Windows x86-64 and ARM64, and macOS Intel and Apple silicon builds (each: build, open the tab, decompile `fib`). Cosmopolitan builds (x86-64, ARM64, fat) are decompiled from the ELF files the build makes them from (the `.com` itself is a shell script, a PE and a Mach-O at once), with a "Program" choice for the fat one; a universal Mach-O (lipo) offers its slices. Not covered: WebAssembly programs (Ghidra has no WebAssembly processor in this build), a `.com` downloaded and loaded back in (only the build's own ELF files are read),
stripped programs (no function names, so there is nothing to pick), and a decompiler's usual limits (names and types are guesses;
the output is not your source). Package it with `GHIDRA=<dir> build/package_site.sh ...`.

## SDL3: static or dynamic

The SDL3 samples carry a `Makefile` and a linker script, `sdl3.ld`. The Makefile finds the target from the compiler (`$(CC) -dumpmachine`, or `cosmocc` by name) and links SDL3 the way the flag says:

```
make                                  # dynamic, with this machine's cc
make SDL=static
make SDL=static  SDL_DIR=$HOME/sdl3   # folder with include/ and lib/
make SDL=dynamic CC="clang --target=x86_64-w64-windows-gnu"
make SDL=dynamic CC="clang --target=arm64-apple-macosx11.0.0"
make CC=cosmocc                       # always dynamic
make info SDL=static                  # print what it would run
```

| Target | `SDL=static` | `SDL=dynamic` |
|---|---|---|
| Linux, glibc or musl | `-Wl,-Bstatic sdl3.ld -Wl,-Bdynamic -lm -ldl -lpthread` | `sdl3.ld -Wl,-rpath,'$ORIGIN'` (keep `libSDL3.so.0` next to the program) |
| Windows | `-static -lSDL3` and the Windows system libraries | `-lSDL3` (keep `SDL3.dll` next to `program.exe`) |
| macOS | `libSDL3.a` and the frameworks | `-lSDL3 -Wl,-rpath,@executable_path` (keep `libSDL3.0.dylib` next to the program) |
| WebAssembly (wasi-sdk) | `-lSDL3` (`program.wasm`) | refused: SDL3 is built into the program |
| Cosmopolitan | refused: no foreign library can be linked into an APE | `program.com`, loads SDL3 with `cosmo_dlopen` |

Switching `SDL=` relinks (the Makefile keeps the last mode in `.mode`). Tested here with GNU Make 4.3 and gcc and clang/lld on Linux x86-64, building and running the sample both ways against an SDL3 built here (`tests/playground/pg_makefile_test.js`, `SDL_DIR=` names that install; static has no libSDL3 in `ldd`, dynamic does). The Windows, macOS, musl and Cosmopolitan lines are checked as the commands `make` prints (`make info`), not linked.

### Make in the page

The **MAKE** tab runs the project's `Makefile` in the page with `make.js`, a small GNU make written for this (Ctrl+Shift+M, or Run > Run make). Type what you would type after `make`: `SDL=static`, `CC="clang --target=arm64-apple-macosx11.0.0" SDL=dynamic`, `info`, `clean`, `-n`, `-B`, `-f other.mk`. `CC` starts as the system chosen under Build for, so the Makefile's checks see that target; a `CC=` with another `--target=` (or `cosmocc`) builds for that one instead. A compiler command in a recipe builds the project for that target with the page's own clang and lld (the sources on its command line, SDL3 static when the line says `-static`, `-Bstatic` or names `libSDL3.a`, dynamic otherwise); the files come back as links under the output and in the Build tab.

What it understands: `=` `:=` `::=` `?=` `+=` `!=`, `ifeq` `ifneq` `ifdef` `ifndef` with `else` and `else if...`, `include`, explicit and `%` pattern rules, `.PHONY`, order-only prerequisites, `$@ $< $^ $+ $? $*` and `$(@D)`, `$(var:a=b)`, and the functions shell, wildcard, subst, patsubst, filter, filter-out, findstring, sort, strip, word, words, firstword, lastword, dir, notdir, basename, suffix, addprefix, addsuffix, join, if, or, and, foreach, call, value, origin, error, warning, info. Recipes run in a shell of its own: echo, printf, cat, cmp, rm, cp, mv, mkdir, touch, uname, test, true, false, exit, pipes, `&& || ;`, `> >> <` and `2>/dev/null`; any other command is "not found". What it does not do: parallel jobs, `define`, target-specific variables, built-in implicit rules, `-c` compiles (one command compiles and links the whole project), and file times (every run starts with no products, so it rebuilds). `tests/make_test.js` runs the SDL3 Makefile and a features file through this and GNU make and compares what they print; `tests/playground/pg_make_test.js` runs the Makefile in the page and builds for Windows, macOS and WebAssembly; `tests/playground/pg_makefile_project_test.js` makes, edits, runs, reloads, downloads, uploads, renames and deletes Makefiles in the project (a `Makefile`, `GNUmakefile`, `makefile` or `*.mk` file is highlighted as a makefile; `-f` takes any project file).

In the **Linker** tab's Options, `SDL=static` or `SDL=dynamic` does the same for the Build button (it is not passed to the linker; the default is static; WebAssembly is always static, glibc and Cosmopolitan always dynamic).

**Real projects.** `tests/projects/` builds Lua, cJSON, zlib and a libavutil subset of FFmpeg through the MAKE tab (see its README for the commands and results). That needed built-in rules (`%.o: %.c`), `-c` compiles that return objects, `ar`/`ranlib` (an archive is a list of its objects, all linked), `expr`, `sh -c`, backticks and `( ... )` groups, and `AR`/`ARFLAGS`/`RANLIB`. FFmpeg's `./configure && make -j` cannot run in the page. The shell in make.js has `for`, `while`, `if`, `{ }`, `( )`, `$(...)`, backticks, `${v:-x}`, `${v%x}`, `$((n))`, pipes, and `sed`, `grep`, `tr`, `head`, `tail`, `sort`, `uniq`, `wc`, `cut`, `md5sum`, `sha256sum`, `mktemp`, `basename`, `dirname`, `expr`, `test`; make has `define`, `override`, target-specific variables, `$(eval)`, `$(wordlist)`, `$(flavor)`, `MAKECMDGOALS` and recursive `$(MAKE)`. A WebAssembly (WASI) program that an earlier step made can be run by the Makefile. Not there: `.SECONDEXPANSION`, `vpath`, `$(file)`, `find`, `awk`, `case`, `-j`, file times.

## Samples that are downloaded when chosen

Three samples in the dropdown (and the command palette) are too big to live inside `playground.js`, so they are gzipped JSON in `samples/`, fetched and unpacked in the page when you pick them (and kept for offline use by the service worker):

- **GCC c-torture tests (C, make check)**: GCC's `gcc.c-torture/execute` suite, 1701 programs, with a `Makefile`. On the WebAssembly (WASI) target `make check` builds and runs them all, `make check ONLY=20000` only those with 20000 in the name, `make check OPT=-O0` changes the optimization level. Each test gets the options its own `dg-options` ask for. A failure that is also in the WASI baseline is printed `FAIL name (expected)` (GCC extensions, GCC optimizer tests); `FAIL name NEW` is the one to look at. On the other targets the programs are only built; run them on that system. Rebuild with `node build/make_ctorture_sample.js <gcc.c-torture/execute dir>`.
- **C self-test (C, Linux/macOS/Cosmopolitan)**: `tests/mac_c_test.c` (see "macOS C self-check") as `main.c`. Build it for a POSIX target, download the program and run it there. It needs processes, sockets and threads, so not for WASI or DOS. Run so far: 186/186 for musl (x86-64; ARM64 under QEMU) and 188/188 for glibc (x86-64), and Cosmopolitan x86-64, ARM64 (QEMU) and fat on Linux, FreeBSD 15.2 and NetBSD 11.1 (the x86-64 half; NetBSD through the APE loader); 202/202 on macOS (GitHub's runners). The `cosmocc` 4.0.2 libraries the page uses have no `llround`, so that one check is left out there. Rebuild with `node build/make_c_selftest_sample.js`.
- **C self-test, Windows (C)**: `tests/win_c_test.c`, the Windows counterpart (150 checks): LLP64 types, printf/scanf, strings, math, time, files, `CreateProcess`, setjmp, Win32 threads and atomics, wide characters and UTF-8 conversion, `LoadLibrary`. Choose the Windows x86-64 target, download `program.exe` and run it on Windows. It also runs under Wine (`tests/playground/pg_samples_test.js` does that when Wine is installed). It leaves out what Windows has no equivalent of: fork, signals, sockets, `mmap`.

`tests/playground/pg_samples_test.js` loads them and runs part of the c-torture suite in the page.

**macOS on GitHub.** `.github/workflows/macos.yml` (start it from the Actions tab) runs on GitHub's macOS runners, Apple silicon and Intel (virtual machines on Apple hardware, not physical Macs: the Apple silicon kernel reports `RELEASE_ARM64_VMAPPLE`): the C self-test built by Apple clang, the self-test built by this project's own Build for macOS (arm64 natively; x86-64 natively on Intel and under Rosetta on Apple silicon), and c-torture at `-O2` and `-O0`. The logs are saved as an artifact. `tests/build_target_program.js <target> <file> <out>` is the command it uses to build with the page's code.

First run (2026-12-13, macOS 15.8.3, Apple clang 17.0.0 from Xcode 16.4): the self-test passes all 202 checks on both machines, built by Apple clang and by the page's code (arm64 natively and x86-64 under Rosetta on Apple silicon, x86-64 natively on Intel; the two programs the page built were byte for byte the same on both runners). c-torture with Apple clang, of 1701: Apple silicon 1610 pass at `-O2` and 1621 at `-O0`, Intel 1615 and 1627. Failing beyond the expected lists: `alias-2` and `alias-3` on both (Mach-O has no symbol aliases) and, on Apple silicon only, `alloca-1` and `pr92904` (clang's Apple arm64 target; the reasons are in `tests/wasi/c_torture_target_notes.json`). Not covered: a physical Mac, macOS versions other than 15, SDL3 windows and the GPU.

**Windows without installing anything.** `node tests/windows_bundle/make_bundle.js <work dir>` builds, with the page's own code, the Windows C self-test (x64 and ARM64) and the c-torture programs at `-O2` and `-O0` for Windows x86-64, and zips them with `run.cmd` and `run.ps1` (Windows PowerShell 5.1 or later). On the PC: extract, double-click `run.cmd`; it runs everything (each test in an empty folder, 20 s limit) and writes `results-<date>.txt`, with every c-torture result next to the one Wine gave (`tests/wasi/baseline_c_torture_windows-x86_64_O*.json`) and folder names written without the user name. First run, on Windows 11 x64 with Windows PowerShell 5.1: the self-test passes 150 of 150, and c-torture fails only where it fails under Wine, except that `pr78622` passes and Defender blocked one program as a false positive (details in `tests/wasi/README.md`, under the targets table).

**Running c-torture on a real system.** `node tests/run_c_torture_here.js [--opt 2] [--jobs 4] [--only text] [--cc clang]` builds and runs all the tests with the C compiler of the machine it is started on (clang, gcc or cc; Node is the only other need) and writes a log (one line per test: `PASS`, `FAIL (expected)`, `FAIL (known on some target)` or `FAIL NEW`, with the reason, then the totals and the compiler version) and a JSON file with the results. It takes the tests from `samples/c-torture.json.gz`, so it needs no GCC checkout. Use it on a real Mac, a real Windows PC (with clang or MinGW gcc in the PATH), a BSD or a real ARM or RISC-V board, and send back the `.log`. It exits 1 if there is a NEW failure. To try it without the system: `--cc x86_64-w64-mingw32-gcc --run wine64 --exe .exe` (MinGW gcc and Wine on Linux; start node with a small environment, `env -i HOME=$HOME PATH=$PATH WINEPREFIX=... node ...`, because Wine 9 aborts in a huge one). The runner was also run as a real Windows program: Windows Node 24 and llvm-mingw's `clang.exe` (clang 23.1.7, UCRT) under Wine, with no `--run` (`wine64 node.exe tests\run_c_torture_here.js --cc <path>\clang.exe`; start it with its output redirected to files, because Node under Wine fails on a pipe): 1610 pass, 0 NEW failures, as in the page. On the run that was made with MinGW gcc 13 and `--run`: 1674 pass; the failures that are not on the lists are 12 recent (2023-25) GCC tests that this old MinGW gcc does not pass either.

## Cosmopolitan, fat binaries and dynamic SDL3

- **Cosmopolitan fat (x86-64 + ARM64)** compiles the project twice and joins the two programs with
  `apelink`, Cosmopolitan's own linker, running as WebAssembly (`apelink.xz`, built by
  `build/make_apelink_wasm.sh` from Cosmopolitan's unmodified `tool/build/apelink.c` plus one small patch). The result is
  one `program.com` for Linux, macOS, Windows and the BSDs on Intel/AMD, and Linux and macOS on ARM64. The x86-64 half
  was run natively on Linux, FreeBSD 15.2 and NetBSD 11.1 (NetBSD's `/bin/sh` will not start an APE file: run it as
  `ape-x86_64.elf program.com`, the loader from `sysroot-cosmo-ape.tar.xz`), and the ARM64 half under qemu with
  Cosmopolitan's `ape-aarch64.elf` loader. Thread-local variables: the Cosmopolitan libraries keep the thread pointer at
  `%gs:0x30` (x86-64) and in `x28` (ARM64), where clang's code does not look, so after the link the worker rewrites
  clang's thread-pointer loads to the library's (`cosmoTlsRewrite` in `targets_worker.js`), and on ARM64 it compiles
  with `x18` and `x28` reserved, as the libraries are. Before that, `_Thread_local` crashed, and on ARM64 any function
  that happened to use `x28` across a library call could crash too. `apelink` runs with `-s`: the WebAssembly build
  cannot read symbol tables, and programs that use the time zone functions (which bring a zip) needed one. The Windows
  and macOS halves could not be run here (the Wine and Darling available cannot start any APE, not even one
  built by the official `cosmocc`), so test them on a real machine.
  lld's output needs a few fixes to the GNU-ld linker scripts before apelink accepts it; `make_cosmo_sysroots.sh` applies them.
- **SDL3 on Cosmopolitan** is never built into the program. `libSDL3.a` there is a thin layer
  (`build/sdl3-cosmo/gen.py`, `build/make_sdl3_cosmo.sh`) that, the first time SDL is used, opens the SDL3 library of the
  system the program runs on (`SDL3.dll`, `libSDL3.so.0` or `libSDL3.dylib`, first next to the program, then wherever
  the system looks; the environment variable `SDL3_LIBRARY` names one explicitly) with `cosmo_dlopen()`, and forwards
  every SDL call through `cosmo_dltramp()`. A Build offers those libraries as downloads to keep next to the program.
  **Windows:** SDL3.dll uses the Microsoft calling convention and a Cosmopolitan program the System V one, and `cosmo_dltramp()` only
  converts integer arguments. So the generated layer has a typed wrapper for each SDL function (the prototypes are read from the SDL
  headers when it is built) that calls the DLL as a Windows function when it runs on Windows (floating point and struct arguments are
  right), the printf style functions (`SDL_Log`, `SDL_SetError`, `SDL_snprintf`, `SDL_RenderDebugTextFormat` ...) are formatted by the
  program, and `SDL_RunApp` and `SDL_EnterAppMainCallbacks` run in the program (the DLL would call `SDL_AppInit` and the others with the
  wrong convention). What cannot work on Windows is any other function pointer you hand SDL (timers, event filters, thread functions,
  callback audio streams, log functions). Not run on Windows yet: this was only checked on Linux, and the Windows branch by reading
  the machine code (`SDL_RenderLine` puts the renderer in `rcx`, the floats in `xmm1`..`xmm3` and the last one on the stack). A failure to
  load `SDL3.dll` now shows a message box as well, since a program started by a double click closes its console at once.
  `SDL3.dll` is the full Windows build (WASAPI and DirectSound audio, Direct3D 11/12 and OpenGL renderers, GPU API, Vulkan, HIDAPI, XInput, DirectInput, camera, dialogs; 3.4 MB for x86-64). Tested on Windows 11 with the full build: a Cosmopolitan program opens a Direct3D 11 window and uses WASAPI audio. Cosmopolitan's own exception handlers turn every exception into a crash signal, including ones a graphics driver throws and catches itself, so the layer removes them when SDL3.dll is first loaded and puts back one that passes on only exceptions raised by the program's own code (`tests/winprobe/diag.c` traces this step by step).

  **Linux SDL3 libraries:** the `libSDL3.so.0` the site offers for the glibc targets (x86-64, ARM64, ARM, i386, RISC-V 64) and, for Cosmopolitan, x86-64 as `libSDL3.so.0` and ARM64 as `libSDL3-aarch64.so.0` is a full build (`build/make_sdl3_linux_full.sh`): X11, Wayland, KMS/DRM, OpenGL/GLES, Vulkan, ALSA, PulseAudio, PipeWire, JACK, sndio, joysticks, haptics, sensors, camera and dialogs, loaded from the system when used, so it needs only glibc 2.34 or newer (Ubuntu 22.04, Debian 12). With no display it falls back to the dummy video driver. Tested here headless and against a virtual X11 display (X11 driver, OpenGL renderer); not on real audio, Wayland or game controllers. Run here: x86-64 natively (X11 on a virtual display), ARM64, ARM and RISC-V 64 under qemu and i386 natively (window and driver lists, no display). The dynamic (`SDL=dynamic`) libraries of the musl Linux targets (`build/make_sdl3_linux_dynamic.sh`, full build by default, `HEADLESS=1` for the old one) are the same full build; run here with the musl loader on x86-64 and i386 and (under qemu) ARM64, ARM and RISC-V 64: dummy fallback and drawing; X11 could not be tried because the system libraries here are glibc ones. The macOS ones are unchanged.
  The sample **SDL3 tour, fat Cosmopolitan (C)** (`tests/playground/pg_sdl_tour_test.js`) uses it for a fat binary and goes
  through the SDL3 options in tables at the top of the file: every `SDL_INIT_*` subsystem, hints, a window made with a property
  bag (resizable, borderless, always on top, high pixel density, fullscreen, hidden, maximized, transparent), the renderer
  (vsync modes, logical presentation, blend mode, primitives, `SDL_RenderGeometry`, a streaming texture, the built-in debug
  font), an audio stream playing a tone, joysticks and gamepads (with rumble), keyboard, text input, mouse (relative mode,
  wheel), touch, clipboard, drag and drop, and a report of the system (CPU features, power, locale, displays, audio devices,
  paths). Options can also be given as words on the command line (`program.com audio=0 vsync=2 fullscreen`). With no display
  it uses SDL's dummy drivers and saves `sdl_frame.bmp`. Tested: it builds, runs natively on Linux x86-64 headless, takes
  command line options, and stops with a clear message when the library is missing. Not tested: a real window, sound, a
  gamepad, camera, or the macOS and Windows runs of this particular sample.
- **Linux (glibc)** targets build ordinary dynamically linked glibc programs, so the system's own libraries can be used: glibc, libm and, for C++,
  libstdc++ come from the machine the program runs on (glibc 2.35 or newer: Ubuntu 22.04+, Debian 12+, Fedora 36+), and SDL3 is loaded from
  `libSDL3.so.0`, either the headless one offered with the build or the system's (any build with that soname and SDL's exported functions works). Built
  from Ubuntu 22.04's glibc 2.35 headers and GCC 12's libstdc++ headers (`build/make_glibc_sysroots.sh`), with a shared SDL3 per
  architecture (`build/make_sdl3_glibc.sh`). Run for all five architectures, C and C++ with exceptions
  (x86-64 natively; the others under qemu, `tests/playground/pg_sdl_glibc_test.js`).
- **`SDL=dynamic` on Linux** makes a musl program that imports musl's functions from the loader and SDL3 from `libSDL3.so.0` next to it
  (`build/make_sdl3_linux_dynamic.sh`: a shared SDL3 per architecture, plus a link-time stub of musl's public symbols, since musl's libc *is* the
  loader). It runs where musl is installed: Alpine, or `sudo apt install musl` on Debian/Ubuntu. Run for all five architectures
  (x86-64 natively, the rest under qemu), including C++ with exceptions.
- **`SDL=dynamic`** (Windows and macOS targets; Linux above): the program is linked against `SDL3.dll`'s import library
  or `libSDL3.0.dylib` (`build/make_sdl3_dynamic.sh`) instead of embedding SDL, and the library is offered as a download.
  You can replace the DLL or dylib with the official one. Linux programs are linked statically against musl, so they cannot load shared libraries.
- **Intel Macs** have no `dlopen()` in Cosmopolitan (the program is a static Mach-O with no dynamic linker), and a real polyfill
  would mean running Apple's dyld inside the process, which cannot be tested without a Mac. Instead, a Cosmopolitan program that uses SDL3
  also carries a native macOS Intel build of itself and the SDL3 dylib (appended to the file, see `withMacPayload` in `targets_worker.js`);
  `libSDL3.a`'s start-up code (`gen.py`) unpacks them into `$TMPDIR/.cosmo-sdl-*/` and runs the native program on an Intel Mac. The same source is
  compiled twice, so Cosmopolitan-only code in a program that uses SDL3 cannot be compiled for the Mac copy (the build then says so and leaves the copy out).
- **Other limits of Cosmopolitan's dlopen**: on Linux the first `cosmo_dlopen()` compiles a
  small helper with the system `cc` (so `libSDL3.a` puts a ready made one, `build/make_dlopen_helpers.sh`, in `$TMPDIR/.cosmo/` when there is
  no compiler); OpenBSD is unsupported. The libSDL3.0.dylib handed out has SDL's Cocoa window driver with Metal and OpenGL and falls
  back to the dummy drivers without a window server (`build/make_sdl3_dynamic.sh` also builds a headless one for tests).
- jart/cosmopolitan#1478 (programs that `cosmo_dlopen()` a host library and call into it crash on Linux x86-64 in builds after
  commit 5ddb5c2, which moved the TLS block from `%gs` to `%fs`): the cosmocc 4.0.2 libraries used here still use `%gs` and are not
  affected (`tests/playground/pg_cosmo_dlopen_test.js` checks this, and `make_cosmo_sysroots.sh` warns when given libraries that use `%fs`).

## Runnable code blocks for web pages and mdBook (`embed/`)

`embed/wasm-clang-embed.js` turns `language-c` and `language-cpp` code blocks into editable, runnable ones
(Run / Edit / Reset / Copy / show hidden lines), compiled and run in the visitor's browser in a real WASI runtime (arguments, stdin, environment, files, `/tmp`, UTF-8). `embed/mdbook-c-test.js` is `mdbook test` for C and C++ (also an mdBook renderer, so `mdbook build` fails when a block is wrong). `build/package_embed.sh c|cpp` packs a minimal
static bundle (see `embed/README.md`).

## WebAssembly 3.0

Programs are compiled with the WebAssembly 3.0 features the browser accepts (checked by `wasmfeatures.js`):
tail calls, extended constants, SIMD and relaxed SIMD, and exnref exception handling when C++ exceptions are on.
The page shows which were used. Untick *WebAssembly 3.0* for output that runs on older engines. (memory64, multiple memories
and GC aren't used: a C library for 64-bit memories doesn't exist for WASI preview 1, and C/C++ has no use for GC types.
The compiler binaries themselves are ordinary WebAssembly built by wasi-sdk.)

## Old computers: what the output needs

Measured with `tests/wasi/old_cpu_test.js` (the instructions of the finished executable, and runs on the oldest CPU models QEMU and DOSBox-X have). The compile options box takes
`-march=`/`-mcpu=` (and `-mno-sse`, `-mno-mmx` ...), so the baseline can be lowered where the libraries allow it.

| Target | What a program needs | Lower it |
| --- | --- | --- |
| Linux i386 (musl) | **C:** no SSE, MMX or CMOV by default, so a Pentium runs it (`cmpxchg8b` appears where the program uses 64-bit atomics). The C library is Pentium class. **C++** and 64-bit integer division link Alpine's libc++, libunwind and compiler-rt, which use SSE2, CMOV and Pentium Pro NOPs: Pentium 4 / Athlon 64 and later for C++ | `-march=i486` (and no 64-bit atomics) runs on a 486. `-march=pentium4` and newer do use SSE2. Rebuilding the LLVM runtimes for i586/i486 would lower C++ |
| DOS (DJGPP) | no SSE; runs on cputype 386, 486 and Pentium in DOSBox-X; needs an x87 FPU | `-march=i386` for a 386. `-lemu` in the linker box links DJGPP's FPU emulator (the linker box passes `-l` and `-L` to DJGPP's ld); the emulator itself has not been tried on a PC without an FPU |
| Linux x86-64 | SSE2 (part of the 64-bit ABI, in every 64-bit PC) and nothing newer: no AVX, POPCNT or BMI; runs on QEMU's `qemu64` and `Opteron_G1` | cannot be lowered (SSE2 is the floating point unit of the ABI), does not need to be |
| Linux ARM (32-bit) | ARMv7 (Alpine's armv7 libraries): Cortex-A7/A8/A9 and later; **stops on ARMv6** (Raspberry Pi 1 and Zero) | needs ARMv6 libraries (Alpine's `armhf`): not built |
| Linux ARM64, RISC-V 64 | ARMv8.0 (Cortex-A53), rv64gc | – |
| macOS Intel | compiled for `penryn` (SSE4.1); macOS 10.13 or later | – |
| Windows | x86-64 and ARM64 only: there is no 32-bit Windows target | – |
| WebAssembly | the sysroot is built with bulk memory, reference types, sign extension, non-trapping float-to-int, multi-value and extended constants (browsers of 2023–2024 and later: Safari needs 17.4 for extended constants); *WebAssembly 3.0* off keeps newer features out of your own code | – |

## macOS C self-check

`tests/mac_c_test.c` exercises most of C and libc (types, printf/scanf, strings, math, time, files, processes,
signals, threads, mmap, sockets, dlopen, regex, Mach and sysctl calls) and exits non-zero on any failure. Build it for
a Mac in the playground (drop the file in, pick *macOS Intel* or *macOS Apple silicon*, Build) and run the download.
Under Darling set `MAC_C_SKIP_CHILD_SIGNAL=1 MAC_C_SKIP_SOCKETS=1` (Darling ends the session when a child is killed by a
signal, and stops during the threaded socket test).

The macOS Intel target's minimum version is macOS 10.13 (High Sierra); it was tested on 10.14 (Mojave). Apple silicon needs macOS 11 (Big Sur) or later.
`build/make_macos_rtlib.sh` adds compiler-rt's `___isPlatformVersionAtLeast` so `@available` and
`__builtin_available` work on systems older than the one the code assumes.

# Rebuilding the binaries

vasm: `build/build_vasm.sh /path/to/wasi-sdk vasm.tar.gz` (the tarball is from
http://www.compilers.de/vasm.html).

Everything in `build/` and `memfs_src/` is needed to reproduce `clang`, `lld`,
`memfs` and `sysroot.tar` from a [wasi-sdk](https://github.com/WebAssembly/wasi-sdk)
release and an [llvm-project](https://github.com/llvm/llvm-project) checkout
(currently wasi-sdk 34 and LLVM 23.1.5):

```bash
# memfs
make -C memfs_src WASI_SDK=/path/to/wasi-sdk && cp memfs_src/memfs memfs

# clang + lld (LLVM needs a patch to build for WASI; see build/build_llvm.sh)
git -C /path/to/llvm-project apply $PWD/build/llvm-wasi.patch
build/build_llvm.sh /path/to/wasi-sdk /path/to/llvm-project /path/to/workdir
cp /path/to/workdir/wasm/bin/clang.wasm clang
cp /path/to/workdir/wasm/bin/lld.wasm lld

# sysroot
build/make_sysroot.sh /path/to/wasi-sdk
```

Add-ons: `build/make_linux_sysroots.sh`, `make_windows_sysroots.sh`,
`make_macos_sysroots.sh` (libc and libc++ for the hosted targets),
`make_cosmo_sysroots.sh` (from a cosmocc release), and for SDL3
`make_sdl3_wasi.sh`, `make_sdl3_linux.sh`, `make_sdl3_windows.sh`, `make_sdl3_macos.sh`. The WebAssembly SDL port
(canvas video driver and animation-frame main loop) is in `build/sdl3-wasi/`.

`build/llvm-wasi.patch` is based on the WASI patch from
[YoWASP/llvm-project](https://github.com/YoWASP/llvm-project).


## Test kit for C, C++ and WASI (`tests/wasi/`)

Runs existing suites against the playground's own WASI layer and toolchain, in Node: the WebAssembly wasi-testsuite (72 tests, all pass),
its C tests built by our clang, GCC's gcc.c-torture (1701 programs: 1605 pass at -O2, the rest are GNU extensions clang lacks or GCC-specific
behaviour, each with a reason), the libc++ test suite (about 7700 applicable tests, ~93% pass; the rest are threads, `mkstemp`/`mkfifo`, and a few
diagnostics) and our own UTF-8 and program tests. See `tests/wasi/README.md`. The file system (`memfs_src/memfs.c`) is a complete WASI preview 1
implementation; every string that crosses the boundary (file names, arguments, environment, text) is UTF-8. Programs run in their own file system
with the project's files as root and working directory, plus `/tmp`.

## Native app with Wasmtime (Linux, macOS, Windows)

`wasmtime-app/` is the playground in a native window (wry: WebKitGTK, WKWebView, WebView2) in which clang, lld and the WASI programs run natively in an embedded Wasmtime instead of the browser engine. A small local HTTP server serves the site and a `/_native/*` API (files, untar, run); `shared.js` detects it and uses `NativeFS`/`runNative`. The first start compiles clang and lld (about a minute) and caches the machine code. Build and package notes: `wasmtime-app/README-build.txt`, `build/package_wasmtime_app.py`. Test: `node tests/playground/pg_native_test.js <url>` against `--server`. Only Linux x86-64 was run; the Windows and macOS builds are cross compiled and untested. The LibreSprite editor and Ghidra stay browser-only.
