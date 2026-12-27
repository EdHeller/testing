# Clang/LLD in WebAssembly

This is the demo for my CppCon 2019 talk! You can view the talk on [youtube](https://www.youtube.com/watch?v=5N4b-rU-OAA)

Thing should work, but it's still very much alpha demoware. Go to https://binji.github.io/wasm-clang to see it in action.

Most of the JavaScript code can be found here. If you're interested in the implementation of the in-memory filesystem, take a look at https://github.com/binji/llvm-project/tree/master/binji.

Some notes on how I built this, sorry that they are relatively sparse: https://gist.github.com/binji/b7541f9740c21d7c6dac95cbc9ea6fca

# Documentation

- This README: what the playground does and how it is built.
- [`docs/TESTING.md`](docs/TESTING.md): where it was tested, what fails and why, how to test on a real system.
- [`tests/wasi/README.md`](tests/wasi/README.md): the test kit (WASI, c-torture on every target, libc++).
- [`embed/README.md`](embed/README.md): runnable code blocks for web pages and mdBook.
- [`docs/PWA.md`](docs/PWA.md): installing the site as an app.
- [`docs/DOS_IN_APE.md`](docs/DOS_IN_APE.md): how the "Cosmopolitan fat + DOS" target puts a DOS program in an APE file.
- [`docs/UPSTREAM_PROPOSAL_APE_DOS.md`](docs/UPSTREAM_PROPOSAL_APE_DOS.md): a draft proposal, not sent.

# Directory structure

## Shared utilities

- `clang`: clang compiler, compiled to wasm w/ WASI (preview1)
- `lld`: lld linker, compiled to wasm w/ WASI (preview1)
- `memfs`: WASI (preview1) implementation of in-memory filesystem; source in `memfs_src/`,
- `shared.js`: shared utilities for the page, its workers and d8
- `sysroot.tar`: C++ standard headers and libraries (from wasi-sdk; see `build/make_sysroot.sh`)
- `service_worker.js`: Service worker for offline use
- `version.js`: the version of the site, shown by Help > About

## Compile C++ code in d8 (v8's console shell)

- `d8.js`

## Playground (`index.html`, the home page)

A VS Code-style page built on the [Monaco editor](https://github.com/microsoft/monaco-editor). Monaco is shipped as
plain static files in `vendor/monaco` (the AMD build of monaco-editor 0.58.0, loaded with its own `loader.js`), so the
site needs **no node and no build step at run time**: serve the folder with any static web server
(for example `python3 -m http.server`) and open `index.html`. Node/npm was only used once to download the Monaco files.
(`playground.html` just redirects here.)

Features:

- **Settings > Fonts** chooses the editor's font (from the coding fonts installed on the computer, or any font-family list, with or without ligatures) and sets the size of the editor, the output and other panels, the problems list, the explorer, the side bar, the tabs, the menus and the status bar, each on its own (kept in the browser). **Help > About** shows the version of the site.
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
  Cosmopolitan's `-mtiny` libraries (the default ones need cosmocc's patched GNU ld), from cosmocc 5.0.0. On x86-64 one file of
  them is rebuilt with `build/cosmo-dlopen-tls.patch`: in 5.0.0 `cosmo_dlopen` calls host libraries (SDL3) on Cosmopolitan's own
  thread pointer, and the host C library crashes at its first thread-local access (`build/make_cosmo_sysroots.sh` explains).
  One branch of `kcpuids.o` is also patched: Cosmopolitan left the AVX2 flag set when CPUID leaf 1 reports no AVX, which a
  virtual machine can do (macOS 10.14 in a VM on a Core Ultra 9 275HX did), and `strstr()` then died with an illegal instruction. With the fix, the fat C self-test passes there (186 checks,
  sockets included).
  **The `.com` starts by name on the BSDs too.** apelink's `.com` has NUL bytes on its first line (DOS header fields inside the
  opening `MZqFpD='` string), and NetBSD's `/bin/sh` and ksh refuse a line with a NUL. The build rewrites those 52 bytes, which only
  DOS reads, into one shell command that takes the `.com`'s own script out of the file and runs it with `eval`
  (`apeShellFirstLine` in `targets_worker.js`), so every shell reads only text. Tested: NetBSD 11.1 and FreeBSD 15.2 (C self-test
  186/186 for x86-64 and fat, by `./name`, through `sh` and `ksh`, found on `PATH`, a path with a space), Linux bash, dash, zsh and
  busybox sh, the APE loader and `--assimilate`. Not tested on a real Mac or on Windows (the fields changed are ones they do not read;
  Wine and Darling here fail on the original `.com` as well). The fat + DOS build with the option "DOS starts program.com by itself"
  keeps those fields for DOS, so then it gives `program.elf` (`apelink -V elf`: the x86-64 program as a plain ELF file with the BSD
  notes) for NetBSD.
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
- **Cosmopolitan fat + DOS** (`cosmo-fat-dos`): the fat build above, plus a 32-bit DOS `program.exe` made from the same C sources. By default `program.com` gets the BSD-friendly first line
  above and DOS runs it with `APEDOS program.com` (or runs `program.exe`). With the option **DOS starts program.com by itself** (Build and run;
  off by default, shown for this target) **DOS runs `program.com` by itself**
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

