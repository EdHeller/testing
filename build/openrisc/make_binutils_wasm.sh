#!/bin/bash
# GNU as and ld for OpenRISC Linux (binutils 2.42, target or1k-linux-musl) as WebAssembly (WASI) commands: or1k-as and or1k-ld,
# what the page's experimental "Linux OpenRISC" target assembles and links with. Built as build/make_djgpp_ld.sh builds DJGPP's
# ld: an i686 host (32-bit, like wasm32) compiled by wasi-sdk's clang, then Binaryen's --fpcast-emu, because BFD calls
# functions through pointers of another type, which traps in WebAssembly.
#
# Usage: [WASM_OPT=wasm-opt] build/openrisc/make_binutils_wasm.sh <wasi-sdk dir> <binutils-2.42 source> <out dir> [work dir]
#   Writes <out dir>/or1k-as.wasm and <out dir>/or1k-ld.wasm.
set -euo pipefail
SDK=$(realpath "$1"); SRC=$(realpath "$2"); OUT=$(realpath -m "$3"); WORK=$(realpath -m "${4:-$(mktemp -d)}")
HERE=$(cd "$(dirname "$0")" && pwd); LDC=$HERE/../ld-classic
mkdir -p "$WORK/b" "$OUT"; cd "$WORK/b"
export CC="$SDK/bin/clang --target=wasm32-wasip1 --sysroot=$SDK/share/wasi-sysroot -I$LDC/wasi-include" AR=$SDK/bin/llvm-ar RANLIB=$SDK/bin/llvm-ranlib
CF="-O1 -w -Wno-implicit-function-declaration -Wno-int-conversion -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_PROCESS_CLOCKS -D_WASI_EMULATED_GETPID -D_WASI_EMULATED_MMAN"
LF="-lwasi-emulated-signal -lwasi-emulated-process-clocks -lwasi-emulated-getpid -lwasi-emulated-mman"
$CC -O1 -DWASI_PORT_C -D_WASI_EMULATED_SIGNAL -c "$LDC/wasi_port.c" -o "$WORK/wasi_port.o"
if [ ! -f Makefile ]; then
  CFLAGS="$CF" LDFLAGS="$WORK/wasi_port.o $LF" "$SRC/configure" --build=x86_64-linux-gnu --host=i686-pc-linux-gnu \
    --target=or1k-linux-musl --prefix=/usr/local --disable-nls --disable-werror --disable-gdb --disable-gdbserver \
    --disable-binutils --disable-gprof --disable-gprofng --disable-gold --disable-plugins --disable-shared --disable-libctf \
    --disable-sim --disable-readline --without-zlib --without-zstd --without-debuginfod --without-msgpack --enable-static \
    > configure.log 2>&1
fi
make configure-libiberty configure-zlib configure-bfd configure-opcodes configure-libsframe configure-gas configure-ld > configure2.log 2>&1
make -j"${JOBS:-$(nproc)}" all-zlib CFLAGS="$CF" > zlib.log 2>&1
make -j"${JOBS:-$(nproc)}" -C libiberty CFLAGS="$CF -std=gnu89" > libiberty.log 2>&1
make -j"${JOBS:-$(nproc)}" -C libsframe CFLAGS="$CF" > libsframe.log 2>&1
make -j"${JOBS:-$(nproc)}" -C bfd CFLAGS="$CF" > bfd.log 2>&1
make -j"${JOBS:-$(nproc)}" -C opcodes CFLAGS="$CF" > opcodes.log 2>&1
# gas's CGEN operand parser (OpenRISC's) returns from errors with longjmp: WebAssembly exceptions (exnref), as the Ghidra
# decompiler uses, so the page's browsers and Node 24 run it
SJ="-mllvm -wasm-enable-sjlj -mllvm -wasm-use-legacy-eh=false"
make -j"${JOBS:-$(nproc)}" -C gas CFLAGS="$CF $SJ" LDFLAGS="$WORK/wasi_port.o $LF -lsetjmp" as-new > gas.log 2>&1
make -C ld CFLAGS="$CF" LDFLAGS="$WORK/wasi_port.o $LF" ldemul-list.h > ld.log 2>&1
make -j"${JOBS:-$(nproc)}" -C ld CFLAGS="$CF" LDFLAGS="$WORK/wasi_port.o $LF" ld-new >> ld.log 2>&1
"${WASM_OPT:-wasm-opt}" --all-features --fpcast-emu -O1 gas/as-new -o "$OUT/or1k-as.wasm"
"${WASM_OPT:-wasm-opt}" --all-features --fpcast-emu -O1 ld/ld-new -o "$OUT/or1k-ld.wasm"
ls -la "$OUT/or1k-as.wasm" "$OUT/or1k-ld.wasm"
