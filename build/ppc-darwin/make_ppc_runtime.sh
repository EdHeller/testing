#!/bin/bash
# Builds the start code and stubs PowerPC Mac OS X programs link with, into <tools>/ppc-runtime:
#   crt1.<V>.o            Apple's Csu-79 start code, as its Makefile builds crt1.o for 10.4 and earlier
#                         (OLD_LIBSYSTEM_SUPPORT: start calls _start in crt.c, which runs the initializers through dyld)
#   dyld                  a stub /usr/lib/dyld (linking an MH_DYLINKER makes the classic ld write LC_LOAD_DYLINKER)
#   libppc_compat.a       atomic8_ppc.c: 8-byte atomics, which 10.3 and 10.4 have no library for
#   <V>/libSystem.B.dylib a stub of /usr/lib/libSystem.B.dylib with the names in libsystem-ppc-exports.txt, less those
#                         hidden for that version
# for V = 10.3 and 10.4.
#
# Usage: build/ppc-darwin/make_ppc_runtime.sh <tools prefix (make_ppc_toolchain.sh's)> <Csu-79 source> <work dir>
set -euo pipefail
TOOLS=$(realpath "$1"); CSU=$(realpath "$2"); WORK=$(realpath -m "$3")
HERE=$(cd "$(dirname "$0")" && pwd)
T=powerpc-apple-darwin8
B=$TOOLS/bin; LD=$B/$T-ld
OUT=$TOOLS/ppc-runtime
rm -rf "$OUT" "$WORK"; mkdir -p "$OUT" "$WORK"

printf '\t.text\n\t.globl __dyld_start\n__dyld_start:\n\ttrap\n' > "$WORK/dyld.s"
"$B/$T-as" -arch ppc "$WORK/dyld.s" -o "$WORK/dyld.o"
"$LD" -arch ppc -macosx_version_min 10.3 -dylinker -dylinker_install_name /usr/lib/dyld -o "$OUT/dyld" "$WORK/dyld.o"

for V in 10.3 10.4; do
  G=("$B/$T-gcc" -mmacosx-version-min=$V -mlong-double-64 -msymbol-stubs -DCRT -DOLD_LIBSYSTEM_SUPPORT)
  for f in start.s dyld_glue.s; do "${G[@]}" -c -x assembler-with-cpp "$CSU/$f" -o "$WORK/${f%.s}-$V.o"; done
  # __private_extern__ was a keyword of Apple's GCC
  "${G[@]}" -Os '-D__private_extern__=__attribute__((visibility("hidden"))) extern' -c "$CSU/crt.c" -o "$WORK/crt-$V.o"
  "$LD" -arch ppc -macosx_version_min $V -r -keep_private_externs -o "$OUT/crt1.$V.o" \
    "$WORK/start-$V.o" "$WORK/crt-$V.o" "$WORK/dyld_glue-$V.o"

  # less the ___atomic_ names (a current libSystem's; libppc_compat.a has them for 10.3 and 10.4)
  grep -v '^___atomic_' "$HERE/libsystem-ppc-exports.txt" > "$WORK/exports.txt"
  python3 "$HERE/../ld-classic/libsystem_stub.py" "$WORK/exports.txt" $V "$WORK/libSystem-$V.s"
  "$B/$T-as" -arch ppc "$WORK/libSystem-$V.s" -o "$WORK/libSystem-$V.o"
  mkdir -p "$OUT/$V"
  if [ $V = 10.3 ]; then CUR=71.0.0; else CUR=88.0.0; fi
  "$LD" -arch ppc -macosx_version_min $V -dylib -install_name /usr/lib/libSystem.B.dylib -compatibility_version 1.0.0 \
    -current_version $CUR -o "$OUT/$V/libSystem.B.dylib" "$WORK/libSystem-$V.o"
  ln -s libSystem.B.dylib "$OUT/$V/libSystem.dylib"
done
# (linked before libSystem: the stub has a current libSystem's ___atomic_ names, which 10.3 and 10.4 lack)
"$B/$T-gcc" -mmacosx-version-min=10.3 -mlong-double-64 -msymbol-stubs -mcpu=750 -O2 -c "$HERE/atomic8_ppc.c" -o "$WORK/atomic8_ppc.o"
"$B/$T-ar" rc "$OUT/libppc_compat.a" "$WORK/atomic8_ppc.o"
"$B/$T-ranlib" "$OUT/libppc_compat.a"
ls -R "$OUT"
