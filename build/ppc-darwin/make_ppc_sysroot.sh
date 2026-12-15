#!/bin/bash
# Packs what the page's PowerPC Mac targets (experimental/targets_experimental.js) compile and link with into
# sysroot-ppc-darwin.tar, from a toolchain make_ppc_toolchain.sh built:
#   sysroots/ppc-darwin/usr/include          the C headers (make_ppc_headers.py's sysroot)
#   sysroots/ppc-darwin/gcc/include, gcc/include-fixed   GCC's own headers
#   sysroots/ppc-darwin/c++/                 libstdc++'s headers (include/c++/14.2.0)
#   sysroots/ppc-darwin/lib/                 crt1.10.3.o, crt1.10.4.o, dyld, 10.3/ and 10.4/ (the libSystem stubs),
#                                            libppc_compat.a, libgcc.a, libef_ppc.a, libstdc++.a
#
# Usage: build/ppc-darwin/make_ppc_sysroot.sh <toolchain prefix> <output dir>
set -euo pipefail
P=$(realpath "$1"); OUT=$(realpath -m "$2")
T=powerpc-apple-darwin8; G=$P/lib/gcc/$T/14.2.0
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
R=$W/sysroots/ppc-darwin
mkdir -p "$R/usr" "$R/gcc" "$R/lib" "$OUT"
cp -rL "$P/sysroot/usr/include" "$R/usr/"
cp -rL "$G/include" "$G/include-fixed" "$R/gcc/"
cp -rL "$P/$T/include/c++/14.2.0" "$R/c++"
RT=$P/ppc-runtime
cp "$RT"/crt1.10.3.o "$RT"/crt1.10.4.o "$RT"/dyld "$RT"/libppc_compat.a "$R/lib/"
for v in 10.3 10.4; do mkdir -p "$R/lib/$v"; cp -L "$RT/$v/libSystem.B.dylib" "$R/lib/$v/"; cp -L "$RT/$v/libSystem.B.dylib" "$R/lib/$v/libSystem.dylib"; done
cp "$G/libgcc.a" "$G/libef_ppc.a" "$P/$T/lib/libstdc++.a" "$R/lib/"
(cd "$W" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner -cf "$OUT/sysroot-ppc-darwin.tar" sysroots)
ls -la "$OUT/sysroot-ppc-darwin.tar"
