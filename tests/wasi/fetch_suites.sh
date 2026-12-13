#!/bin/bash
# Downloads the third-party test suites the kit runs into ./suites (git clones, not part of this repository: they have their own licences).
#   tests/wasi/fetch_suites.sh [dir]
# - wasi-testsuite  (Apache-2.0)   prebuilt tests (branch prod/testsuite-base) and the sources of the C tests (main)
# - gcc             (GPL-3.0+)     only gcc/testsuite/gcc.c-torture/execute (sparse checkout)
# - llvm-project    (Apache-2.0 with LLVM exception)  only libcxx/test (sparse checkout)
set -euo pipefail
DEST=${1:-$(cd "$(dirname "$0")" && pwd)/suites}
mkdir -p "$DEST"
cd "$DEST"
clone() { [ -d "$2" ] || git clone -q --depth 1 "${@:3}" "$1" "$2"; }
clone https://github.com/WebAssembly/wasi-testsuite.git wasi-testsuite-base -b prod/testsuite-base
clone https://github.com/WebAssembly/wasi-testsuite.git wasi-testsuite-main
if [ ! -d gcc ]; then
  git clone -q --depth 1 --filter=blob:none --sparse https://github.com/gcc-mirror/gcc.git gcc
  (cd gcc && git sparse-checkout set gcc/testsuite/gcc.c-torture/execute)
fi
if [ ! -d llvm-project ]; then
  # the libc++ tests of the release the sysroot's libc++ comes from (wasi-sdk 35: LLVM 23.1.6)
  git clone -q --depth 1 --filter=blob:none --sparse --branch "${LIBCXX_TESTS_TAG:-llvmorg-23.1.6}" https://github.com/llvm/llvm-project.git llvm-project
  (cd llvm-project && git sparse-checkout set libcxx/test)
fi
echo "suites are in $DEST"
