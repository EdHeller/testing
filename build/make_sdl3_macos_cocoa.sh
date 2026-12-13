#!/bin/bash
# SDL3 for macOS with its real Cocoa window driver, built against a macOS SDK that
# you provide (for example MacOSX11.3.sdk; Apple's SDK license doesn't allow
# redistributing it, so the SDK is used here only and never packed). The output
# contains no Apple code: libSDL3.a, SDL's headers, and empty "stub" .tbd files for
# the system frameworks, which tell the linker which frameworks to load at run time.
#
# Metal and OpenGL are on because SDL's Cocoa driver has no software framebuffer of its own:
# SDL_GetWindowSurface draws through a GPU renderer (Metal, or OpenGL as a fallback).
#
# Usage: build/make_sdl3_macos_cocoa.sh <SDL checkout> <MacOSX.sdk dir> <work dir> <output dir>
# Output: sysroot-sdl3-macos-headers.tar, sysroot-sdl3-macos-x86_64.tar, sysroot-sdl3-macos-arm64.tar
set -euo pipefail
SDL=$(realpath "$1"); SDK=$(realpath "$2"); WORK=$(realpath -m "$3"); OUT=$(realpath -m "$4")
# LLVM_SUFFIX: what the LLVM tools' names end in (-20 for Debian's llvm-20 packages; set it empty for Homebrew's llvm, as on macOS)
SUF=${LLVM_SUFFIX--20}
CLANG=${CLANG:-clang$SUF}; AR=${AR:-llvm-ar$SUF}; RANLIB=${RANLIB:-llvm-ranlib$SUF}
STRIP=${LLVM_STRIP:-llvm-strip}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$WORK/bin" "$OUT"
python3 "$HERE/sdl3-wasi/apply.py" "$SDL"
# CMake's Darwin support wants these tool names.
for t in install_name_tool:llvm-install-name-tool$SUF libtool:llvm-libtool-darwin$SUF lipo:llvm-lipo$SUF \
         otool:llvm-otool$SUF strip:llvm-strip$SUF nm:llvm-nm$SUF ranlib:llvm-ranlib$SUF ar:llvm-ar$SUF codesign:true; do
  ln -sf "$(command -v "${t##*:}")" "$WORK/bin/${t%%:*}"
done
export PATH=$WORK/bin:$PATH

# Frameworks the program must load (install names as in the system's dyld cache).
FRAMEWORKS="Cocoa:A AppKit:C Foundation:C CoreFoundation:A CoreGraphics:A QuartzCore:A IOKit:A Carbon:A
            CoreAudio:A AudioToolbox:A CoreServices:A CoreVideo:A Metal:A OpenGL:A UniformTypeIdentifiers:A"

for arch in x86_64 arm64; do
  # Intel goes back to 10.13 (High Sierra and Mojave); Apple silicon starts at 11.
  if [ "$arch" = x86_64 ]; then MINOS=10.13; else MINOS=11.0; fi
  ARCHTRIPLE=$arch-apple-macosx$MINOS.0
  build=$WORK/cocoa-$arch
  cmake -G Ninja -S "$SDL" -B "$build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_SYSTEM_NAME=Darwin \
    -DCMAKE_SYSTEM_PROCESSOR=$arch -DCMAKE_OSX_SYSROOT="$SDK" -DCMAKE_OSX_DEPLOYMENT_TARGET=$MINOS \
    -DCMAKE_OSX_ARCHITECTURES=$arch -DCMAKE_C_COMPILER=$CLANG -DCMAKE_OBJC_COMPILER=$CLANG \
    -DCMAKE_C_COMPILER_TARGET=$ARCHTRIPLE -DCMAKE_OBJC_COMPILER_TARGET=$ARCHTRIPLE \
    -DCMAKE_AR="$(command -v $AR)" -DCMAKE_RANLIB="$(command -v $RANLIB)" -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY \
    -DCMAKE_INSTALL_PREFIX="$build/install" -DSDL_SHARED=OFF -DSDL_STATIC=ON -DSDL_TESTS=OFF \
    -DSDL_EXAMPLES=OFF -DSDL_TEST_LIBRARY=OFF -DSDL_CAMERA=OFF -DSDL_GPU=OFF -DSDL_RENDER_GPU=OFF \
    -DSDL_VULKAN=OFF -DSDL_OPENGL=ON -DSDL_OPENGLES=OFF -DSDL_METAL=ON -DSDL_HIDAPI=OFF \
    -DSDL_JOYSTICK=OFF -DSDL_HAPTIC=OFF -DSDL_SENSOR=OFF -DSDL_DIALOG=OFF -DSDL_ASSEMBLY=OFF \
    -DSDL_FRAMEWORK=OFF > "$build.log" 2>&1
  ninja -C "$build" SDL3-static >> "$build.log" 2>&1
  ninja -C "$build" install >> "$build.log" 2>&1

  stage=$WORK/stage-$arch/sysroots/macos-$arch
  rm -rf "$WORK/stage-$arch"; mkdir -p "$stage/usr/lib"
  cp "$build/install/lib/libSDL3.a" "$stage/usr/lib/"; "$STRIP" --strip-debug "$stage/usr/lib/libSDL3.a"
  stub() {  # <path> <install name> [objc classes the framework adds on newer systems]
    mkdir -p "$(dirname "$1")"
    local classes=""
    [ -n "${3:-}" ] && classes="    objc-classes: [ $3 ]"
    cat > "$1" <<TBD
--- !tapi-tbd
tbd-version: 4
targets: [ x86_64-macos, arm64-macos ]
install-name: '$2'
current-version: 1
exports:
  - targets: [ x86_64-macos, arm64-macos ]
    symbols: [ _wasmclang_stub_symbol ]
$classes
...
TBD
  }
  stub "$stage/usr/lib/libobjc.tbd" /usr/lib/libobjc.A.dylib
  for fv in $FRAMEWORKS; do
    f=${fv%%:*}; v=${fv##*:}
    # UniformTypeIdentifiers only exists on macOS 11 and later. Naming its class here (the framework
    # is linked weakly) makes the reference weak, so older systems such as Mojave start without it.
    extra=""; [ "$f" = UniformTypeIdentifiers ] && extra="UTType"
    stub "$stage/System/Library/Frameworks/$f.framework/$f.tbd" "/System/Library/Frameworks/$f.framework/Versions/$v/$f" "$extra"
  done
  (cd "$WORK/stage-$arch" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
      -cf "$OUT/sysroot-sdl3-macos-$arch.tar" sysroots)
  echo "macos-$arch (Cocoa): $(du -h "$OUT/sysroot-sdl3-macos-$arch.tar" | cut -f1)"
done
hs=$WORK/stage-headers/sysroots/macos-headers/usr/include; rm -rf "$WORK/stage-headers"; mkdir -p "$hs"
cp -r "$WORK/cocoa-arm64/install/include/SDL3" "$hs/SDL3"
(cd "$WORK/stage-headers" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
    -cf "$OUT/sysroot-sdl3-macos-headers.tar" sysroots)
