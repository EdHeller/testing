#!/bin/bash
# Compiles C for 32-bit Intel Mac OS X 10.4 or 10.5 and links it with the classic ld.
#
# Usage: build/ld-classic/cc_macos_i386.sh <10.4|10.5> <output> <file.c|file.s|file.S|file.o|lib.a>...
#   ROOT   the directory make_macos_i386.sh made (default: $HERE/../../out/macos-i386)
#   CFLAGS more clang flags (-I, -D, -O...)
#   -c     as the second argument: <output> is an object file; compile one source and do not link
# Needs clang-20 (or CLANG) and python3.
#
# Each source is compiled to assembly, rewritten by stubify.py (call stubs, coalesced weak definitions; see there), then
# assembled. 10.4 programs are built with __DARWIN_UNIX03=0 (10.4 has no $UNIX2003 functions) and no stack protector
# (___stack_chk_guard came in 10.5). The CPU is the Yonah (Core Solo and Core Duo, the first Intel Macs).
# C only for now: clang's unwind tables (__eh_frame) are not in the form this linker reads, so there are none, and so
# no C++ exceptions.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
VER=$1; shift
COMPILE_ONLY=0; [ "$1" = -c ] && { COMPILE_ONLY=1; shift; }
OUT=$1; shift
case $VER in 10.4|10.5) ;; *) echo "version must be 10.4 or 10.5" >&2; exit 2 ;; esac
ROOT=${ROOT:-$HERE/../../out/macos-i386}
CLANG=${CLANG:-clang-20}
CF=(--target=i386-apple-macosx$VER -isysroot "$ROOT/sysroot" -march=yonah -fno-asynchronous-unwind-tables
    -fno-unwind-tables -fno-omit-frame-pointer -Wunguarded-availability)
[ "$VER" = 10.4 ] && CF+=(-D__DARWIN_UNIX03=0 -fno-stack-protector)
# shellcheck disable=SC2206
CF+=(${CFLAGS:-})

T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
compile() {  # <source> <object>
  local b=$T/$(basename "$1")
  case $1 in
    *.s) cp "$1" "$b.s" ;;
    *.S) "$CLANG" "${CF[@]}" -Wno-unused-command-line-argument -E -x assembler-with-cpp "$1" -o "$b.s" ;;
    *)   "$CLANG" "${CF[@]}" -S "$1" -o "$b.s" ;;
  esac
  python3 "$HERE/stubify.py" --os=$VER "$b.s" "$b.st.s"
  "$CLANG" "${CF[@]}" -Wno-unused-command-line-argument -c -x assembler "$b.st.s" -o "$2" 2>&1 | grep -v "is deprecated\|change section name\|\.section\|^ *^" >&2 || true
  [ -s "$2" ]
}
if [ $COMPILE_ONLY = 1 ]; then compile "$1" "$OUT"; exit; fi

objs=(); n=0
for f; do
  case $f in
    *.o|*.a|*.dylib) objs+=("$f") ;;
    *) n=$((n+1)); compile "$f" "$T/$n.o"; objs+=("$T/$n.o") ;;
  esac
done
L=$ROOT/lib
"$ROOT/bin/ld_classic" -arch i386 -macosx_version_min $VER -dynamic -o "$OUT" "$L/crt1.$VER.o" "${objs[@]}" \
  "$L/dyld" -L"$L/$VER" -lSystem "$L/libclang_rt.i386.a"
