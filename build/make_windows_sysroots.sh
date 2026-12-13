#!/bin/bash
# Builds the Windows sysroot tarballs (mingw-w64 C runtime and headers, libc++,
# libunwind, compiler-rt builtins, and import libraries) from an llvm-mingw
# release (https://github.com/mstorsjo/llvm-mingw, UCRT flavor).
#
# Usage: build/make_windows_sysroots.sh <llvm-mingw .tar.xz> <work dir> <output dir>
# Output: sysroot-mingw-headers.tar (shared), sysroot-windows-x86_64.tar and
# sysroot-windows-aarch64.tar. Each unpacks under sysroots/<name>/.
set -euo pipefail

TARBALL=$(realpath "$1")
WORK=$(realpath -m "$2")
OUT=$(realpath -m "$3")

mkdir -p "$OUT"
rm -rf "$WORK"; mkdir -p "$WORK/root"
tar xJf "$TARBALL" -C "$WORK/root" --strip-components=1 \
  --wildcards '*/generic-w64-mingw32/*' '*/x86_64-w64-mingw32/lib/*' \
  '*/aarch64-w64-mingw32/lib/*' '*/lib/clang/*/lib/windows/*'
ROOT=$WORK/root

pack() {  # <name> <dir containing the content>
  local name=$1 dir=$2
  local long
  long=$(cd "$WORK/stage" && find "sysroots/$name" | awk 'length($0) > 99' | head -3)
  if [ -n "$long" ]; then echo "paths too long:"; echo "$long"; exit 1; fi
  (cd "$WORK/stage" && tar --format=gnu --sort=name --owner=0 --group=0 \
      --numeric-owner --hard-dereference -cf "$OUT/sysroot-$name.tar" "sysroots/$name")
  echo "$name: $(du -h "$OUT/sysroot-$name.tar" | cut -f1), $(tar tf "$OUT/sysroot-$name.tar" | wc -l) entries"
}

# Headers are the same for every architecture.
mkdir -p "$WORK/stage/sysroots/mingw-headers"
cp -r "$ROOT/generic-w64-mingw32/include" "$WORK/stage/sysroots/mingw-headers/"
rm -rf "$WORK/stage/sysroots/mingw-headers/include/c++/v1/__cxx03"
pack mingw-headers x

LIBS="libc++.a libc++abi.a libunwind.a libmingw32.a libmingwex.a libmoldname.a
      libucrt.a libucrtbase.a libadvapi32.a libshell32.a libuser32.a libkernel32.a
      libntdll.a libws2_32.a libbcrypt.a libole32.a liboleaut32.a libgdi32.a
      libcomdlg32.a libcomctl32.a libwinmm.a libshlwapi.a libpsapi.a libuserenv.a
      libversion.a libsynchronization.a libmswsock.a libcrypt32.a libiphlpapi.a
      libsecur32.a libsetupapi.a libimm32.a libdbghelp.a librpcrt4.a libuuid.a
      libwinpthread.a"
for line in x86_64:x86_64 aarch64:aarch64; do
  IFS=: read -r id arch <<<"$line"
  dest="$WORK/stage/sysroots/windows-$id"
  rm -rf "$dest"; mkdir -p "$dest/lib" "$dest/rt"
  for f in crt2.o crtbegin.o crtend.o $LIBS; do
    cp "$ROOT/$arch-w64-mingw32/lib/$f" "$dest/lib/"
  done
  cp "$ROOT"/lib/clang/*/lib/windows/libclang_rt.builtins-$arch.a "$dest/rt/libclang_rt.builtins.a"
  pack "windows-$id" x
done
