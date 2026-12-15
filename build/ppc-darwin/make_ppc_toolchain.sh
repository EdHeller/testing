#!/bin/bash
# Builds a cross toolchain for PowerPC Mac OS X 10.3 and 10.4 on Linux, into <prefix>:
#   bin/powerpc-apple-darwin8-gcc, -g++   GCC 14.2 (C and C++ compilers; libstdc++ is not built yet)
#   bin/powerpc-apple-darwin8-as          Apple's assembler (cctools-port 921)
#   bin/powerpc-apple-darwin8-ld          the classic cctools ld (build/ld-classic/make_ld_classic.sh)
#   bin/powerpc-apple-darwin8-ranlib      Apple's ranlib: the classic ld can't read llvm-ar's index for big-endian
#   bin/powerpc-apple-darwin8-ar          llvm-ar in Darwin format
#   lib/gcc/.../libgcc.a, libgcc_eh.a, libef_ppc.a (saveGPR/restGPR and the rest, which GCC calls on Darwin)
#   ppc-runtime/                          crt1, dyld and libSystem stubs (make_ppc_runtime.sh)
# and a sysroot (<prefix>/sysroot): the current macOS headers of sysroot-macos-headers.tar.xz with PowerPC's pieces
# from xnu-1228.15.4 (make_ppc_headers.py).
#
# Usage: build/ppc-darwin/make_ppc_toolchain.sh <work dir> [<prefix>]   (prefix default: out/ppc-tools)
# Needs: git, clang, the 32-bit C library (for the classic ld), GCC's build needs (gcc, g++, make, flex, bison,
# libgmp-dev, libmpfr-dev, libmpc-dev), genisoimage (for make_test_iso.sh), llvm-ar.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
WORK=$(realpath -m "$1"); PREFIX=$(realpath -m "${2:-$REPO/out/ppc-tools}")
T=powerpc-apple-darwin8; GCCV=14.2.0
LLVM_AR=${LLVM_AR:-$(command -v llvm-ar || command -v llvm-ar-20)}
J=${JOBS:-$(nproc)}
mkdir -p "$WORK" "$PREFIX/bin"
export PATH="$PREFIX/bin:$PATH"   # libgcc's build calls powerpc-apple-darwin8-ar and the rest by name
cd "$WORK"
[ -d gcc-$GCCV ] || git clone -q --depth 1 -b releases/gcc-$GCCV https://github.com/gcc-mirror/gcc.git gcc-$GCCV
[ -d xnu-1228 ] || git clone -q --depth 1 -b xnu-1228.15.4 https://github.com/apple-oss-distributions/xnu.git xnu-1228
[ -d Csu ] || git clone -q --depth 1 -b Csu-79 https://github.com/apple-oss-distributions/Csu.git Csu

# the classic ld (this also fetches cctools-port into ld-work)
[ -x "$PREFIX/bin/$T-ld" ] || "$REPO/build/ld-classic/make_ld_classic.sh" "$WORK/ld-work" "$PREFIX/bin/$T-ld"

# as and ranlib from cctools-port
if [ ! -x "$PREFIX/bin/$T-as" ] || [ ! -x "$PREFIX/bin/$T-ranlib" ]; then
  rm -rf cctb; mkdir cctb
  (cd cctb && "$WORK/ld-work/cctools-port/cctools/configure" -q --target=$T --prefix="$PREFIX" \
     && make -s -j"$J" -C libstuff && make -s -j"$J" -C as && make -s -C as install && make -s -j"$J" -C misc)
  cp cctb/misc/ranlib "$PREFIX/bin/$T-ranlib"
fi
printf '#!/bin/sh\nexec %s --format=darwin "$@"\n' "$LLVM_AR" > "$PREFIX/bin/$T-ar"; chmod +x "$PREFIX/bin/$T-ar"

# the sysroot
S=$PREFIX/sysroot; rm -rf "$S"; mkdir -p "$S"
tar xf "$REPO/sysroot-macos-headers.tar.xz" -C "$S"
mv "$S"/sysroots/macos-headers/* "$S"/; rm -rf "$S/sysroots" "$S/usr/include/c++"
python3 "$HERE/make_ppc_headers.py" "$WORK/xnu-1228" "$S/usr/include" > /dev/null

# GCC: the compilers, then the libgcc archives (the whole of libgcc wants shared-library pieces, emutls_s.o, that a
# build with --disable-shared does not make)
if [ ! -x "$PREFIX/bin/$T-gcc" ]; then
rm -rf gccb; mkdir gccb
(cd gccb && "../gcc-$GCCV/configure" --target=$T --prefix="$PREFIX" --with-sysroot="$S" --enable-languages=c,c++ \
   --disable-multilib --disable-nls --disable-shared --disable-libssp --disable-libgomp --disable-libquadmath \
   --disable-libatomic --disable-libitm --disable-libsanitizer --disable-libvtv --disable-bootstrap \
   --with-as="$PREFIX/bin/$T-as" --with-ld="$PREFIX/bin/$T-ld" > configure.log \
 && make -j"$J" all-gcc > all-gcc.log 2>&1 && make install-gcc > install-gcc.log 2>&1)
fi
(cd gccb && make -j"$J" configure-target-libgcc > libgcc.log 2>&1 \
 && make -j"$J" -C $T/libgcc libgcc.a libgcc_eh.a libef_ppc.a >> libgcc.log 2>&1)
GL=$PREFIX/lib/gcc/$T/$GCCV
for a in libgcc.a libgcc_eh.a libef_ppc.a; do
  cp "gccb/$T/libgcc/$a" "$GL/$a"; "$PREFIX/bin/$T-ranlib" "$GL/$a" 2>/dev/null
done

# crt1, dyld and libSystem stubs
"$HERE/make_ppc_runtime.sh" "$PREFIX" "$WORK/Csu" "$WORK/rt"
echo "PowerPC toolchain in $PREFIX"