- **A window of its own (no server):** `native/desktop/` is a small Rust program (`wry`/`tao`: the system's web view, WebView2 on Windows,
  WKWebView on macOS, WebKitGTK on Linux) that shows the files of the `site` folder next to it through a private address
  (`https://app.localhost/` on Windows, `app://localhost/` elsewhere), so there is no port and nothing to start first. Downloads go through
  one Save As window (a script in the page hands the bytes to the program). See "Native apps" below.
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
**Code help (what Monaco does for TypeScript, JSON and CSS, for C and C++).** The Monaco editor ships language services for those languages; here the same features work for C and C++, from `cppservice.js`, which reads the project with a small scanner (there is no language server: clang runs as a compiler). It gives: suggestions (keywords, snippets such as `for`, `main`, `class`, the project's functions, types, macros and members, the C library, `std::` names, `#include` names; functions are inserted with their parameters as placeholders); hover (declaration, the comment above it, a function's parameters); signature help while you type a call; Go to Definition and Declaration (F12, also into another file), Find All References, Rename Symbol (F2 in the editor; all files, whole names in the code, not in comments or strings), highlight of the same name, outline (Ctrl+Shift+O) and breadcrumbs, folding of blocks, `#if` and comments, expand selection (Shift+Alt+Right), links on `#include "file"`, a `▶ Run` and `✓ Check Code` above `main`, quick fixes (Ctrl+.) made from clang's own fix-it hints (a missing `;`, a misspelled name), and two options that are off by default: parameter name hints (`add(a: 1, b: 2)`) and reference counts above functions. They are in the Run and Build options ("Code help" turns them all off). The scanner alone does not know types (`c.` would offer every member of the project, and a rename changes every use of the name), so **Type info from clang** (on by default) asks clang itself, in the background: after a `.`, `->` or `::` the members clang finds for that very variable, with their types; while you type a call, the overloads of the function (`-code-completion-at`); on hover, the real type of a variable or expression (`v : std::vector<int>`), found by a probe statement `__typeof__(x) *p; p->__vibe` whose error message names the type; and, if "Show types of auto variables" is ticked, the deduced type after each `auto` name. A question takes about a second, is given up after 6 seconds (the scanner's answer stands) and is not asked while a program runs. **Checks while typing** chooses what the squiggles say: Errors only, Normal (the Warnings box: -Wall -Wextra) or Strict (adds -Wpedantic -Wshadow -Wconversion -Wformat=2 -Wnull-dereference -Wcast-qual -Wold-style-cast -Woverloaded-virtual). **Lifetime checks** (on by default, Check the code) adds clang's lifetime safety analysis (`-Wlifetime-safety`; for C files also `-fexperimental-lifetime-safety-c`) to Run, Build, Check Code and the checks while typing: it follows pointers, references and views such as `std::string_view` through each function and warns when one is used after what it points to is gone ("local variable 's' does not live long enough", a temporary, "'v' is later invalidated" after a `push_back`; in C, a pointer to a local kept after its block ends, or stack memory returned). Clang marks the analysis experimental: it looks at one function at a time and may miss cases or, rarely, warn about correct code; untick it then. `pg_lifetime_test.js` tests it. `cppservice_clang_test.js` tests the parsers of clang's output, `pg_clanghelp_test.js` the page. **Analyze (Static Analyzer)** runs clang's static analyzer (`clang -analyze`, built into the shipped clang when it is built with `build/build_llvm.sh`) over every source file and lists what it finds with the path that leads there ("Memory is allocated", "Taking false branch", "Use of memory after it is released"): leaks, use after free, null dereferences, garbage values, division by zero, array bounds; "Analyzer checks" chooses Standard or Thorough (adds security, nullability, taint, padding, portability). It is slower than Check Code and needs code that compiles. `pg_analyzer_test.js` tests it. **Layout.** The Run and Build options are in four sections that fold (Build and run, Check the code, Editor help, Formatting); which are open is remembered. On a narrow screen (up to 760 px, a phone) the side bar is a drawer: the file icon opens it over the editor, a tap outside or picking a file closes it; the menus are one ☰ button that lists them all (File, View, Run, Settings, Help) with finger-sized rows and no shortcut hints; long lines wrap; the status bar keeps only the problem counts, what is happening and the target; the controls are bigger for fingers, fields use 16 px text so that iOS does not zoom, there is no minimap, and the panel below the editor scrolls its tabs. `pg_sections_test.js` tests the sections and the phone layout (the other browser tests open all sections first, see `pg2_lib.js`). **libc++ checks** (Run options, default Debug): C++ programs are built with libc++'s hardening in Debug mode, so an out-of-range `std::vector[]`, `front()` of an empty container or a null `unique_ptr` dereference stops the program with a message (`vector.h:414: libc++ Hardening assertion __n < size() failed: vector[] index out of bounds`) instead of a bare `unreachable executed`; Extensive and Fast check as much without the message, None leaves such a mistake as undefined behaviour. A program that traps anyway (abort, a bad pointer, a division by zero, runaway recursion) gets a hint line under the error. `pg_trap_test.js` tests it. **Tidy (clang-tidy)** runs clang-tidy (inside `clang.xz`: clang, lld and clang-tidy are one WebAssembly program, LLVM's multicall build, see `build/build_llvm.sh`) over every source file with the project's compiler options: bug-prone code, modernization, performance, readability and the analyzer's checks, each finding marked with its check name. The list of checks is the "Tidy checks" field (a `-checks=` list; a `.clang-tidy` file in the project replaces it). The fixes it can make are kept, not applied: **Apply tidy fixes** puts them in the editor as one step that Ctrl+Z undoes. `pg_tidy_test.js` tests it. The clang is built with the analyzer, which makes `clang.xz` about 6 MB larger. **One program for clang, lld and clang-tidy:** `clang.xz` (23.7 MB) is LLVM's multicall build of all three, so they share one copy of LLVM and clang; separately they were 21.6 + 16.3 + 10.2 MB. The name it is started with picks the tool (`clang`, `ld.lld`, `ld64.lld`, `wasm-ld`, `clang-tidy`). `tests/playground/cppservice_unit_test.js` tests the scanner, `pg_codehelp_test.js` the page.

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
`build/make_ghidra_decompiler_wasm.sh` (1.2 MB compressed; `build/ghidra-wasm-coretypes.patch` gives its types C names:
`int`, `long`, `char`, `undefined8`, sized as the target's compiler sizes them, so `long` is 4 bytes on Windows) with the processor specifications for x86-64, x86, ARM64, ARM and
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
- **C self-test (C, Linux/macOS/Cosmopolitan)**: `tests/mac_c_test.c` (see "macOS C self-check") as `main.c`. Build it for a POSIX target, download the program and run it there. It needs processes, sockets and threads, so not for WASI or DOS. Results: [`docs/TESTING.md`](docs/TESTING.md). Rebuild with `node build/make_c_selftest_sample.js`.
- **C self-test, Windows (C)**: `tests/win_c_test.c`, the Windows counterpart (150 checks): LLP64 types, printf/scanf, strings, math, time, files, `CreateProcess`, setjmp, Win32 threads and atomics, wide characters and UTF-8 conversion, `LoadLibrary`. Choose the Windows x86-64 target, download `program.exe` and run it on Windows. It also runs under Wine (`tests/playground/pg_samples_test.js` does that when Wine is installed). It leaves out what Windows has no equivalent of: fork, signals, sockets, `mmap`.

`tests/playground/pg_samples_test.js` loads them and runs part of the c-torture suite in the page.

Where these and the other tests were run, what fails and why, and how to run them on a real system: [`docs/TESTING.md`](docs/TESTING.md).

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
| macOS Intel | compiled for `penryn` (SSE4.1); macOS 10.13 or later | the target *macOS Intel, OS X 10.8+* (C and C++, no SDL3) |
| macOS Intel, OS X 10.8+ | compiled for `core2` (SSSE3), libc++ too; OS X 10.8 or later | the target *OS X 10.6+* |
| macOS Intel, OS X 10.6+ | compiled for `core2`, libc++ too; OS X 10.6 or later on a 64-bit Intel Mac; no `thread_local` | not below 10.6: see below |
| Windows | x86-64 and ARM64 only: there is no 32-bit Windows target | – |
| WebAssembly | the sysroot is built with bulk memory, reference types, sign extension, non-trapping float-to-int, multi-value and extended constants (browsers of 2023–2024 and later: Safari needs 17.4 for extended constants); *WebAssembly 3.0* off keeps newer features out of your own code | – |

## macOS C self-check

`tests/mac_c_test.c` exercises most of C and libc (types, printf/scanf, strings, math, time, files, processes,
signals, threads, mmap, sockets, dlopen, regex, Mach and sysctl calls) and exits non-zero on any failure. Build it for
a Mac in the playground (drop the file in, pick *macOS Intel* or *macOS Apple silicon*, Build) and run the download.
Under Darling set `MAC_C_SKIP_CHILD_SIGNAL=1 MAC_C_SKIP_SOCKETS=1` (Darling ends the session when a child is killed by a
signal, and stops during the threaded socket test).

**Darling** (used by `pg_main_test.js` and, with `DARLING=1`, `pg_sdl_dynamic_test.js`) is installed from its nightly builds at
https://downloads.darlinghq.org/ (two archives, `darling-<date>-<commit>-macho.tar.xz` and `-host-x86_64.tar.xz`, unpacked into `/`, then
`/opt/darling/bin/darling` on the `PATH`); it needs user namespaces and FUSE, and ran in a cloud container. Building it from source means 173 submodules
and hours. Native Mach-O programs run there (the C self-check passes, SDL3 with the headless library draws). Cosmopolitan programs do not: even a
"hello" stops with a segmentation fault, most likely because Cosmopolitan makes raw XNU system calls and Darling implements them in its own libSystem.
So a Cosmopolitan build is checked on a real Mac only.

The macOS Intel target's minimum version is macOS 10.13 (High Sierra); it was tested on 10.14 (Mojave). Apple silicon needs macOS 11 (Big Sur) or later.

**OS X 10.8 and later** (target *macOS Intel, OS X 10.8+*, `macos-legacy-x86_64`): C and C++ for Intel Macs back to 10.8 Mountain Lion, without SDL3
(SDL3 itself needs 10.13). It uses the same C headers, with `x86_64-apple-macosx10.8.0` and the Core 2, and its own libc++
(`sysroot-macos-legacy-x86_64.tar.xz`, made by `build/make_macos_legacy.sh`): libc++ 20.1.8 built for 10.8, with
`build/macos-legacy-libcxx.patch` so that it doesn't call what 10.8 lacks (`clock_gettime` came in 10.12, `openat` and friends in 10.10,
`utimensat` in 10.13). The compiler warns (`-Wunguarded-availability`) when your own code calls something newer than 10.8; wrap such
calls in `if (__builtin_available(macOS 10.12, *))`, as `tests/mac_c_test.c` does for `clock_gettime`.
`tests/playground/pg_mac_legacy_test.js` builds the C and C++ self-tests (`tests/mac_c_test.c`, `tests/mac_cxx_test.cpp`) for it and checks
the programs: minimum version 10.8 (`LC_VERSION_MIN_MACOSX`), `LC_MAIN` and the classic dyld info, only long-standing symbols bound at start,
no instruction newer than the Core 2; with `DARLING=1` it runs them under Darling (they pass). Darling is a current macOS, and no OS X
older than 10.14 was available to run them on, so 10.8 to 10.13 are untested.

