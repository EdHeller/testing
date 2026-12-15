#!/bin/bash
# Builds a cross toolchain for OpenRISC 1000 Linux (or1k-linux-musl) on Linux, into <prefix>:
#   bin/or1k-linux-musl-gcc, -g++, -as, -ld and the rest   GCC 14.2 and GNU binutils 2.42
#   or1k-linux-musl/lib/libstdc++.a, lib/gcc/.../libgcc.a  static only (--disable-shared)
#   sysroot/                                                musl 1.2.5's headers and libc.a, crt1.o and the rest
# Programs are static ELF files for 32-bit big-endian OpenRISC; qemu-or1k (user mode) runs them on a PC.
#
# Usage: build/openrisc/make_or1k_toolchain.sh <work dir> [<prefix>]   (prefix default: out/or1k-tools)
#   Sources: GCC from gcc-mirror on GitHub, musl from a GitHub mirror (kraj/musl, tag v1.2.5), binutils 2.42 from Ubuntu's
#   source packages (apt-get source binutils; deb-src must be on), or BINUTILS=<binutils-2.42.tar.xz>.
# Needs: git, gcc, g++, make, flex, bison, texinfo, libgmp-dev, libmpfr-dev, libmpc-dev.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$HERE/../.." && pwd)
WORK=$(realpath -m "$1"); PREFIX=$(realpath -m "${2:-$REPO/out/or1k-tools}")
T=or1k-linux-musl; GCCV=14.2.0; S=$PREFIX/sysroot
J=${JOBS:-$(nproc)}
mkdir -p "$WORK" "$PREFIX/bin" "$S/usr"
export PATH="$PREFIX/bin:$PATH"
cd "$WORK"
[ -d gcc-$GCCV ] || git clone -q --depth 1 -b releases/gcc-$GCCV https://github.com/gcc-mirror/gcc.git gcc-$GCCV
[ -d musl ] || git clone -q --depth 1 -b v1.2.5 https://github.com/kraj/musl.git musl
if [ ! -d binutils-2.42 ]; then
  if [ -z "${BINUTILS:-}" ]; then apt-get source -qq --download-only binutils >/dev/null 2>&1; BINUTILS=$(ls binutils_2.42.orig.tar.*); fi
  tar xf "$BINUTILS"
fi

# binutils
if [ ! -x "$PREFIX/bin/$T-ld" ]; then
  rm -rf bb; mkdir bb
  (cd bb && ../binutils-2.42/configure --target=$T --prefix="$PREFIX" --with-sysroot="$S" --disable-nls --disable-werror \
     --disable-gdb --disable-gdbserver --disable-sim --disable-gprofng --disable-multilib > configure.log \
   && make -j"$J" > make.log 2>&1 && make install > install.log 2>&1)
fi

# musl's headers, then GCC's compilers and libgcc, then musl, then libstdc++
make -s -C musl ARCH=or1k prefix=/usr DESTDIR="$S" install-headers
if [ ! -x "$PREFIX/bin/$T-gcc" ]; then
  rm -rf gb; mkdir gb
  (cd gb && "../gcc-$GCCV/configure" --target=$T --prefix="$PREFIX" --with-sysroot="$S" --enable-languages=c,c++ \
     --disable-multilib --disable-nls --disable-shared --disable-libssp --disable-libgomp --disable-libquadmath \
     --disable-libatomic --disable-libitm --disable-libsanitizer --disable-libvtv --disable-bootstrap --disable-libmudflap \
     --enable-tls --enable-__cxa_atexit --enable-libstdcxx-time --with-native-system-header-dir=/usr/include > configure.log \
   && make -j"$J" all-gcc > all-gcc.log 2>&1 && make install-gcc > install-gcc.log 2>&1 \
   && make -j"$J" all-target-libgcc > libgcc.log 2>&1 && make install-target-libgcc >> libgcc.log 2>&1)
fi
if [ ! -f "$S/usr/lib/libc.a" ]; then
  rm -rf mb; mkdir mb
  (cd mb && ../musl/configure --target=$T --prefix=/usr --disable-shared CC="$T-gcc" CFLAGS="-O2" > configure.log \
   && make -j"$J" > make.log 2>&1 && make DESTDIR="$S" install > install.log 2>&1)
fi
(cd gb && make -j"$J" all-target-libstdc++-v3 > libstdc++.log 2>&1 && make install-target-libstdc++-v3 >> libstdc++.log 2>&1)
# libatomic, for 8-byte atomics (OpenRISC has 4-byte ones only), built on its own: the top-level configure above has it off
rm -rf la; mkdir la
(cd la && "../gcc-$GCCV/libatomic/configure" --host=$T --build=x86_64-pc-linux-gnu --prefix="$PREFIX" --disable-shared \
   --enable-static --disable-multilib CC="$T-gcc" CFLAGS=-O2 > configure.log 2>&1 && make -j"$J" > make.log 2>&1 \
   && cp .libs/libatomic.a "$PREFIX/$T/lib/")
echo "OpenRISC toolchain in $PREFIX"
