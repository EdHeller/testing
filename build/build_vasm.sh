#!/bin/bash
# Builds vasm6502_oldstyle (the 6502 assembler used by 6502.html) as a WASI
# preview1 command.
#
# Usage: build/build_vasm.sh <wasi-sdk dir> <vasm.tar.gz> [output]
# Source: http://www.compilers.de/vasm.html (currently 2.0f)
set -euo pipefail

SDK=$(realpath "$1")
TARBALL=$(realpath "$2")
OUT=$(realpath -m "${3:-$(cd "$(dirname "$0")/.." && pwd)/vasm6502_oldstyle}")

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
tar xzf "$TARBALL" -C "$WORK"
cd "$WORK/vasm"
mkdir -p obj
make -s CPU=6502 SYNTAX=oldstyle \
  CC="$SDK/bin/clang --target=wasm32-wasip1" \
  LD="$SDK/bin/clang --target=wasm32-wasip1" LDFLAGS=-lm
"$SDK/bin/llvm-strip" -o "$OUT" vasm6502_oldstyle
echo "wrote $OUT ($(stat -c%s "$OUT") bytes)"
