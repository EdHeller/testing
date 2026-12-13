#!/bin/bash
# Builds LibreSprite (https://github.com/LibreSprite/LibreSprite) for wasm32-wasip1 so the playground can use it as the
# editor for PNG, ICO, GIF and Aseprite files. It needs JSPI in the browser (it has its own blocking event loop).
#
# Usage: build/make_libresprite_wasi.sh <LibreSprite checkout> <wasi-sdk dir> <SDL3 wasi sysroot tar> <work dir> <output dir>
#   <SDL3 wasi sysroot tar>  sysroot-sdl3-wasi.tar from build/make_sdl3_wasi.sh (has canvas_pollEvent for input)
# Outputs: libresprite.xz and libresprite-data.tar.xz (copy both next to the site's index.html).
# The checkout is not modified; a patched copy is built (libresprite-wasi/libresprite-wasi.patch, ~150 lines: no threads,
# no processes or sockets, SDL3 backend). Needs git, python3, ninja, a C/C++ compiler (for the host-side 'gen' tool) and
# network access to fetch zlib, libpng, libjpeg-turbo, freetype and giflib.
set -euo pipefail
SRC=$(realpath "$1"); W=$(realpath "$2"); SDLTAR=$(realpath "$3"); WORK=$(realpath -m "$4"); OUT=$(realpath -m "$5")
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(dirname "$HERE")
RES=$HERE/libresprite-wasi
mkdir -p "$WORK" "$OUT"; cd "$WORK"
P=$WORK/prefix; mkdir -p "$P/include" "$P/lib"
log() { echo "== $*"; }

# CMake 4.1 or newer is needed by LibreSprite's CMakeLists.
CM=cmake
if ! cmake --version | head -1 | awk '{split($3,v,"."); exit !(v[1]>4 || (v[1]==4 && v[2]>=1))}'; then
  log "installing a recent CMake into a virtual environment"
  python3 -m venv cm && ./cm/bin/pip install -q cmake && CM=$WORK/cm/bin/cmake
fi

# The compile flags for everything: C++ exceptions as exnref (what the playground runs), setjmp through wasm EH.
EH="-fwasm-exceptions -mllvm -wasm-use-legacy-eh=false -mllvm -wasm-enable-sjlj"
FL="-Os $EH -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_PROCESS_CLOCKS -D_WASI_EMULATED_MMAN -D_WASI_EMULATED_GETPID -D_GNU_SOURCE"
CC="$W/bin/clang --target=wasm32-wasip1"; CXX="$W/bin/clang++ --target=wasm32-wasip1"; AR=$W/bin/llvm-ar
TC="-DCMAKE_TOOLCHAIN_FILE=$W/share/cmake/wasi-sdk-p1.cmake -DWASI_SDK_PREFIX=$W"

# ---- libraries -------------------------------------------------------------------------------------------------------
log "libraries"
mkdir -p deps && cd deps
for r in madler/zlib pnggroup/libpng freetype/freetype libjpeg-turbo/libjpeg-turbo mirrorer/giflib; do
  [ -d "$(basename $r)" ] || git clone -q --depth 1 "https://github.com/$r.git"
