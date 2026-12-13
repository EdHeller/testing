#!/bin/bash
# Builds SDL3 as shared libraries, for programs that load SDL3 at run time instead of embedding it:
#   - Windows x86-64 and ARM64: SDL3.dll (llvm-mingw) and the import library libSDL3.dll.a
#   - macOS x86-64 and ARM64: libSDL3.0.dylib with the Cocoa window driver (Metal and OpenGL), linked from the
#     static libraries the macOS scripts built, plus a headless one, each as a universal file
#   - Linux x86-64 (glibc): libSDL3.so.0, used to try the Cosmopolitan loader
# and packs:
#   sysroot-sdl3-windows-dyn-<id>.tar   the import library, for linking
#   sysroot-sdl3-macos-dyn-<arch>.tar   the Cocoa dylib, for linking (ld64.lld cannot read universal files)
#   sysroot-sdl3-libs.tar               the libraries to hand out next to a program
#
# Usage: build/make_sdl3_dynamic.sh <SDL checkout (already patched by make_sdl3_*.sh)> <llvm-mingw dir>
#            <macOS add-on dir: sysroot-sdl3-macos-<arch>.tar (Cocoa), sysroot-sdl3-macos-headless-<arch>.tar, sysroot-macos-*.tar> <work dir> <output dir>
set -euo pipefail
SDL=$(realpath "$1"); MINGW=$(realpath "$2"); MAC=$(realpath "$3"); WORK=$(realpath -m "$4"); OUT=$(realpath -m "$5")
CLANG=${CLANG:-clang-20}; AR=${LLVM_AR:-llvm-ar-20}; LIPO=${LLVM_LIPO:-llvm-lipo-20}; STRIP=${LLVM_STRIP:-llvm-strip}
mkdir -p "$WORK" "$OUT"
# SDL's version, for the dylib's current_version
SDLVER=$(awk '/#define SDL_(MAJOR|MINOR|MICRO)_VERSION/{v=v (v?".":"") $3} END{print v}' "$SDL/include/SDL3/SDL_version.h")
tarit() { (cd "$1" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner -cf "$2" "${@:3}"); }
LIBS=$WORK/libs; rm -rf "$LIBS"; mkdir -p "$LIBS"/{windows-x86_64,windows-aarch64,macos-universal,linux-x86_64}

# --- Windows -----------------------------------------------------------------------------
for id in x86_64 aarch64; do
  b=$WORK/dll-$id; rm -rf "$b"
  PATH=$MINGW/bin:$PATH cmake -G Ninja -S "$SDL" -B "$b" -DCMAKE_BUILD_TYPE=Release -DCMAKE_SYSTEM_NAME=Windows \
    -DCMAKE_SYSTEM_PROCESSOR=$id -DCMAKE_C_COMPILER=$MINGW/bin/$id-w64-mingw32-clang \
    -DCMAKE_CXX_COMPILER=$MINGW/bin/$id-w64-mingw32-clang++ -DCMAKE_RC_COMPILER=$MINGW/bin/llvm-rc -DCMAKE_C_FLAGS=-O2 \
    -DSDL_SHARED=ON -DSDL_STATIC=OFF -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_TEST_LIBRARY=OFF -DSDL_INSTALL_DOCS=OFF > "$b.log" 2>&1
  # (everything SDL has for Windows is on: WASAPI and DirectSound audio, the Direct3D 11/12 and OpenGL renderers, the GPU API, Vulkan,
  # HIDAPI, XInput, DirectInput, Windows.Gaming.Input, the camera, file dialogs. They load Windows' own DLLs when they are used,
  # so the library still needs nothing but what Windows 11 has.)
  PATH=$MINGW/bin:$PATH ninja -C "$b" SDL3-shared >> "$b.log" 2>&1
  "$MINGW/bin/llvm-strip" --strip-unneeded "$b/SDL3.dll" -o "$LIBS/windows-$id/SDL3.dll"
  s=$WORK/stage-win-$id; rm -rf "$s"; mkdir -p "$s/sysroots/windows-$id/lib"
  cp "$b/libSDL3.dll.a" "$s/sysroots/windows-$id/lib/"
  tarit "$s" "$OUT/sysroot-sdl3-windows-dyn-$id.tar" sysroots
  echo "windows-$id: $(du -h "$LIBS/windows-$id/SDL3.dll" | cut -f1)"
done

