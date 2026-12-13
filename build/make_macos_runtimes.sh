#!/bin/bash
# Cross-builds static libc++ (with libc++abi merged in) for macOS, for x86_64 and arm64, against a sysroot assembled by
# make_macos_headers.py. The system libraries (libSystem, libunwind) stay
# dynamic; only the C++ runtime is linked into the program.
#
# Usage: build/make_macos_runtimes.sh <llvm-project> <macos sysroot> <work dir>
# Needs clang >= 20 (with the X86 and AArch64 backends), cmake and ninja.
set -euo pipefail

LLVM=$(realpath "$1")
SYSROOT=$(realpath "$2")
WORK=$(realpath -m "$3")
CLANG=${CLANG:-clang-20}
CLANGXX=${CLANGXX:-clang++-20}
AR=${AR:-llvm-ar-20}
RANLIB=${RANLIB:-llvm-ranlib-20}

for arch in x86_64 arm64; do
  # Intel goes back to 10.13 (High Sierra and later, which includes Mojave); Apple silicon starts at 11.
  if [ "$arch" = x86_64 ]; then triple=$arch-apple-macosx10.13.0; else triple=$arch-apple-macosx11.0.0; fi
  build=$WORK/$arch
  cmake -G Ninja -S "$LLVM/runtimes" -B "$build" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_SYSTEM_NAME=Darwin -DCMAKE_SYSTEM_PROCESSOR=$arch \
    -DCMAKE_C_COMPILER=$CLANG -DCMAKE_CXX_COMPILER=$CLANGXX \
    -DCMAKE_C_COMPILER_TARGET=$triple -DCMAKE_CXX_COMPILER_TARGET=$triple \
    -DCMAKE_ASM_COMPILER_TARGET=$triple \
    -DCMAKE_C_FLAGS="-isysroot $SYSROOT -Os" -DCMAKE_CXX_FLAGS="-isysroot $SYSROOT -Os" \
    -DCMAKE_AR="$(command -v $AR)" -DCMAKE_RANLIB="$(command -v $RANLIB)" \
    -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY \
    -DCMAKE_INSTALL_PREFIX="$build/install" \
    -DLLVM_ENABLE_RUNTIMES="libcxx;libcxxabi" \
    -DLIBCXX_ENABLE_SHARED=OFF -DLIBCXXABI_ENABLE_SHARED=OFF \
    -DLIBCXX_ENABLE_STATIC_ABI_LIBRARY=ON -DLIBCXX_CXX_ABI=libcxxabi \
    -DLIBCXXABI_USE_LLVM_UNWINDER=OFF -DLIBCXXABI_ENABLE_STATIC_UNWINDER=OFF \
    -DLIBCXX_INCLUDE_TESTS=OFF -DLIBCXX_INCLUDE_BENCHMARKS=OFF \
    -DLIBCXXABI_INCLUDE_TESTS=OFF -DLIBCXX_ENABLE_EXPERIMENTAL_LIBRARY=OFF
  ninja -k 0 -C "$build" cxx
  ninja -C "$build" install-cxx-headers
done
