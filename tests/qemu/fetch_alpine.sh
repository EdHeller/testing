#!/bin/sh
# Downloads Alpine 3.21 netboot kernels and minirootfs for x86_64 and aarch64 into <dir> (default /home/user/kit/qemu/alpine).
set -e
D=${1:-/home/user/kit/qemu/alpine}; B=https://dl-cdn.alpinelinux.org/alpine/v3.21/releases
mkdir -p "$D"; cd "$D"
for a in x86_64 aarch64; do
  f=$(curl -s $B/$a/ | grep -o "alpine-minirootfs-[0-9.]*-$a.tar.gz" | sort -uV | tail -1)
  [ -f "$f" ] || curl -sO $B/$a/$f
  mkdir -p net-$a; [ -f net-$a/vmlinuz-virt ] || curl -s -o net-$a/vmlinuz-virt $B/$a/netboot/vmlinuz-virt
done
# the aarch64 kernel is an EFI "zboot" image; QEMU's -kernel wants the plain arm64 Image inside it
python3 -I - "$D/net-aarch64" <<'PY'
import sys,struct,zlib,os
d=sys.argv[1];b=open(d+'/vmlinuz-virt','rb').read()
if b[4:8]==b'zimg':
    off,size=struct.unpack('<II',b[8:16]);ct=b[24:28].rstrip(b'\0')
    assert ct==b'gzip',ct
    open(d+'/Image','wb').write(zlib.decompress(b[off:off+size],31))
else:
    open(d+'/Image','wb').write(b)
print('aarch64 Image', os.path.getsize(d+'/Image'))
PY
