#!/bin/bash
# Builds sysroot-macos-legacy-x86_64.tar: the libraries of the "macOS Intel, OS X 10.8+" target (C and C++, no SDL), and with
# MIN=10.6 sysroot-macos-legacy106-x86_64.tar for the "OS X 10.6+" target (the same, built for 10.6, and its crt1.o).
#   usr/lib/libc++.a, libc++abi.a  libc++ 20.1.8 (the version of the C++ headers in sysroot-macos-headers), built for
#                                  x86_64-apple-macosx10.8.0 and the Core 2 (the oldest Intel Mac CPU 10.8 runs on),
#                                  with build/macos-legacy-libcxx.patch
#   usr/lib/libclang_rt.osx.a      compiler-rt's os_version_check.c (___isPlatformVersionAtLeast, for @available)
#   usr/lib/libSystem.tbd          the same stub as the 10.13 target's
# The target shares sysroot-macos-headers with the other macOS targets.
#
# Why 10.8 for the first: lld writes LC_MAIN, the entry point command that dyld understands from 10.8 on. 10.6 and 10.7 want
# LC_UNIXTHREAD and a crt1.o: the 10.6 target links build/macos-crt1/crt1.S (written for this project) as its start, and
# macho_unixthread.js replaces LC_MAIN after the link. 10.6 has no thread-local storage (TLV came in 10.7), so clang
# builds libc++ for it without thread_local, and refuses thread_local and _Thread_local in programs.
#
# What the patch changes (each only when building for an older macOS than the function needs):
#   clock_gettime (10.12): system_clock and file_time_type use gettimeofday, steady_clock mach_absolute_time
#   openat, unlinkat, fdopendir, fchmodat (10.10): remove_all walks with directory_iterator, permissions uses chmod
#   utimensat (10.13): last_write_time uses utimes
# and for 10.6, build/macos-crt1/compat_10_6.c adds mbsnrtowcs_l and wcsnrtombs_l (10.7) to libc++.a.
# Every other symbol the two libraries take from libSystem exists on 10.7 already (checked by hand: nm -u).
#
# Usage: build/make_macos_legacy.sh <llvm-project at llvmorg-20.1.8> <compiler-rt source dir> <work dir> <output dir>
#   llvm-project needs only runtimes, libcxx, libcxxabi, libc, cmake, llvm/cmake, llvm/utils/lit, llvm/utils/llvm-lit
#   and libunwind/include (a sparse checkout is enough). It is patched in place. compiler-rt can be any recent one.
#   The C headers come from sysroot-macos-headers.tar.xz in this repository.
# Needs clang-20 and lld-20 (Ubuntu 24.04: apt install clang-20 lld-20 llvm-20), cmake and ninja.
set -euo pipefail

LLVM=$(realpath "$1"); CRT=$(realpath "$2"); WORK=$(realpath -m "$3"); OUT=$(realpath -m "$4")
HERE=$(cd "$(dirname "$0")" && pwd)
CLANG=${CLANG:-clang-20}; CLANGXX=${CLANGXX:-clang++-20}; AR=${AR:-llvm-ar-20}; RANLIB=${RANLIB:-llvm-ranlib-20}
MIN=${MIN:-10.8}
case $MIN in 10.8) NAME=macos-legacy-x86_64 ;; 10.6) NAME=macos-legacy106-x86_64 ;; *) echo "MIN must be 10.8 or 10.6" >&2; exit 2 ;; esac
TRIPLE=x86_64-apple-macosx$MIN.0
rm -rf "$WORK"; mkdir -p "$WORK" "$OUT"

# The C headers only (the C++ headers come from the libc++ build itself).
(cd "$WORK" && xz -dc "$HERE/../sysroot-macos-headers.tar.xz" | tar x)
SYS=$WORK/sysroots/macos-headers; rm -rf "$SYS/usr/include/c++"

if ! grep -q "MIN_REQUIRED__ < 101200" "$LLVM/libcxx/src/chrono.cpp"; then patch -d "$LLVM" -p1 < "$HERE/macos-legacy-libcxx.patch"; fi

