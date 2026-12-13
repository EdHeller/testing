#!/bin/bash
# Builds one sysroot tarball per Linux architecture, each with musl libc, libc++,
# libc++abi, libunwind and compiler-rt's builtins, from Alpine Linux packages.
#
# Usage: [LLVM_STRIP=/path/to/llvm-strip] build/make_linux_sysroots.sh <work dir> <output dir>
# Output: <output dir>/sysroot-linux-<id>.tar for each architecture. Each
# unpacks under sysroots/<id>/ (see targets_worker.js).
set -euo pipefail

WORK=$(realpath -m "$1")
OUT=$(realpath -m "$2")
ALPINE=https://dl-cdn.alpinelinux.org/alpine/v3.24/main
MUSL=1.2.6-r3
LLVM=22.1.3-r0

mkdir -p "$WORK/dl" "$WORK/stage" "$OUT"

# id  alpine-arch  compiler-rt-dir  compiler-rt-arch-suffix
ARCHS="x86_64:x86_64:x86_64-alpine-linux-musl:x86_64
i386:x86:i586-alpine-linux-musl:i386
aarch64:aarch64:aarch64-alpine-linux-musl:aarch64
arm:armv7:armv7-alpine-linux-musleabihf:armhf
riscv64:riscv64:riscv64-alpine-linux-musl:riscv64"

for line in $ARCHS; do
  IFS=: read -r id arch rtdir rtarch <<<"$line"
  src="$WORK/dl/$arch"
  root="$WORK/root/$arch"
  mkdir -p "$src"
  rm -rf "$root"; mkdir -p "$root"
  for pkg in musl-dev-$MUSL libc++-dev-$LLVM libc++-static-$LLVM \
             llvm-libunwind-static-$LLVM compiler-rt-$LLVM; do
    [ -s "$src/$pkg.apk" ] || curl -sSfL -o "$src/$pkg.apk" "$ALPINE/$arch/$pkg.apk"
    tar xzf "$src/$pkg.apk" -C "$root" 2>/dev/null || true  # apk signature noise
  done

  dest="$WORK/stage/sysroots/linux-$id"
  rm -rf "$dest"; mkdir -p "$dest/usr/lib" "$dest/rt"
  cp -r "$root/usr/include" "$dest/usr/"
  rm -rf "$dest/usr/include/c++/v1/__cxx03"   # only needed for -std=c++03
  for f in crt1.o rcrt1.o Scrt1.o crti.o crtn.o libc.a libm.a libdl.a libpthread.a librt.a \
           libutil.a libresolv.a libcrypt.a libxnet.a libssp_nonshared.a \
           libc++.a libc++abi.a libunwind.a; do
    cp "$root/usr/lib/$f" "$dest/usr/lib/"
  done
  rtsrc="$root/usr/lib/llvm22/lib/clang/22/lib/$rtdir"
  cp "$rtsrc/libclang_rt.builtins-$rtarch.a" "$dest/rt/libclang_rt.builtins.a"
  cp "$rtsrc/clang_rt.crtbegin-$rtarch.o" "$dest/rt/crtbegin.o"
  cp "$rtsrc/clang_rt.crtend-$rtarch.o" "$dest/rt/crtend.o"

  # Drop debug info: some of it is zlib-compressed, which our lld can't read,
  # and it's dead weight here anyway.
  find "$dest" \( -name '*.a' -o -name '*.o' \) -print0 |
      xargs -0 "${LLVM_STRIP:-llvm-strip}" --strip-debug

  # The Tar reader in shared.js can't handle names over 100 characters.
  long=$(cd "$WORK/stage" && find "sysroots/linux-$id" | awk 'length($0) > 99' | head -3)
  if [ -n "$long" ]; then echo "paths too long:"; echo "$long"; exit 1; fi
  (cd "$WORK/stage" && tar --format=gnu --sort=name --owner=0 --group=0 \
      --numeric-owner --hard-dereference -cf "$OUT/sysroot-linux-$id.tar" "sysroots/linux-$id")
  echo "$id: $(du -h "$OUT/sysroot-linux-$id.tar" | cut -f1), $(tar tf "$OUT/sysroot-linux-$id.tar" | wc -l) entries"
done
