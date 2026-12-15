# PowerPC Mac OS X 10.3 and 10.4

This directory builds a cross toolchain that makes C and C++ programs for PowerPC Macs running Mac OS X **10.3 Panther** and
**10.4 Tiger** (G3 and later). LLVM can't do this: it has no PowerPC Mach-O writer, and clang does not accept
`powerpc-apple-darwin` targets. GCC still has the Darwin PowerPC port, so the toolchain is:

- **GCC 14.2** for `powerpc-apple-darwin8` (the compilers, libgcc and libstdc++);
- **Apple's assembler** and `ranlib` from cctools-port 921;
- the **classic cctools ld**, the same linker `build/ld-classic/` builds for 32-bit Intel;
- Apple's **Csu-79** start code, and stub `libSystem.B.dylib` files to link against.

It is a native tool. The experimental build of the site has the same toolchain as WebAssembly (`experimental/README.md`): GCC's `cc1` and `cc1plus` (`build/make_gcc_wasm.sh`), `as` (`make_as_ppc.sh` with `WASI_SDK` set), the classic ld, and `sysroot-ppc-darwin.tar` (`make_ppc_sysroot.sh`). **Nothing built here has run on PowerPC yet**: Darling runs Intel code
only, and there is no PowerPC Mac OS X system here. `make_test_iso.sh` makes a disc to try the programs in an emulator
(Infinite Mac, QEMU, SheepShaver and PearPC can run 10.3 or 10.4 with your own copy of the system).

## Files

| file | what it is |
|------|------------|
| `make_ppc_toolchain.sh` | fetches GCC 14.2, xnu-1228.15.4 and Csu-79, builds the classic ld, `as` and `ranlib`, the sysroot, GCC and libgcc, runs `make_ppc_runtime.sh`, then builds libstdc++ |
| `ld-wrapper.sh` | installed as `powerpc-apple-darwin8-ld`: runs the classic ld with the flags GCC's driver passes, which takes any Darwin linker for ld64 (`-demangle` is dropped, `-platform_version macos X Y` becomes `-macosx_version_min X`) |
| `make_ppc_headers.py` | adds PowerPC to the current macOS headers of `sysroot-macos-headers.tar.xz`, with the `ppc/` headers of xnu-1228.15.4 (10.5.8), all under the APSL (below) |
| `make_ppc_runtime.sh` | builds `crt1.10.3.o` and `crt1.10.4.o`, a stub dyld, the libSystem stubs and `libppc_compat.a` |
| `libsystem-ppc-exports.txt` | the names the libSystem stubs export: Darling's PowerPC slices, which use the old symbol table (`build/ld-classic/exports.py` reads them) |
| `cxa_atexit_ppc.c` | `__cxa_atexit`, which registers the destructors of C++ static objects: 10.3 has none (it came in 10.4). Programs for 10.4 use it too |
| `atomic8_ppc.c` | 8-byte atomic operations (`__atomic_load_8` and the rest), behind one lock: 32-bit PowerPC has no 8-byte atomic instructions, and 10.3 and 10.4 have no library for them |
| `cc_macos_ppc.sh` | the compiler driver: `cc_macos_ppc.sh 10.3|10.4 <out> <files>` |
| `make_as_ppc.sh` | builds `as` for PowerPC from cctools-port alone, natively or (with `WASI_SDK=<dir>`) as WebAssembly for the experimental build |
| `make_ppc_sysroot.sh` | packs the toolchain's headers, start files and libraries into `sysroot-ppc-darwin.tar`, the experimental targets' sysroot |
| `make_test_iso.sh` | puts programs on an HFS and ISO 9660 disc with a `run.sh` that runs them and saves the output on the Desktop |

## How the programs are made

- **Stubs.** `-msymbol-stubs` makes GCC write the `__picsymbolstub1` stubs and lazy pointers that 10.3 and 10.4's dyld
  bind through `dyld_stub_binding_helper`, as Apple's GCC did.
