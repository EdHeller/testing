#!/bin/bash
# Builds clang and lld as wasm32-wasip1 commands, for use by shared.js.
#
# Usage: build/build_llvm.sh <wasi-sdk dir> <llvm-project checkout> <work dir>
#
# Set LLVM_TARGETS (e.g. "X86;WebAssembly") to build fewer backends; the default
# is all of them, including the experimental ones (ARC, CSKY, DirectX, M68k,
# Xtensa), so the result can generate code for any system.
#
# Set LLD_WASM_ONLY=1 for an lld with only the WebAssembly linker (needs build/lld-wasm-only.patch
# applied to the llvm-project checkout too); that makes lld.wasm much smaller.
#
# Needs a host compiler + cmake + ninja, to build llvm-tblgen etc. natively first.
#
# LLVM upstream does not support WASI as a host. The patch in build/llvm-wasi.patch
# (derived from https://github.com/YoWASP/llvm-project, rebased to LLVM 23.1.5; applies unchanged to 23.1.7)
# must be applied to the llvm-project checkout first:
#   git -C <llvm-project> apply build/llvm-wasi.patch
#
# The sysroot's C++ libraries come from wasi-sdk, so clang must emit the exception handling calls those libraries
# provide. wasi-sdk 35 builds its LLVM 23.1.6 with two patches (a new Wasm EH personality ABI, PRs 209282 and 222747,
# and the wasm32-webp2 target); its libunwind and libc++abi only work with code built that way, so apply them too:
#   git -C <llvm-project> apply build/wasi-sdk-35/llvm-toolchain-pr-209282-and-pr-222747.patch build/wasi-sdk-35/llvm-toolchain-webp2.patch
# (copied from https://github.com/WebAssembly/wasi-sdk/tree/wasi-sdk-35/src, Apache-2.0 WITH LLVM-exception, see build/wasi-sdk-35/LICENSE).
# Without them, C++ with exceptions fails to link: undefined symbol _Unwind_CallPersonality.
set -euo pipefail

SDK=$(realpath "$1")
SRC=$(realpath "$2")
WORK=$(realpath -m "$3")
JOBS=${JOBS:-$(nproc)}

mkdir -p "$WORK/native" "$WORK/wasm"

if [ ! -x "$WORK/native/bin/clang-tblgen" ]; then
  cmake -G Ninja -S "$SRC/llvm" -B "$WORK/native" \
    -DCMAKE_BUILD_TYPE=Release \
    -DLLVM_ENABLE_PROJECTS="clang;lld" -DLLVM_TARGETS_TO_BUILD="X86;WebAssembly" \
    -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF
  ninja -C "$WORK/native" -j"$JOBS" llvm-tblgen clang-tblgen llvm-min-tblgen
fi

# Size matters here: the binaries are downloaded by every visitor.
# wasi-libc emulates these; LLVM needs them.
EMU="-D_WASI_EMULATED_MMAN -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_PROCESS_CLOCKS -D_WASI_EMULATED_GETPID"
LIBS="-lwasi-emulated-mman -lwasi-emulated-signal -lwasi-emulated-process-clocks -lwasi-emulated-getpid"

# clang, lld and clang-tidy as ONE program (LLVM's multicall "llvm-driver" build): each alone carries a whole copy of LLVM (lld has the
# code generators for LTO) and clang-tidy a whole clang, so together they are 23.7 MB as xz instead of 21.6 + 16.3 + 10.2 MB. The program
# name (argv[0]: clang, ld.lld, ld64.lld, wasm-ld, lld-link, clang-tidy) picks the tool; the site ships it as clang.xz and shared.js loads
# it for lld and clang-tidy too. clang-tidy does not support the multicall build upstream; build/clang-tidy-multicall.patch adds it:
#   git -C <llvm-project> apply build/clang-tidy-multicall.patch
# Every other LLVM tool that could join is switched off, so it holds only these three (clang-format, under 1 MB, stays separate).
DRIVER_OFF=(-DCLANG_TOOL_CLANG_INSTALLAPI_BUILD=OFF -DCLANG_TOOL_CLANG_SCAN_DEPS_BUILD=OFF)
for t in dsymutil llvm_ar llvm_cgdata llvm_cxxfilt llvm_debuginfod llvm_debuginfod_find llvm_dwp llvm_gsymutil llvm_ifs llvm_libtool_darwin \
         llvm_lipo llvm_ml llvm_nm llvm_objcopy llvm_objdump llvm_rc llvm_readobj llvm_readtapi llvm_size llvm_symbolizer sancov; do
  DRIVER_OFF+=("-DLLVM_TOOL_${t^^}_BUILD=OFF")
