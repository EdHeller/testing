#!/bin/bash
# Builds Ghidra's C++ decompiler (the standalone fork https://github.com/mauricelam/ghidra-decompiler, which has a memory-based
# C interface for WebAssembly; ghidra-wasm-coretypes.patch gives its types C names) with wasi-sdk, as a reactor module, and packs the processor specifications the playground's
# targets need. Driven by ghidra.js (reads ELF, PE and Mach-O programs, makes the image the decompiler takes).
#
# Usage: build/make_ghidra_decompiler_wasm.sh <wasi-sdk dir> <work dir> <output dir>
# Outputs: ghidra_decompiler2.xz and ghidra-specs.tar.xz (copy both next to the site's index.html). The "2" is for the C type
# names: the service worker keeps .xz files cache-first, so a changed decompiler gets a new name.
# Needs git, python3, xz and network access (zlib and the decompiler are cloned).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
W=$(realpath "$1"); WORK=$(realpath -m "$2"); OUT=$(realpath -m "$3")
mkdir -p "$WORK" "$OUT"; cd "$WORK"
[ -d gd ] || git clone -q --depth 1 https://github.com/mauricelam/ghidra-decompiler gd
[ -d zlib ] || git clone -q --depth 1 https://github.com/madler/zlib.git zlib
# C names for the decompiler's types (int, long, char, undefined8 ...) sized from the target's compiler spec
grep -q 'specSize(' gd/wasm_wrapper.cc || patch -s -d gd -p1 < "$HERE/ghidra-wasm-coretypes.patch"
EH="-fwasm-exceptions -mllvm -wasm-use-legacy-eh=false"
FL="-Os $EH -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_PROCESS_CLOCKS -D_WASI_EMULATED_MMAN -D_WASI_EMULATED_GETPID"
# zlib (the decompiler reads compressed specifications through it)
if [ ! -f zlib-prefix/lib/libz.a ]; then
  cmake -S zlib -B zlib-build -G Ninja -DCMAKE_TOOLCHAIN_FILE=$W/share/cmake/wasi-sdk-p1.cmake -DWASI_SDK_PREFIX=$W \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS="$FL" -DZLIB_BUILD_EXAMPLES=OFF > zlib.log 2>&1
  ninja -C zlib-build zlibstatic >> zlib.log 2>&1
  mkdir -p zlib-prefix/lib zlib-prefix/include; cp zlib-build/libz.a zlib-prefix/lib/; cp zlib/zlib.h zlib-build/zconf.h zlib-prefix/include/
fi
# The object list is the one in Makefile.wasm
CORE="xml marshal space float address pcoderaw translate opcodes globalcontext"
DECCORE="capability architecture options graph cover block cast typeop database cpool comment stringmanage modelrules fspec action loadimage grammar varnode op type variable varmap jumptable emulate emulateutil flow userop expression multiprecision funcdata funcdata_block funcdata_op funcdata_varnode unionresolve pcodeinject heritage prefersplit rangeutil ruleaction subflow blockaction merge double transform constseq bitfield coreaction condexe override dynamic crc32 prettyprint printlanguage printc printjava memstate opbehavior paramid signature"
SLEIGH="sleigh pcodeparse pcodecompile sleighbase slghsymbol slghpatexpress slghpattern semantics context slaformat compression filemanage"
EXTRA="callgraph ifacedecomp ifaceterm interface loadimage_xml raw_arch testfunction unify xml_arch codedata sleigh_arch inject_sleigh"
ALL="$CORE $DECCORE $EXTRA $SLEIGH libdecomp wasm_wrapper"
mkdir -p obj
for f in $ALL; do echo $f; done | xargs -P"$(nproc)" -I{} sh -c "$W/bin/clang++ --target=wasm32-wasip1 $FL -DGHIDRA_NO_BFD -w -I$WORK/zlib-prefix/include -I$WORK/gd -c $WORK/gd/{}.cc -o obj/{}.o"
L=$W/share/wasi-sysroot/lib/wasm32-wasip1
$W/bin/wasm-ld -m wasm32 --no-entry --export=init_decompiler --export=decompile_pcode --export=detect_architecture --export=free_string \
  --export=malloc --export=free --export=_initialize -z stack-size=8388608 --initial-memory=67108864 --max-memory=2147483648 \
  -L$L/eh -L$L/noeh -L$L $L/crt1-reactor.o obj/*.o zlib-prefix/lib/libz.a -lc++ -lc++abi -lunwind \
  -lwasi-emulated-signal -lwasi-emulated-process-clocks -lwasi-emulated-mman -lc \
  $W/lib/clang/23/lib/wasm32-unknown-wasip1/libclang_rt.builtins.a -o ghidra_decompiler.wasm
xz -9e -T0 --check=crc32 -c ghidra_decompiler.wasm > "$OUT/ghidra_decompiler2.xz"

# Specifications for the architectures our targets produce (x86-64, x86, AArch64, ARM, RISC-V), with processors.json for them.
python3 - "$WORK/gd" "$WORK/specs" <<'PY'
import json, os, shutil, sys
src, dst = sys.argv[1:]
shutil.rmtree(dst, ignore_errors=True)
want = {'x86:LE:64:default', 'x86:LE:32:default', 'AARCH64:LE:64:v8A', 'AARCH64:LE:64:AppleSilicon', 'ARM:LE:32:v8', 'RISCV:LE:64:default', 'RISCV:LE:32:default'}
procs = [p for p in json.load(open(os.path.join(src, 'wasm_examples/processors.json'))) if p['id'] in want]
paths = set()
for p in procs:
    paths |= {p['sla'], p['pspec']} | {c['spec'] for c in p['compilers']}
for rel in paths:
    os.makedirs(os.path.join(dst, os.path.dirname(rel)), exist_ok=True)
    shutil.copy(os.path.join(src, rel), os.path.join(dst, rel))
json.dump(procs, open(os.path.join(dst, 'Processors/processors.json'), 'w'))
PY
(cd specs && tar --sort=name --owner=0 --group=0 --numeric-owner -cf ../ghidra-specs.tar Processors)
xz -9e -T0 --check=crc32 -c ghidra-specs.tar > "$OUT/ghidra-specs.tar.xz"
ls -la "$OUT/ghidra_decompiler2.xz" "$OUT/ghidra-specs.tar.xz"
