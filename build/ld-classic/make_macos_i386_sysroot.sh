#!/bin/bash
# Packs the lib/ folder make_macos_i386.sh made into sysroot-macos-i386.tar (sysroots/macos-i386/lib/...), for the page's
# experimental "Mac OS X 10.4+ Intel 32-bit" target (experimental/targets_experimental.js). Its C headers are those of the
# macos-headers sysroot, which the page already has. The libSystem.dylib links become copies (the page unpacks no links).
#
# Usage: build/ld-classic/make_macos_i386_sysroot.sh <make_macos_i386.sh's output dir> <output dir>
set -euo pipefail
IN=$(realpath "$1"); OUT=$(realpath -m "$2")
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
mkdir -p "$W/sysroots/macos-i386" "$OUT"
cp -rL "$IN/lib" "$W/sysroots/macos-i386/"
(cd "$W" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner -cf "$OUT/sysroot-macos-i386.tar" sysroots)
ls -la "$OUT/sysroot-macos-i386.tar"
