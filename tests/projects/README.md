# Real projects built through the page's MAKE tab

`page_make.js <site> <project dir> [make args]` uploads a folder into the page, runs make there and saves the products.
Needs `git clone` of each project (the sources are not kept here).

| Project | Command | Result |
|---|---|---|
| Lua (dev) | `-f makefile CFLAGS="-O2 -std=c99 -DLUA_USE_POSIX" CWARNS= MYCFLAGS= MYLDFLAGS= MYLIBS= lua` | builds, links; the ELF prints `Lua 5.4 42 xxx` |
| cJSON | `cJSON_test` (its own Makefile, `-Werror -pedantic`, `expr`, backticks) | builds; test program runs |
| zlib | `-f Makefile.in 'CFLAGS="-O2 -DZ_HAVE_UNISTD_H -DZ_HAVE_STDARG_H"' libz.a example` | builds; `example` passes |
| FFmpeg libavutil subset | copy `libavutil/` from a FFmpeg clone, add the files in `ffmpeg-libavutil/` (config.h, demo.c, Makefile at top; avconfig.h and ffversion.h in libavutil/) | 17 objects, md5/adler32/base64 match native |

| jsmn (WASI) | `TARGET=wasi`, default goal (its Makefile builds four configurations and runs each) | all four test programs build and run in the page, 16 of 16 pass in each |
| Kilo | default goal | builds (an interactive terminal editor; not run) |
| QuickJS | `qjs` | the engine and `qjsc` compile and link (about 60 files, 45 s). Then the Makefile runs `./qjsc` to make `repl.c`: that works only for a WebAssembly (WASI) build, and QuickJS does not compile for WASI (`malloc_usable_size`). Stops there. |
| hiredis | `libhiredis.a hiredis-test` | the library builds; `test.c` needs `<linux/errqueue.h>`, which the musl sysroot does not have |
| lz4 | `lz4` | not supported: its Makefiles use a make framework built on `.SECONDEXPANSION`, `find` and `$(file ...)` |
| bzip2, miniz | | CMake only now, no Makefile to run |

Not possible in the page: FFmpeg's own `./configure && make` (needs a real shell, compiler probes, `make -j`, `nasm`); the subset above replaces configure with a hand-written config.h.
Known limit: an archive made by `ar` here is a member list and all members are linked (a real archive links only what is needed), so a library must list every object it depends on.

A program the Makefile builds can be run by the Makefile (a code generator, a test) when the build is for WebAssembly (WASI). For a Linux, Windows or macOS build make says that it cannot run the program (exit 126).
`tests/make/compare.js file.mk [target]` runs a makefile with `make.js` and with GNU make and shows both outputs.