**OS X 10.6 and 10.7** (target *macOS Intel, OS X 10.6+*, `macos-legacy106-x86_64`): lld writes the `LC_MAIN` entry point, which dyld
reads from 10.8 on; 10.6 and 10.7 need `LC_UNIXTHREAD`. This target links a start object of this project's (`build/macos-crt1/crt1.S`:
`start` takes argc, argv and envp from the stack the kernel made, calls `main` and `exit`, and defines `environ` and the other program
globals with the `__program_vars` record dyld reads) with `-e start -headerpad 0x200`, and `macho_unixthread.js` then replaces
`LC_MAIN` with `LC_UNIXTHREAD` (its `rip` is `start`). libc++ is built for 10.6 (`MIN=10.6 build/make_macos_legacy.sh`), with its own
`mbsnrtowcs_l` and `wcsnrtombs_l` (`build/macos-crt1/compat_10_6.c`: OS X has them from 10.7). 10.6 has no thread-local storage, so
clang refuses `thread_local` and `_Thread_local` for this target (use the 10.8+ target for them). It needs a 64-bit Intel Mac (Core 2
or newer): lld writes no 32-bit Mach-O, so the first Intel Macs (Core Solo, Core Duo) are out. `pg_mac_legacy_test.js` checks this
target too (`LC_UNIXTHREAD` at `start`, no thread-local data, nothing newer than 10.6 bound at start); under Darling the self-tests
pass, and argv, `environ` and the exit status come through `start`. No 10.6 or 10.7 Mac was available, so they are untested there.

