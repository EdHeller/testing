#!/bin/bash
# Builds Apple's classic static linker ("ld", cctools-921, before ld64) as a Linux program: build/ld-classic/README.md
# says what it is for. It links Mach-O for i386 (and ppc and arm), not x86_64.
#
# Usage: build/ld-classic/make_ld_classic.sh <work dir> <output: the ld_classic program>
#   Fetches apple-oss-distributions/cctools at tag cctools-921 (the linker) and tpoechtrager/cctools-port at branch
#   921-ld64-409.12 (libstuff and the headers that let cctools build off macOS) into the work dir.
# Needs git, clang and the 32-bit C library (Ubuntu: apt install clang gcc-multilib). The linker keeps pointers in
# 32-bit fields of the Mach-O symbol table (nlist's n_strx), so it must be a 32-bit program: -m32 here, and wasm32 later.
set -euo pipefail

WORK=$(realpath -m "$1"); OUT=$(realpath -m "$2")
HERE=$(cd "$(dirname "$0")" && pwd)
CC=${CC:-clang -m32}; AR=${AR:-ar}
mkdir -p "$WORK" "$(dirname "$OUT")"
cd "$WORK"
[ -d cctools-921 ] || git clone -q --depth 1 -b cctools-921 https://github.com/apple-oss-distributions/cctools.git cctools-921
[ -d cctools-port ] || git clone -q --depth 1 -b 921-ld64-409.12 https://github.com/tpoechtrager/cctools-port.git cctools-port

P=$WORK/cctools-port/cctools
COMMON="-I. -I../include -I../include/foreign -D__DARWIN_UNIX03 -D__LITTLE_ENDIAN__=1 -DEMULATED_HOST_CPU_TYPE=7
  -DEMULATED_HOST_CPU_SUBTYPE=10 -DHAVE_UTIMENSAT=1 -DHAVE_STAT_ST_MTIM=1 -O1 -std=gnu11 -w"

# libstuff (cctools-port's: the same as Apple's, made to build off macOS)
O=$WORK/obj/libstuff; rm -rf "$O"; mkdir -p "$O"
for f in allocate apple_version arch arch_usage best_arch breakout bytesex checkout crc32 dylib_roots dylib_table port \
         errors execute fatal_arch fatals get_arch_from_host get_toc_byte_sex guess_short_name hash_string hppa llvm lto \
         macosx_deployment_target ofile ofile_error ofile_get_word print reloc rnd seg_addr_table set_arch_flag_name \
         swap_headers symbol_list SymLoc unix_standard_mode version_number writeout coff_bytesex; do
  (cd "$P/libstuff" && $CC $COMMON -DPROGRAM_PREFIX='""' -DPACKAGE_NAME='"cctools"' -DPACKAGE_VERSION='"921"' -c $f.c -o "$O/$f.o")
done
rm -f "$WORK/libstuff.a"; $AR rcs "$WORK/libstuff.a" "$O"/*.o

# the linker: Apple's ld/ sources, with pass1-load-commands.patch, built inside cctools-port's tree for its headers
L=$P/ld_classic; rm -rf "$L"; cp -r "$WORK/cctools-921/ld" "$L"
patch -s -d "$L" -p2 < "$HERE/pass1-load-commands.patch"
O=$WORK/obj/ld; rm -rf "$O"; mkdir -p "$O"
$CC -O1 -c "$HERE/port.c" -o "$O/port.o"
for f in ld pass1 objects sections cstring_literals symbols fvmlibs layout specs pass2 generic_reloc rld sets \
         4byte_literals 8byte_literals literal_pointers dylibs indirect_sections mod_sections i860_reloc ppc_reloc \
         m88k_reloc hppa_reloc sparc_reloc coalesced_sections uuid debugcompunit debugline arm_reloc; do
  # -DDEBUG as Apple's Makefile builds it (a label the dead-stripping code jumps to is inside #ifdef DEBUG)
  (cd "$L" && $CC $COMMON -DDEBUG -include "$HERE/port.h" -c $f.c -o "$O/$f.o")
done
$CC -o "$OUT" "$O"/*.o "$WORK/libstuff.a"
"$OUT" -v 2>&1 | head -1 || true
