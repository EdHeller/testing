# C and C++ test kit for the playground's WASI

This kit checks three things, with existing test suites wherever there is one:

1. **The WASI layer** (what a program gets from `shared.js` and the in-memory file system `memfs`): every WASI preview 1 call.
2. **The toolchain** (clang + lld running as WebAssembly, the wasi-libc and libc++ in `sysroot.tar`): that it builds C and C++.
3. **The programs it builds**: that they behave as the language and the library say, when run on that WASI layer.

Everything runs in Node (24 or newer, `--experimental-wasm-exnref`), without a browser. The same `shared.js`, `memfs`, `clang`, `lld` and
`sysroot.tar` that the page loads are used (`wasi_host.js` loads `shared.js` itself), so what passes here is what the page does.
The browser is only needed for the page's own tests (`tests/playground/pg_*_test.js`).

## Suites

| script | suite | what it checks |
| --- | --- | --- |
| `run_wasi_testsuite.js` | [WebAssembly/wasi-testsuite](https://github.com/WebAssembly/wasi-testsuite), prebuilt tests (72: C, Rust, AssemblyScript) | every WASI preview 1 call (files, directories, symlinks, rights, `poll_oneoff`, args, environment, clocks, random, `proc_exit` ...) on the WASI layer |
| `run_wasi_testsuite_src.js` | the C tests of the same suite, built from source by the playground's clang | compiler + wasi-libc + WASI layer together |
| `utf8_tests.js` | ours (`utf8/`) | UTF-8: arguments, environment, stdin/stdout/stderr bytes, file names and contents (C and C++, `std::filesystem`), the C library's multibyte and wide character functions, UTF-8 source files, identifiers, literals, file names and diagnostics of the compiler, `-D` with UTF-8, a BOM, the host side of the file system and tar files (POSIX, GNU, pax, long names) |
| `run_programs.js` | ours (`programs/`) | what a program expects of its environment: sleeping really waits, time, holes in files, `pread/pwrite`, `O_APPEND`, `ftruncate`, timestamps, directories, renaming, deep paths, thousands of files, removing files while reading a directory, the descriptor limit, a 40 MB file, `chdir`/`getcwd`/`realpath`, 200 MB of memory, `atexit` |
| `run_c_torture.js` | [GCC's gcc.c-torture/execute](https://github.com/gcc-mirror/gcc/tree/master/gcc/testsuite/gcc.c-torture/execute) (1701 C programs) | code generation and the C library, at `-O0` and `-O2` |
| `run_c_torture_targets.js` | the same 1702 programs, built by the playground's **other targets** | code generation and the C library of `linux-x86_64` (run natively), `linux-i386`, `linux-arm`, `linux-aarch64` and `linux-riscv64` (musl, run with `qemu-<arch>-static`) and `dos-i386` (DJGPP, run in DOSBox-X), at `-O0` and `-O2`; see "The other targets" below |
| `old_cpu_test.js` | ours | what CPU the output of the Linux, DOS and x86-64 targets needs: instruction families in the finished executable (SSE, CMOV, MMX, `cmpxchg8b`, AVX ...) and runs on the oldest CPU models QEMU (486, Pentium, Opteron_G1, ARMv7, ARMv8.0, rv64) and DOSBox-X (386, 486, Pentium) have; limits that are known and not fixed are printed as `KNOWN` (see "Old computers" in the main README) |
| `run_libcxx.js` | the [libc++ test suite](https://github.com/llvm/llvm-project/tree/main/libcxx/test) (about 8500 programs) | the C++ standard library as it is built here, C++23, with exceptions |

The third-party suites are not part of this repository: `fetch_suites.sh` clones them (into `suites/`, which is ignored by git):

```bash
tests/wasi/fetch_suites.sh              # wasi-testsuite, gcc (only the torture tests), llvm-project (only libcxx/test)
tests/wasi/run_all.sh quick             # about 5 minutes: samples of the big suites
tests/wasi/run_all.sh full              # about an hour
```

or run one of them: `node --experimental-wasm-exnref tests/wasi/run_wasi_testsuite.js tests/wasi/suites/wasi-testsuite-base`.
The scripts find `clang`, `lld`, `sysroot.tar` (or the `.xz` files) and `memfs` next to the site's `index.html`; from a git checkout, which
does not have `sysroot-wasi-eh.tar.xz` (libc++ with exceptions), point `WASI_KIT_SITE` at an unpacked site folder.

## How results are judged

* `run_wasi_testsuite.js` follows the suite's own rules: each test's `.json` gives arguments, environment, the directory that is preopened as `/`, the expected exit
  code and, if present, stdout. Known failures would go into `expected_failures.json` (there are none: all 72 pass).
* `run_c_torture.js` and `run_libcxx.js` compare with a **baseline** (`baseline_c_torture_O2.json`, `baseline_c_torture_O0.json`, `baseline_libcxx_c++23.json`): every result
  that is not a pass is listed with the reason. A result that differs from the baseline (a test that used to pass and fails, or the other way round) is reported
  and makes the script exit with 1. After a deliberate change, `--write-baseline` writes a new baseline.
  `c_torture_notes.json` explains the failures of the GCC tests that are about GCC rather than about us.
* The libc++ tests carry their own conditions (`UNSUPPORTED:`, `REQUIRES:`, `XFAIL:`, `ADDITIONAL_COMPILE_FLAGS:` ...). `lit_lite.js` evaluates them against the features
  of this configuration, found out with the compiler the way libc++'s own test configuration does (`<__config>` macros, small probe programs), so a test that does not
  apply is *unsupported*, not failed; one that is marked `XFAIL` must still fail.

The programs run in a fresh file system each time (the `/` preopen with the files the test needs, and `/tmp`), not inside the compiler's, with their own
`stdin`/`stdout`/`stderr` captured as bytes. `wasi_host.js` (`runProgram`) and `toolchain.js` (`Toolchain`: build, run, macros) are small and meant to be reused.

## What the kit found (and what was changed because of it)

* The in-memory file system could not do most of WASI: no `fd_pwrite`, `fd_renumber`, `path_link`, symbolic links, directory renames, `O_APPEND`, rights, timestamps;
  several calls aborted the module instead of returning an error (renaming a directory, writing to a file opened for appending). `memfs_src/memfs.c` is a new, complete
  implementation; all 72 tests of the WASI testsuite pass.
* `args_get`/`environ_get` wrote a NULL pointer past the array, overwriting the first character of the first argument or variable.
* Strings were not UTF-8: file names, arguments, environment variables and canvas text were converted one 16-bit unit per byte, and the size passed to the file system was
  the length of the JavaScript string, not the number of bytes. Names with accents, CJK or emoji were wrong or broke the file system. Now every string that crosses the
  boundary is UTF-8. The tar reader understands pax headers and long names, and creates the folders above a file; the playground's tar writer no longer drops names
  longer than 100 bytes.
* `sleep`, `usleep` and `nanosleep` returned at once without JSPI (`poll_oneoff` was not implemented). It now blocks, and implements fd readiness and error events.
* The sysroot lacked `libsetjmp.a` (so `setjmp` could not be linked), and the empty libraries build scripts name with `-l` (`-lpthread`, `-lrt`, `-lutil`, `-ldl` ...);
  they were added. A program that uses `setjmp`/`longjmp` is now built with the exception handling flags and libraries automatically.
* wasi-libc keeps `getpid`, `clock()`, `signal` and `mmap` behind opt-in macros and libraries: they are switched on for every build.
* There was no `/tmp`: now there is, and `TMPDIR` is set.

## The other targets (c-torture on Linux x86-64, i386, ARM, ARM64, RISC-V 64, Windows x86-64 and DOS)

`run_c_torture_targets.js` builds the same GCC programs the way the page builds a project for another target, and runs them where that target runs:

```bash
node tests/wasi/run_c_torture_targets.js tests/wasi/suites/gcc/gcc/testsuite/gcc.c-torture/execute --target linux-x86_64 --opt 2
node tests/wasi/run_c_torture_targets.js <dir> --target linux-aarch64 --opt 0     # needs qemu-aarch64-static (or an ARM64 machine); linux-i386, linux-arm and linux-riscv64 need qemu-<arch>-static
node tests/wasi/run_c_torture_targets.js <dir> --target dos-i386 --opt 2          # needs dosbox-x
```

`targets_host.js` loads `targets_worker.js` (unchanged) into Node and sends it the `project` message the Build button sends, so what is tested is the page's own build
(`cc1`, `cofffix.js`, `lld` or `djld`, the sysroots). Options: `--jobs N` (builds in parallel; default 4), `--filter text`, `--every N` and `--limit N` (samples),
`--keep` (keep the executables), `--timeout ms`, `--write-baseline`. DOS programs run 40 to a DOSBox-X start; a program that hangs is reported as a timeout and the rest go on.
Results are compared with the baseline of the target (`baseline_c_torture_<target>_O<opt>.json`) and, as a second list, with the WASI baseline: a test that passes on WASI and fails
on the target is a target-specific failure. `c_torture_target_notes.json` explains those.

| target | `-O2` pass | `-O0` pass | passes on WASI, fails here |
| --- | --- | --- | --- |
| Linux x86-64 (musl, static; run natively) | 1618 / 1702 | 1629 / 1702 | `991014-1` (clang refuses a 2^62-element array), `frame-address` at `-O2` (tail call; passes at `-O0`) |
| Linux ARM64 (musl, static; run under QEMU) | 1616 / 1702 | 1625 / 1702 | the same two |
| Linux i386 (musl, static; QEMU) | 1616 / 1702 | 1626 / 1702 | `pr105613`, `pr84748`, `pr93213` (`__int128` does not exist on a 32-bit target) |
| Linux ARM 32-bit (musl, static; QEMU) | 1614 / 1702 | 1626 / 1702 | the same three, and `frame-address` at `-O2` |
| Linux RISC-V 64 (musl, static; QEMU) | 1617 / 1702 | 1625 / 1702 | `991014-1` |
| DOS (DJGPP; run in DOSBox-X) | 1611 / 1702 | 1622 / 1702 | `loop-2f`, `loop-2g` (no `mmap`), `pr105613`, `pr84748`, `pr93213` (`__int128` does not exist on 32-bit x86), `pr28982b` (default stack), `pr41463` (`size_t`), `pr78622` (printf `%hhd`); at `-O2` also `20010122-1` (needs frame pointers) |
| Cosmopolitan x86-64 (run natively on Linux; also FreeBSD 15.2 and NetBSD 11.1, see below) | 1607 / 1628 built | not run | the 9 below, and `20010122-1` (aborts; cause not looked into) |
| Cosmopolitan ARM64 (run under QEMU) | 1606 / 1625 built | not run | the same |
| Windows x86-64 (MinGW; run with Wine 9) | 1611 / 1702 | 1618 / 1702 | `loop-2f`, `loop-2g` (no `sys/mman.h`), `pr78622` (Wine's printf has no `hh`; passes on real Windows), `comp-goto-1`, `pr36339` (`long` is 32 bits on Windows and the test keeps a pointer in it) |

Wine 9 aborts (`free(): invalid pointer`) when it starts in a very large environment, so the harness and `pg_main_test.js` give it a small one (HOME, PATH, WINEPREFIX). Windows ARM64 and macOS cannot be run here (macOS: see "macOS on GitHub" in the top README).

Real Windows (2026-12-13; Windows 11 Home 10.0.26300, x64, Intel Core Ultra 9 275HX; `tests/windows_bundle`, the same programs as the Wine run): 1610 of 1635 programs pass at `-O2` and 1618 of 1634 at `-O0`. Every failure is one Wine has too, with Windows' own exit codes (`abort` is `0xC0000409`), except: `pr78622` passes (Wine's printf lacks `hh`, the UCRT has it), and at `-O2` Microsoft Defender would not start the `builtin-prefetch-1` program ("contains a virus or potentially unwanted software"), a false positive on this small unsigned test program; its `-O0` build ran and passed. The Windows self-test passes 150 of 150 there.

Cosmopolitan (2026-12-13, `-O2` only, run by hand with `run_c_torture_targets.js --keep` and a small shell runner; these two are not in the baselines): 1628 of the tests build for x86-64 and 1625 for ARM64. Nine more than on musl fail to build: eight because Cosmopolitan's headers, which every file includes first, already declare `int16_t`, `ssize_t` and the like with other types (`20110418-1`, `20190820-1`, `memclr`, `memcpy-a1/a2/a4/a8`, `pr42833`), and `980716-1` because the library has its own global `stub`. The notes are in `c_torture_target_notes.json`. The same x86-64 programs gave the same 21 failures, with the same exit codes, on Linux, on FreeBSD 15.2 and on NetBSD 11.1 (x86-64 virtual machines under QEMU without KVM; NetBSD's `/bin/sh` refuses an APE file, "nul in shell input", so there they ran through Cosmopolitan's `ape-x86_64.elf` loader). `run_c_torture_targets.js` does not know how to run `cosmo-*` programs (it hands them to the shell), so its own summary for these targets is meaningless.


The remaining failures are not about the target: they fail on WASI too (GCC extensions clang does not have, tests that need GCC's optimizer, and so on); 80 tests fail on WASI and on all six of the others at `-O2`.
The same tests pass at `-O0` and fail at `-O2` on 12 (x86-64), 10 (ARM64), 11 (i386), 13 (ARM), 9 (RISC-V) and 12 (DOS) programs; they are all explained in the notes. `-O3` (and `-Os` on x86-64) on Linux x86-64, ARM64, i386, ARM and RISC-V 64 give exactly the `-O2` results (there is no WASI baseline at `-O3`: the script says so and you compare with the `-O2` baseline of the target).

What the run found and what was changed because of it:

* **DOS: a section with 65535 or more relocations was linked wrongly.** A COFF section holds a 16-bit relocation count; clang marks a bigger one with `IMAGE_SCN_LNK_NRELOC_OVFL`
  and writes the real count in the first record. DJGPP's linker (binutils 2.30) does not know that: it reads 65534 records and leaves the rest of the section unrelocated, so the
  program jumps to wrong addresses and dies with exit 255 (`memclr.c` and `memcpy-a*.c`, which have one huge `main`). `targets_worker.js` now compiles such a file again with
  `-ffunction-sections -fdata-sections` (each function in its own section, so no section is anywhere near the limit); a single function that is still over the limit is refused with
  an error that says so, instead of producing a program that crashes. For that to be safe `cofffix.js` no longer gives every COMDAT section a `.gnu.linkonce` name (the linker
  merges those by name, so two files with a static function of the same name would have been mixed up): only sections that hold a global symbol do.
  `tests/dos/reloc_overflow_test.js` checks all of it, including a 70000-relocation program that runs in DOSBox-X.
* **Compile options: `-fno-strict-aliasing`, `-funsigned-char`, `-fno-math-errno`, `-ftrapping-math`, `-fno-trapping-math` were rejected** ("unknown argument") because the compile-options
  box hands the options to `clang -cc1`, which spells some of them differently. `API.cc1Flags` (`shared.js`) now translates or drops them; `pg_compiler_flags_test.js` checks it.

DOS limits that remain (DJGPP and a 32-bit target, not the playground): no `mmap`; no `__int128`; the C99 `hh` length modifier is ignored by `printf`; the default stack is small
(a program that needs more sets `unsigned _stklen = 0x100000;`); `size_t` is `unsigned long` in DJGPP's headers and `unsigned int` in clang's `__SIZE_TYPE__`, which matters only to a program
that declares `malloc` itself; a crash and an `abort()` both end with exit code 255.

## Known limits (not failures of the kit)

`tmpfile`, `mkstemp`, `mkdtemp`, `tmpnam` and `system` are not in wasi-libc; `dup` is not supported by WASI; there are no threads, processes, sockets or signals
(`std::thread` fails when it starts a thread); a function the program names is the one it calls (no symbol aliases); stack is 1 MB unless `-z stack-size=` says otherwise;
`(int)` conversions of out-of-range floating point values trap (undefined behaviour in C). The GCC tests that need GNU extensions clang does not have (nested functions,
computed `goto`, some `asm` constraints) do not compile. The reasons are in the baselines.
