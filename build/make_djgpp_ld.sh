#!/bin/bash
# DJGPP's linker (GNU ld, binutils 2.30, target i586-pc-msdosdjgpp, COFF "coff-go32-exe") as a WebAssembly (WASI) command, the "djld" the
# playground runs for the DOS targets (tool('djld', 'ld', '-T', 'djgpp.djl', ...) in targets_worker.js).
#
# The vanilla GNU binutils 2.30 source (https://ftp.gnu.org/gnu/binutils/binutils-2.30.tar.xz) is enough. Its BFD is full of function pointers that are cast
# to another signature (BFD_JUMP_TABLE_* in the target vectors cast bfd_true/bfd_void/_bfd_void_bfd ... to every slot, coff_set_alignment_hook is a
# `void (*)(bfd *)` called as `void (*)(bfd *, asection *, void *)`, ...). That is fine on x86 and a trap in WebAssembly, where call_indirect checks the signature
# ("null function or function signature mismatch" in coff_real_object_p at the first COFF object). Binaryen's --fpcast-emu pass (what Emscripten's
# EMULATE_FUNCTION_POINTER_CAST uses) routes all indirect calls through one uniform signature, which fixes every such call at once; no source patch is needed.
# Result, checked here: the linked hello world is byte-identical to the one of the native DJGPP ld 2.30 (kit/dj/djgpp/bin/i586-pc-msdosdjgpp-ld).
# DJGPP's own source archive (bnu230s.zip) was not reachable and is not needed for the COFF go32 backend to work.
#
# Usage: [WASM_OPT=path/to/wasm-opt] build/make_djgpp_ld.sh <wasi-sdk dir> <binutils source dir> <output ld.wasm> [work dir]
#   wasm-opt: Binaryen (version_123 from the npm package "binaryen" or the GitHub release), from PATH unless WASM_OPT is set
#   binutils source: the unpacked binutils-2.30.tar.xz (or the DJGPP bnu230s.zip, which was not tried)
# Test of a result: node tests/dos/ld_test.js <ld.wasm>   (links a hello world with the sysroot of sysroot-dos-i386.tar.xz and runs the result in DOSBox-X)
set -euo pipefail
SDK=$(realpath "$1"); SRC=$(realpath "$2"); OUT=$(realpath -m "$3"); WORK=$(realpath -m "${4:-$(mktemp -d)}")
mkdir -p "$WORK/b"; cd "$WORK/b"
export CC="$SDK/bin/clang --target=wasm32-wasip1 --sysroot=$SDK/share/wasi-sysroot" AR=$SDK/bin/llvm-ar RANLIB=$SDK/bin/llvm-ranlib
# Old autoconf: no "wasm32-wasi" host triple, so it is configured as an i686 host (32-bit, like wasm32) with the wasi-sdk compiler.
CF="-O1 -w -Wno-implicit-function-declaration -Wno-int-conversion -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_PROCESS_CLOCKS -D_WASI_EMULATED_GETPID -D_WASI_EMULATED_MMAN"
LF="-lwasi-emulated-signal -lwasi-emulated-process-clocks -lwasi-emulated-getpid -lwasi-emulated-mman"
CFLAGS="$CF" LDFLAGS="$LF" "$SRC/configure" --build=x86_64-linux-gnu --host=i686-pc-linux-gnu --target=i586-pc-msdosdjgpp --prefix=/usr/local \
  --disable-nls --disable-werror --disable-gdb --disable-gas --disable-binutils --disable-gprof --disable-gold --disable-plugins --disable-shared \
  --disable-libctf --disable-sim --disable-readline --without-zlib --enable-static > configure.log 2>&1
make configure-libiberty configure-zlib configure-bfd configure-ld > configure2.log 2>&1
make -j"$(nproc)" all-zlib CFLAGS="$CF" > zlib.log 2>&1
make -j"$(nproc)" -C libiberty CFLAGS="$CF -std=gnu89" > libiberty.log 2>&1
make -j"$(nproc)" -C bfd CFLAGS="$CF" > bfd.log 2>&1
# ld wants libopcodes.a (not used by ld for this target; its setjmp needs wasm exception handling) and umask() (WASI has none)
mkdir -p opcodes && "$AR" rcs opcodes/libopcodes.a
printf '#include <sys/types.h>\nmode_t umask(mode_t m) { (void)m; return 022; }\n' > shim.c && $CC -Os -c shim.c -o shim.o
make -C ld CFLAGS="$CF" LDFLAGS="$PWD/shim.o $LF" ldemul-list.h > ld.log 2>&1
make -C ld CFLAGS="$CF" LDFLAGS="$PWD/shim.o $LF" ld-new >> ld.log 2>&1
mkdir -p "$(dirname "$OUT")"
"${WASM_OPT:-wasm-opt}" --all-features --fpcast-emu ld/ld-new -o "$OUT"
ls -la "$OUT"
