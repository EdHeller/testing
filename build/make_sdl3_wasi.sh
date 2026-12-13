#!/bin/bash
# Builds SDL3 for wasm32-wasip1 (canvas video driver, callbacks main loop) and
# packs sysroot-sdl3-wasi.tar, which unpacks into the wasm sysroot.
#
# Usage: build/make_sdl3_wasi.sh <SDL checkout (patched in place)> <wasi-sdk dir> <work dir> <output dir>
set -euo pipefail
SDL=$(realpath "$1"); W=$(realpath "$2"); WORK=$(realpath -m "$3"); OUT=$(realpath -m "$4")
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$WORK" "$OUT"
python3 "$HERE/sdl3-wasi/apply.py" "$SDL"
cmake -G Ninja -S "$SDL" -B "$WORK/build" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_TOOLCHAIN_FILE="$W/share/cmake/wasi-sdk-p1.cmake" -DWASI_SDK_PREFIX="$W" \
  -DCMAKE_C_FLAGS="-Os -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_PROCESS_CLOCKS" \
  -DCMAKE_INSTALL_PREFIX="$WORK/install" -DSDL_SHARED=OFF -DSDL_STATIC=ON -DSDL_TESTS=OFF \
  -DSDL_EXAMPLES=OFF -DSDL_TEST_LIBRARY=OFF -DSDL_AUDIO=OFF -DSDL_JOYSTICK=OFF -DSDL_HAPTIC=OFF \
  -DSDL_HIDAPI=OFF -DSDL_SENSOR=OFF -DSDL_CAMERA=OFF -DSDL_DIALOG=OFF -DSDL_GPU=OFF \
  -DSDL_RENDER_GPU=OFF -DSDL_VULKAN=OFF -DSDL_OPENGL=OFF -DSDL_OPENGLES=OFF -DSDL_POWER=OFF \
  -DSDL_DUMMYVIDEO=OFF -DSDL_OFFSCREEN=OFF > "$WORK/build.log" 2>&1
ninja -C "$WORK/build" SDL3-static >> "$WORK/build.log" 2>&1
ninja -C "$WORK/build" install >> "$WORK/build.log" 2>&1
stage=$WORK/stage; rm -rf "$stage"; mkdir -p "$stage/lib/wasm32-wasip1"
cp -r "$WORK/install/include" "$stage/include"
cp "$WORK/install/lib/libSDL3.a" "$stage/lib/wasm32-wasip1/"
"$W/bin/llvm-strip" --strip-debug "$stage/lib/wasm32-wasip1/libSDL3.a" 2>/dev/null || true
(cd "$stage" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner -cf "$OUT/sysroot-sdl3-wasi.tar" include lib)
echo "sdl3-wasi: $(du -h "$OUT/sysroot-sdl3-wasi.tar" | cut -f1)"
