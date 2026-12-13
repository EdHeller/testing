#!/bin/bash
# "Link SDL3 dynamically" for the Linux targets. Programs here are normally static musl programs; the dynamic
# variant is a musl program that finds SDL3 (libSDL3.so.0) and musl itself at run time, so it runs on musl
# based systems (Alpine) and on others that have musl installed (Debian/Ubuntu: `sudo apt install musl`).
#
# Per architecture this builds
#   libSDL3.so         SDL3 as a shared library against musl: the full build of make_sdl3_linux_full.sh (X11, Wayland, ALSA, PulseAudio,
#                      joysticks ... loaded from the system when used; the dummy video driver when there is no display), or with
#                      HEADLESS=1 only the dummy and offscreen video drivers. It needs the same -dev packages as make_sdl3_linux_full.sh (headers only).
#   libc.so            a link time stub that only names musl's public functions and data, so lld can make a program
#                      import them from the loader at run time (the real libc is the loader, ld-musl-<arch>.so.1)
# and packs both as sysroot-sdl3-linux-dyn-<id>.tar (under sysroots/linux-<id>/usr/lib/dyn/).
#
# Usage: build/make_sdl3_linux_dynamic.sh <SDL checkout> <Alpine roots dir (x86_64/ aarch64/ ...)> <linux kernel headers dir>
#            <dir holding sysroot-linux-<id>.tar> <work dir> <output dir>
set -euo pipefail
SDL=$(realpath "$1"); ROOTS=$(realpath "$2"); LHS=$(realpath "$3"); SYS=$(realpath "$4"); WORK=$(realpath -m "$5"); OUT=$(realpath -m "$6")
CLANG=${CLANG:-clang-20}; AR=${AR:-llvm-ar-20}; RANLIB=${RANLIB:-llvm-ranlib-20}; NM=${LLVM_NM:-llvm-nm-20}; STRIP=${LLVM_STRIP:-llvm-strip}
mkdir -p "$WORK" "$OUT"
python3 "$(cd "$(dirname "$0")" && pwd)/sdl3-wasi/apply.py" "$SDL"   # the headless fallback (WASMCLANG_HEADLESS_DEFAULT) is in this patch
if [ -n "${HEADLESS:-}" ]; then
  SDLOPTS="-DSDL_UNIX_CONSOLE_BUILD=ON -DSDL_X11=OFF -DSDL_WAYLAND=OFF -DSDL_KMSDRM=OFF -DSDL_OPENGL=OFF -DSDL_OPENGLES=OFF -DSDL_VULKAN=OFF -DSDL_GPU=OFF -DSDL_RENDER_GPU=OFF -DSDL_DBUS=OFF -DSDL_LIBUDEV=OFF -DSDL_IBUS=OFF -DSDL_PIPEWIRE=OFF -DSDL_PULSEAUDIO=OFF -DSDL_ALSA=OFF -DSDL_JACK=OFF -DSDL_SNDIO=OFF -DSDL_HIDAPI=OFF -DSDL_CAMERA=OFF -DSDL_DIALOG=OFF -DSDL_LIBURING=OFF -DSDL_OFFSCREEN=ON -DSDL_DUMMYVIDEO=ON"
else
  SDLOPTS="-DSDL_X11=ON -DSDL_WAYLAND=ON -DSDL_KMSDRM=ON -DSDL_OPENGL=ON -DSDL_OPENGLES=ON -DSDL_VULKAN=ON -DSDL_GPU=ON -DSDL_RENDER_GPU=ON -DSDL_DBUS=ON -DSDL_LIBUDEV=ON -DSDL_IBUS=ON -DSDL_PIPEWIRE=ON -DSDL_PULSEAUDIO=ON -DSDL_ALSA=ON -DSDL_JACK=ON -DSDL_SNDIO=ON -DSDL_HIDAPI=ON -DSDL_CAMERA=ON -DSDL_DIALOG=ON -DSDL_OFFSCREEN=ON -DSDL_DUMMYVIDEO=ON -DSDL_LIBURING=OFF"
fi

# id  alpine-arch  triple  extra flags
CONFIGS="x86_64:x86_64:x86_64-unknown-linux-musl:
i386:x86:i386-unknown-linux-musl:
aarch64:aarch64:aarch64-unknown-linux-musl:
arm:armv7:armv7-unknown-linux-musleabihf:
riscv64:riscv64:riscv64-unknown-linux-musl:-march=rv64gc -mabi=lp64d"

