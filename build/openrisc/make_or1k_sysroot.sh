#!/bin/bash
# Packs what the page's experimental "Linux OpenRISC" target (experimental/targets_experimental.js) compiles and links with into
# sysroot-or1k-linux.tar, from a toolchain make_or1k_toolchain.sh built:
#   sysroots/or1k-linux/usr/include, usr/lib   musl 1.2.5's headers, libraries and start files
#   sysroots/or1k-linux/c++/                   libstdc++'s headers (include/c++/14.2.0)
#   sysroots/or1k-linux/gcc/include            GCC's own headers
#   sysroots/or1k-linux/gcc/lib                crtbeginT.o, crtend.o, libgcc.a, libstdc++.a, libatomic.a
#
# Usage: build/openrisc/make_or1k_sysroot.sh <toolchain prefix> <output dir>
set -euo pipefail
P=$(realpath "$1"); OUT=$(realpath -m "$2")
T=or1k-linux-musl; G=$P/lib/gcc/$T/14.2.0
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
R=$W/sysroots/or1k-linux
mkdir -p "$R/usr/lib" "$R/gcc/lib" "$OUT"
cp -rL "$P/sysroot/usr/include" "$R/usr/"
for f in crt1.o crti.o crtn.o libc.a libm.a libpthread.a libdl.a librt.a libcrypt.a libresolv.a libutil.a libxnet.a; do
  [ -e "$P/sysroot/usr/lib/$f" ] && cp -L "$P/sysroot/usr/lib/$f" "$R/usr/lib/"
done
cp -rL "$P/$T/include/c++/14.2.0" "$R/c++"
cp -rL "$G/include" "$R/gcc/"
cp "$G/crtbeginT.o" "$G/crtend.o" "$G/libgcc.a" "$P/$T/lib/libstdc++.a" "$P/$T/lib/libatomic.a" "$R/gcc/lib/"
# (without debug information, which is most of libstdc++.a)
for a in "$R"/usr/lib/*.a "$R"/gcc/lib/*.a; do "$P/bin/$T-strip" --strip-debug "$a"; done
(cd "$W" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner -cf "$OUT/sysroot-or1k-linux.tar" sysroots)
ls -la "$OUT/sysroot-or1k-linux.tar"
