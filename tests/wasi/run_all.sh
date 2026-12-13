#!/bin/bash
# Runs the whole kit. Usage: tests/wasi/run_all.sh [quick|full] [suites dir]
#   quick (default): the WASI conformance tests, the UTF-8 tests, our own program tests, 300 gcc torture tests, 300 libc++ tests (~5 minutes)
#   full:            everything, all of gcc.c-torture/execute at -O0 and -O2 and the libc++ test suite at C++23 (about an hour)
# Needs node 24+, and the suites (tests/wasi/fetch_suites.sh). The compiler, linker and sysroot are those of this folder (or $WASI_KIT_SITE).
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
MODE=${1:-quick}
S=${2:-$HERE/suites}
cd "$HERE"
N="node --experimental-wasm-exnref"
rc=0
step() { echo; echo "=== $*"; }
run() { "$@" || rc=1; }
step "WASI conformance: wasi-testsuite (prebuilt, C + Rust + AssemblyScript)"; run $N run_wasi_testsuite.js "$S/wasi-testsuite-base"
step "WASI conformance: wasi-testsuite C tests built by our clang";           run $N run_wasi_testsuite_src.js "$S/wasi-testsuite-main"
step "UTF-8";                                                                 run $N utf8_tests.js
step "programs (time, files, directories, descriptors, memory)";              run $N run_programs.js
if [ "$MODE" = full ]; then
  step "gcc.c-torture/execute -O2"; run $N run_c_torture.js "$S/gcc/gcc/testsuite/gcc.c-torture/execute" --opt 2
  step "gcc.c-torture/execute -O0"; run $N run_c_torture.js "$S/gcc/gcc/testsuite/gcc.c-torture/execute" --opt 0
  step "libc++ tests (C++23)";      run $N run_libcxx.js "$S/llvm-project/libcxx/test"
else
  step "gcc.c-torture/execute (every 6th test) -O2"; run $N run_c_torture.js "$S/gcc/gcc/testsuite/gcc.c-torture/execute" --opt 2 --every 6
  step "libc++ tests (a sample)";                    run $N run_libcxx.js "$S/llvm-project/libcxx/test" --sample 300
fi
echo; [ $rc = 0 ] && echo "ALL PASSED (or as in the baselines)" || echo "SOMETHING DIFFERS: see above"
exit $rc