# --- macOS -----------------------------------------------------------------------------------
# Two libraries per architecture, linked from the static libraries the macOS scripts built:
#   cocoa     (the one handed out): SDL's Cocoa window driver with Metal and OpenGL, from
#             make_sdl3_macos_cocoa.sh; the frameworks are loaded when it starts, and SDL falls back to
#             the dummy / offscreen drivers when there is no window server, as the static build did
#   headless  (for machines and tests with no window server): make_sdl3_macos.sh's
# Only SDL's own functions are exported, like the official library.
mkdir -p "$LIBS/macos-headless-universal"
FRAMEWORKS="Cocoa AppKit Foundation CoreFoundation CoreGraphics QuartzCore IOKit Carbon CoreAudio AudioToolbox CoreServices CoreVideo Metal OpenGL"
for arch in x86_64 arm64; do
  minos=$([ $arch = x86_64 ] && echo 10.13.0 || echo 11.0.0)
  for variant in cocoa headless; do
    r=$WORK/mac-$variant-$arch; rm -rf "$r"; mkdir -p "$r/root" "$r/sdl" "$r/obj"
    for t in sysroot-macos-$arch sysroot-macos-rt-$arch sysroot-macos-headers; do tar -xf "$MAC/$t.tar" -C "$r/root"; done
    if [ $variant = cocoa ]; then
      tar -xf "$MAC/sysroot-sdl3-macos-$arch.tar" -C "$r/sdl"
      tar -xf "$MAC/sysroot-sdl3-macos-$arch.tar" -C "$r/root"      # the framework stubs
      extra=(-F "$r/root/sysroots/macos-$arch/System/Library/Frameworks" -lobjc)
      for f in $FRAMEWORKS; do extra+=(-framework $f); done
      extra+=(-weak_framework UniformTypeIdentifiers)
    else
      tar -xf "$MAC/sysroot-sdl3-macos-headless-$arch.tar" -C "$r/sdl"
      extra=()
    fi
    lib=$r/sdl/sysroots/macos-$arch/usr/lib/libSDL3.a
    # The static library has two copies of some objects (a real one and a dummy); the first wins.
    (cd "$r/obj" && for n in $($AR t "$lib" | awk '!seen[$0]++'); do $AR x "$lib" "$n"; done)
    sed 's/^/_/' "$(dirname "$0")/sdl3-cosmo/symbols.txt" > "$r/exports.txt"
    lld -flavor darwin -arch $arch -platform_version macos $minos 11.0.0 -dylib -install_name @rpath/libSDL3.0.dylib \
      -compatibility_version 1.0.0 -current_version $SDLVER -syslibroot "$r/root/sysroots/macos-$arch" \
      -exported_symbols_list "$r/exports.txt" -o "$r/libSDL3.0.dylib" "$r"/obj/* \
      "$r/root/sysroots/macos-$arch/usr/lib/libclang_rt.osx.a" "${extra[@]}" -lSystem -undefined dynamic_lookup 2>&1 \
      | grep -v "newer than target minimum" || true
    [ -s "$r/libSDL3.0.dylib" ] || { echo "linking $variant $arch failed" >&2; exit 1; }
    echo "macos-$variant-$arch: $(du -h "$r/libSDL3.0.dylib" | cut -f1)"
  done
  s=$WORK/stage-mac-$arch; rm -rf "$s"; mkdir -p "$s/sysroots/macos-$arch/usr/lib"
  cp "$WORK/mac-cocoa-$arch/libSDL3.0.dylib" "$s/sysroots/macos-$arch/usr/lib/libSDL3.dylib"   # for linking programs
  tarit "$s" "$OUT/sysroot-sdl3-macos-dyn-$arch.tar" sysroots
done
$LIPO -create "$WORK/mac-cocoa-x86_64/libSDL3.0.dylib" "$WORK/mac-cocoa-arm64/libSDL3.0.dylib" -output "$LIBS/macos-universal/libSDL3.0.dylib"
$LIPO -create "$WORK/mac-headless-x86_64/libSDL3.0.dylib" "$WORK/mac-headless-arm64/libSDL3.0.dylib" -output "$LIBS/macos-headless-universal/libSDL3.0.dylib"

# --- Linux (glibc): headless here; the x86-64 library the site offers is the full one of make_sdl3_linux_full.sh (swapped into sysroot-sdl3-libs.tar and sysroot-sdl3-glibc-x86_64.tar) ---
b=$WORK/so-x86_64; rm -rf "$b"
cmake -G Ninja -S "$SDL" -B "$b" -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=$CLANG -DSDL_UNIX_CONSOLE_BUILD=ON \
  -DSDL_SHARED=ON -DSDL_STATIC=OFF -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_TEST_LIBRARY=OFF -DSDL_X11=OFF -DSDL_WAYLAND=OFF \
  -DSDL_KMSDRM=OFF -DSDL_OPENGL=OFF -DSDL_OPENGLES=OFF -DSDL_VULKAN=OFF -DSDL_GPU=OFF -DSDL_RENDER_GPU=OFF -DSDL_AUDIO=OFF \
  -DSDL_JOYSTICK=OFF -DSDL_HAPTIC=OFF -DSDL_HIDAPI=OFF -DSDL_SENSOR=OFF -DSDL_CAMERA=OFF -DSDL_DIALOG=OFF -DSDL_DUMMYVIDEO=ON \
  -DSDL_OFFSCREEN=ON -DSDL_POWER=OFF -DCMAKE_C_FLAGS="-Os -DWASMCLANG_HEADLESS_DEFAULT=1" > "$b.log" 2>&1
ninja -C "$b" SDL3-shared >> "$b.log" 2>&1
$STRIP --strip-unneeded "$b/libSDL3.so.0" -o "$LIBS/linux-x86_64/libSDL3.so.0" 2>/dev/null || \
  $STRIP --strip-unneeded "$(readlink -f "$b/libSDL3.so")" -o "$LIBS/linux-x86_64/libSDL3.so.0"
tarit "$WORK" "$OUT/sysroot-sdl3-libs.tar" --transform 's,^libs,sysroots/sdl3-libs,' libs
ls -la "$OUT"/sysroot-sdl3-windows-dyn-* "$OUT"/sysroot-sdl3-macos-dyn-* "$OUT/sysroot-sdl3-libs.tar"
