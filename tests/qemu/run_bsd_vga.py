#!/usr/bin/env python3
"""Runs the Cosmopolitan fat program inside a BSD installer ISO under QEMU (TCG, no serial console needed):
boots on the emulated VGA, types commands through the QEMU monitor (sendkey), and gets the output back
through a FAT disk the commands write to. A screenshot of the final screen is saved too.
usage: run_bsd_vga.py <openbsd|netbsd> <iso> <bindir> <workdir> [cpu]"""
import sys, os, subprocess, socket, time, shutil
kind, iso, bindir, work = sys.argv[1:5]; cpu = sys.argv[5] if len(sys.argv) > 5 else 'qemu64'
RUN = '''export HOME=/tmp TMPDIR=/tmp; (sysctl kern.version hw.model hw.machine; echo ==sh; cp /mnt/FAT.COM /tmp/f; chmod +x /tmp/f; sh /tmp/f; echo SHRC=$?; echo ==direct; /tmp/f; echo DRC=$?) > /mnt/OUT.TXT 2>&1
cat /mnt/OUT.TXT
sync
'''
shutil.rmtree(work, ignore_errors=True); os.makedirs(work)
os.chdir(work)
# a FAT16 volume inside an MBR partition at 1 MiB (the BSD installers do not mount a bare, partition-less FAT disk)
import struct
subprocess.check_call(['truncate', '-s', '15M', 'vol.img'])
subprocess.check_call(['mformat', '-i', 'vol.img', '::'])
open('RUN.SH', 'w').write(RUN)
subprocess.check_call(['mcopy', '-i', 'vol.img', bindir + '/cosmo-fat/program.com', '::/FAT.COM'])
subprocess.check_call(['mcopy', '-i', 'vol.img', 'RUN.SH', '::/RUN.SH'])
vol = open('vol.img', 'rb').read(); img = bytearray(1024 * 1024) + vol; total = len(img) // 512
img[446:462] = struct.pack('<B3sB3sII', 0x80, b'\x00\x00\x00', 0x06, b'\xff\xff\xff', 2048, total - 2048)
img[510:512] = b'\x55\xaa'; open('fat.img', 'wb').write(img)
q = subprocess.Popen(['qemu-system-x86_64', '-M', 'pc', '-cpu', cpu, '-m', '1024', '-display', 'none', '-serial', 'file:ser.txt',
    '-monitor', 'unix:mon.sock,server,nowait', '-cdrom', iso, '-boot', 'd', '-drive', 'file=fat.img,format=raw,if=virtio'])
time.sleep(3)
s = socket.socket(socket.AF_UNIX); s.connect('mon.sock'); time.sleep(1); s.recv(65536)
SHIFT = {'>': '.', '<': 'comma', '&': '7', ';': None, '$': '4', '?': 'slash', '|': 'backslash', ':': None, '_': 'minus', '+': 'equal', '(': '9', ')': '0', '"': 'apostrophe', '*': '8', '~': 'grave'}
PLAIN = {' ': 'spc', '\n': 'ret', '/': 'slash', '.': 'dot', '-': 'minus', '=': 'equal', ';': 'semicolon', ',': 'comma', "'": 'apostrophe', '\\': 'backslash'}
def key(k): s.send(('sendkey %s\n' % k).encode()); time.sleep(0.12)
def typ(t):
    for c in t:
        if c.isupper(): key('shift-' + c.lower())
        elif c == ':': key('shift-semicolon')
        elif c in SHIFT and SHIFT[c]: key('shift-' + SHIFT[c])
        elif c in PLAIN: key(PLAIN[c])
        else: key(c)
def shot(name):
    s.send(('screendump %s.ppm\n' % name).encode()); time.sleep(1.5)
    try:
        subprocess.call(['python3', '-I', '-c', 'from PIL import Image;Image.open("%s.ppm").save("%s.png")' % (name, name)])
    except Exception: pass
if kind == 'openbsd':
    time.sleep(8); key('ret')            # boot> prompt of the CD loader: boot the default (bsd.rd)
    time.sleep(float(os.environ.get('BOOT_WAIT', 90)))
    shot('s1_installer')
    typ('s\n'); time.sleep(6)
    cmds = ['cd /dev && sh MAKEDEV sd0 && cd /', 'mount -t msdos /dev/sd0i /mnt', 'sh /mnt/RUN.SH', 'umount /mnt']
else:   # netbsd: sysinst menus -> Utility menu -> Run /bin/sh
    time.sleep(float(os.environ.get('BOOT_WAIT', 120)))
    shot('s1_language'); key('ret'); time.sleep(3)
    shot('s1b_keyboard'); key('ret'); time.sleep(3)
    shot('s1c_main'); typ('e\n'); time.sleep(3)
    shot('s1d_utility'); typ('a\n'); time.sleep(4)
    shot('s1e_shell')
    cmds = ['dmesg | grep -i "^ld0\\|vioblk\\|^cpu0" | head -5', 'mount -t msdos /dev/ld0e /mnt', 'sh /mnt/RUN.SH', 'umount /mnt']
for c in cmds:
    typ(c + '\n'); time.sleep(float(os.environ.get('CMD_WAIT', 8)))
shot('s2_final')
s.send(b'quit\n'); time.sleep(1); q.kill()
subprocess.call(['mcopy', '-i', 'fat.img@@1M', '::/OUT.TXT', 'OUT.TXT'])
print(open('OUT.TXT', errors='replace').read() if os.path.exists('OUT.TXT') else 'no OUT.TXT produced (see s2_final.png)')
