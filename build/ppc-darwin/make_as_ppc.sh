#!/bin/bash
# Builds Apple's PowerPC assembler (cctools-port 921's as/ppc, the "as" behind `as -arch ppc`) as one program, without the
# driver that picks an assembler per -arch. With WASI_SDK set it is a WebAssembly (WASI) command: the as the page runs for
# the PowerPC Mac targets.
#
# Usage: [WASI_SDK=<wasi-sdk dir>] build/ppc-darwin/make_as_ppc.sh <ld-classic work dir> <output>
#   <ld-classic work dir>: where build/ld-classic/make_ld_classic.sh, run with the same WASI_SDK (or none), put cctools-port
#   and libstuff.a.
#   WASM_OPT: Binaryen's wasm-opt (version_123, the npm package "binaryen" has it), from PATH unless set. The assembler calls
#   its pseudo-op handlers through one function pointer type that not all of them have, which traps in WebAssembly;
#   wasm-opt --fpcast-emu makes every indirect call take one signature (as build/make_djgpp_ld.sh does for GNU ld).
set -euo pipefail
WORK=$(realpath "$1"); OUT=$(realpath -m "$2")
HERE=$(cd "$(dirname "$0")" && pwd); LDC=$HERE/../ld-classic
CC=${CC:-clang -m32}; LINK_EXTRA=()
if [ -n "${WASI_SDK:-}" ]; then
  CC="$WASI_SDK/bin/clang --target=wasm32-wasip1 --sysroot=$WASI_SDK/share/wasi-sysroot -D__i386__ -D_WASI_EMULATED_MMAN
      -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_PROCESS_CLOCKS -D_WASI_EMULATED_GETPID -I$LDC/wasi-include -include $LDC/wasi_port.h -DWASI_PORT_RENAME_MAIN"
  LINK_EXTRA=(-lwasi-emulated-mman -lwasi-emulated-signal -lwasi-emulated-process-clocks -lwasi-emulated-getpid -Wl,-z,stack-size=1048576)
fi
A=$WORK/cctools-port/cctools/as
O=$WORK/obj/as-ppc; rm -rf "$O"; mkdir -p "$O"
for f in app as atof-generic atof-ieee expr fixes flonum-const flonum-copy flonum-mult frags hash hex-value input-file \
         input-scrub layout messages obstack read sections symbols write_object xmalloc dwarf2dbg ppc; do
  (cd "$A" && $CC -I. -I../include -I../include/foreign -I../libstuff -DNeXT_MOD -DASLIBEXECDIR='"/usr/libexec/as/"' \
     -D__DARWIN_UNIX03 -DPPC -D__LITTLE_ENDIAN__=1 -DPROGRAM_PREFIX='""' -O1 -std=gnu11 -w -c $f.c -o "$O/$f.o")
done
if [ -n "${WASI_SDK:-}" ]; then
  for f in wasi_port wasi_main; do $CC -O1 -DWASI_PORT_C -c "$LDC/$f.c" -o "$O/$f.o"; done
fi
$CC -o "$OUT" "$O"/*.o "$WORK/libstuff.a" "${LINK_EXTRA[@]}"
[ -n "${WASI_SDK:-}" ] && "${WASM_OPT:-wasm-opt}" --all-features --fpcast-emu -O1 "$OUT" -o "$OUT"
ls -la "$OUT"