done
cd ..
lib() {  # name target [cmake args]  (library targets only: the test programs would need setjmp support at link time)
  n=$1; t=$2; shift 2
  "$CM" -S deps/$n -B build-$n -G Ninja $TC -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$P" -DCMAKE_C_FLAGS="$FL" \
    -DBUILD_SHARED_LIBS=OFF "$@" > build-$n.log 2>&1
  ninja -C build-$n $t >> build-$n.log 2>&1
  cp build-$n/*.a "$P/lib/"
}
lib zlib zlibstatic -DZLIB_BUILD_EXAMPLES=OFF
cp deps/zlib/zlib.h build-zlib/zconf.h "$P/include/"
lib libpng png_static -DPNG_SHARED=OFF -DPNG_TESTS=OFF -DPNG_TOOLS=OFF -DPNG_EXECUTABLES=OFF -DPNG_FRAMEWORK=OFF -DZLIB_ROOT="$P" -DPNG_ARM_NEON=off
cp deps/libpng/png.h deps/libpng/pngconf.h build-libpng/pnglibconf.h "$P/include/"
lib libjpeg-turbo jpeg-static -DENABLE_SHARED=OFF -DWITH_SIMD=OFF -DWITH_TURBOJPEG=OFF -DWITH_JPEG8=ON -DZLIB_ROOT="$P"
cp deps/libjpeg-turbo/src/{jpeglib.h,jmorecfg.h,jerror.h} build-libjpeg-turbo/jconfig.h "$P/include/"
lib freetype freetype -DFT_DISABLE_BZIP2=ON -DFT_DISABLE_BROTLI=ON -DFT_DISABLE_HARFBUZZ=ON -DFT_DISABLE_PNG=ON -DFT_REQUIRE_ZLIB=OFF
mkdir -p "$P/include/freetype2" && cp -r deps/freetype/include/* "$P/include/freetype2/" && cp -r build-freetype/include/* "$P/include/freetype2/" 2>/dev/null || true
[ -d deps/libwebp ] || git clone -q --depth 1 https://github.com/webmproject/libwebp.git deps/libwebp
"$CM" -S deps/libwebp -B build-libwebp -G Ninja $TC -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS="$FL" -DBUILD_SHARED_LIBS=OFF \
  -DWEBP_BUILD_ANIM_UTILS=OFF -DWEBP_BUILD_CWEBP=OFF -DWEBP_BUILD_DWEBP=OFF -DWEBP_BUILD_GIF2WEBP=OFF -DWEBP_BUILD_IMG2WEBP=OFF \
  -DWEBP_BUILD_VWEBP=OFF -DWEBP_BUILD_WEBPINFO=OFF -DWEBP_BUILD_WEBPMUX=OFF -DWEBP_BUILD_EXTRAS=OFF -DWEBP_BUILD_LIBWEBPMUX=OFF \
  -DWEBP_USE_THREAD=OFF -DWEBP_ENABLE_SIMD=OFF > build-libwebp.log 2>&1
ninja -C build-libwebp webp sharpyuv webpdemux >> build-libwebp.log 2>&1
mkdir -p "$P/include/webp"; cp deps/libwebp/src/webp/{decode,encode,types,mux_types,format_constants,demux,mux}.h "$P/include/webp/"; cp build-libwebp/libwebp.a build-libwebp/libwebpdemux.a build-libwebp/libsharpyuv.a "$P/lib/"
# LibRaw (camera RAW files): no build system of its own that fits, so the sources of its Makefile.am are compiled here
[ -d deps/LibRaw ] || git clone -q --depth 1 https://github.com/LibRaw/LibRaw.git deps/LibRaw
mkdir -p build-libraw
RAWSRCS=$(sed -n '/^lib_libraw_a_SOURCES/,/^$/p' deps/LibRaw/Makefile.am | grep -o 'src/[A-Za-z0-9_/]*\.cpp' | grep -v 'integration/')
for f in $RAWSRCS; do echo $f; done | xargs -P"$(nproc)" -I{} sh -c 'o=build-libraw/$(echo {} | tr / _ | sed "s/\.cpp$/.o/"); '"$CXX"' '"$FL"' -DLIBRAW_NOTHREADS -DUSE_X3FTOOLS -DUSE_ZLIB -DUSE_JPEG -DUSE_JPEG8 -w -Ideps/LibRaw -I'"$P"'/include -c deps/LibRaw/{} -o $o'
$AR rcs "$P/lib/libraw.a" build-libraw/*.o
mkdir -p "$P/include/libraw"; cp deps/LibRaw/libraw/*.h "$P/include/libraw/"
G=deps/giflib/lib; mkdir -p build-gif
for f in dgif_lib egif_lib gifalloc gif_err gif_font gif_hash openbsd-reallocarray quantize; do $CC -Os -I$G -c $G/$f.c -o build-gif/$f.o; done
$AR rcs "$P/lib/libgif.a" build-gif/*.o; cp $G/gif_lib.h "$P/include/"

# ---- patched copy of LibreSprite ----------------------------------------------------------------------------------------
log "patched copy"
rm -rf lsw; mkdir lsw
(cd "$SRC" && tar --exclude=.git --exclude=build -cf - .) | tar -xf - -C lsw
(cd lsw && patch -p1 < "$RES/libresprite-wasi.patch")
cp -r "$RES/src/." lsw/src/    # files that replace or extend LibreSprite's own: ico_format.cpp (every kind of icon), retro_formats.cpp (NES, Game Boy, SNES, Mega Drive,
# IFF, ZX Spectrum, C64), more_formats.cpp and tiff_format.cpp (TIFF, Netpbm, PSD, raw ...) and camera_raw_format.cpp (LibRaw)
$CXX $FL -c lsw/third_party/tinyxml2/tinyxml2.cpp -o tinyxml2.o && $AR rcs "$P/lib/libtinyxml2.a" tinyxml2.o
cp lsw/third_party/tinyxml2/tinyxml2.h "$P/include/"

# ---- SDL3 (our canvas build) and the small SDL3_image stand-in -----------------------------------------------------------
log "SDL3"
mkdir -p sdltmp && tar -xf "$SDLTAR" -C sdltmp
cp -r sdltmp/include/* "$P/include/"; cp sdltmp/lib/wasm32-wasip1/libSDL3.a "$P/lib/"
SHIM=$WORK/shim; rm -rf "$SHIM"; cp -r "$RES/shim" "$SHIM"
sed -e 's/@PIXMAN_VERSION_MAJOR@/0/;s/@PIXMAN_VERSION_MINOR@/43/;s/@PIXMAN_VERSION_MICRO@/4/' lsw/third_party/pixman/pixman/pixman-version.h.in > "$SHIM/include/pixman-version.h"
mkdir -p "$P/include/SDL3_image" "$P/lib/cmake/SDL3" "$P/lib/cmake/SDL3_image"
cp "$SHIM/SDL3_image/SDL_image.h" "$P/include/SDL3_image/"
$CC $FL -I"$SHIM" -I"$P/include" -c "$SHIM/sdl_image.c" -o sdl_image.o && $AR rcs "$P/lib/libSDL3_image.a" sdl_image.o
cat > "$P/lib/cmake/SDL3/SDL3Config.cmake" <<CM
set(SDL3_FOUND TRUE)
set(SDL3_INCLUDE_DIRS $P/include)
set(SDL3_LIBRARIES $P/lib/libSDL3.a)
add_library(SDL3::SDL3 STATIC IMPORTED)
set_target_properties(SDL3::SDL3 PROPERTIES IMPORTED_LOCATION $P/lib/libSDL3.a INTERFACE_INCLUDE_DIRECTORIES $P/include)
CM
cat > "$P/lib/cmake/SDL3_image/SDL3_imageConfig.cmake" <<CM
set(SDL3_image_FOUND TRUE)
set(SDL3_IMAGE_INCLUDE_DIRS $P/include)
set(SDL3_IMAGE_LIBRARIES $P/lib/libSDL3_image.a $P/lib/libpng.a $P/lib/libz.a)
add_library(SDL3_image::SDL3_image STATIC IMPORTED)
set_target_properties(SDL3_image::SDL3_image PROPERTIES IMPORTED_LOCATION $P/lib/libSDL3_image.a INTERFACE_INCLUDE_DIRECTORIES $P/include INTERFACE_LINK_LIBRARIES "$P/lib/libpng.a;$P/lib/libz.a")
CM

# ---- the generator tool (runs on this machine; built from the unpatched checkout, in the work dir) ------------------------------------------------------------------------------
log "gen (host tool)"
rm -rf native; g++ -O2 -c "$SRC/third_party/tinyxml2/tinyxml2.cpp" -o host-tinyxml2.o && mkdir -p native/lib && ar rcs native/lib/libtinyxml2.a host-tinyxml2.o
"$CM" -S "$SRC" -B native -G Ninja -DGEN_ONLY=ON -DUSE_SDL2_BACKEND=OFF -DCMAKE_BUILD_TYPE=Release \
  -DTINYXML2_INCLUDE_DIR="$SRC/third_party/tinyxml2" -DTINYXML2_LIBRARY=tinyxml2 -DCMAKE_EXE_LINKER_FLAGS=-L$WORK/native/lib > native.log 2>&1
ninja -C native gen >> native.log 2>&1

# ---- LibreSprite ------------------------------------------------------------------------------------------------------------
log "configure"
F="$FL -I$SHIM/include -include $SHIM/wasi_compat.h"
rm -rf wasi
"$CM" -S lsw -B wasi -G Ninja $TC -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$P" -DCMAKE_FIND_ROOT_PATH="$P" \
  -DUSE_SDL2_BACKEND=OFF -DUSE_SDL3_BACKEND=ON -DCMAKE_C_FLAGS="$F" -DCMAKE_CXX_FLAGS="$F" -DCMAKE_CXX_SCAN_FOR_MODULES=OFF \
  -DTINYXML2_INCLUDE_DIR=$WORK/lsw/third_party/tinyxml2 -DTINYXML2_LIBRARY="$P/lib/libtinyxml2.a" \
  -DLibArchive_LIBRARY="$P/lib/libz.a" -DLibArchive_INCLUDE_DIR="$P/include" \
  -DPIXMAN_INCLUDE_DIR=$WORK/lsw/third_party/pixman/pixman -DPIXMAN_LIBRARY=pixman -DENABLE_TESTS=OFF -DWITH_WEBP_SUPPORT=ON -DWEBP_LIBRARIES_OVERRIDE="$P/lib/libwebp.a;$P/lib/libwebpdemux.a;$P/lib/libsharpyuv.a" -DWEBP_INCLUDE_OVERRIDE="$P/include" > wasi.log 2>&1
# 'gen' must be the host program: let the wasm one "link" (it is never run) and put the real one in its place, newer than anything.
python3 - <<'PY'
s=open('wasi/build.ninja').read()
i=s.index('build bin/gen:'); j=s.index('LINK_FLAGS =',i); k=s.index('\n',j)
open('wasi/build.ninja','w').write(s[:k]+' -Wl,--unresolved-symbols=ignore-all'+s[k:])
PY
ninja -C wasi bin/gen > /dev/null 2>&1 || true
cp native/bin/gen wasi/bin/gen; touch -d '+2 days' wasi/bin/gen
log "build (several minutes)"
ninja -C wasi -k 0 > wasi-build.log 2>&1 || true   # the final link by CMake does not know about wasm exceptions; we link below
test -f wasi/src/CMakeFiles/libresprite.dir/main/main.cpp.obj

# ---- link like the playground does (exnref libraries, canvas imports allowed to stay undefined) -----------------------------
log "link"
L=$W/share/wasi-sysroot/lib/wasm32-wasip1
LIBS=$(cd wasi && ninja -t commands bin/libresprite | tail -1 | grep -o '[^ ]*\.a' | awk '!s[$0]++' | tr '\n' ' ')
# The file formats register themselves from static initialisers, so the application's own libraries are linked whole.
KEEP="libapp-lib.a libbase-lib.a libcfg-lib.a libclip.a libcss-lib.a libdoc-lib.a libfilters-lib.a libfixmath-lib.a libflic-lib.a libgfx-lib.a librender-lib.a libshe.a libui-lib.a libundo.a libdelta.a"
KEEPP=""; for k in $KEEP; do KEEPP="$KEEPP lib/$k"; done
(cd wasi && $W/bin/wasm-ld -m wasm32 --export-dynamic --allow-undefined-file="$REPO/lib/wasm32-wasip1/libcanvas.imports" -z stack-size=8388608 \
  -L$L/eh -L$L/noeh -L$L $L/crt1-command.o src/CMakeFiles/libresprite.dir/main/main.cpp.obj \
  --whole-archive $KEEPP --no-whole-archive $LIBS $LIBS $P/lib/libraw.a -lc++ -lc++abi -lunwind -lsetjmp \
  -lwasi-emulated-signal -lwasi-emulated-process-clocks -lwasi-emulated-mman -lwasi-emulated-getpid -lc \
  $W/lib/clang/23/lib/wasm32-unknown-wasip1/libclang_rt.builtins.a -o bin/libresprite.wasm)

# ---- outputs -----------------------------------------------------------------------------------------------------------------
log "packaging"
xz -9e -T0 --check=crc32 -c wasi/bin/libresprite.wasm > "$OUT/libresprite.xz"
rm -rf datatmp && mkdir datatmp && cp -r wasi/bin/data datatmp/data
rm -f datatmp/data/fonts/font-jp.ttf datatmp/data/fonts/font-kr.ttf datatmp/data/fonts/font-zh.ttf   # CJK fonts: ~15 MB of the 24
(cd datatmp && tar --sort=name --owner=0 --group=0 --numeric-owner -cf ../libresprite-data.tar data)
xz -9e -T0 --check=crc32 -c libresprite-data.tar > "$OUT/libresprite-data.tar.xz"
ls -la "$OUT/libresprite.xz" "$OUT/libresprite-data.tar.xz"
