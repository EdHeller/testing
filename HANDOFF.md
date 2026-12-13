# Handoff: what this repository is, what is done, what is left

A browser C/C++ playground (clang and lld as WebAssembly, Monaco, many targets, an mdBook drop-in). Fork of binji/wasm-clang. Read `README.md` first
(sections "Old computers", "Samples that are downloaded when chosen", "Cosmopolitan, fat binaries ...", "macOS C self-check") and `tests/wasi/README.md`.

## Done and tested (on Linux, in a container)
- Targets: WASI, Linux (x86-64, i386, ARM, ARM64, RISC-V 64; musl and glibc), Windows (x86-64, ARM64), macOS (Intel, Apple silicon), DOS (DJGPP, C only),
  fat Cosmopolitan. c-torture (GCC's gcc.c-torture/execute, 1702 tests) results are in `tests/wasi/baseline_c_torture_*.json` and the README tables.
- Samples in the page: the GCC c-torture tests (`make check`), the POSIX C self-test, the Windows C self-test (`samples/*.json.gz`, rebuilt with
  `build/make_ctorture_sample.js` and `build/make_c_selftest_sample.js`).
- Wine 9 ran: Windows x86-64 programs, the Windows self-test (150 checks), c-torture (1611/1702 at -O2), and the c-torture runner as a Windows program
  (Windows Node + clang.exe under Wine). Wine 9 aborts in a very large environment, so start it with `env -i HOME=... PATH=... WINEPREFIX=...`.

## Done and tested on GitHub's macOS runners (2026-12-13; virtual machines on Apple hardware, not physical Macs)
- macOS 15.8.3, Apple clang 17.0.0 (Xcode 16.4), on `macos-15` (Apple silicon) and `macos-15-intel`. Results and reasons are in the README
  ("macOS on GitHub") and `tests/wasi/c_torture_target_notes.json`.
- POSIX self-test: 202/202 built by Apple clang, and 202/202 for the programs the page built (arm64 natively, x86-64 under Rosetta and natively on Intel).
- c-torture with Apple clang: no unexplained failures left; alias-2 and alias-3 fail on both (Mach-O has no aliases), alloca-1 and pr92904 on Apple
  silicon (clang's Apple arm64 target). These four now have target notes, so the next run should exit 0.

## Done and tested on a real Windows PC (2026-12-13, the owner's: Windows 11 Home 10.0.26300, x64)
- With `tests/windows_bundle` (the page's own builds, nothing installed): the Windows self-test 150/150; c-torture 1610/1635 programs at -O2 and
  1618/1634 at -O0, every failure one that Wine has too, except `pr78622`, which passes (the note blaming the C runtime was wrong: it is Wine's
  printf). Defender refused to start the -O2 `builtin-prefetch-1` program as malware (a false positive; its -O0 build passed). Details in
  `tests/wasi/README.md`. Programs built for Windows can be flagged by Defender like this; signing them is not done.
- The SDL3 graphics sample (x64, built by the page) opens its window and exits 0 on Windows 11.
- The Cosmopolitan fat self-test on Windows 11: 178 of 186. The 8 failures are Windows differences, not page bugs: `ftruncate` on a file
  opened with `O_APPEND` (Cosmopolitan opens it for appending only), so the size check after it; `symlink` (Windows allows it only to
  administrators or in Developer Mode), and the `readlink`, directory count and clean-up checks that depend on it; `chmod 0600` (no Unix
  permission bits); `execl("/bin/sh")` (there is no /bin/sh; `system` and `popen` pass, they use Cosmopolitan's built-in shell).
  The exit code shows as 256: Cosmopolitan reports exit status 1 to Windows shifted left by 8.
- Cosmopolitan hello and the `_Thread_local` test (main thread and a second thread) give the right output on Windows 11.

## Done and tested on the BSDs (2026-12-13; FreeBSD 15.2 and NetBSD 11.1, x86-64 virtual machines under QEMU without KVM)
- Cosmopolitan x86-64 and fat programs: hello, threads with `_Thread_local`, the POSIX self-test 186/186, c-torture at -O2 with the same 21
  failures as on Linux. NetBSD's `/bin/sh` refuses APE files; run them with the `ape-x86_64.elf` loader. Details in `tests/wasi/README.md`.
- Bugs found and fixed on the way (all targets, see the README's Cosmopolitan section): `_Thread_local` crashed on Cosmopolitan x86-64 and
  ARM64; on ARM64 user code could clobber `x28`, the library's thread pointer; time zone functions broke the apelink step; the self-test sample
  did not compile for musl, glibc or Cosmopolitan. The `cosmocc` 4.0.2 libraries lack `llround`.
- The DOS page tests (`pg_cosmo_dos_test.js`, `pg_cosmo_dos_self_test.js`) need `dosbox-x`, `busybox`, `zsh`, `mtools`, `qemu-system-i386`
  and the FreeDOS 1.3 floppy edition unpacked to `/home/user/kit/fd` (from www.ibiblio.org).

## NOT tested anywhere yet
- A physical Mac, macOS versions other than 15, SDL3 windows and the GPU on macOS.
- Windows ARM64 on real hardware, Windows 10, OpenBSD, the BSDs on ARM64 or real hardware, real ARM/RISC-V boards,
  real DOS hardware/MS-DOS, Firefox and Safari. Windows ARM64 under QEMU: the owner reports that SDL3 and the default sample ran fine there.
- Darling cannot run in the cloud container (the kernel has no module support, so no darling-mach); do not spend time on it.

## Running `.github/workflows/macos.yml` again (done once, see above)
1. The tree is on GitHub (EdHeller/testing); its default branch is `claude/stoic-hamilton-0hgccp`, which has the workflow. The workflow has
   `workflow_dispatch`, so it only appears in the Actions tab on the default branch.
2. Actions -> "macOS" -> Run workflow. It runs on `macos-15` (Apple silicon) and `macos-15-intel` (check the runner names are still valid).
3. Download the artifacts `macos-logs-macos-15` and `macos-logs-macos-15-intel` (self_test_native.log, self_test_playground.log, c_torture_O2.log, c_torture_O0.log).
4. Read them: any `FAIL NEW` in a c-torture log, any `FAIL` line in the self-test logs, and whether the playground-built arm64 and x86-64 programs ran.
   Explanations for known failures are in `tests/wasi/c_torture_notes.json` and `c_torture_target_notes.json`; add notes for new ones.
Next, Windows: `node tests/windows_bundle/make_bundle.js <work dir>` builds the Windows self-test (x64 and ARM64) and c-torture at -O2 and -O0
for windows-x86_64 with the page's code and zips them with `run.cmd`/`run.ps1`. Nothing has to be installed on the PC: extract, double-click
`run.cmd`, send back `results-<date>.txt`, which compares every program with its Wine result. (`node tests/run_c_torture_here.js` with clang or
MinGW gcc on the PC tests that compiler instead of the playground.)

## Rules the owner set (keep following them)
- Do not send or push the upstream proposal for the APE-DOS magic.
- DOS is C only: never add C++ for DOS.
- Keep the owner's email address out of any request to an outside service.
- No model names or identifiers in commits, code comments or other repository files.
- Say honestly what could not be tested; do not claim a pass that was not run.
- Tests that call `llvm-ar-20`, `llvm-nm-20` or `llvm-objdump-20` need those names on PATH (symlinks to the installed LLVM tools).