done

cmake -G Ninja -S "$SRC/llvm" -B "$WORK/wasm" \
  -DCMAKE_TOOLCHAIN_FILE="$SDK/share/cmake/wasi-sdk-p1.cmake" \
  -DWASI_SDK_PREFIX="$SDK" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_FLAGS_RELEASE="-Os -DNDEBUG" -DCMAKE_CXX_FLAGS_RELEASE="-Os -DNDEBUG" \
  -DCMAKE_C_FLAGS="$EMU" -DCMAKE_CXX_FLAGS="$EMU -fno-exceptions -include endian.h" \
  -DCMAKE_EXE_LINKER_FLAGS="$LIBS -Wl,-z,stack-size=33554432 -Wl,--max-memory=2147483648 -Wl,--strip-all" \
  -DLLVM_NATIVE_TOOL_DIR="$WORK/native/bin" \
  -DLLVM_ENABLE_PROJECTS="clang;lld;clang-tools-extra" -DLLVM_TARGETS_TO_BUILD="${LLVM_TARGETS:-all}" \
  -DLLVM_EXPERIMENTAL_TARGETS_TO_BUILD="${LLVM_EXPERIMENTAL_TARGETS-$([ -n "${LLVM_TARGETS:-}" ] || echo all)}" \
  -DLLVM_HOST_TRIPLE=wasm32-unknown-wasip1 -DLLVM_DEFAULT_TARGET_TRIPLE=wasm32-unknown-wasip1 \
  -DLLVM_ENABLE_THREADS=OFF -DLLVM_ENABLE_PIC=OFF -DLLVM_ENABLE_PLUGINS=OFF \
  -DLLVM_ENABLE_ZLIB=OFF -DLLVM_ENABLE_ZSTD=OFF -DLLVM_ENABLE_LIBXML2=OFF \
  -DLLVM_ENABLE_TERMINFO=OFF -DLLVM_ENABLE_LIBEDIT=OFF -DLLVM_ENABLE_CURL=OFF \
  -DLLVM_ENABLE_BACKTRACES=OFF -DLLVM_ENABLE_CRASH_OVERRIDES=OFF \
  -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF \
  -DLLVM_INCLUDE_UTILS=OFF -DLLVM_INCLUDE_DOCS=OFF -DLLVM_BUILD_TOOLS=OFF \
  -DCLANG_ENABLE_STATIC_ANALYZER=ON -DCLANG_ENABLE_ARCMT=OFF -DCLANG_ENABLE_OBJC_REWRITER=OFF \
  -DCLANG_PLUGIN_SUPPORT=OFF -DCLANG_INCLUDE_TESTS=OFF -DCLANG_INCLUDE_DOCS=OFF \
  -DLLD_BUILD_TOOLS=ON -DLLD_WASM_ONLY=$([ -n "${LLD_WASM_ONLY:-}" ] && echo ON || echo OFF) \
  -DLLVM_TOOL_LLVM_DRIVER_BUILD=ON "${DRIVER_OFF[@]}"

ninja -C "$WORK/wasm" -j"$JOBS" llvm-driver clang-format ${EXTRA_TARGETS:-}
echo "clang, lld and clang-tidy: $WORK/wasm/bin/llvm   clang-format: $WORK/wasm/bin/clang-format   (wasm files; the site ships them xz -9e -T0 --check=crc32 as clang.xz (the llvm program) and clang-format.xz)"
