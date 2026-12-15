#!/bin/bash
# Builds the Cosmopolitan libc sysroot tarballs from a cosmocc release
# (https://github.com/jart/cosmopolitan/releases or https://cosmo.zip/pub/cosmocc/, cosmocc-<version>.zip, already
# unzipped). The site's sysroots are built from cosmocc 5.0.0.
#
# Why the "tiny" libraries: the normal cosmocc libraries rely on a patched GNU ld to
# set up IFUNC dispatch, which lld doesn't do (programs linked against them
# crash at startup). The -mtiny libraries have no IFUNCs and link fine with lld.
#
# Usage: build/make_cosmo_sysroots.sh <unzipped cosmocc dir> <work dir> <output dir> [<cosmopolitan source, same version>]
# With the source, the x86-64 dlopen.o is rebuilt with cosmo-dlopen-tls.patch, which fixes two bugs of cosmocc 5.0.0 that
# crash a host library (loaded with cosmo_dlopen) at its first use of thread-local data, as SDL3 and glibc's dlerror do:
# cosmo_dltramp() no longer switched to the host's thread pointer (left over from when Cosmopolitan used %gs, not %fs), and
# the host's thread pointer was recorded wrongly (%fs:0x30, glibc's pointer guard, instead of %fs:0). Without the source,
# those bugs stay.
# Output: sysroot-cosmo-headers.tar, sysroot-cosmo-x86_64.tar, sysroot-cosmo-aarch64.tar
set -euo pipefail

CC=$(realpath "$1"); WORK=$(realpath -m "$2"); OUT=$(realpath -m "$3"); SRC=${4:+$(realpath "$4")}
# Strip with the GNU strip that comes with cosmocc: llvm-strip rewrites COMDAT groups as plain groups, and
# lld then no longer merges the duplicate PE import tables, which breaks the program on Windows.
STRIP_X86=${STRIP_X86:-$CC/bin/x86_64-linux-cosmo-strip}; STRIP_A64=${STRIP_A64:-$CC/bin/aarch64-linux-cosmo-strip}
mkdir -p "$OUT"; rm -rf "$WORK"; mkdir -p "$WORK"

pack() {
  (cd "$WORK" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
      -cf "$OUT/sysroot-$1.tar" "sysroots/$1")
  echo "$1: $(du -h "$OUT/sysroot-$1.tar" | cut -f1)"
}

# The thread pointer: cosmocc 4.0.2 kept it at %gs:0x30 on every system; 5.0.0 keeps it in %fs on Linux and the BSDs
# (cosmo_dlopen() of host libraries still needs cosmo-dlopen-tls.patch, see above). targets_worker.js
# (cosmoTlsRewrite) relies on the 5.0.0 kind: the per-register __get_tls_<reg> functions must be in the library.
if ! nm "$CC/x86_64-linux-cosmo/lib/tiny/libcosmo.a" 2>/dev/null | grep ' T __get_tls_rax$' >/dev/null; then
  echo "WARNING: this cosmocc has no __get_tls_rax: thread-local variables in programs will not work (use 5.0.0 or newer)" >&2
fi

mkdir -p "$WORK/sysroots/cosmo-headers"
cp -r "$CC/include" "$WORK/sysroots/cosmo-headers/include"
pack cosmo-headers

