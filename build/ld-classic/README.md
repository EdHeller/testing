# The classic Mac OS X linker, for 32-bit Intel Macs

This directory builds Apple's classic static linker as a Linux program. That is the `ld` of cctools-921, which Xcode
shipped as `ld_classic` beside ld64, and which is plain C. It then uses it to link C programs that clang compiles for
32-bit Intel Mac OS X **10.4 Tiger and 10.5 Leopard**: the first Intel Macs (Core Solo and Core Duo).
lld cannot do this: it writes no Mach-O for i386 or for systems this old.

`make_ld_classic.sh` builds it natively, or, with `WASI_SDK=<wasi-sdk dir>`, as a WebAssembly (WASI) program, which the
experimental build of the site uses (`experimental/ld_classic.xz`, for the 32-bit Intel 10.4 and the PowerPC targets).
The WebAssembly ld writes the same files as the native one; only the random LC_UUID differs.

## Files

| file | what it is |
|------|------------|
| `make_ld_classic.sh` | fetches cctools-921 (Apple) and cctools-port 921 (its libstuff and the headers that build it off macOS), applies the patch, builds `ld_classic` with `clang -m32` |
| `pass1-load-commands.patch` | the linker skips load commands newer than itself in its input objects (LC_VERSION_MIN_MACOSX, LC_BUILD_VERSION and others) instead of refusing them |
| `port.h`, `port.c` | what the linker needs from macOS that Linux has differently: BSD `qsort_r`, `uuid_generate_random` |
| `make_macos_i386.sh` | builds the start code, stubs and runtime library programs link with (below) |
| `cc_macos_i386.sh` | the compiler driver: clang to assembly, `stubify.py`, clang's assembler, `ld_classic` |
| `stubify.py` | rewrites clang's i386 assembly into what this linker expects (below) |
| `libsystem_stub.py`, `libsystem-i386-exports.txt` | the libSystem.B.dylib stub each version links against (the classic ld reads no .tbd files) |
| `exports.py` | how the export list was made, from Darling's i386 libSystem and the libraries it re-exports |
| `wasi_port.h`, `wasi_port.c`, `wasi_main.c`, `wasi-include/` | what the WASI build needs that WASI lacks: stubs for processes and users (popen, fork, getpwnam, kill fail as on a system without them), no-op chmod/fchmod, mkstemp and mktemp, and a `main` with no `envp` |
| `make_macos_i386_sysroot.sh` | packs what `make_macos_i386.sh` makes into `sysroot-macos-i386.tar`, the experimental 10.4 target's sysroot |
| `os_version_10_4.c` | `__isPlatformVersionAtLeast` for `__builtin_available`, from the kernel version (compiler-rt's needs dispatch_once, 10.6) |

`make_macos_i386.sh` makes:

| path | what it is |
|------|------------|
| `lib/crt1.10.4.o`, `lib/crt1.10.5.o` | Apple's Csu-79 start code, built as its Makefile builds crt1.o and crt1.10.5.o, with `__DYNAMIC__` (a GCC macro clang lacks) |
| `lib/dyld` | a stub `/usr/lib/dyld`: linking an MH_DYLINKER is how this linker knows to write LC_LOAD_DYLINKER and link for dyld |
| `lib/10.4/`, `lib/10.5/` | the libSystem stubs, without the names the libraries hide for that version |
| `lib/libclang_rt.i386.a` | compiler-rt builtins for i386 (`___udivdi3` and the rest; 10.4 and 10.5 hide them in libSystem), with `os_version_10_4.c` |
| `sysroot/` | the C headers of `sysroot-macos-headers.tar.xz` |

## What clang emits that this linker does not take

The classic ld links what GCC 4.0 made, and `stubify.py` closes the gaps:

- **Call stubs.** ld64 makes the stubs that calls into dylibs go through; the classic ld expects the compiler to
  have made them. Each call or jump to a symbol the file does not define goes to a local stub. The stub jumps through
  a non-lazy pointer (`__IMPORT,__pointers`), which dyld binds when the program loads. Functions newer than the
  version stay weak references (the headers mark them weak_import), so dyld leaves them NULL where they are missing.
- **Weak definitions** (inline functions, templates, helpers clang adds) go in coalesced sections
  (`__textcoal_nt`, `__const_coal`, `__datacoal_nt`).
- **`__literal16`** sections, which came later, become `__const`.
- **Unwind tables.** clang's `__eh_frame` is not in the form this linker reads (GCC gave each entry a symbol). Programs
  are built with no unwind tables, and `.cfi` directives are dropped. So **C only** for now: no C++ exceptions.
- clang's `___clang_at_available_requires_core_foundation_framework` is left out. It is an unused function that
  makes a link fail without CoreFoundation, and `os_version_10_4.c` needs no CoreFoundation.
- **10.4 names.** For 10.4 the driver builds with `__DARWIN_UNIX03=0` (10.4 has no `$UNIX2003` functions) and no
  stack protector (`___stack_chk_guard` came in 10.5). The pass maps `realpath$DARWIN_EXTSN`, which the headers
  choose whenever `_DARWIN_C_SOURCE` is defined, to plain `realpath`.

## Build and test

```bash
build/ld-classic/make_ld_classic.sh /tmp/ldc-work /tmp/ldc/bin/ld_classic
build/ld-classic/make_macos_i386.sh /tmp/ldc/bin/ld_classic <llvm-project>/compiler-rt /tmp/ldc-work/rt /tmp/ldc-root
ROOT=/tmp/ldc-root build/ld-classic/cc_macos_i386.sh 10.4 hello hello.c
ROOT=/tmp/ldc-root DARLING=1 node tests/macos_i386_test.js
```

Needs clang-20, llvm-20 and gcc-multilib (for `-m32`) on Ubuntu 24.04.

`tests/macos_i386_test.js` builds a hello program, a constructor and atexit program, and `tests/mac_c_test.c` for both
versions. It checks the headers (i386, LC_UNIXTHREAD, LC_LOAD_DYLINKER, libSystem.B), the imports (on 10.4, no name 10.4
lacks; functions newer than 10.5 weak) and the instructions (none newer than the Yonah). With `DARLING=1` it runs them.

## What has been tested

- **Under Darling (i386):** all of the above, and `mac_c_test.c` passes, 205 checks with 0 failed, for 10.4 and 10.5.
  Darling's libraries are a current macOS's, though.
- **Not tested on a real Mac.** Nothing has run on a real 10.4, 10.5 or later Mac yet, and nothing in this repository
  checks the export list against a real 10.4 or 10.5 libSystem. The 10.4 checks are by name: no `$` suffixes and no
  stack protector.
- macOS 10.14 Mojave is the last macOS that runs 32-bit programs.
