#!/bin/sh
# Boots Alpine's kernel under QEMU full-system emulation with a tiny initramfs (Alpine minirootfs + the test
# programs), runs every program inside Alpine (musl), prints their output and powers off.
# usage: run_alpine.sh <x86_64|aarch64> <bindir> [workdir]
#   bindir holds <target>/program and cosmo-fat/program.com as written by build_binaries.js
set -e
ARCH=$1; BIN=$2; K=${KIT:-/home/user/kit/qemu}; W=${3:-$K/work-$ARCH}; A=$K/alpine
rm -rf "$W"; mkdir -p "$W/root"; cd "$W"
/usr/bin/tar xzf $A/alpine-minirootfs-*-$ARCH.tar.gz -C root --no-same-owner
mkdir -p root/t
case $ARCH in
  x86_64)  cp "$BIN/linux-x86_64/program" root/t/musl_native; QEMU="qemu-system-x86_64 -M q35 -cpu max -m 1024 -smp 2"; KERNEL=$A/net-x86_64/vmlinuz-virt; CON=ttyS0 ;;
  aarch64) cp "$BIN/linux-aarch64/program" root/t/musl_native; QEMU="qemu-system-aarch64 -M virt -cpu ${CPU:-cortex-a72} -m 1024 -smp 2"; KERNEL=$A/net-aarch64/Image; CON=ttyAMA0 ;;
esac
cp "$BIN/cosmo-fat/program.com" root/t/fat.com
cat > root/init <<INIT
#!/bin/sh
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev 2>/dev/null
echo "== uname: \$(uname -a)"; echo "== cpu: \$(grep -m1 -i 'model name\|Features' /proc/cpuinfo | cut -c1-120)"
echo "== musl: \$(ls /lib/ld-musl-*)"
chmod +x /t/*
echo "== T1 static musl program built by the site"; /t/musl_native; echo "RESULT T1 rc=\$?"
echo "== T2 Cosmopolitan fat APE, run through sh"; sh /t/fat.com; echo "RESULT T2 rc=\$?"
echo "== T3 Cosmopolitan fat APE, run directly"; /t/fat.com; echo "RESULT T3 rc=\$?"
echo ALPINE-TESTS-DONE
poweroff -f
INIT
chmod +x root/init
(cd root && find . | cpio -o -H newc -R 0:0 2>/dev/null | gzip -1) > initramfs.gz
timeout ${TMO:-600} $QEMU -nographic -no-reboot -kernel $KERNEL -initrd initramfs.gz -append "console=$CON rdinit=/init panic=-1 quiet" 2>&1 | tee run.log | tr -d '\r'