**Mac OS X 10.4 and 10.5 on 32-bit Intel** (native tool, not in the page yet): lld can't do these. 10.4 and 10.5 predate the
compressed dyld info (`LC_DYLD_INFO`) that lld writes, and `dyld_stub_binder`; and lld writes no 32-bit Mach-O. `build/ld-classic/` builds
Apple's classic linker (the `ld` of cctools-921, plain C) as a Linux program, with Apple's own start code (Csu-79).
`build/ld-classic/cc_macos_i386.sh 10.4|10.5` compiles C with clang for the first Intel Macs (Core Solo, Core Duo) and links it.
A pass over clang's assembly adds the call stubs and coalesced sections this older linker expects; `build/ld-classic/README.md` has
the details. C only for now: clang's unwind tables are not in the form the classic linker reads, so there are no C++ exceptions.
`tests/macos_i386_test.js` checks the programs. Under Darling (i386) the C self-test passes for both versions, 205 checks with 0 failed.
They are untested on a real Mac; macOS 10.14 is the last that runs 32-bit programs. A WebAssembly build of the linker, for the page,
is the next step.
**Mac OS X 10.3 and 10.4 on PowerPC** (native tool, not in the page): LLVM has no PowerPC Mach-O writer, so `build/ppc-darwin/`
builds a GCC 14.2 cross compiler for `powerpc-apple-darwin8`, with Apple's assembler (cctools-port) and the same classic linker.
`build/ppc-darwin/cc_macos_ppc.sh 10.3|10.4` compiles C for the G3 and later. Nothing has run on PowerPC here (Darling runs Intel
code only); `build/ppc-darwin/make_test_iso.sh` makes a disc to try the programs in an emulator such as Infinite Mac.
`build/ppc-darwin/README.md` has the details.
`build/make_macos_rtlib.sh` adds compiler-rt's `___isPlatformVersionAtLeast` so `@available` and
`__builtin_available` work on systems older than the one the code assumes.

