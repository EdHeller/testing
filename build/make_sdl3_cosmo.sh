#!/bin/bash
# SDL3 for Cosmopolitan programs. SDL is not built into them: libSDL3.a here is a thin layer that
# loads the SDL3 shared library of the system the program runs on (SDL3.dll, libSDL3.so.0 or
# libSDL3.dylib) with cosmo_dlopen() the first time SDL is used, and forwards each call through
# cosmo_dltramp(). See sdl3-cosmo/gen.py. The program looks for the library next to itself first.
#
# Usage: build/make_sdl3_cosmo.sh <unzipped cosmocc dir> <sysroot-sdl3-linux-x86_64.tar (for the headers)> <Alpine roots dir (for make_dlopen_helpers.sh)> <work dir> <output dir>
# Output: sysroot-sdl3-cosmo-headers.tar, sysroot-sdl3-cosmo-x86_64.tar, sysroot-sdl3-cosmo-aarch64.tar
set -euo pipefail
CC=$(realpath "$1"); HDR=$(realpath "$2"); ROOTS=$(realpath "$3"); WORK=$(realpath -m "$4"); OUT=$(realpath -m "$5")
HERE=$(cd "$(dirname "$0")" && pwd)
rm -rf "$WORK"; mkdir -p "$WORK" "$OUT"
tarit() { (cd "$1" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner -cf "$2" "${@:3}"); }

bash "$HERE/make_dlopen_helpers.sh" "$ROOTS" "$WORK/helpers" > /dev/null
mkdir -p "$WORK/x" && tar -xf "$HDR" -C "$WORK/x"
INC=$(dirname "$(ls -d "$WORK"/x/sysroots/*/usr/include/SDL3)")   # the SDL headers: the generated file includes them and takes the prototypes from them
python3 "$HERE/sdl3-cosmo/gen.py" "$HERE/sdl3-cosmo/symbols.txt" "$WORK/sdl3dyn.c" "$WORK/helpers" "$HERE/sdl3-cosmo/dlopen-helper.c" "$INC/SDL3"
(cd "$WORK" && "$CC/bin/cosmocc" -c -Os -I"$INC" -o sdl3dyn.o sdl3dyn.c)   # also writes .aarch64/sdl3dyn.o
for line in x86_64:sdl3dyn.o aarch64:.aarch64/sdl3dyn.o; do
  arch=${line%%:*}; obj=${line#*:}
  d=$WORK/pack-$arch/sysroots/cosmo-$arch/lib; mkdir -p "$d"
  "$CC/bin/$arch-linux-cosmo-ar" rcs "$d/libSDL3.a" "$WORK/$obj"
  tarit "$WORK/pack-$arch" "$OUT/sysroot-sdl3-cosmo-$arch.tar" sysroots
done
h=$WORK/pack-headers/sysroots/cosmo-headers/include; mkdir -p "$h"
cp -r "$(ls -d "$WORK"/x/sysroots/*/usr/include/SDL3)" "$h/SDL3"
tarit "$WORK/pack-headers" "$OUT/sysroot-sdl3-cosmo-headers.tar" sysroots
ls -la "$OUT"/sysroot-sdl3-cosmo-*
