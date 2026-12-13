#!/bin/bash
# Cross-builds SDL3 (static) for Windows x86-64 and ARM64 with the llvm-mingw
# headers from make_windows_sysroots.sh, and packs each as an add-on tarball that
# unpacks into that sysroot: sysroot-sdl3-windows-<id>.tar. Uses SDL's Windows
# (GDI) video driver, plus the dummy driver for headless use.
#
# Usage: build/make_sdl3_windows.sh <SDL checkout> <mingw root> <work dir> <output dir>
#   <mingw root>: an unpacked llvm-mingw tree (has generic-w64-mingw32/include).
set -euo pipefail

SDL=$(realpath "$1"); MINGW=$(realpath "$2"); WORK=$(realpath -m "$3"); OUT=$(realpath -m "$4")
CLANG=${CLANG:-clang-20}; AR=${AR:-llvm-ar-20}; RANLIB=${RANLIB:-llvm-ranlib-20}
STRIP=${LLVM_STRIP:-llvm-strip}; RC=${RC:-llvm-rc-20}
mkdir -p "$WORK" "$OUT"

for line in x86_64:x86_64-w64-windows-gnu aarch64:aarch64-w64-windows-gnu; do
  IFS=: read -r id triple <<<"$line"
  arch=$id
  build=$WORK/windows-$id
  cmake -G Ninja -S "$SDL" -B "$build" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_SYSTEM_NAME=Windows -DCMAKE_SYSTEM_PROCESSOR=$arch \
    -DCMAKE_C_COMPILER=$CLANG -DCMAKE_C_COMPILER_TARGET=$triple -DCMAKE_CXX_COMPILER=${CLANGXX:-clang++-20} -DCMAKE_CXX_COMPILER_TARGET=$triple -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_CXX_FLAGS="-Os -D_UCRT -nostdinc -isystem $($CLANG -print-resource-dir)/include -isystem $MINGW/generic-w64-mingw32/include" \
    -DCMAKE_C_FLAGS="-Os -fgnuc-version=4.2.1 -D_UCRT -nostdinc -isystem $($CLANG -print-resource-dir)/include -isystem $MINGW/generic-w64-mingw32/include" \
    -DCMAKE_AR="$(command -v $AR)" -DCMAKE_RANLIB="$(command -v $RANLIB)" -DCMAKE_RC_COMPILER="$(command -v $RC)" \
    -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY -DCMAKE_INSTALL_PREFIX="$build/install" \
    -DSDL_SHARED=OFF -DSDL_STATIC=ON -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_TEST_LIBRARY=OFF \
    -DSDL_INSTALL_DOCS=OFF -DSDL_OPENGL=OFF -DSDL_OPENGLES=OFF -DSDL_VULKAN=OFF -DSDL_GPU=OFF \
    -DSDL_RENDER_GPU=OFF -DSDL_HIDAPI=OFF -DSDL_CAMERA=OFF -DSDL_DIALOG=OFF -DSDL_DIRECTX=OFF \
    -DSDL_RENDER_D3D=OFF -DSDL_RENDER_D3D11=OFF -DSDL_RENDER_D3D12=OFF -DSDL_WASAPI=OFF \
    -DSDL_DUMMYVIDEO=ON -DSDL_OFFSCREEN=ON > "$build.log" 2>&1
  ninja -C "$build" SDL3-static >> "$build.log" 2>&1
  ninja -C "$build" install >> "$build.log" 2>&1

  stage=$WORK/stage-$id/sysroots/windows-$id
  rm -rf "$WORK/stage-$id"; mkdir -p "$stage/lib"
  cp "$build/install/lib/libSDL3.a" "$stage/lib/"
  "$STRIP" --strip-debug "$stage/lib/libSDL3.a"
  # Headers are the same for every architecture; they go with the mingw headers.
  if [ "$id" = x86_64 ]; then
    hs=$WORK/stage-headers/sysroots/mingw-headers
    rm -rf "$WORK/stage-headers"; mkdir -p "$hs"
    cp -r "$build/install/include" "$hs/include"
    (cd "$WORK/stage-headers" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
        -cf "$OUT/sysroot-sdl3-windows-headers.tar" sysroots)
  fi
  (cd "$WORK/stage-$id" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
      -cf "$OUT/sysroot-sdl3-windows-$id.tar" sysroots)
  echo "windows-$id: $(du -h "$OUT/sysroot-sdl3-windows-$id.tar" | cut -f1)"
done
