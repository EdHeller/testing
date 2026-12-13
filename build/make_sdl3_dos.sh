#!/bin/bash
# SDL3 for DOS (DJGPP), built from upstream SDL's own DOS port (libsdl-org/SDL, main branch: src/video/dos = VGA mode 13h and VESA VBE 1.2/2.0 with a linear
# or banked frame buffer, src/timer/dos, src/core/dos with a cooperative thread scheduler, Sound Blaster audio, joystick, docs/README-dos.md). Released SDL
# (3.4.x) has no DOS port; the first version of these sysroots was built from 3.4.20 with a driver of its own, whose sources were lost.
#
# Usage: build/make_sdl3_dos.sh <SDL source dir> <DJGPP dir> <llvm-ar dir> <output dir> [work dir]
#   SDL source:  git clone --depth 1 https://github.com/libsdl-org/SDL   (main; tested with commits e6c2806289a9 and 43aa26b5490b, which say 3.5.0)
#   DJGPP dir:   the tree with bin/i586-pc-msdosdjgpp-gcc (kit/dj/djgpp: the build-djgpp gcc 12.2 tarball)
#   llvm-ar dir: a directory with llvm-ar and llvm-ranlib (wasi-sdk's bin); DJGPP's own ar needs libfl.so.2 of the host, which is not always installed
# Output: sysroot-sdl3-dos-i386.tar.xz (sysroots/dos-i386/lib/libSDL3.a) and sysroot-sdl3-dos-headers.tar.xz (sysroots/dos-i386/include/SDL3/*.h),
#   the layout targets_data.js (`sdl: ['sdl3-dos-headers', 'sdl3-dos-i386']`) expects.
set -euo pipefail
SRC=$(realpath "$1"); DJ=$(realpath "$2"); LLVM=$(realpath "$3"); OUT=$(realpath -m "$4"); WORK=$(realpath -m "${5:-$(mktemp -d)}")
mkdir -p "$OUT" "$WORK"; export PATH="$DJ/bin:$PATH"
cmake -S "$SRC" -B "$WORK/b" -G Ninja -DCMAKE_TOOLCHAIN_FILE="$SRC/build-scripts/i586-pc-msdosdjgpp.cmake" -DCMAKE_BUILD_TYPE=Release \
  -DSDL_SHARED=OFF -DSDL_STATIC=ON -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_INSTALL_DOCS=OFF -DCMAKE_AR="$LLVM/llvm-ar" -DCMAKE_RANLIB="$LLVM/llvm-ranlib" > "$WORK/configure.log" 2>&1
cmake --build "$WORK/b" --target SDL3-static > "$WORK/build.log" 2>&1
T="$WORK/t"; rm -rf "$T"; mkdir -p "$T/lib/sysroots/dos-i386/lib" "$T/inc/sysroots/dos-i386/include/SDL3"
cp "$WORK/b/libSDL3.a" "$T/lib/sysroots/dos-i386/lib/"
cp "$SRC"/include/SDL3/*.h "$T/inc/sysroots/dos-i386/include/SDL3/"
cp "$WORK/b/include-revision/SDL3/SDL_revision.h" "$T/inc/sysroots/dos-i386/include/SDL3/"   # the generated one wins
tar -C "$T/lib" --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -cf - sysroots | xz -9e > "$OUT/sysroot-sdl3-dos-i386.tar.xz"
tar -C "$T/inc" --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -cf - sysroots | xz -9e > "$OUT/sysroot-sdl3-dos-headers.tar.xz"
ls -la "$OUT"