while IFS=: read -r id arch triple extra; do
  b=$WORK/so-$id; rm -rf "$b"
  mkdir -p "$WORK/sys-$id"; tar -xf "$SYS/sysroot-linux-$id.tar" -C "$WORK/sys-$id"
  EXTRA_INC=""; STUBS=$WORK/stubs-$id; mkdir -p "$STUBS" "$WORK/arch-$id/dbus"
  if [ -z "${HEADLESS:-}" ]; then   # headers of X11, Wayland, ALSA ... from the build machine; CMake wants to find (empty stand-ins of) their libraries
    case $id in i386|arm) sed 's/typedef long dbus_int64_t/typedef long long dbus_int64_t/; s/typedef unsigned long dbus_uint64_t/typedef unsigned long long dbus_uint64_t/; s/val##L)/val##LL)/; s/val##UL)/val##ULL)/' /usr/lib/x86_64-linux-gnu/dbus-1.0/include/dbus/dbus-arch-deps.h > "$WORK/arch-$id/dbus/dbus-arch-deps.h";;
                *) cp /usr/lib/x86_64-linux-gnu/dbus-1.0/include/dbus/dbus-arch-deps.h "$WORK/arch-$id/dbus/";; esac
    for l in X11 Xext Xcursor Xi Xrandr Xfixes Xss Xtst Xrender asound udev GL OpenGL GLX EGL GLESv2 GLESv1_CM; do : > "$STUBS/lib$l.so"; done
    EXTRA_INC="-I$WORK/arch-$id -idirafter /usr/include"
  fi
  rt=$(ls "$WORK"/sys-$id/sysroots/linux-$id/rt/libclang_rt.builtins.a)   # 32 bit targets need its 64 bit arithmetic helpers
  cmake -G Ninja -S "$SDL" -B "$b" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=$arch \
    -DCMAKE_C_COMPILER=$CLANG -DCMAKE_C_COMPILER_TARGET=$triple \
    -DCMAKE_SYSROOT="$ROOTS/$arch" -DCMAKE_LIBRARY_PATH="$STUBS" -DCMAKE_C_FLAGS="-O2 -fvisibility=hidden $extra -DWASMCLANG_HEADLESS_DEFAULT=1 -isystem $LHS/$arch/usr/include $EXTRA_INC" \
    -DCMAKE_AR="$(command -v $AR)" -DCMAKE_RANLIB="$(command -v $RANLIB)" \
    -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY \
    -DCMAKE_SHARED_LINKER_FLAGS="-fuse-ld=lld -nostdlib -Wl,--unresolved-symbols=ignore-all $rt" \
    -DSDL_SHARED=ON -DSDL_STATIC=OFF -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_TEST_LIBRARY=OFF \
    -DSDL_INSTALL_DOCS=OFF $SDLOPTS > "$b.log" 2>&1
  ninja -C "$b" SDL3-shared >> "$b.log" 2>&1

  # The stub: every global symbol libc.a defines (functions and data of the right size).
  libc=$(ls "$WORK"/sys-$id/sysroots/linux-$id/usr/lib/libc.a)
  $NM -g --defined-only -S --format=posix "$libc" 2>/dev/null | python3 -c '
import sys,re
seen=set();out=["/* generated */"]
for l in sys.stdin:
    p=l.split()
    if len(p)<3 or l.endswith(":\n") or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$",p[0]): continue
    name,t=p[0],p[1]; size=int(p[3],16) if len(p)>3 else 8
    if name in seen: continue
    seen.add(name)
    weak="__attribute__((weak)) " if t in "WwVv" else ""
    if t in "TtWwiI": out.append("%svoid %s(void){}"%(weak,name))
    elif t in "BbDdRrVvGgSsCc": out.append("%schar %s[%d]={0};"%(weak,name,max(size,1)))
print("\n".join(out))' > "$WORK/stub-$id.c"
  $CLANG --target=$triple $extra -ffreestanding -fno-builtin -nostdlib -fPIC -w -c "$WORK/stub-$id.c" -o "$WORK/stub-$id.o"
  ld.lld -shared -soname libc.so -o "$WORK/libc-$id.so" "$WORK/stub-$id.o"

  s=$WORK/stage-$id; rm -rf "$s"; mkdir -p "$s/sysroots/linux-$id/usr/lib/dyn"
  $STRIP --strip-unneeded "$(readlink -f "$b/libSDL3.so")" -o "$s/sysroots/linux-$id/usr/lib/dyn/libSDL3.so"
  cp "$WORK/libc-$id.so" "$s/sysroots/linux-$id/usr/lib/dyn/libc.so"
  (cd "$s" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner -cf "$OUT/sysroot-sdl3-linux-dyn-$id.tar" sysroots)
  echo "linux-$id: $(du -h "$s/sysroots/linux-$id/usr/lib/dyn/libSDL3.so" | cut -f1) libSDL3.so, $(grep -c . "$WORK/stub-$id.c") stub symbols"
done <<<"$CONFIGS"
