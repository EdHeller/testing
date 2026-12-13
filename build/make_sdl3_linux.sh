#!/bin/bash
# Cross-builds SDL3 (static, software rendering, offscreen/dummy video) for the
# Linux sysroots made by make_linux_sysroots.sh, and packs each as an add-on
# tarball that unpacks into that sysroot: sysroot-sdl3-linux-<id>.tar.
#
# Usage: build/make_sdl3_linux.sh <SDL checkout> <alpine root dir> <linux-headers dir> <work dir> <output dir>
#   <alpine root dir>: contains <alpine arch>/usr/include (from make_linux_sysroots.sh's work/root)
#   <linux-headers dir>: contains <alpine arch>/usr/include/linux (Alpine's linux-headers package)
set -euo pipefail

SDL=$(realpath "$1"); ROOTS=$(realpath "$2"); LHS=$(realpath "$3")
WORK=$(realpath -m "$4"); OUT=$(realpath -m "$5")
CLANG=${CLANG:-clang-20}; AR=${AR:-llvm-ar-20}; RANLIB=${RANLIB:-llvm-ranlib-20}
STRIP=${LLVM_STRIP:-llvm-strip}
mkdir -p "$WORK" "$OUT"
python3 "$(cd "$(dirname "$0")" && pwd)/sdl3-wasi/apply.py" "$SDL"

# id  alpine-arch  triple  extra flags
CONFIGS="x86_64:x86_64:x86_64-unknown-linux-musl:
i386:x86:i386-unknown-linux-musl:
aarch64:aarch64:aarch64-unknown-linux-musl:
arm:armv7:armv7-unknown-linux-musleabihf:
riscv64:riscv64:riscv64-unknown-linux-musl:-march=rv64gc -mabi=lp64d"

for line in $CONFIGS; do
  IFS=: read -r id arch triple extra <<<"$line"
  build=$WORK/linux-$id
  cmake -G Ninja -S "$SDL" -B "$build" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=$arch \
    -DCMAKE_C_COMPILER=$CLANG -DCMAKE_C_COMPILER_TARGET=$triple \
    -DCMAKE_SYSROOT="$ROOTS/$arch" -DCMAKE_C_FLAGS="-Os $extra -DWASMCLANG_HEADLESS_DEFAULT=1 -isystem $LHS/$arch/usr/include" \
    -DCMAKE_AR="$(command -v $AR)" -DCMAKE_RANLIB="$(command -v $RANLIB)" \
    -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY -DCMAKE_INSTALL_PREFIX="$build/install" \
    -DSDL_SHARED=OFF -DSDL_STATIC=ON -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_TEST_LIBRARY=OFF \
    -DSDL_INSTALL_DOCS=OFF -DSDL_UNIX_CONSOLE_BUILD=ON -DSDL_X11=OFF -DSDL_WAYLAND=OFF \
    -DSDL_KMSDRM=OFF -DSDL_OPENGL=OFF -DSDL_OPENGLES=OFF -DSDL_VULKAN=OFF -DSDL_GPU=OFF \
    -DSDL_RENDER_GPU=OFF -DSDL_DBUS=OFF -DSDL_LIBUDEV=OFF -DSDL_IBUS=OFF -DSDL_PIPEWIRE=OFF \
    -DSDL_PULSEAUDIO=OFF -DSDL_ALSA=OFF -DSDL_JACK=OFF -DSDL_SNDIO=OFF -DSDL_HIDAPI=OFF \
    -DSDL_CAMERA=OFF -DSDL_DIALOG=OFF -DSDL_LIBURING=OFF -DSDL_OFFSCREEN=ON > "$build.log" 2>&1
  ninja -C "$build" SDL3-static >> "$build.log" 2>&1
  ninja -C "$build" install >> "$build.log" 2>&1

  stage=$WORK/stage-$id/sysroots/linux-$id/usr
  rm -rf "$WORK/stage-$id"; mkdir -p "$stage/lib"
  cp -r "$build/install/include" "$stage/include"
  cp "$build/install/lib/libSDL3.a" "$stage/lib/"
  "$STRIP" --strip-debug "$stage/lib/libSDL3.a"
  (cd "$WORK/stage-$id" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
      -cf "$OUT/sysroot-sdl3-linux-$id.tar" sysroots)
  echo "linux-$id: $(du -h "$OUT/sysroot-sdl3-linux-$id.tar" | cut -f1)"
done
