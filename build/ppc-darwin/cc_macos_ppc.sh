#!/bin/bash
# Compiles C or C++ for PowerPC Mac OS X 10.3 or 10.4 with the GCC cross compiler and links it with the classic ld.
#
# Usage: build/ppc-darwin/cc_macos_ppc.sh <10.3|10.4> <output> <file.c|file.cpp|file.s|file.o|lib.a>...
#   TOOLS   the prefix make_ppc_toolchain.sh installed into (default: $HERE/../../out/ppc-tools)
#   CFLAGS  more compiler flags (-O2 is the default optimization)
#
# GCC writes symbol stubs and lazy pointers itself (-msymbol-stubs: the form the classic ld and the dyld of 10.3 and
# 10.4 know). long double is 64-bit (-mlong-double-64): the 128-bit long double, and the printf$LDBL128 names the
# headers choose for it, came in 10.4. The CPU is the G3 (-mcpu=750), which every Mac that runs 10.3 has.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
VER=$1 OUT=$2; shift 2
case $VER in 10.3|10.4) ;; *) echo "version must be 10.3 or 10.4" >&2; exit 2 ;; esac
TOOLS=${TOOLS:-$HERE/../../out/ppc-tools}
T=powerpc-apple-darwin8; B=$TOOLS/bin; RT=$TOOLS/ppc-runtime
# shellcheck disable=SC2206
# __DARWIN_UNIX03=0: 10.3 and 10.4 programs get the legacy functions, even with _DARWIN_C_SOURCE
CF=(-mmacosx-version-min=$VER -D__DARWIN_UNIX03=0 -mlong-double-64 -msymbol-stubs -mcpu=750 -O2 ${CFLAGS:-})
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
objs=(); n=0; cxx=0
for f; do
  case $f in
    *.o|*.a|*.dylib) objs+=("$f") ;;
    *.cpp|*.cc|*.cxx) n=$((n+1)); cxx=1; "$B/$T-g++" "${CF[@]}" -c "$f" -o "$W/$n.o"; objs+=("$W/$n.o") ;;
    *) n=$((n+1)); "$B/$T-gcc" "${CF[@]}" -c "$f" -o "$W/$n.o"; objs+=("$W/$n.o") ;;
  esac
done
LIBGCC=$("$B/$T-gcc" -print-libgcc-file-name)
extra=()
[ $cxx = 1 ] && extra+=("$TOOLS/$T/lib/libstdc++.a")
"$B/$T-ld" -arch ppc -macosx_version_min $VER -dynamic -o "$OUT" "$RT/crt1.$VER.o" "${objs[@]}" "${extra[@]}" \
  "$RT/dyld" -L"$RT/$VER" "$RT/libppc_compat.a" -lSystem "$LIBGCC" "$(dirname "$LIBGCC")/libef_ppc.a" -lSystem
