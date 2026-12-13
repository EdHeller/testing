#!/bin/bash
# A full SDL3 (X11, Wayland, KMS/DRM, OpenGL/GLES, Vulkan, the GPU API, ALSA, PulseAudio, PipeWire, JACK, sndio, joysticks and
# gamepads (udev, evdev, HIDAPI), haptics, sensors, camera, dialogs, D-Bus, IBus) as libSDL3.so.0 for the glibc architectures (x86_64, aarch64, arm, i386, riscv64).
# SDL loads X11, Wayland, ALSA, Pulse ... from the system when a driver starts, so the library itself needs only libc and libm
# and runs on systems that have none of them. With no display it falls back to the dummy video driver (WASMCLANG_HEADLESS_DEFAULT).
# It is compiled against the glibc 2.36 headers and libc of make_glibc_sysroots.sh (one root per architecture), so it needs glibc 2.34 or newer (Ubuntu 22.04, Debian 12);
# the X11, Wayland ... headers come from the build machine:
#   sudo apt install libx11-dev libxext-dev libxcursor-dev libxi-dev libxrandr-dev libxfixes-dev libxss-dev libxtst-dev libxrender-dev \
#     libwayland-dev wayland-protocols libxkbcommon-dev libasound2-dev libpulse-dev libudev-dev libdbus-1-dev libdrm-dev libgbm-dev \
#     libgl-dev libegl-dev libgles-dev libdecor-0-dev libpipewire-0.3-dev libsndio-dev libjack-jackd2-dev libibus-1.0-dev libusb-1.0-0-dev libxcb1-dev libvulkan-dev
#
# Only headers of those packages are needed (also for the other architectures: they are the same for all, except D-Bus' type header,
# which this script writes for the 32 bit ones); nothing of them is linked.
#
# Usage: build/make_sdl3_linux_full.sh <SDL checkout> <glibc roots dir of make_glibc_sysroots.sh (has <id>/ for each architecture)> <work dir> <output dir> [ids]
# Output: <output dir>/libSDL3-<id>.so.0 for each id (default: x86_64 aarch64 arm i386 riscv64)
set -euo pipefail
SDL=$(realpath "$1"); ROOTS=$(realpath "$2"); WORK=$(realpath -m "$3"); OUT=$(realpath -m "$4"); IDS=${5:-"x86_64 aarch64 arm i386 riscv64"}
CLANG=${CLANG:-clang-20}; STRIP=${LLVM_STRIP:-llvm-strip}
mkdir -p "$WORK" "$OUT"
python3 "$(cd "$(dirname "$0")" && pwd)/sdl3-wasi/apply.py" "$SDL"   # the headless fallback (WASMCLANG_HEADLESS_DEFAULT) is in this patch
# id:cmake processor:triple:extra flags
CONFIGS="x86_64:x86_64:x86_64-unknown-linux-gnu:
i386:i386:i386-unknown-linux-gnu:
aarch64:aarch64:aarch64-unknown-linux-gnu:
arm:arm:armv7-unknown-linux-gnueabihf:
riscv64:riscv64:riscv64-unknown-linux-gnu:-march=rv64gc -mabi=lp64d"
for id in $IDS; do
  IFS=: read -r _ arch triple extra <<<"$(grep "^$id:" <<<"$CONFIGS")"
  R=$ROOTS/$id; G=$(ls -d "$R"/usr/lib/gcc/*/12); b=$WORK/so-$id; rm -rf "$b"
  F="--target=$triple $extra --sysroot=$R --gcc-install-dir=$G"
  INC="-idirafter /usr/include"
  if [ "$id" = x86_64 ]; then INC="$INC -idirafter /usr/include/x86_64-linux-gnu"
  else   # D-Bus' header with the sizes of integers: x86_64's is wrong for 32 bit systems
    mkdir -p "$WORK/arch-$id/dbus"
    case $id in i386|arm) sed 's/typedef long dbus_int64_t/typedef long long dbus_int64_t/; s/typedef unsigned long dbus_uint64_t/typedef unsigned long long dbus_uint64_t/; s/val##L)/val##LL)/; s/val##UL)/val##ULL)/' /usr/lib/x86_64-linux-gnu/dbus-1.0/include/dbus/dbus-arch-deps.h > "$WORK/arch-$id/dbus/dbus-arch-deps.h";;
                *) cp /usr/lib/x86_64-linux-gnu/dbus-1.0/include/dbus/dbus-arch-deps.h "$WORK/arch-$id/dbus/";; esac
    INC="-I$WORK/arch-$id $INC"
  fi
  # CMake wants to FIND the libraries of X11, ALSA ... for a target, although SDL loads them at run time and links none of them:
  # empty stand-in files of the right names are enough
  STUBS=$WORK/stubs-$id; mkdir -p "$STUBS"
  for l in X11 Xext Xcursor Xi Xrandr Xfixes Xss Xtst Xrender asound udev GL OpenGL GLX EGL GLESv2 GLESv1_CM; do : > "$STUBS/lib$l.so"; done
  cmake -G Ninja -S "$SDL" -B "$b" -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=$CLANG -DCMAKE_LIBRARY_PATH="$STUBS" \
    -DCMAKE_C_FLAGS="$F -O2 -fvisibility=hidden $INC -DWASMCLANG_HEADLESS_DEFAULT=1" \
    -DCMAKE_SHARED_LINKER_FLAGS="$F -fuse-ld=lld -Wl,--as-needed" -DCMAKE_EXE_LINKER_FLAGS="$F -fuse-ld=lld" \
    -DSDL_SHARED=ON -DSDL_STATIC=OFF -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_TEST_LIBRARY=OFF -DSDL_INSTALL_DOCS=OFF \
    -DSDL_X11=ON -DSDL_WAYLAND=ON -DSDL_KMSDRM=ON -DSDL_OPENGL=ON -DSDL_OPENGLES=ON -DSDL_VULKAN=ON -DSDL_GPU=ON -DSDL_RENDER_GPU=ON \
    -DSDL_DBUS=ON -DSDL_LIBUDEV=ON -DSDL_IBUS=ON -DSDL_PIPEWIRE=ON -DSDL_PULSEAUDIO=ON -DSDL_ALSA=ON -DSDL_JACK=ON -DSDL_SNDIO=ON \
    -DSDL_HIDAPI=ON -DSDL_CAMERA=ON -DSDL_DIALOG=ON -DSDL_OFFSCREEN=ON -DSDL_DUMMYVIDEO=ON -DSDL_LIBURING=OFF > "$b.log" 2>&1 </dev/null
  ninja -C "$b" SDL3-shared >> "$b.log" 2>&1 </dev/null
  $STRIP --strip-unneeded "$(readlink -f "$b/libSDL3.so")" -o "$OUT/libSDL3-$id.so.0"
  rm -rf "$b"
  echo "$id: $(du -h "$OUT/libSDL3-$id.so.0" | cut -f1); highest glibc symbol: $(llvm-objdump -T "$OUT/libSDL3-$id.so.0" | grep -o 'GLIBC_[0-9.]*' | sort -uV | tail -1)"
done