- **Legacy names.** Programs build with `__DARWIN_UNIX03=0`: the `$UNIX2003` and `$DARWIN_EXTSN` names came in 10.5.
  `sys/cdefs.h` treats PowerPC as it treats i386 (both had the legacy and the UNIX03 functions).
- **10.3 names.** stdin, stdout and stderr are `&__sF[0]` and the rest, as before 10.5 (`__stdinp` and the others are
  not in 10.3). The ctype functions are calls (`isalpha`, `tolower`), not the inline ones, which call `___tolower` and
  `___runetype`.
- **long double** is 64-bit (`-mlong-double-64`): the 128-bit long double, and the `$LDBL128` names for it, came in 10.4.
- **Weak imports.** Functions newer than the version are weak references, which dyld leaves NULL where they are missing.
  GCC has no `__builtin_available`; `tests/mac_c_test.c` defines one for GCC that reads `kern.osrelease`.
- **libgcc and libef_ppc.** GCC calls `saveGPR`, `restGPR`, `saveFP` and `restFP` in function prologues on Darwin;
  `libef_ppc.a` has them.
- **Archives** are indexed with Apple's `ranlib`: the classic ld can't read the index llvm-ar writes for big-endian
  objects.

## C++

C++ uses GCC's **libstdc++** (C++23, and the C++26 parts GCC 14 has), linked statically, as is libgcc:

- **Exceptions** unwind with libgcc's DWARF unwinder, which finds each image's `__eh_frame` through keymgr, as Apple's
  GCC did on 10.3 and 10.4. The unwinder and the 64-bit division functions are linked from libgcc: the libSystem stubs
  leave out every name libgcc has, which a current libSystem exports and 10.3 does not.
- **thread_local** works on both versions: GCC keeps it in its own emulation (emutls), on pthread keys.
- **Static destructors** run through `cxa_atexit_ppc.c`'s `__cxa_atexit`.
- **libstdc++ is configured for 10.3.** Its configure tests link against the stub libSystem, which has a current
  libSystem's names, so `make_ppc_toolchain.sh` turns off what 10.3 lacks: `aligned_alloc`, `posix_memalign`,
  `timespec_get`, `uselocale`, `strnlen`, `arc4random` and `getentropy` (`std::random_device` reads `/dev/urandom`),
  and the `*at` functions and `utimensat` (`std::filesystem` uses `chmod`, `utime` and the rest instead).
- **Newer functions are bound lazily**, when first called: `std::filesystem::space` calls `statvfs`, which came in 10.4,
  and on 10.3 dyld stops the program at that call with "lazy symbol binding failed".
- `cc_macos_ppc.sh` compiles `.cpp`, `.cc` and `.cxx` files with `powerpc-apple-darwin8-g++` and adds `libstdc++.a`.

## Headers

Apple's PowerPC headers come from xnu-1228.15.4 (Mac OS X 10.5.8, the last xnu with PowerPC), under the Apple Public
Source License, as the rest of the macOS headers here. `make_ppc_headers.py` copies `bsd/ppc`, `osfmk/mach/ppc` and
`libkern/ppc`, writes the few PowerPC headers that came later (`_endian.h`, `_mcontext.h`, `_limits.h`, `_param.h`,
`_OSByteOrder.h`) from their i386 versions, and adds a PowerPC branch to each header that chooses by CPU.

## Build and test

```bash
build/ppc-darwin/make_ppc_toolchain.sh /tmp/ppc-work out/ppc-tools
```

```bash
build/ppc-darwin/cc_macos_ppc.sh 10.3 ctest_10.3 tests/mac_c_test.c
```

```bash
build/ppc-darwin/cc_macos_ppc.sh 10.3 cxxtest_10.3 tests/mac_cxx_test.cpp
```

```bash
build/ppc-darwin/make_test_iso.sh ppc-tests.iso ctest_10.3 cxxtest_10.3
```

In the emulator, load the disc, open Terminal and run `sh /Volumes/PPCTESTS/run.sh`. The output is also saved to
`~/Desktop/ppc-test-output.txt`.
