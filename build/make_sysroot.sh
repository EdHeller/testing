#!/bin/bash
# Assembles sysroot.tar (the C/C++ headers and libraries that the in-browser
# clang/lld see) from a wasi-sdk release, plus the canvas headers in this repo.
#
# Usage: build/make_sysroot.sh /path/to/wasi-sdk [output.tar]
#
# The tar is read by the small Tar class in shared.js, so it must be GNU format,
# contain only regular files and directories, and have names < 100 chars.
set -euo pipefail

SDK=$(realpath "$1")
REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT=$(realpath -m "${2:-$REPO/sysroot.tar}")
SYSROOT=$SDK/share/wasi-sysroot
CLANG_VER=$(ls "$SDK/lib/clang" | sort -n | tail -1)
TRIPLE=wasm32-wasip1

STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$STAGE/include" "$STAGE/lib/$TRIPLE/noeh" "$STAGE/lib/clang/$CLANG_VER/lib/wasm32-unknown-wasip1"

# C headers + libc++ headers (no-exceptions flavor; skip the C++03 copy). The tar keeps one layout, the one shared.js reads:
# include/<triple>/ for the C headers and include/<triple>/noeh/c++/v1 for libc++. wasi-sdk 34 and older ship it so; from
# wasi-sdk 35 the headers every target shares are in include/ (libc++ in include/c++/v1) and include/<triple>/ only has the
# target's own, so those are merged here.
mkdir -p "$STAGE/include/$TRIPLE"
if [ -f "$SYSROOT/include/stdio.h" ]; then
  for f in "$SYSROOT/include/"*; do
    case "$(basename "$f")" in wasm32-*|c++) ;; *) cp -rL "$f" "$STAGE/include/$TRIPLE/" ;; esac
  done
  mkdir -p "$STAGE/include/$TRIPLE/noeh/c++"
  cp -rL "$SYSROOT/include/c++/v1" "$STAGE/include/$TRIPLE/noeh/c++/"
fi
cp -rL "$SYSROOT/include/$TRIPLE/." "$STAGE/include/$TRIPLE/"
rm -rf "$STAGE/include/$TRIPLE/eh"
find "$STAGE/include" -name __cxx03 -prune -exec rm -rf {} +

# libc, crt, and the no-exceptions libc++/libc++abi.
for f in crt1-command.o libc.a libm.a libc-printscan-long-double.a \
         libc-printscan-no-floating-point.a libwasi-emulated-getpid.a \
         libwasi-emulated-mman.a libwasi-emulated-process-clocks.a \
         libwasi-emulated-signal.a; do
  cp "$SYSROOT/lib/$TRIPLE/$f" "$STAGE/lib/$TRIPLE/"
done
cp "$SYSROOT/lib/$TRIPLE/noeh/"{libc++.a,libc++abi.a} "$STAGE/lib/$TRIPLE/noeh/"
# setjmp/longjmp (needs the exception handling flavour, see below), dlopen stubs, and the empty libraries that build scripts name with -l
# (-lpthread -lrt -lutil ...): without them such a link fails with "unable to find library".
for f in libsetjmp.a libdl.a libcrypt.a libpthread.a libresolv.a librt.a libutil.a libxnet.a crt1-reactor.o; do
  cp "$SYSROOT/lib/$TRIPLE/$f" "$STAGE/lib/$TRIPLE/"
done

# clang's builtin headers + compiler-rt builtins.
cp -r "$SDK/lib/clang/$CLANG_VER/include" "$STAGE/lib/clang/$CLANG_VER/"
cp "$SDK/lib/clang/$CLANG_VER/lib/wasm32-unknown-wasip1/libclang_rt.builtins.a" \
   "$STAGE/lib/clang/$CLANG_VER/lib/wasm32-unknown-wasip1/"

# Canvas support (see shared.js).
cp "$REPO/include/canvas.h" "$REPO/include/canvas_main.h" "$STAGE/include/"
cp "$REPO/lib/$TRIPLE/libcanvas.imports" "$STAGE/lib/$TRIPLE/"

# Longest path check: the Tar reader does not support long names.
LONG=$(cd "$STAGE" && find . -mindepth 1 | sed 's|^\./||' | awk 'length($0) > 99')
if [ -n "$LONG" ]; then echo "paths too long for tar reader:"; echo "$LONG"; exit 1; fi

(cd "$STAGE" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
    --hard-dereference -cf "$OUT" include lib)
echo "wrote $OUT ($(du -h "$OUT" | cut -f1), $(tar tf "$OUT" | wc -l) entries)"

# The C++ exception handling flavor (libc++, libc++abi and libunwind built for
# WebAssembly exceptions) is a separate, optional download. It unpacks into the
# same layout, next to the no-exceptions files.
EH_OUT=$(dirname "$OUT")/sysroot-wasi-eh.tar
EH_STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE" "$EH_STAGE"' EXIT
mkdir -p "$EH_STAGE/include/$TRIPLE" "$EH_STAGE/lib/$TRIPLE/eh"
cp -rL "$SYSROOT/include/$TRIPLE/eh" "$EH_STAGE/include/$TRIPLE/"
if [ ! -d "$SYSROOT/include/$TRIPLE/eh/c++" ]; then   # (wasi-sdk 35 and newer: one libc++ header tree for both flavours, see above)
  mkdir -p "$EH_STAGE/include/$TRIPLE/eh/c++"
  cp -rL "$SYSROOT/include/c++/v1" "$EH_STAGE/include/$TRIPLE/eh/c++/"
fi
find "$EH_STAGE/include" -name __cxx03 -prune -exec rm -rf {} +
cp "$SYSROOT/lib/$TRIPLE/eh/"{libc++.a,libc++abi.a,libunwind.a} "$EH_STAGE/lib/$TRIPLE/eh/"
(cd "$EH_STAGE" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
    --hard-dereference -cf "$EH_OUT" include lib)
echo "wrote $EH_OUT ($(du -h "$EH_OUT" | cut -f1), $(tar tf "$EH_OUT" | wc -l) entries)"
