#!/bin/bash
# Packs the minimal "runnable code blocks" build for web pages and mdBook books:
# one wasm-clang/ folder of static files (no server code, no node) plus a demo page.
#
# Usage: build/package_embed.sh <c|cpp> <llvm.wasm> <sysroots dir> <output.tar.xz>
#   llvm.wasm: the multicall program from build/build_llvm.sh (clang, lld and clang-tidy in one), packed as clang.xz.
#   c:   C only. A much smaller C library bundle (no libc++).
#   cpp: C and C++ (with an optional C++ exceptions bundle, fetched only when a block asks).
set -euo pipefail

FLAVOR=$1
CLANG=$(realpath "$2"); SYSROOTS=$(realpath "$3"); OUT=$(realpath -m "$4")
case "$FLAVOR" in c|cpp) ;; *) echo "flavor must be c or cpp" >&2; exit 1 ;; esac
REPO=$(cd "$(dirname "$0")/.." && pwd)

STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
TOP=$STAGE/wasm-clang-embed-$FLAVOR
A=$TOP/wasm-clang
mkdir -p "$A"

cp "$REPO"/embed/wasm-clang-embed.js "$REPO"/embed/wasm-clang-embed-worker.js "$REPO"/embed/mdbook-c-test.js "$A/"
# the book test (mdbook-c-test.js) runs in node on the same files
cp "$REPO"/tests/wasi/toolchain.js "$REPO"/tests/wasi/wasi_host.js "$A/"
cp "$REPO"/shared.js "$REPO"/loader.js "$REPO"/wasmfeatures.js "$REPO"/xz-decompress.min.js "$REPO"/memfs "$A/"
cp "$REPO"/LICENSE "$REPO"/LICENSE.llvm "$REPO"/LICENSE.xz-decompress "$A/"
xz -9e -T0 -c --check=crc32 "$CLANG" > "$A/clang.xz"

if [ "$FLAVOR" = c ]; then
  # Keep the C library and compiler headers; drop libc++, libc++abi, libunwind and their headers.
  python3 - "$SYSROOTS/sysroot.tar" "$STAGE/sysroot.tar" <<'PY'
import re, sys, tarfile
src, dst = sys.argv[1:3]
with tarfile.open(src) as t, tarfile.open(dst, 'w', format=tarfile.GNU_FORMAT) as o:
    for m in t:
        if '/c++/' in m.name or re.search(r'/lib(c\+\+|c\+\+abi|unwind)[^/]*$', m.name):
            continue
        o.addfile(m, t.extractfile(m) if m.isfile() else None)
PY
  xz -9e -T0 -c --check=crc32 "$STAGE/sysroot.tar" > "$A/sysroot.tar.xz"
else
  xz -9e -T0 -c --check=crc32 "$SYSROOTS/sysroot.tar" > "$A/sysroot.tar.xz"
  xz -9e -T0 -c --check=crc32 "$SYSROOTS/sysroot-wasi-eh.tar" > "$A/sysroot-wasi-eh.tar.xz"
fi

sed "s/@FLAVOR@/$FLAVOR/g" "$REPO/embed/demo-$FLAVOR.html" > "$TOP/demo.html"
cp "$REPO/embed/README.md" "$TOP/README.md"
mkdir -p "$TOP/mdbook"; cp -r "$REPO"/embed/mdbook/. "$TOP/mdbook/"

rm -f "$OUT"
tar --owner=0 --group=0 --numeric-owner -C "$STAGE" -cf - "wasm-clang-embed-$FLAVOR" | xz -9e -T0 > "$OUT"
echo "wrote $OUT ($(du -h "$OUT" | cut -f1))"
