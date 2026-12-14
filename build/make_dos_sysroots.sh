#!/bin/bash
# The sysroot of the "Cosmopolitan DOS 32-bit (DJGPP)" target: DJGPP's headers and libraries (libc, libm, libgcc, crt0, the linker script),
# CWSDPMI.EXE (the DPMI host), CWSDSTUB.EXE (the same host as a stub: it is put in front of the programs, so they are one file),
# optionally HX's HDPMI32.EXE and APEDOS.EXE.
#
# Usage: build/make_dos_sysroots.sh <unpacked djgpp tree> <cwsdpmi.zip> <output dir> [hxrt.zip] [APEDOS.EXE]
#   djgpp tree: https://github.com/andrewwutw/build-djgpp/releases (djgpp-linux64-gcc1220.tar.bz2)
#   cwsdpmi.zip: the FreeDOS package (https://www.ibiblio.org/pub/micro/pc-stuff/freedos/files/repositories/latest/tools/cwsdpmi.zip)
#   hxrt.zip: HXRT from https://github.com/Baron-von-Riedesel/HX/releases (HDPMI32.EXE, HX's DPMI host, is added)
#   APEDOS.EXE: from build/make_apedos.sh (runs the DOS program inside a "fat + DOS" .com)
# Output: sysroot-dos-i386.tar
set -euo pipefail
DJ=$(realpath "$1"); CW=$(realpath "$2"); OUT=$(realpath -m "$3"); HX=${4:+$(realpath "$4")}; APEDOS=${5:+$(realpath "$5")}; mkdir -p "$OUT"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
R=$T/sysroots/dos-i386; mkdir -p "$R/include" "$R/lib" "$R/rt"
cp -r "$DJ/i586-pc-msdosdjgpp/sys-include/." "$R/include/"
# SDL_stdinc.h (and others) make alloca a macro for __builtin_alloca; DJGPP's stdlib.h then declares "void *__builtin_alloca(size_t)",
# a conflicting type. Do what glibc's alloca.h does: drop the macro, declare the function, and map it to the builtin.
sed -i 's|^void \*\t\talloca(size_t _size);$|#undef alloca\nvoid *\t\talloca(size_t _size);\n#define alloca(_size) __builtin_alloca(_size)|' "$R/include/stdlib.h"
grep -q '^#define alloca(_size) __builtin_alloca' "$R/include/stdlib.h"
L=$DJ/i586-pc-msdosdjgpp/lib; G=$DJ/lib/gcc/i586-pc-msdosdjgpp/12.2.0
cp "$L/crt0.o" "$L/libc.a" "$L/libm.a" "$L/libemu.a" "$L/djgpp.djl" "$R/lib/"
cp "$G/libgcc.a" "$R/lib/"
mkdir -p "$T/cw" && unzip -qo "$CW" -d "$T/cw"
cp "$T/cw/BIN/CWSDPMI.EXE" "$R/rt/CWSDPMI.EXE"
cp "$T/cw/BIN/CWSDSTUB.EXE" "$R/rt/CWSDSTUB.EXE"   # the stub with CWSDPMI inside, put in front of the program
cp "$T/cw/APPINFO/CWSDPMI.LSM" "$R/rt/" 2>/dev/null || true
for f in CWSDPMI.DOC COPYING.CWS; do [ -f "$T/cw/DOC/CWSDPMI/$f" ] && cp "$T/cw/DOC/CWSDPMI/$f" "$R/rt/$f"; done
if [ -n "$HX" ]; then mkdir -p "$T/hx" && unzip -qo "$HX" -d "$T/hx" && cp "$T/hx/BIN/HDPMI32.EXE" "$R/rt/" && cp "$T/hx/DOC/HDPMI.TXT" "$R/rt/HDPMI.TXT"; fi
[ -n "$APEDOS" ] && cp "$APEDOS" "$R/rt/APEDOS.EXE"
(cd "$T" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner -cf "$OUT/sysroot-dos-i386.tar" sysroots)
ls -la "$OUT/sysroot-dos-i386.tar"