# Rebuilding the binaries

vasm: `build/build_vasm.sh /path/to/wasi-sdk vasm.tar.gz` (the tarball is from
http://www.compilers.de/vasm.html).

Everything in `build/` and `memfs_src/` is needed to reproduce `clang`, `lld`,
`memfs` and `sysroot.tar` from a [wasi-sdk](https://github.com/WebAssembly/wasi-sdk)
release and an [llvm-project](https://github.com/llvm/llvm-project) checkout
(currently wasi-sdk 35 and LLVM 23.1.7; the SDL3 add-ons are SDL main at 43aa26b, 3.5.0):

```bash
# memfs
make -C memfs_src WASI_SDK=/path/to/wasi-sdk && cp memfs_src/memfs memfs

# clang + lld (LLVM needs a patch to build for WASI, and wasi-sdk 35's two patches so that
# C++ exceptions match its libraries; see build/build_llvm.sh)
git -C /path/to/llvm-project apply $PWD/build/llvm-wasi.patch \
  $PWD/build/wasi-sdk-35/llvm-toolchain-pr-209282-and-pr-222747.patch $PWD/build/wasi-sdk-35/llvm-toolchain-webp2.patch
EXTRA_TARGETS=clang-tidy build/build_llvm.sh /path/to/wasi-sdk /path/to/llvm-project /path/to/workdir
for f in clang lld clang-format clang-tidy; do xz -9e -T0 --check=crc32 -c /path/to/workdir/wasm/bin/$f > $f.xz; done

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

## Native apps (Linux, macOS, Windows)

`native/` is a Cargo workspace (Rust) with two programs and the code they share (`native/shell/`: the window, downloads, links, finding the
site). How to build and package them is in `native/README.md`.

- `native/desktop/` (`wasm-clang-desktop`): the playground in a window, with no server; everything runs in the web view, as in a browser.
- `native/wasmtime-app/` (`wasm-clang-wasmtime`): the same window, but clang, lld and the other WASI tools run natively in an embedded
  Wasmtime instead of the web view's engine. A small server on 127.0.0.1 serves the site and a `/_native/*` API (files, untar, run);
  `shared.js` detects it and uses `NativeFS`/`runNative`. The first start compiles clang and lld (about 40 s here) and caches the machine
  code. `--server` runs it without a window, for any browser. The LibreSprite editor, Ghidra and the programs started with Run stay in the
  web view.

Tested (2026-12-13, Linux x86-64): with `wasm-clang-wasmtime --server --site . --port 8765`, these page tests pass with
`PG_URL=http://127.0.0.1:8765 node tests/playground/<test>.js .`: `pg_cosmo_test`, `pg_cosmo_fat_test`, `pg_cosmo_dos_test`,
`pg_cosmo_dlopen_test`, `pg_linker_flags_test`, `pg_linker_test`, `pg_compiler_flags_test`, `pg_sdl_dynamic_test`,
`pg_project_upload_test`, `pg_fs_test` and `pg_dos_test`; so does `native/tests/smoke_test.py`. Both windows were opened under Xvfb
(WebKitGTK): Run compiles and runs the sample in each, and Download saves through the Save As window. The Windows programs were cross
compiled (`x86_64-pc-windows-gnu`) but not started; macOS was not built here. The workflow `.github/workflows/native.yml` builds and checks
both programs on Windows, macOS and Linux runners and uploads the packages.

The programs read every page file from the `site` folder next to them, so a new site needs no new program:
`build/repackage_native.py <package.zip> <site folder> <output.zip>` replaces the `site` folder of a package.

## Branches, and how to pull just one

The branches hold separate projects. To download a single one, without the others:

```bash
git clone --single-branch --branch <branch> https://github.com/EdHeller/testing.git
```

Add `--depth 1` to skip the history, which makes the download much smaller. If you already have a clone:

```bash
git remote set-branches --add origin <branch>
```

```bash
git fetch origin <branch>
```

```bash
git switch <branch>
```

What each branch is (a best guess from its files and commits, 2026-12-26):

| Branch | What it is |
|---|---|
| `claude/stoic-hamilton-0hgccp` | The default branch and the one you are reading: the C/C++ playground (clang and lld in the browser) and its native apps. |
| `claude/rocket-ruckus` | Rocket Ruckus, a bazooka physics puzzle game for Android and iPhone, in `rocket-ruckus/` with a built APK and IPA. The rest is a slightly older copy of the playground (2.2.2). |
| `rocketslime-progress` | Work in progress on a PC port of *Dragon Quest Heroes: Rocket Slime* (DS), in `rocketslime-pc/`: engine, recompiler and a bot that plays the whole game. Needs your own ROM. The rest is an older copy of the playground. |
| `claude/coropata-port-backup` | Backup of a C/SDL3 port of the puzzle game *Coropata*, with a level editor, Android project and stage solutions. Only that project, no playground. Needs your own copy of the PC game. |
| `ms3-xbox-builds` | Android and Linux builds of a port of *Metal Slug 3* (Xbox). Only the built programs, no source. Needs your own disc image. |
| `build-out/sdl3-macos` | Not source: SDL3 for macOS (arm64 and x86-64) as built by a GitHub Actions run, probably so the playground can link Mac programs. Safe to ignore unless you work on that. |
