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

## NOT tested anywhere yet (no Mac or real Windows was available)
- Real macOS (Intel and Apple silicon): the Mach-O programs the page builds, the POSIX self-test, c-torture with Apple clang.
- Windows ARM64, real Windows, BSDs, real ARM/RISC-V boards, real DOS hardware/MS-DOS, Firefox and Safari.
- Darling cannot run in the cloud container (the kernel has no module support, so no darling-mach); do not spend time on it.

## The next step: run `.github/workflows/macos.yml` on GitHub's macOS runners
1. Push this tree to the GitHub repository (it is about 150 MB; no file is over 100 MB). The workflow has `workflow_dispatch`, so it only appears in the
   Actions tab once it is on the default branch.
2. Actions -> "macOS" -> Run workflow. It runs on `macos-15` (Apple silicon) and `macos-15-intel` (check the runner names are still valid).
3. Download the artifacts `macos-logs-macos-15` and `macos-logs-macos-15-intel` (self_test_native.log, self_test_playground.log, c_torture_O2.log, c_torture_O0.log).
4. Read them: any `FAIL NEW` in a c-torture log, any `FAIL` line in the self-test logs, and whether the playground-built arm64 and x86-64 programs ran.
   Explanations for known failures are in `tests/wasi/c_torture_notes.json` and `c_torture_target_notes.json`; add notes for new ones.
Do the same on Windows if wanted: `node tests/run_c_torture_here.js` with clang or MinGW gcc, and run `win_c_test.exe` from the sample.

## Rules the owner set (keep following them)
- Do not send or push the upstream proposal for the APE-DOS magic.
- DOS is C only: never add C++ for DOS.
- Keep the owner's email address out of any request to an outside service.
- No model names or identifiers in commits, code comments or other repository files.
- Say honestly what could not be tested; do not claim a pass that was not run.
- Tests that call `llvm-ar-20`, `llvm-nm-20` or `llvm-objdump-20` need those names on PATH (symlinks to the installed LLVM tools).
