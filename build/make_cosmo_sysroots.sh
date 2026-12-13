#!/bin/bash
# Builds the Cosmopolitan libc sysroot tarballs from a cosmocc release
# (https://github.com/jart/cosmopolitan/releases, cosmocc-<version>.zip, already unzipped).
#
# Why the "tiny" libraries: the normal cosmocc libraries rely on a patched GNU ld to
# set up IFUNC dispatch, which lld doesn't do (programs linked against them
# crash at startup). The -mtiny libraries have no IFUNCs and link fine with lld.
#
# Usage: build/make_cosmo_sysroots.sh <unzipped cosmocc dir> <work dir> <output dir>
# Output: sysroot-cosmo-headers.tar, sysroot-cosmo-x86_64.tar, sysroot-cosmo-aarch64.tar
set -euo pipefail

CC=$(realpath "$1"); WORK=$(realpath -m "$2"); OUT=$(realpath -m "$3")
# Strip with the GNU strip that comes with cosmocc: llvm-strip rewrites COMDAT groups as plain groups, and
# lld then no longer merges the duplicate PE import tables, which breaks the program on Windows.
STRIP_X86=${STRIP_X86:-$CC/bin/x86_64-linux-cosmo-strip}; STRIP_A64=${STRIP_A64:-$CC/bin/aarch64-linux-cosmo-strip}
mkdir -p "$OUT"; rm -rf "$WORK"; mkdir -p "$WORK"

pack() {
  (cd "$WORK" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner \
      -cf "$OUT/sysroot-$1.tar" "sysroots/$1")
  echo "$1: $(du -h "$OUT/sysroot-$1.tar" | cut -f1)"
}

# jart/cosmopolitan#1478: after commit 5ddb5c2 (newer than cosmocc 4.0.2) the Cosmopolitan TLS block
# is addressed through %fs instead of %gs on Linux/FreeBSD x86-64, and programs that load a host
# shared library with cosmo_dlopen() and call into it crash. The libraries bundled here must be the
# older, working kind: warn if the cosmocc given uses %fs.
OBJDUMP=${LLVM_OBJDUMP:-llvm-objdump}
if command -v "$OBJDUMP" >/dev/null; then
  lib=$CC/x86_64-linux-cosmo/lib/tiny/libcosmo.a
  fs=$("$OBJDUMP" -d --no-show-raw-insn "$lib" 2>/dev/null | grep -c '%fs:0x30' || true)
  gs=$("$OBJDUMP" -d --no-show-raw-insn "$lib" 2>/dev/null | grep -c '%gs:0x30' || true)
  if [ "$fs" -gt "$gs" ]; then
    echo "WARNING: this cosmocc addresses its TLS through %fs ($fs uses vs $gs for %gs): cosmo_dlopen() of host" >&2
    echo "         libraries will crash on Linux x86-64 (https://github.com/jart/cosmopolitan/issues/1478)." >&2
    echo "         Use cosmocc 4.0.2, or one with that issue fixed, or tests/playground/pg_cosmo_dlopen_test.js will fail." >&2
  else
    echo "TLS check: %gs ($gs uses) vs %fs ($fs uses): fine for cosmo_dlopen() (issue 1478 not present)"
  fi
fi

mkdir -p "$WORK/sysroots/cosmo-headers"
cp -r "$CC/include" "$WORK/sysroots/cosmo-headers/include"
pack cosmo-headers

for arch in x86_64 aarch64; do
  d=$WORK/sysroots/cosmo-$arch/lib; mkdir -p "$d"
  src=$CC/$arch-linux-cosmo/lib/tiny
  if [ $arch = x86_64 ]; then cp "$src"/{ape.o,crt.o,ape.lds,libcosmo.a,libcxx.a} "$d/"
  else cp "$src"/{crt.o,aarch64.lds,libcosmo.a,libcxx.a} "$d/"; fi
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
