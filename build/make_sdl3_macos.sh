#!/bin/bash
# Headless SDL3 for macOS (x86-64 and Apple silicon), built without Apple's
# frameworks, which the browser toolchain doesn't have: only the dummy video
# driver (software surfaces; no window appears), no audio or input. Packs
# sysroot-sdl3-macos-headless-headers.tar and sysroot-sdl3-macos-<arch>.tar.
#
# Needs the macOS header sysroot from make_macos_sysroots.sh (sysroot-macos-headers.tar).
# Usage: build/make_sdl3_macos.sh <SDL checkout> <sysroot-macos-headers.tar> <work dir> <output dir>
set -euo pipefail
SDL=$(realpath "$1"); HDRTAR=$(realpath "$2"); WORK=$(realpath -m "$3"); OUT=$(realpath -m "$4")
CLANG=${CLANG:-clang-20}; AR=${AR:-llvm-ar-20}; RANLIB=${RANLIB:-llvm-ranlib-20}; STRIP=${LLVM_STRIP:-llvm-strip}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$WORK" "$OUT"
python3 "$HERE/sdl3-wasi/apply.py" "$SDL"
rm -rf "$WORK/root"; mkdir "$WORK/root"; tar xf "$HDRTAR" -C "$WORK/root"
R=$WORK/root/sysroots/macos-headers

for arch in x86_64 arm64; do
  # Intel goes back to 10.13 (High Sierra and Mojave); Apple silicon starts at 11.
  if [ "$arch" = x86_64 ]; then MINOS=10.13; else MINOS=11.0; fi
  ARCHTRIPLE=$arch-apple-macosx$MINOS.0
  build=$WORK/mac-$arch
  cmake -G Ninja -S "$SDL" -B "$build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_SYSTEM_NAME=Generic \
    -DWASMCLANG_MACOS_HEADLESS=ON -DSDL_PTHREADS=ON -DHAVE_PTHREAD_SETNAME_NP=0 -DSDL_ASSEMBLY=OFF \
    -DCMAKE_C_COMPILER=$CLANG -DCMAKE_C_COMPILER_TARGET=$ARCHTRIPLE \
    -DCMAKE_C_FLAGS="-Os -isysroot $R -fdefine-target-os-macros -DSDL_PLATFORM_MACOS=1 -DWASMCLANG_HEADLESS_DEFAULT=1" \
    -DCMAKE_AR="$(command -v $AR)" -DCMAKE_RANLIB="$(command -v $RANLIB)" \
    -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY -DCMAKE_INSTALL_PREFIX="$build/install" \
    -DSDL_SHARED=OFF -DSDL_STATIC=ON -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_TEST_LIBRARY=OFF \
    -DSDL_AUDIO=OFF -DSDL_JOYSTICK=OFF -DSDL_HAPTIC=OFF -DSDL_HIDAPI=OFF -DSDL_SENSOR=OFF \
    -DSDL_CAMERA=OFF -DSDL_DIALOG=OFF -DSDL_GPU=OFF -DSDL_RENDER_GPU=OFF -DSDL_VULKAN=OFF \
    -DSDL_OPENGL=OFF -DSDL_OPENGLES=OFF -DSDL_POWER=OFF -DSDL_DUMMYVIDEO=ON -DSDL_OFFSCREEN=OFF > "$build.log" 2>&1
  ninja -C "$build" SDL3-static >> "$build.log" 2>&1
  ninja -C "$build" install >> "$build.log" 2>&1
  stage=$WORK/stage-$arch/sysroots/macos-$arch/usr/lib
  rm -rf "$WORK/stage-$arch"; mkdir -p "$stage"
  cp "$build/install/lib/libSDL3.a" "$stage/"; "$STRIP" --strip-debug "$stage/libSDL3.a"
  (cd "$WORK/stage-$arch" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
      -cf "$OUT/sysroot-sdl3-macos-headless-$arch.tar" sysroots)
  echo "macos-$arch: $(du -h "$OUT/sysroot-sdl3-macos-headless-$arch.tar" | cut -f1)"
done
# Headers are shared.
hs=$WORK/stage-headers/sysroots/macos-headers/usr/include; rm -rf "$WORK/stage-headers"; mkdir -p "$hs"
cp -r "$WORK/mac-arm64/install/include/SDL3" "$hs/SDL3"
(cd "$WORK/stage-headers" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
    -cf "$OUT/sysroot-sdl3-macos-headless-headers.tar" sysroots)
