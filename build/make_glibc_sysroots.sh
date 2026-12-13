#!/bin/bash
# Sysroots for building Linux programs that use the system's glibc (and libstdc++) instead of musl: the headers, start
# files and shared libraries of Ubuntu 22.04's glibc 2.35 and GCC 12 runtime, for x86-64, i386, ARM64, ARM and RISC-V.
# Programs built against them need glibc 2.35 or newer on the machine they run on (Ubuntu 22.04+, Debian 12+, Fedora 36+).
#
# Usage: build/make_glibc_sysroots.sh <work dir> <output dir>
# Output: sysroot-glibc-common.tar (the headers every architecture shares) and sysroot-glibc-<id>.tar
set -euo pipefail
WORK=$(realpath -m "$1"); OUT=$(realpath -m "$2"); mkdir -p "$WORK" "$OUT"
HERE=$(cd "$(dirname "$0")" && pwd)
python3 - "$WORK" <<'PY'
import gzip, os, re, sys, urllib.request
work = sys.argv[1]
ARCHS = {'x86_64': ('amd64', 'http://archive.ubuntu.com/ubuntu'), 'i386': ('i386', 'http://archive.ubuntu.com/ubuntu'),
         'aarch64': ('arm64', 'http://ports.ubuntu.com/ubuntu-ports'), 'arm': ('armhf', 'http://ports.ubuntu.com/ubuntu-ports'),
         'riscv64': ('riscv64', 'http://ports.ubuntu.com/ubuntu-ports')}
WANT = ['libc6', 'libc6-dev', 'linux-libc-dev', 'libgcc-s1', 'libgcc-12-dev', 'libstdc++6', 'libstdc++-12-dev']
vkey = lambda v: [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', v)]
for id, (arch, mirror) in ARCHS.items():
    best = {}
    for pocket, comp in (('jammy', 'main'), ('jammy-updates', 'main'), ('jammy', 'universe'), ('jammy-updates', 'universe')):
        data = gzip.decompress(urllib.request.urlopen(f'{mirror}/dists/{pocket}/{comp}/binary-{arch}/Packages.gz', timeout=120).read()).decode()
        for stanza in data.split('\n\n'):
            f = dict(l.split(': ', 1) for l in stanza.split('\n') if ': ' in l and not l.startswith(' '))
            if f.get('Package') in WANT and (f['Package'] not in best or vkey(f['Version']) > vkey(best[f['Package']]['Version'])):
                best[f['Package']] = f
    os.makedirs(f'{work}/dl/{id}', exist_ok=True)
    for n in WANT:
        dest = f'{work}/dl/{id}/{os.path.basename(best[n]["Filename"])}'
        if not os.path.exists(dest): urllib.request.urlretrieve(f'{mirror}/{best[n]["Filename"]}', dest)
PY
tarit() { (cd "$1" && tar --format=gnu --sort=name --owner=0 --group=0 --numeric-owner -cf "$2" "${@:3}"); }
for id in x86_64 i386 aarch64 arm riscv64; do
  r=$WORK/root/$id; rm -rf "$r"; mkdir -p "$r"
  for d in "$WORK"/dl/$id/*.deb; do dpkg-deb -x "$d" "$r"; done
  trip=$(ls "$r/usr/include" | grep -E -- '-linux-gnu' | head -1)          # e.g. x86_64-linux-gnu, arm-linux-gnueabihf
  gcc=$(ls -d "$r"/usr/lib/gcc/*/12 | head -1)
  s=$WORK/stage/$id/sysroots/glibc-$id; rm -rf "$WORK/stage/$id"; mkdir -p "$s/lib/$trip" "$s/usr/lib/$trip" "$s/usr/lib/gcc/12" "$s/usr/include"
  cp -r "$r/usr/include/$trip" "$s/usr/include/"                              # asm/, bits/, gnu/, sys/, c++/12/bits/c++config.h ...
  for f in libc.so.6 libm.so.6 libdl.so.2 libpthread.so.0 librt.so.1 libgcc_s.so.1 libstdc++.so.6 libmvec.so.1; do
    for d in lib usr/lib; do [ -e "$r/$d/$trip/$f" ] && { cp -L "$r/$d/$trip/$f" "$s/lib/$trip/"; break; }; done; done
  for f in "$r"/lib/ld-linux* "$r"/lib64/ld-linux*; do [ -e "$f" ] && { mkdir -p "$s/$(dirname "${f#$r/}")"; cp -L "$f" "$s/${f#$r/}"; }; done
  for f in crt1.o Scrt1.o crti.o crtn.o libc.so libc_nonshared.a libdl.a libpthread.a librt.a; do
    [ -e "$r/usr/lib/$trip/$f" ] && cp -L "$r/usr/lib/$trip/$f" "$s/usr/lib/$trip/"; done
  for f in crtbegin.o crtbeginS.o crtend.o crtendS.o libgcc.a libgcc_s.so; do cp -L "$gcc/$f" "$s/usr/lib/gcc/12/"; done
  cp -r "$r/usr/lib/gcc/$(basename "$(dirname "$gcc")")/12/include" "$s/usr/lib/gcc/12/" 2>/dev/null || true
  # Linker scripts so that -lm and -lstdc++ work: the packages only have these on some architectures.
  printf 'GROUP ( /lib/%s/libm.so.6 )\n' "$trip" > "$s/usr/lib/$trip/libm.so"
  printf 'GROUP ( /lib/%s/libstdc++.so.6 )\n' "$trip" > "$s/usr/lib/gcc/12/libstdc++.so"
  echo "$trip" > "$s/triplet"
  tarit "$WORK/stage/$id" "$OUT/sysroot-glibc-$id.tar" sysroots
  echo "glibc-$id ($trip): $(du -h "$OUT/sysroot-glibc-$id.tar" | cut -f1)"
done
# The headers all architectures share (taken from x86-64; the per-architecture directories are in each tar).
r=$WORK/root/x86_64; c=$WORK/stage/common/sysroots/glibc-common/usr; rm -rf "$WORK/stage/common"; mkdir -p "$c"
cp -r "$r/usr/include" "$c/"; rm -rf "$c/include/x86_64-linux-gnu" "$c/include/linux/a.out.h"
tarit "$WORK/stage/common" "$OUT/sysroot-glibc-common.tar" sysroots
echo "glibc-common: $(du -h "$OUT/sysroot-glibc-common.tar" | cut -f1)"
