#!/bin/bash
# Builds apelink (Cosmopolitan's linker, which joins an x86-64 and an ARM64 program into one
# "fat" actually portable executable) as a WebAssembly command, so the playground can run it.
#
# Usage: build/make_apelink_wasm.sh <wasi-sdk dir> <cosmopolitan checkout> <output apelink.wasm>
#
# apelink.c is compiled unchanged except for one patch (apelink-lld.patch: it looks up _start
# among the global symbols, but lld makes the hidden _start local). Cosmopolitan's own headers
# are used for the ELF, Mach-O, PE and zip structures; the overlay/ directory maps the libc
# headers apelink includes onto WASI's, and shim.c supplies the few functions that are
# Cosmopolitan-only (tinyprint, FormatInt64, mmap of a private file, in-order output).
set -euo pipefail
SDK=$(realpath "$1"); C=$(realpath "$2"); OUT=$(realpath -m "$3")
H=$(cd "$(dirname "$0")/apelink-wasm" && pwd)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/zpatch"
cp "$C/tool/build/apelink.c" "$T/apelink.c"
patch -s "$T/apelink.c" < "$H/apelink-lld.patch"
# Cosmopolitan's zlib declares the *_combine functions with a 64-bit offset.
for f in adler32 crc32; do sed -E 's/z_off_t (len2|len)\b/int64_t \1/g' "$C/third_party/zlib/$f.c" > "$T/zpatch/$f.c"; done
CF="--target=wasm32-wasip1 --sysroot=$SDK/share/wasi-sysroot -Os -w -I$H/overlay -I$C -include $H/overlay/prelude.h
    -D_COSMO_SOURCE -D_WASI_EMULATED_MMAN -DZLIB_IMPLEMENTATION -DDEF_MEM_LEVEL=8 -Dz_off_t=int64_t"
OBJS=()
for f in "$T/apelink.c" "$C"/libc/elf/{findelfsectionbyname,getelfprogramheaderaddress,getelfsectionaddress,getelfsectionheaderaddress,getelfsectionname,getelfsectionnamestringtable,getelfsegmentaddress,getelfstring,getelfstringtable,getelfsymbols,getelfsymboltable,iself64binary}.c \
         "$C/tool/build/lib/parsesupportvector.c" "$C"/libc/str/{getzipeocd,iszipeocd32,iszipeocd64}.c \
         "$C/third_party/haclstar/blake2b.c" "$T/zpatch/adler32.c" "$T/zpatch/crc32.c" \
         "$C"/third_party/zlib/{deflate,trees,zutil,compress}.c "$H/shim.c"; do
  o="$T/$(basename "$f" .c).o"
  "$SDK/bin/clang" $CF -c "$f" -o "$o"
  OBJS+=("$o")
done
mkdir -p "$(dirname "$OUT")"
"$SDK/bin/clang" --target=wasm32-wasip1 --sysroot="$SDK/share/wasi-sysroot" -Os "${OBJS[@]}" -o "$OUT" -lwasi-emulated-mman -Wl,--strip-all
echo "wrote $OUT ($(du -h "$OUT" | cut -f1))"