for arch in x86_64 aarch64; do
  d=$WORK/sysroots/cosmo-$arch/lib; mkdir -p "$d"
  src=$CC/$arch-linux-cosmo/lib/tiny
  if [ $arch = x86_64 ]; then cp "$src"/{ape.o,crt.o,ape.lds,libcosmo.a,libcxx.a} "$d/"
  else cp "$src"/{crt.o,aarch64.lds,libcosmo.a,libcxx.a} "$d/"; fi
  if [ $arch = x86_64 ] && [ -n "$SRC" ]; then
    p=$WORK/dlopen-fix; mkdir -p "$p"
    patch -s -o "$p/dlopen.c" "$SRC/libc/dlopen/dlopen.c" "$(dirname "$0")/cosmo-dlopen-tls.patch"
    (cd "$p" && "$CC/bin/cosmocc" -mtiny -Os -std=gnu23 -D_COSMO_SOURCE -I"$SRC" -c dlopen.c -o dlopen.o)
    "$CC/bin/x86_64-linux-cosmo-ar" r "$d/libcosmo.a" "$p/dlopen.o"   # (replaces the member of that name)
    echo "x86-64 dlopen.o rebuilt with cosmo-dlopen-tls.patch"
  fi
  if [ $arch = x86_64 ]; then
    # Cosmopolitan's CPU check (_init_kCpuids, libc/nexgen32e/kcpuids.S) clears the AVX2 and AVX-512 bits of CPUID leaf 7
    # when the system hasn't turned AVX on, but it skips that clearing altogether when leaf 1 doesn't report AVX. A
    # virtual machine can hide AVX in leaf 1 and still pass leaf 7 through: macOS 10.14 in a VM on a Core Ultra 9 275HX
    # does. strstr() then takes its AVX2 path and the program dies with SIGILL ("Illegal instruction: 4"). Make that
    # branch go to the clearing code instead (je +0x4f -> je +0x26).
    python3 - "$d/libcosmo.a" <<'PY'
import sys
p = sys.argv[1]; b = open(p, "rb").read()
old = bytes.fromhex("41f6401b10744f41f6401b08741f"); new = bytes.fromhex("41f6401b10742641f6401b08741f")
assert b.count(old) == 1, "kcpuids.o is not the cosmocc 5.0.0 one: check the AVX2 clearing by hand"
open(p, "wb").write(b.replace(old, new)); print("x86-64 kcpuids.o: AVX2 cleared when leaf 1 has no AVX")
PY
  fi
  # lld can't read the zlib-compressed debug sections.
  STRIP=$([ $arch = x86_64 ] && echo "$STRIP_X86" || echo "$STRIP_A64")
  for f in "$d"/*.[oa]; do "$STRIP" --strip-debug "$f"; done
  # Fix up the linker scripts, which were written for GNU ld, so that lld output can be
  # joined into a fat binary by apelink (see make_apelink_wasm.sh):
  #  - the address-0 .zip output section confuses lld ("output file too large") and makes
  #    apelink look for a zip directory; nothing in a plain program uses it, so drop it;
  #  - ape.lds picks the PE entry point with !DEFINED(EfiMain), which lld evaluates too late;
  #  - aarch64.lds relies on DATA_SEGMENT_ALIGN, which lld does not implement: start the data
  #    segment on its own page so the loadable segments don't share a page (apelink insists).
  python3 - "$d/$([ $arch = x86_64 ] && echo ape || echo aarch64).lds" $arch <<'PY'
import re, sys
p, arch = sys.argv[1], sys.argv[2]
s = open(p).read()
s, n = re.subn(r"  \.zip 0 : \{.*?\n  \}\n", "  __zip_cdir_start = 0; __zip_cdir_size = 0;\n", s, count=1, flags=re.S)
assert n == 1
s = s.replace("/DISCARD/ : {", "/DISCARD/ : {\n    *(.zip.file .zip.cdir .zip.eocd)", 1)
if arch == "x86_64":
    assert " && !DEFINED(EfiMain)" in s
    s = s.replace(" && !DEFINED(EfiMain)", "")
else:
    assert s.count("  .tdata : {\n") == 1
    s = s.replace("  .tdata : {\n", "  . = ALIGN(CONSTANT(MAXPAGESIZE));\n  .tdata : {\n", 1)
    s = s.replace(". = DATA_SEGMENT_ALIGN(CONSTANT(MAXPAGESIZE), CONSTANT(COMMONPAGESIZE));", ". = ALIGN(CONSTANT(MAXPAGESIZE));")
    s = s.replace(". = DATA_SEGMENT_RELRO_END(24, .);", "").replace(". = DATA_SEGMENT_END(.);", "")
open(p, "w").write(s)
PY
  pack cosmo-$arch
done

# The loaders and loader source that apelink bundles into a fat binary.
mkdir -p "$WORK/sysroots/cosmo-ape/lib"
cp "$CC/bin"/{ape-x86_64.elf,ape-aarch64.elf,ape-m1.c} "$WORK/sysroots/cosmo-ape/lib/"
pack cosmo-ape
