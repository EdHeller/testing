#!/bin/bash
# Builds what cc_macos_i386.sh links 32-bit Intel Mac OS X 10.4 and 10.5 programs with, into <output dir>:
#   bin/ld_classic                 (copied from the given path; make_ld_classic.sh builds it)
#   sysroot/                       the C headers of sysroot-macos-headers.tar.xz (they have the i386 parts)
#   lib/crt1.10.4.o, crt1.10.5.o   Apple's Csu-79 start code (crt1.o and crt1.10.5.o of the 10.5 SDK), built by clang
#   lib/dyld                       a stub of /usr/lib/dyld, so the classic ld writes LC_LOAD_DYLINKER and links for dyld
#   lib/10.4/, lib/10.5/           libSystem.B.dylib stubs: the names of libsystem-i386-exports.txt, less those the
#                                  libraries mark hidden for that version ($ld$hide$os10.N$)
#   lib/libclang_rt.i386.a         compiler-rt's builtins for i386 (___udivdi3 and the rest), and os_version_10_4.c
#                                  for __builtin_available
#
# Usage: build/ld-classic/make_macos_i386.sh <ld_classic> <compiler-rt source dir> <work dir> <output dir>
#   Fetches apple-oss-distributions/Csu at tag Csu-79 into the work dir. Needs clang-20, llvm-ar-20, git and python3.
#
# libsystem-i386-exports.txt lists what Darling's libSystem.B.dylib and the libraries it re-exports export for i386
# (exports.py made it, from /opt/darling/libexec/darling/usr/lib). That is a current libSystem, so the stubs have names
# 10.4 and 10.5 never had; the headers decide what a program asks for (they mark later functions weak_import, which
# the classic ld turns into weak references), and tests/macos_i386_test.sh checks what the test programs import.
set -euo pipefail

LDC=$(realpath "$1"); CRT=$(realpath "$2"); WORK=$(realpath -m "$3"); OUT=$(realpath -m "$4")
HERE=$(cd "$(dirname "$0")" && pwd)
CLANG=${CLANG:-clang-20}; AR=${AR:-llvm-ar-20}
[ -d "$CRT/lib/builtins" ] && CRT=$CRT/lib/builtins
rm -rf "$OUT"; mkdir -p "$WORK" "$OUT/bin" "$OUT/lib"
cp "$LDC" "$OUT/bin/ld_classic"
LD=$OUT/bin/ld_classic
(cd "$OUT" && xz -dc "$HERE/../../sysroot-macos-headers.tar.xz" | tar x && mv sysroots/macos-headers sysroot && rmdir sysroots)
rm -rf "$OUT/sysroot/usr/include/c++"
export ROOT=$OUT
cc() { "$HERE/cc_macos_i386.sh" "$1" -c "$3" "$2"; }   # cc <version> <source> <object>

[ -d "$WORK/Csu" ] || git clone -q --depth 1 -b Csu-79 https://github.com/apple-oss-distributions/Csu.git "$WORK/Csu"

# dyld stub: an MH_DYLINKER with LC_ID_DYLINKER /usr/lib/dyld. Linking it is how the classic ld knows the program is
# for dyld (LC_LOAD_DYLINKER, LC_DYSYMTAB, and indirect symbols bound by dyld).
printf '\t.text\n\t.globl __dyld_start\n__dyld_start:\n\thlt\n' > "$WORK/dyld.s"
"$CLANG" --target=i386-apple-macosx10.4 -c "$WORK/dyld.s" -o "$WORK/dyld.o"
"$LD" -arch i386 -macosx_version_min 10.4 -dylinker -dylinker_install_name /usr/lib/dyld -o "$OUT/lib/dyld" "$WORK/dyld.o"

for V in 10.4 10.5; do
  # crt1: as Csu's Makefile builds crt1.v1.o (10.4: start calls _start in crt.c, which runs the initializers through
  # dyld) and crt1.v2.o (10.5: dyld runs them, start calls main). __DYNAMIC__ is a macro GCC defined and clang does not.
  X=$WORK/crt1-$V; rm -rf "$X"; mkdir -p "$X"
  if [ $V = 10.4 ]; then D="-DCRT -DOLD_LIBSYSTEM_SUPPORT -D__DYNAMIC__=1"; else D="-DCRT -D__DYNAMIC__=1"; fi
  for f in start.s crt.c dyld_glue.s; do
    src=$WORK/Csu/$f; [ $f = crt.c ] || { "$CLANG" --target=i386-apple-macosx$V $D -Wno-unused-command-line-argument -E -x assembler-with-cpp "$src" -o "$X/$f.pp.s"; src=$X/$f.pp.s; }
    CFLAGS="$D -Os" cc $V "$src" "$X/${f%.*}.o"
  done
  "$LD" -arch i386 -macosx_version_min $V -r -keep_private_externs -o "$OUT/lib/crt1.$V.o" "$X/start.o" "$X/crt.o" "$X/dyld_glue.o"

  mkdir -p "$OUT/lib/$V"
  python3 "$HERE/libsystem_stub.py" "$HERE/libsystem-i386-exports.txt" $V "$WORK/libSystem-$V.s"
  "$CLANG" --target=i386-apple-macosx$V -c "$WORK/libSystem-$V.s" -o "$WORK/libSystem-$V.o"
  if [ $V = 10.4 ]; then CUR=88.0.0; else CUR=111.0.0; fi
  "$LD" -arch i386 -macosx_version_min $V -dylib -install_name /usr/lib/libSystem.B.dylib -compatibility_version 1.0.0 \
    -current_version $CUR -o "$OUT/lib/$V/libSystem.B.dylib" "$WORK/libSystem-$V.o"
  ln -s libSystem.B.dylib "$OUT/lib/$V/libSystem.dylib"
done

# compiler-rt builtins, built for 10.4 (so they suit both). Where i386/ has an assembly version, it replaces the C one.
X=$WORK/builtins; rm -rf "$X"; mkdir -p "$X"
for f in "$CRT"/*.c "$CRT"/i386/*.S; do
  b=$(basename "$f"); b=${b%.*}
  case $b in os_version_check|emutls|enable_execute_stack|clear_cache|eprintf|gcc_personality_v0|atomic*|\
             trampoline_setup|apple_versioning|cpu_model*|crtbegin|crtend) continue ;; esac
  [ "${f##*.}" = c ] && [ -e "$CRT/i386/$b.S" ] && continue
  if [ "${f##*.}" = S ]; then
    "$CLANG" --target=i386-apple-macosx10.4 -I"$CRT" -E -x assembler-with-cpp "$f" -o "$X/$b.pp.s"; f=$X/$b.pp.s
  fi
  CFLAGS="-Os -I$CRT" cc 10.4 "$f" "$X/$b.o" 2>/dev/null || { echo "builtins: skipped $b (does not build for i386)"; rm -f "$X/$b.o"; }
done
cc 10.4 "$HERE/os_version_10_4.c" "$X/os_version_10_4.o"
# an object with no symbols (128-bit functions, which i386 lacks) is left out
for o in "$X"/*.o; do [ -n "$(llvm-nm-20 -g "$o" 2>/dev/null)" ] || rm "$o"; done
"$AR" rcs --format=darwin "$OUT/lib/libclang_rt.i386.a" "$X"/*.o
echo "$(ls "$X"/*.o | wc -l) builtins objects; done: $OUT"
