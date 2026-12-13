#!/bin/bash
# SDL3 as a shared library built against glibc (the sysroots of make_glibc_sysroots.sh), for the "Linux (glibc)"
# targets: libSDL3.so.0 with the dummy and offscreen video drivers. A program built for those targets links against it
# and loads libSDL3.so.0 when it starts, so any system's own libSDL3.so.0 (a distro package, a build with X11 or Wayland)
# can be used in its place: the soname and the exported functions are the same.
#
# Usage: build/make_sdl3_glibc.sh <SDL checkout> <work dir of make_glibc_sysroots.sh (has root/<id>)> <sysroot-sdl3-linux-x86_64.tar (for the headers)> <work dir> <output dir>
# Output: sysroot-sdl3-glibc-headers.tar, sysroot-sdl3-glibc-<id>.tar
set -euo pipefail
SDL=$(realpath "$1"); ROOTS=$(realpath "$2"); HDR=$(realpath "$3"); WORK=$(realpath -m "$4"); OUT=$(realpath -m "$5")
CLANG=${CLANG:-clang-20}; STRIP=${LLVM_STRIP:-llvm-strip}
mkdir -p "$WORK" "$OUT"
python3 "$(cd "$(dirname "$0")" && pwd)/sdl3-wasi/apply.py" "$SDL"   # the headless fallback (WASMCLANG_HEADLESS_DEFAULT) is in this patch
tarit() { (cd "$1" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner -cf "$2" "${@:3}"); }
CONFIGS="x86_64:x86_64:x86_64-unknown-linux-gnu:
i386:i386:i386-unknown-linux-gnu:
aarch64:aarch64:aarch64-unknown-linux-gnu:
arm:arm:armv7-unknown-linux-gnueabihf:
riscv64:riscv64:riscv64-unknown-linux-gnu:-march=rv64gc -mabi=lp64d"
while IFS=: read -r id arch triple extra; do
  b=$WORK/so-$id; rm -rf "$b"
  cmake -G Ninja -S "$SDL" -B "$b" -DCMAKE_BUILD_TYPE=Release -DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=$arch \
    -DCMAKE_C_COMPILER=$CLANG -DCMAKE_C_COMPILER_TARGET=$triple -DCMAKE_SYSROOT="$ROOTS/root/$id" \
    -DCMAKE_C_FLAGS="-Os $extra -DWASMCLANG_HEADLESS_DEFAULT=1 --gcc-install-dir=$(ls -d "$ROOTS"/root/$id/usr/lib/gcc/*/12)" \
    -DCMAKE_SHARED_LINKER_FLAGS="-fuse-ld=lld" -DCMAKE_EXE_LINKER_FLAGS="-fuse-ld=lld" \
    -DSDL_SHARED=ON -DSDL_STATIC=OFF -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_TEST_LIBRARY=OFF -DSDL_INSTALL_DOCS=OFF \
    -DSDL_UNIX_CONSOLE_BUILD=ON -DSDL_X11=OFF -DSDL_WAYLAND=OFF -DSDL_KMSDRM=OFF -DSDL_OPENGL=OFF -DSDL_OPENGLES=OFF \
    -DSDL_VULKAN=OFF -DSDL_GPU=OFF -DSDL_RENDER_GPU=OFF -DSDL_DBUS=OFF -DSDL_LIBUDEV=OFF -DSDL_IBUS=OFF -DSDL_PIPEWIRE=OFF \
    -DSDL_PULSEAUDIO=OFF -DSDL_ALSA=OFF -DSDL_JACK=OFF -DSDL_SNDIO=OFF -DSDL_HIDAPI=OFF -DSDL_CAMERA=OFF -DSDL_DIALOG=OFF \
    -DSDL_LIBURING=OFF -DSDL_OFFSCREEN=ON -DSDL_DUMMYVIDEO=ON > "$b.log" 2>&1 </dev/null
  ninja -C "$b" SDL3-shared >> "$b.log" 2>&1 </dev/null
  s=$WORK/stage-$id; rm -rf "$s"; mkdir -p "$s/sysroots/glibc-$id/usr/lib/dyn"
  $STRIP --strip-unneeded "$(readlink -f "$b/libSDL3.so")" -o "$s/sysroots/glibc-$id/usr/lib/dyn/libSDL3.so"
  tarit "$s" "$OUT/sysroot-sdl3-glibc-$id.tar" sysroots
  echo "glibc-$id: $(du -h "$s/sysroots/glibc-$id/usr/lib/dyn/libSDL3.so" | cut -f1)"
done <<<"$CONFIGS"
rm -rf "$WORK/x" "$WORK/stage-headers"; mkdir -p "$WORK/x" && tar -xf "$HDR" -C "$WORK/x"
h=$WORK/stage-headers/sysroots/glibc-common/usr/include; mkdir -p "$h"
cp -r "$(ls -d "$WORK"/x/sysroots/*/usr/include/SDL3)" "$h/SDL3"
tarit "$WORK/stage-headers" "$OUT/sysroot-sdl3-glibc-headers.tar" sysroots
