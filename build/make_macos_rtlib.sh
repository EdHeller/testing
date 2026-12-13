#!/bin/bash
# Builds libclang_rt.osx.a (just compiler-rt's os_version_check.c, which provides
# ___isPlatformVersionAtLeast, used by __builtin_available and @available when a
# program is built for an older macOS than the code assumes). A macOS SDK is
# needed only to compile it (for <dispatch/dispatch.h>); the result is LLVM code and
# contains nothing from the SDK.
#
# Usage: build/make_macos_rtlib.sh <llvm-project> <MacOSX.sdk dir> <work dir> <output dir>
# Output: sysroot-macos-rt-x86_64.tar and sysroot-macos-rt-arm64.tar (unpack into sysroots/macos-<arch>)
set -euo pipefail
LLVM=$(realpath "$1"); SDK=$(realpath "$2"); WORK=$(realpath -m "$3"); OUT=$(realpath -m "$4")
CLANG=${CLANG:-clang-20}; AR=${AR:-llvm-ar-20}
mkdir -p "$WORK" "$OUT"
for line in x86_64:10.13 arm64:11.0; do
  arch=${line%%:*}; min=${line##*:}
  d=$WORK/stage-$arch/sysroots/macos-$arch/usr/lib; rm -rf "$WORK/stage-$arch"; mkdir -p "$d"
  $CLANG --target=$arch-apple-macosx$min.0 -isysroot "$SDK" -fdefine-target-os-macros -Os \
    -c "$LLVM/compiler-rt/lib/builtins/os_version_check.c" -o "$WORK/os_version_check-$arch.o"
  $AR rcs "$d/libclang_rt.osx.a" "$WORK/os_version_check-$arch.o"
  (cd "$WORK/stage-$arch" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
      -cf "$OUT/sysroot-macos-rt-$arch.tar" sysroots)
  echo "macos-rt-$arch: $(du -h "$OUT/sysroot-macos-rt-$arch.tar" | cut -f1)"
done
