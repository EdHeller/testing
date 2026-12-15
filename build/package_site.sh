#!/bin/bash
# Packs the site into one .tar.xz: the web files, xz-compressed clang, lld and
# sysroot (the workers fetch <name>.xz), and the sources needed to rebuild.
#
# Usage: build/package_site.sh <clang.wasm> <lld.wasm> <sysroots dir> <output.tar.xz>
#   <sysroots dir> holds the sysroot-*.tar files made by the make_*_sysroots scripts.
set -euo pipefail

CLANG=$(realpath "$1")
LLD=$(realpath "$2")
SYSROOTS=$(realpath "$3")
OUT=$(realpath -m "$4")
REPO=$(cd "$(dirname "$0")/.." && pwd)

STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
SITE=$STAGE/wasm-clang-site
mkdir -p "$SITE"

cd "$REPO"
cp -r *.html *.css *.js memfs vasm6502_oldstyle include lib build memfs_src tests vendor embed local \
      README.md LICENSE* "$SITE/"
# wasmcc (local/) is self-contained: it carries the node side of the test kit next to it
cp tests/wasi/toolchain.js tests/wasi/wasi_host.js tests/wasi/xzcat.js "$SITE/local/"

xz -9e -T0 -c --check=crc32 "$CLANG" > "$SITE/clang.xz"
xz -9e -T0 -c --check=crc32 "$LLD" > "$SITE/lld.xz"
# Optional: set CLANG_FORMAT=<clang-format.wasm> to include the code formatter (Format Document).
if [ -n "${CLANG_FORMAT:-}" ]; then
  xz -9e -T0 -c --check=crc32 "$(realpath "$CLANG_FORMAT")" > "$SITE/clang-format.xz"
fi
# Optional: set CLANG_TIDY=<clang-tidy.wasm> to include clang-tidy (the Tidy button; fetched when first used).
if [ -n "${CLANG_TIDY:-}" ]; then
  xz -9e -T0 -c --check=crc32 "$(realpath "$CLANG_TIDY")" > "$SITE/clang-tidy.xz"
fi
# Optional: set LIBRESPRITE=<dir with libresprite.xz and libresprite-data.tar.xz> (build/make_libresprite_wasi.sh) to
# open PNG, ICO, GIF and Aseprite files in the LibreSprite pixel editor.
if [ -n "${LIBRESPRITE:-}" ]; then
  cp "$(realpath "$LIBRESPRITE")"/libresprite.xz "$(realpath "$LIBRESPRITE")"/libresprite-data.tar.xz "$SITE/"
fi
# Optional: set GHIDRA=<dir with ghidra_decompiler2.xz and ghidra-specs.tar.xz> (build/make_ghidra_decompiler_wasm.sh) for the
# Decompile panel.
if [ -n "${GHIDRA:-}" ]; then
  cp "$(realpath "$GHIDRA")"/ghidra_decompiler2.xz "$(realpath "$GHIDRA")"/ghidra-specs.tar.xz "$SITE/"
fi
# Optional: set APELINK=<apelink.wasm> (build/make_apelink_wasm.sh) for the "Cosmopolitan fat" target.
if [ -n "${APELINK:-}" ]; then
  xz -9e -T0 -c --check=crc32 "$(realpath "$APELINK")" > "$SITE/apelink.xz"
fi
for tar in "$SYSROOTS"/sysroot-*.tar; do
  xz -9e -T0 -c --check=crc32 "$tar" > "$SITE/$(basename "$tar").xz"
done
if [ -e sysroot.tar.xz ] && [ ! sysroot.tar -nt sysroot.tar.xz ]; then
  cp sysroot.tar.xz "$SITE/"
else
  xz -9e -T0 -c --check=crc32 sysroot.tar > "$SITE/sysroot.tar.xz"
fi

rm -f "$OUT"
tar --owner=0 --group=0 --numeric-owner -C "$STAGE" -cf - wasm-clang-site | xz -9e -T0 > "$OUT"
echo "wrote $OUT ($(du -h "$OUT" | cut -f1))"
