# Where the playground's programs were tested, and what fails

Two test programs are used everywhere:

- **C self-test**: `tests/mac_c_test.c` (POSIX systems) and `tests/win_c_test.c` (Windows). Each check is one feature of C or the C library.
- **c-torture**: GCC's `gcc.c-torture/execute`, about 1700 small programs. Each one is built with the page's own compiler and linker for the
  target, then run there. The total varies a little between targets because a few tests don't build everywhere.

Results are from 2026-12-13 unless marked otherwise.

## What works

The c-torture counts give passes out of the programs that built. The failures are explained below.

| Where it ran | Programs built for | C self-test | c-torture `-O2` | c-torture `-O0` |
| --- | --- | --- | --- | --- |
| Node (the page's own WASI) | WebAssembly | – | 1605 / 1701 | – |
| Linux x86-64 | Linux x86-64 (musl) | 186 / 186 | 1618 / 1702 | 1629 / 1702 |
| Linux x86-64 | Linux x86-64 (glibc) | 188 / 188 | – | – |
| QEMU (user mode) | Linux ARM64 (musl) | 186 / 186 | 1616 / 1702 | 1625 / 1702 |
| QEMU (user mode) | Linux i386 (musl) | – | 1616 / 1702 | 1626 / 1702 |
| QEMU (user mode) | Linux ARM 32-bit (musl) | – | 1614 / 1702 | 1626 / 1702 |
| QEMU (user mode) | Linux RISC-V 64 (musl) | – | 1617 / 1702 | 1625 / 1702 |
| DOSBox-X | DOS (DJGPP) | – | 1611 / 1702 | 1622 / 1702 |
| DOSBox-X, FreeDOS 1.3 (QEMU), Linux shells, ARM64 (QEMU) | Cosmopolitan fat + DOS (`program.com` runs on DOS by itself) | 32 / 32 page checks | – | – |
| Wine 9 | Windows x86-64 | 150 / 150 | 1611 / 1702 | 1618 / 1702 |
| Windows 11 x64 (a real PC) | Windows x86-64 | 150 / 150 | 1610 / 1635 | 1618 / 1634 |
| Windows 11 x64 (a real PC) | SDL3 graphics sample (x64) | window opens, exits 0 | – | – |
| Windows 11 ARM64 under QEMU (system mode) | Windows ARM64, SDL3 sample | the owner reports it ran fine | – | – |
| macOS 15, Apple silicon (GitHub runner) | macOS arm64 | 202 / 202 | 1610 / 1701 (Apple clang) | 1621 / 1701 (Apple clang) |
| macOS 15, Apple silicon, Rosetta | macOS x86-64 | 202 / 202 | – | – |
| macOS 15, Intel (GitHub runner) | macOS x86-64 | 202 / 202 | 1615 / 1701 (Apple clang) | 1627 / 1701 (Apple clang) |
| macOS 10.14 Mojave, Intel (the owner's virtual machine) | macOS x86-64; SDL3 tour (static and with the dylib) | the owner reports all pass | – | – |
| macOS 10.14 Mojave, Intel (the owner's virtual machine) | Cosmopolitan fat (after the AVX2 fix) | 186 / 186 | – | – |
| Darling (a current macOS on Linux) | macOS Intel, OS X 10.8+ (C self-test, C++ self-test) | 192 / 192, 39 / 39 | – | – |
| Darling (a current macOS on Linux) | macOS Intel, OS X 10.6+ (C self-test, C++ self-test; `LC_UNIXTHREAD`) | 193 / 193, 37 / 37 | – | – |
| Darling (i386) | 32-bit Intel Mac OS X 10.4 and 10.5, classic ld (`build/ld-classic`, native tool; C self-test) | 205 / 205 each | – | – |
| – | PowerPC Mac OS X 10.3 and 10.4, GCC 14.2 (`build/ppc-darwin`, native tool; C and C++ self-tests) | not run: no PowerPC emulator here | – | – |
| Darling (i386) | Experimental: Mac OS X 10.4 Intel, built in the page (WebAssembly classic ld; C self-test) | 205 / 205 | – | – |
| – | Experimental: PowerPC Mac OS X 10.3/10.4 built in the page (WebAssembly GCC, as, classic ld) | not run; same assembly as the native GCC (C and C++ self-tests), C program's sections identical | – | – |
| QEMU (user mode) | Experimental: Linux OpenRISC built in the page (WebAssembly GCC, binutils; C and C++ self-tests) | 178 / 186 (the 8 assume a 64-bit little-endian Mac), 39 / 39 | – | – |
| Linux x86-64 | Cosmopolitan x86-64 and fat | 186 / 186 | 1607 / 1628 | 1618 / 1627 |
| FreeBSD 15.2 x86-64 (QEMU virtual machine) | Cosmopolitan x86-64 and fat | 186 / 186 | 1607 / 1628 | 1618 / 1627 |
| NetBSD 11.1 x86-64 (QEMU virtual machine) | Cosmopolitan x86-64 and fat | 186 / 186 | 1607 / 1628 | 1618 / 1627 |
| QEMU (user mode) | Cosmopolitan ARM64, and the ARM64 half of fat | 186 / 186 | 1606 / 1625 | 1615 / 1624 |
| Windows 11 x64 (a real PC) | Cosmopolitan fat (cosmocc 4.0.2) | 178 / 186 | – | – |

On macOS, c-torture was built by Apple clang, not by the page. The self-test there was run both ways.

Cosmopolitan programs are linked with the cosmocc 5.0.0 libraries. On Linux, ARM64, FreeBSD and NetBSD, 5.0.0 fails exactly the same c-torture tests as 4.0.2, and the BSDs fail exactly the same ones as Linux. On both BSDs `cosmo_dlopen` of the system's libc works, with the host's thread-local `errno` (NetBSD's libc has no `pthread_self`; it is in libpthread). The Windows row is from 4.0.2 and needs a new bundle run.

## What fails, and why

c-torture tests that fail on **every** target, WebAssembly included, are left out of this table: 80 at `-O2`. They use GCC extensions clang lacks, such as nested functions, or they depend on GCC's optimizer. The reason for each is in `tests/wasi/baseline_c_torture_O*.json` and `c_torture_notes.json`.

| Where | Test | What happens | Why |
| --- | --- | --- | --- |
| All except WebAssembly | `991014-1` | does not compile | clang refuses an array of 2^62 elements that GCC accepts |
| Linux x86-64, ARM64, ARM | `frame-address` at `-O2` | wrong result | clang turns the call into a tail call, so the frame it looks at is gone (GCC's `noipa`, which the test relies on, is unknown to clang). Passes at `-O0` |
| Linux i386 and ARM, DOS | `pr105613`, `pr84748`, `pr93213` | do not compile | `__int128` does not exist on 32-bit targets |
| Linux i386 and ARM, DOS at `-O2`; Cosmopolitan at `-O2` | `20010122-1` | aborts | the test needs frame pointers (its own `dg-skip-if` says so): at `-O2` clang omits them and tail-calls, so `__builtin_return_address(1)` reads whatever is on the stack. Passes at `-O0` |
| DOS, Windows | `loop-2f`, `loop-2g` | do not compile | no `mmap` |
| DOS | `pr28982b` | crashes | needs a 512 KB stack, and DJGPP's default is smaller (`unsigned _stklen = 0x100000;` fixes it) |
| DOS | `pr41463` | does not compile | DJGPP's `size_t` is `unsigned long` and clang's is `unsigned int`; only matters to code that declares `malloc` itself |
| DOS; Wine (not real Windows) | `pr78622` | wrong output | that `printf` ignores the C99 `hh` modifier. Real Windows' UCRT has it, and the test passes there |
| Windows | `comp-goto-1`, `pr36339` | crash | `long` is 32 bits on Windows, and the test keeps a pointer in one |
| Windows 11 (real PC) | `builtin-prefetch-1` at `-O2` | blocked | Microsoft Defender called it malware, a false positive; the `-O0` build ran and passed |
| macOS (both) | `alias-2`, `alias-3` | do not compile | Mach-O has no symbol aliases |
| macOS Apple silicon | `alloca-1` | aborts | clang aligns `alloca` to 8 bytes on Apple arm64, and the test expects 16 |
| macOS Apple silicon | `pr92904` | aborts | clang bug on Apple arm64: `va_arg` of a struct aligned to 32 reads the wrong stack slot |
| Cosmopolitan | `20110418-1`, `20190820-1`, `memclr`, `memcpy-a1`/`a2`/`a4`/`a8`, `pr42833` | do not compile | Cosmopolitan's headers are included into every file and already define `int16_t`, `ssize_t` and the like; the test defines them again with other types |
| Cosmopolitan | `980716-1` | does not link | the library has its own global symbol `stub` |
| Cosmopolitan on Windows | self-test: `ftruncate`, then the file size | fail | the file was opened with `O_APPEND`, and Cosmopolitan opens it on Windows for appending only |
| Cosmopolitan on Windows | self-test: `symlink`, `readlink`, directory count, clean-up | fail | Windows creates symbolic links only for administrators or in Developer Mode; the other three depend on the link |
| Cosmopolitan on Windows | self-test: `chmod 0600` | fails | Windows has no Unix permission bits |
| Cosmopolitan on Windows | self-test: `execl("/bin/sh")` | fails | Windows has no `/bin/sh`. `system()` and `popen()` pass, because they use Cosmopolitan's built-in shell |
| NetBSD | `program.com` of the fat + DOS build with "DOS starts program.com by itself" started by name | refused | that `.com` keeps the DOS header fields on its first line (NUL bytes, which NetBSD's shell will not read). Use `program.elf`, which that build gives next to it, or `ape-x86_64.elf program.com`. The other builds (x86-64, fat, fat + DOS with the option off, the default) rewrite the first line into a shell command with no NUL (`apeShellFirstLine`) and start by name: self-test 186/186 on NetBSD 11.1 and FreeBSD 15.2 |

The reasons for every c-torture failure are in `tests/wasi/c_torture_target_notes.json`. Harness details and what the runs changed are in `tests/wasi/README.md`.

## Not tested

- A physical Mac; macOS other than 15 and 10.14; OS X 10.6 to 10.13 for the *OS X 10.6+* and *10.8+* targets; SDL3 windows and the GPU on macOS.
- Windows ARM64 on real hardware (only under QEMU); Windows 10.
- OpenBSD; the BSDs on ARM64 or on real hardware.
- Real ARM and RISC-V boards; real DOS hardware and MS-DOS; Firefox and Safari.
- The native apps (`native/`) on Windows and macOS: cross-compiled for Windows here, built for both by `.github/workflows/native.yml`, but not run here.

## Running the tests on a real system

**macOS (GitHub).** In the Actions tab, run the "macOS" workflow (`.github/workflows/macos.yml`). It runs on `macos-15` (Apple silicon) and `macos-15-intel`. Download the artifacts `macos-logs-*`. In the c-torture logs, look for `FAIL NEW`; in the self-test logs, look for `FAIL`. The runners are virtual machines on Apple hardware, not physical Macs.

**Windows.** `node tests/windows_bundle/make_bundle.js <work dir>` builds the Windows self-test (x64 and ARM64) and c-torture at `-O2` and `-O0` with the page's own code, and zips them with `run.cmd`. On the PC, extract the zip and double-click `run.cmd`; nothing needs installing. It writes `results-<date>.txt`, which compares each program with its Wine result.

**Any system with a C compiler.** `node tests/run_c_torture_here.js [--opt 2] [--cc clang]` runs c-torture with that machine's own compiler and exits 1 on a new failure. This tests the compiler, not the page.

**c-torture for a page target.** `node tests/wasi/run_c_torture_targets.js <dir> --target <id> --opt 2 --keep` builds the programs. It runs them itself for Linux, Windows (Wine) and DOS. Cosmopolitan programs it runs on Linux (x86-64 directly, ARM64 under QEMU); for the BSDs copy the kept programs there and run them yourself (by name; a fat + DOS build made with "DOS starts program.com by itself" through `ape-x86_64.elf` on NetBSD).

**Page tests.** `tests/playground/pg_*.js` drive the page in Chromium. The Cosmopolitan DOS ones need `dosbox-x`, `busybox`, `zsh`, `mtools`, `qemu-system-i386` and the FreeDOS 1.3 floppy edition unpacked to `/home/user/kit/fd`.