FLAGS="-isysroot $SYS -Os -march=core2 -Wunguarded-availability"
cmake -G Ninja -S "$LLVM/runtimes" -B "$WORK/build" \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_SYSTEM_NAME=Darwin -DCMAKE_SYSTEM_PROCESSOR=x86_64 \
  -DCMAKE_C_COMPILER="$CLANG" -DCMAKE_CXX_COMPILER="$CLANGXX" \
  -DCMAKE_C_COMPILER_TARGET=$TRIPLE -DCMAKE_CXX_COMPILER_TARGET=$TRIPLE -DCMAKE_ASM_COMPILER_TARGET=$TRIPLE \
  -DCMAKE_C_FLAGS="$FLAGS" -DCMAKE_CXX_FLAGS="$FLAGS" \
  -DCMAKE_AR="$(command -v "$AR")" -DCMAKE_RANLIB="$(command -v "$RANLIB")" \
  -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY \
  -DLLVM_ENABLE_RUNTIMES="libcxx;libcxxabi" \
  -DLIBCXX_ENABLE_SHARED=OFF -DLIBCXXABI_ENABLE_SHARED=OFF \
  -DLIBCXX_ENABLE_STATIC_ABI_LIBRARY=ON -DLIBCXX_CXX_ABI=libcxxabi \
  -DLIBCXXABI_USE_LLVM_UNWINDER=OFF -DLIBCXXABI_ENABLE_STATIC_UNWINDER=OFF \
  -DLIBCXX_INCLUDE_TESTS=OFF -DLIBCXX_INCLUDE_BENCHMARKS=OFF \
  -DLIBCXXABI_INCLUDE_TESTS=OFF -DLIBCXX_ENABLE_EXPERIMENTAL_LIBRARY=OFF
ninja -C "$WORK/build" cxx 2>&1 | tee "$WORK/ninja.log"
if grep -q "only available on macOS" "$WORK/ninja.log"; then
  echo "libc++ uses a function that is newer than $MIN (see above): extend macos-legacy-libcxx.patch" >&2; exit 1
fi

# os_version_check.c includes <dispatch/dispatch.h> only for dispatch_once_f; the headers here have no libdispatch.
mkdir -p "$WORK/shim/dispatch"
cat > "$WORK/shim/dispatch/dispatch.h" <<'EOF'
/* The two libdispatch declarations compiler-rt's os_version_check.c uses (libSystem has had dispatch_once_f since 10.6). */
typedef long dispatch_once_t;
void dispatch_once_f(dispatch_once_t *predicate, void *context, void (*function)(void *));
EOF
"$CLANG" --target=$TRIPLE -march=core2 -isysroot "$SYS" -I"$WORK/shim" -fdefine-target-os-macros -Os \
  -c "$CRT/lib/builtins/os_version_check.c" -o "$WORK/os_version_check.o"

d=$WORK/stage/sysroots/$NAME/usr/lib; mkdir -p "$d"
cp "$WORK/build/lib/libc++.a" "$WORK/build/lib/libc++abi.a" "$d/"
if [ "$MIN" = 10.6 ]; then
  "$CLANG" --target=$TRIPLE -c "$HERE/macos-crt1/crt1.S" -o "$d/crt1.o"
  # mbsnrtowcs_l and wcsnrtombs_l came in 10.7 (their headers don't say so, so nothing above warns): libc++ gets its own.
  "$CLANG" --target=$TRIPLE -march=core2 -isysroot "$SYS" -Os -Wall -Werror -c "$HERE/macos-crt1/compat_10_6.c" -o "$WORK/compat_10_6.o"
  "$AR" rs "$d/libc++.a" "$WORK/compat_10_6.o"
fi
"$AR" rcs "$d/libclang_rt.osx.a" "$WORK/os_version_check.o"
cat > "$d/libSystem.tbd" <<'TBD'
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
(cd "$WORK/stage" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
    -cf "$OUT/sysroot-$NAME.tar" sysroots)
echo "$NAME: $(du -h "$OUT/sysroot-$NAME.tar" | cut -f1)"
