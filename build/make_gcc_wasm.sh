#!/bin/bash
# GCC's compilers proper, cc1 (C) and cc1plus (C++), for one target, as WebAssembly (WASI) commands: what the page runs for
# the targets clang has no backend for (PowerPC Mac OS X, OpenRISC). The gcc driver is not built: the page passes cc1 the
# options the driver would (targets_worker.js), and runs the assembler and linker itself.
#
# Usage: [WASM_OPT=wasm-opt] [JOBS=n] build/make_gcc_wasm.sh <target triple> <wasi-sdk dir> <gcc source> <deps source dir> <out dir> [work dir]
#   TARGET_TOOLS: the bin folder of the target's native toolchain (from build/ppc-darwin or build/openrisc), with <target>-as,
#   -ld, -objdump and the rest. GCC's configure asks them what they support (COMDAT groups, mergeable strings, .cfi
#   directives, TLS, .p2align) and cc1 writes assembly to match: without them it still works, but writes plainer assembly
#   than the native compiler, and emulated thread-local variables that the target's libstdc++ does not use.
#   target: powerpc-apple-darwin8 or or1k-linux-musl (the triples build/ppc-darwin and build/openrisc build natively)
#   deps source dir: holds gmp_6.3.0*.orig.tar.xz, mpfr4_4.2.1.orig.tar.xz and mpclib3_1.3.1.orig.tar.gz (Ubuntu's source
#   packages: apt-get source --download-only gmp mpfr4 mpclib3), built once for WebAssembly into <work dir>/deps.
#   Writes <out dir>/cc1-<target>.wasm and cc1plus-<target>.wasm.
#
# How: GCC is configured as a cross compiler whose host is "i686-pc-linux-gnu" (a 32-bit host, as wasm32 is; GCC's configure
# has no WASI host), compiled by wasi-sdk's clang, with GCC's generator programs built natively (CC_FOR_BUILD). WASI starts
# no processes, so libiberty's pex functions get the stubs of build/ld-classic/wasi_port.c (cc1 runs none). GC pages come
# from malloc (mmap is off: WASI's emulated munmap only frees whole mappings, and GCC's collector frees parts of them).
set -euo pipefail
T=$1; SDK=$(realpath "$2"); SRC=$(realpath "$3"); DEPS_SRC=$(realpath "$4"); OUT=$(realpath -m "$5")
WORK=$(realpath -m "${6:-$(mktemp -d)}")
HERE=$(cd "$(dirname "$0")" && pwd); LDC=$HERE/ld-classic
J=${JOBS:-$(nproc)}
mkdir -p "$WORK" "$OUT"
SYS=$SDK/share/wasi-sysroot
WF="--target=wasm32-wasip1 --sysroot=$SYS -D_WASI_EMULATED_MMAN -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_PROCESS_CLOCKS"
WF="$WF -D_WASI_EMULATED_GETPID -I$LDC/wasi-include"
WL="-lwasi-emulated-mman -lwasi-emulated-signal -lwasi-emulated-process-clocks -lwasi-emulated-getpid"
export CC="$SDK/bin/clang $WF" CXX="$SDK/bin/clang++ $WF" AR=$SDK/bin/llvm-ar RANLIB=$SDK/bin/llvm-ranlib NM=$SDK/bin/llvm-nm
export CC_FOR_BUILD=gcc CXX_FOR_BUILD=g++

