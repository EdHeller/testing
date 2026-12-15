#!/bin/bash
# Builds a cross toolchain for PowerPC Mac OS X 10.3 and 10.4 on Linux, into <prefix>:
#   bin/powerpc-apple-darwin8-gcc, -g++   GCC 14.2, C and C++
#   bin/powerpc-apple-darwin8-as          Apple's assembler (cctools-port 921)
#   bin/powerpc-apple-darwin8-ld          ld-wrapper.sh, which runs the classic cctools ld (-ld.classic, from
#                                         build/ld-classic/make_ld_classic.sh) with the flags GCC's driver passes
#   bin/powerpc-apple-darwin8-ranlib      Apple's ranlib: the classic ld can't read llvm-ar's index for big-endian
#   bin/powerpc-apple-darwin8-ar          llvm-ar in Darwin format
#   lib/gcc/.../libgcc.a, libgcc_eh.a, libef_ppc.a (saveGPR/restGPR and the rest, which GCC calls on Darwin),
#                                         libemutls_w.a
#   powerpc-apple-darwin8/lib/libstdc++.a and include/c++/14.2.0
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

# the classic ld (this also fetches cctools-port into ld-work), behind ld-wrapper.sh
[ -x "$PREFIX/bin/$T-ld.classic" ] || "$REPO/build/ld-classic/make_ld_classic.sh" "$WORK/ld-work" "$PREFIX/bin/$T-ld.classic"
cp "$HERE/ld-wrapper.sh" "$PREFIX/bin/$T-ld"; chmod +x "$PREFIX/bin/$T-ld"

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
cp "$WORK/ld-work/cctools-921/include/mach-o/getsect.h" "$S/usr/include/mach-o/"

# GCC: the compilers, then the libgcc archives. The whole of libgcc wants shared-library pieces (libgcc_ehs.dylib,
# emutls_s.o) that a build with --disable-shared does not make, so the target libraries are built with
# -o all-target-libgcc. -msymbol-stubs: the classic ld takes no external relocations in __text.
if [ ! -x "$PREFIX/bin/$T-gcc" ]; then
rm -rf gccb; mkdir gccb
(cd gccb && "../gcc-$GCCV/configure" --target=$T --prefix="$PREFIX" --with-sysroot="$S" --enable-languages=c,c++ \
   --disable-multilib --disable-nls --disable-shared --disable-libssp --disable-libgomp --disable-libquadmath \
   --disable-libatomic --disable-libitm --disable-libsanitizer --disable-libvtv --disable-bootstrap \
   --with-as="$PREFIX/bin/$T-as" --with-ld="$PREFIX/bin/$T-ld" > configure.log \
 && make -j"$J" all-gcc > all-gcc.log 2>&1 && make install-gcc > install-gcc.log 2>&1)
fi
(cd gccb && make -j"$J" configure-target-libgcc > libgcc.log 2>&1 \
 && make -j"$J" -C $T/libgcc CFLAGS='-g -O2 -msymbol-stubs' libgcc.a libgcc_eh.a libef_ppc.a emutls.o \
      gthr-default.h unwind.h >> libgcc.log 2>&1)
GL=$PREFIX/lib/gcc/$T/$GCCV
"$LLVM_AR" --format=darwin rc gccb/$T/libgcc/libemutls_w.a gccb/$T/libgcc/emutls.o   # the driver links -lemutls_w
for a in libgcc.a libgcc_eh.a libef_ppc.a libemutls_w.a; do
  cp "gccb/$T/libgcc/$a" "$GL/$a"; "$PREFIX/bin/$T-ranlib" "$GL/$a" 2>/dev/null
  cp "$GL/$a" gccb/gcc/   # where the target libraries' build links from
done
for h in gthr-default.h unwind.h; do cp -L "gccb/$T/libgcc/$h" "$GL/include/"; cp -L "gccb/$T/libgcc/$h" gccb/gcc/include/; done

# crt1, dyld and libSystem stubs, and the sysroot's /usr/lib for the libraries' configure tests: crt1.o, libSystem for
# 10.3, and libSystemStubs.a and libmx.a, which the driver names, as empty placeholders
"$HERE/make_ppc_runtime.sh" "$PREFIX" "$WORK/Csu" "$WORK/rt" > /dev/null
mkdir -p "$S/usr/lib"
cp "$PREFIX/ppc-runtime/crt1.10.3.o" "$S/usr/lib/crt1.o"; cp -L "$PREFIX/ppc-runtime/10.3/"* "$S/usr/lib/"
for l in SystemStubs mx; do
  echo "int __lib${l}_placeholder;" | "$PREFIX/bin/$T-gcc" -c -x c - -o "$WORK/rt/$l.o"
  rm -f "$S/usr/lib/lib$l.a"; "$PREFIX/bin/$T-ar" rc "$S/usr/lib/lib$l.a" "$WORK/rt/$l.o"; "$PREFIX/bin/$T-ranlib" "$S/usr/lib/lib$l.a"
done

# libstdc++, built as programs for 10.3 are. Its configure links tests with -shared-libgcc, which wants crt2.o, crt3_2.o and
# libgcc_s.1.1 (a shared libgcc's pieces): placeholders in GCC's build directory (not the installed toolchain) stand in.
for o in crt2 crt3_2; do "$PREFIX/bin/$T-gcc" -c -x c /dev/null -o gccb/gcc/$o.o; done
cp "$S/usr/lib/libSystemStubs.a" gccb/gcc/libgcc_s.1.1.a
rm -rf gccb/$T/libstdc++-v3
F="-O2 -mmacosx-version-min=10.3 -D__DARWIN_UNIX03=0 -mlong-double-64 -msymbol-stubs -mcpu=750"
# The stub libSystem has a current libSystem's names, so configure would find functions that 10.3 lacks; a program would
# crash calling them. These are left out: aligned_alloc (10.15), posix_memalign (10.6), timespec_get (10.15), uselocale
# (10.4), strnlen (10.7), sockatmark, arc4random (random_device reads /dev/urandom instead), getentropy (10.12), and
# openat, fdopendir, unlinkat, fchmodat (10.10) and utimensat (10.13), which std::filesystem does without.
export ac_cv_func_aligned_alloc=no ac_cv_func_posix_memalign=no ac_cv_func_timespec_get=no ac_cv_func_uselocale=no \
  ac_cv_have_decl_strnlen=no ac_cv_func_sockatmark=no glibcxx_cv_arc4random=no glibcxx_cv_getentropy=no \
  glibcxx_cv_openat=no glibcxx_cv_fdopendir=no glibcxx_cv_unlinkat=no glibcxx_cv_fchmodat=no glibcxx_cv_utimensat=no
for step in configure all install; do
  (cd gccb && make -o all-target-libgcc -o install-target-libgcc -j"$J" CFLAGS_FOR_TARGET="$F" CXXFLAGS_FOR_TARGET="$F" \
     $step-target-libstdc++-v3 >> libstdc++.log 2>&1)
done
echo "PowerPC toolchain in $PREFIX"
