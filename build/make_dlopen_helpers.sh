#!/bin/bash
# Builds the tiny "dlopen helper" programs that Cosmopolitan's cosmo_dlopen() needs on Linux, ready
# made, so that a machine without a C compiler can still load shared libraries.
#
# Why: the first time a Cosmopolitan program calls cosmo_dlopen() on Linux, libc compiles a 20-line C
# program (sdl3-cosmo/dlopen-helper.c, the HELPER text in libc/dlopen/dlopen.c) with the system's
# `cc` into $TMPDIR/.cosmo/dlopen-helper and loads it to get at the system's dlopen. Without `cc`
# (a fresh Ubuntu or WSL, a container) it fails with "dlopen() isn't supported on this platform".
# libSDL3.a (gen.py) puts these prebuilt helpers there when there is no `cc`.
#
# They are built without any C library at all: only the program's own code, a hand written _start
# and a stub library that names the few libc functions used, so one binary works with any glibc or
# musl version. Four helpers: glibc/musl x x86-64/ARM64.
#
# Usage: build/make_dlopen_helpers.sh <dir with Alpine roots x86_64/ and aarch64/ (for the headers)> <output dir>
set -euo pipefail
ROOTS=$(realpath "$1"); OUT=$(realpath -m "$2"); HERE=$(cd "$(dirname "$0")/sdl3-cosmo" && pwd)
CLANG=${CLANG:-clang-20}; STRIP=${LLVM_STRIP:-llvm-strip}
rm -rf "$OUT"; mkdir -p "$OUT"; W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
for arch in x86_64 aarch64; do
  case $arch in
    x86_64)  tgt=x86_64-linux-musl;  gld=/lib64/ld-linux-x86-64.so.2; mld=/lib/ld-musl-x86_64.so.1;  mso=libc.musl-x86_64.so.1;;
    aarch64) tgt=aarch64-linux-musl; gld=/lib/ld-linux-aarch64.so.1;   mld=/lib/ld-musl-aarch64.so.1; mso=libc.musl-aarch64.so.1;;
  esac
  $CLANG --target=$tgt -nostdinc -isystem "$ROOTS/$arch/usr/include" -isystem "$($CLANG -print-resource-dir)/include" \
    -Os -fPIC -fno-stack-protector -fno-asynchronous-unwind-tables -c "$HERE/dlopen-helper.c" -o "$W/main_$arch.o"
  for part in start stub; do $CLANG --target=$tgt -c "$HERE/helper/${part}_$arch.S" -o "$W/${part}_$arch.o"; done
  for flavor in glibc musl; do
    if [ $flavor = glibc ]; then so=libc.so.6; interp=$gld; else so=$mso; interp=$mld; fi
    mkdir -p "$W/$flavor-$arch"
    ld.lld -shared -soname $so -o "$W/$flavor-$arch/$so" "$W/stub_$arch.o"      # only names the symbols the helper imports
    ld.lld -pie -z execstack -z noseparate-code --dynamic-linker=$interp -o "$OUT/helper-$flavor-$arch" \
      "$W/start_$arch.o" "$W/main_$arch.o" -L"$W/$flavor-$arch" -l:$so
    $STRIP --strip-all "$OUT/helper-$flavor-$arch"
  done
done
ls -la "$OUT"
