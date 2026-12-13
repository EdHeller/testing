#!/bin/bash
# Packs the macOS sysroot tarballs from the output of make_macos_headers.py and
# make_macos_runtimes.sh:
#   sysroot-macos-headers.tar  Apple's C headers + libc++ headers (shared)
#   sysroot-macos-x86_64.tar   libc++/libc++abi (static) + a libSystem stub
#   sysroot-macos-arm64.tar    same for Apple silicon
#
# Usage: build/make_macos_sysroots.sh <apple projects dir> <header sysroot> <runtimes dir> <output dir>
set -euo pipefail

PROJECTS=$(realpath "$1")
HEADERS=$(realpath "$2")
RT=$(realpath "$3")
OUT=$(realpath -m "$4")
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$OUT"

pack() {  # <name>
  local name=$1 long
  long=$(cd "$STAGE" && find "sysroots/$name" | awk 'length($0) > 99' | head -3)
  if [ -n "$long" ]; then echo "paths too long:"; echo "$long"; exit 1; fi
  (cd "$STAGE" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
      --hard-dereference -cf "$OUT/sysroot-$name.tar" "sysroots/$name")
  echo "$name: $(du -h "$OUT/sysroot-$name.tar" | cut -f1), $(tar tf "$OUT/sysroot-$name.tar" | wc -l) entries"
}

# Headers: Apple's C library headers (APSL 2.0) and LLVM's libc++ headers.
dest=$STAGE/sysroots/macos-headers
mkdir -p "$dest/usr/include"
cp -r "$HEADERS/usr/include/." "$dest/usr/include/"
mkdir -p "$dest/usr/include/c++"
cp -r "$RT/x86_64/include/c++/v1" "$dest/usr/include/c++/v1"
rm -rf "$dest/usr/include/c++/v1/__cxx03"
cp "$HEADERS/HEADER_SOURCES.txt" "$dest/HEADER_SOURCES.txt"
cp "$PROJECTS/Libc/APPLE_LICENSE" "$dest/APPLE_LICENSE"
pack macos-headers

# Per architecture: the C++ runtime, and a stub libSystem to link against. The
# real libSystem is part of macOS; the stub only tells the linker to record the
# dependency on it. Everything else is resolved when the program starts.
for arch in x86_64 arm64; do
  dest=$STAGE/sysroots/macos-$arch/usr/lib
  mkdir -p "$dest"
  cp "$RT/$arch/lib/libc++.a" "$RT/$arch/lib/libc++abi.a" "$dest/"
  cat > "$dest/libSystem.tbd" <<TBD
--- !tapi-tbd
tbd-version: 4
targets: [ x86_64-macos, arm64-macos ]
install-name: '/usr/lib/libSystem.B.dylib'
current-version: 1351
exports:
  - targets: [ x86_64-macos, arm64-macos ]
    symbols: [ dyld_stub_binder ]
...
TBD
  pack macos-$arch
done