# GMP, MPFR and MPC for WebAssembly, once
D=$WORK/deps
if [ ! -f "$D/lib/libmpc.a" ]; then
  rm -rf "$WORK/dsrc"; mkdir -p "$WORK/dsrc" "$D"
  for t in "$DEPS_SRC"/gmp_*.orig.tar.* "$DEPS_SRC"/mpfr4_*.orig.tar.* "$DEPS_SRC"/mpclib3_*.orig.tar.*; do tar xf "$t" -C "$WORK/dsrc"; done
  # Debian's GMP source leaves out doc/, which GMP's configure still names
  for g in "$WORK/dsrc"/gmp-*; do [ -e "$g/doc/Makefile.in" ] || { mkdir -p "$g/doc"; printf '.DEFAULT:\n\t@true\nall:\n' > "$g/doc/Makefile.in"; }; done
  H=(--build=x86_64-pc-linux-gnu --host=none --prefix="$D" --disable-shared --enable-static)
  (cd "$WORK/dsrc"/gmp-* && CFLAGS=-O2 LDFLAGS="$WL" ./configure "${H[@]}" --disable-assembly > c.log 2>&1 && make -j"$J" > m.log 2>&1 && make install > i.log 2>&1)
  H=(--build=x86_64-pc-linux-gnu --host=i686-pc-linux-gnu --prefix="$D" --disable-shared --enable-static --with-gmp="$D")
  (cd "$WORK/dsrc"/mpfr-* && CFLAGS=-O2 LDFLAGS="$WL" ./configure "${H[@]}" > c.log 2>&1 && make -j"$J" > m.log 2>&1 && make install > i.log 2>&1)
  (cd "$WORK/dsrc"/mpc-* && CFLAGS=-O2 LDFLAGS="$WL" ./configure "${H[@]}" --with-mpfr="$D" > c.log 2>&1 && make -j"$J" > m.log 2>&1 && make install > i.log 2>&1)
fi

# the WASI stubs, linked into cc1 and cc1plus
$CC -O1 -DWASI_PORT_C -c "$LDC/wasi_port.c" -o "$WORK/wasi_port.o"

B=$WORK/build-$T
[ -n "${TARGET_TOOLS:-}" ] && export PATH="$(realpath "$TARGET_TOOLS"):$PATH"   # (configure finds <target>-objdump there)
# configure cache settings, for the top-level configure and for gcc/'s own (run later by make configure-gcc, which sees
# only the environment): no mmap for the collector (above), and none of what WASI lacks
export gcc_cv_func_mmap_anon=no gcc_cv_func_mmap_dev_zero=no gcc_cv_func_mmap_file=no ac_cv_func_mmap_fixed_mapped=no \
  ac_cv_func_mmap=no ac_cv_func_getrlimit=no ac_cv_func_setrlimit=no ac_cv_func_madvise=no ac_cv_func_sigaltstack=no
if [ ! -f "$B/Makefile" ]; then
  rm -rf "$B"; mkdir -p "$B"
  (cd "$B" && CFLAGS="-O2" CXXFLAGS="-O2" LDFLAGS="$WORK/wasi_port.o $WL -Wl,-z,stack-size=8388608 -Wl,--max-memory=4294967296" \
     "$SRC/configure" --build=x86_64-pc-linux-gnu --host=i686-pc-linux-gnu --target=$T --prefix=/gcc \
     --enable-languages=c,c++ --disable-nls --disable-plugin --disable-lto --disable-multilib --disable-shared \
     --disable-bootstrap --disable-libsanitizer --without-isl --without-zstd --disable-host-pie --disable-host-shared \
     --with-gmp="$D" --with-mpfr="$D" --with-mpc="$D" --with-system-zlib=no \
     ${TARGET_TOOLS:+--with-as="$TARGET_TOOLS/$T-as" --with-ld="$TARGET_TOOLS/$T-ld"} > configure.log 2>&1)
fi
(cd "$B" && make -j"$J" all-build-libiberty all-build-libcpp all-build-fixincludes all-libiberty all-libcpp \
   all-libdecnumber all-libbacktrace all-libcody all-zlib > libs.log 2>&1 && make configure-gcc >> libs.log 2>&1)
# (the generator programs run here: the top-level Makefile would pass the native compilers to gcc/, so this does too)
(cd "$B/gcc" && make -j"$J" CC_FOR_BUILD=gcc CXX_FOR_BUILD=g++ cc1 cc1plus > cc1.log 2>&1)
grep -q '^#define HAVE_MMAP_ANON' "$B/gcc/auto-host.h" && { echo "gcc/ was configured with mmap: remove $B/gcc and rerun"; exit 1; }
# without their debug information (cc1 is about 47 MB with it)
"${WASM_OPT:-wasm-opt}" --all-features --strip-debug --strip-producers -O1 "$B/gcc/cc1" -o "$OUT/cc1-$T.wasm"
"${WASM_OPT:-wasm-opt}" --all-features --strip-debug --strip-producers -O1 "$B/gcc/cc1plus" -o "$OUT/cc1plus-$T.wasm"
ls -la "$OUT/cc1-$T.wasm" "$OUT/cc1plus-$T.wasm"
