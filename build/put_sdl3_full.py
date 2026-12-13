#!/usr/bin/env python3
"""Puts the full Linux SDL3 libraries of make_sdl3_linux_full.sh (X11, Wayland, audio ...) in place of the headless ones that
make_sdl3_glibc.sh and make_sdl3_dynamic.sh build, as the site offers them:
  sysroot-sdl3-glibc-<id>.tar   sysroots/glibc-<id>/usr/lib/dyn/libSDL3.so   <- libSDL3-<id>.so.0 (every architecture)
  sysroot-sdl3-libs.tar         sysroots/sdl3-libs/linux-x86_64/libSDL3.so.0 <- libSDL3-x86_64.so.0
                                sysroots/sdl3-libs/linux-aarch64/libSDL3-aarch64.so.0 <- libSDL3-aarch64.so.0
usage: put_sdl3_full.py <dir with libSDL3-<id>.so.0> <dir with the tars (changed in place)>"""
import io, os, sys, tarfile

full, tars = sys.argv[1:3]

def rewrite(tar, replace, add=()):
    """replace: {member name: file}; add: [(member name, file)] for members that are not there yet."""
    path = os.path.join(tars, tar)
    with tarfile.open(path) as t:
        members = [(m, t.extractfile(m).read() if m.isfile() else None) for m in t.getmembers()]
    names = {m.name for m, _ in members}
    with tarfile.open(path + '.new', 'w', format=tarfile.GNU_FORMAT) as t:
        # every parent directory gets its own entry (the page's untar makes a directory only from an entry)
        for d in sorted({'/'.join(n.split('/')[:i]) for n in names for i in range(1, n.rstrip('/').count('/') + 1)} - {n.rstrip('/') for n in names}):
            di = tarfile.TarInfo(d); di.type = tarfile.DIRTYPE; di.mode = 0o755; t.addfile(di); names.add(d)
        for m, data in members:
            if m.name in replace:
                data = open(replace[m.name], 'rb').read(); m.size = len(data); m.mode = 0o755
            t.addfile(m, io.BytesIO(data) if data is not None else None)
        for name, f in add:
            if name in names: continue
            for d in [os.path.dirname(name)]:
                if d not in names:
                    di = tarfile.TarInfo(d); di.type = tarfile.DIRTYPE; di.mode = 0o755; t.addfile(di); names.add(d)
            data = open(f, 'rb').read(); ti = tarfile.TarInfo(name); ti.size = len(data); ti.mode = 0o755
            t.addfile(ti, io.BytesIO(data))
    os.replace(path + '.new', path)
    print(tar, 'updated')

for id in ['x86_64', 'i386', 'aarch64', 'arm', 'riscv64']:
    so = os.path.join(full, f'libSDL3-{id}.so.0')
    if os.path.exists(so) and os.path.exists(os.path.join(tars, f'sysroot-sdl3-glibc-{id}.tar')):
        rewrite(f'sysroot-sdl3-glibc-{id}.tar', {f'sysroots/glibc-{id}/usr/lib/dyn/libSDL3.so': so})
if os.path.exists(os.path.join(tars, 'sysroot-sdl3-libs.tar')):
    rewrite('sysroot-sdl3-libs.tar', {'sysroots/sdl3-libs/linux-x86_64/libSDL3.so.0': os.path.join(full, 'libSDL3-x86_64.so.0')},
            [('sysroots/sdl3-libs/linux-aarch64/libSDL3-aarch64.so.0', os.path.join(full, 'libSDL3-aarch64.so.0'))])
