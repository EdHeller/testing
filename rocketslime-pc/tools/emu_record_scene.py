#!/usr/bin/env python3
"""emu_record_scene STATE.dst FRAMES OUT.json [FIRST_SPRITE_FRAME] -- run the real game from a save state and record, per frame, everything that makes a 2D scene move:
  regs   : per screen dispcnt, bldcnt, bldalpha, bldy, master brightness (change lists)
  scroll : BG scroll writes (the game's setter 0x02021c28.. is given the register address in r0 and hofs | vofs << 16 in r1)
  pal    : palette RAM changes (frame, byte offset, hex) after the first frame
  sprites: every Draw (0x0201ac50): OAM staging family, bank pack/entry, frame, x, y, flags
Needs py-desmume (the rebuilt 0.9.13 core), the ROM next to the project and rs/survey/allentries.pkl style entry cache (RSPC_ENTRY_CACHE)."""
import os, sys, struct, json, pickle, collections
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
from desmume.emulator import DeSmuME

state, N, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
first = int(sys.argv[4]) if len(sys.argv) > 4 else 0
rom = os.environ["RSPC_ROM"]
ents = pickle.load(open(os.environ["RSPC_ENTRY_CACHE"], "rb"))
emu = DeSmuME(); emu.open(rom)
emu.savestate.load_file(state)
rd = lambda a, n: bytes(emu.memory.unsigned[a:a + n])
u32 = lambda a: struct.unpack("<I", rd(a, 4))[0]
u16 = lambda a: struct.unpack("<H", rd(a, 2))[0]
F = [0]; scroll = []; calls = []; cache = {}; cur = [None]


def locate(addr, n=48):
    b = rd(addr, n)
    if b not in cache:
        cache[b] = None
        for p, es in ents.items():
            for i, e in enumerate(es):
                if e.find(b) >= 0:
                    cache[b] = (p, i); break
            if cache[b]: break
    return cache[b]


def wcb(addr, size):
    R = emu.memory.register_arm9
    if 0x2021c00 <= R.pc < 0x2021e00:                  # the generic setter: r1 = hofs | vofs << 16
        scroll.append((F[0], 1 if addr & 0x1000 else 0, (addr & 0xF) // 4, R.r1 & 0xFFFFFFFF))
    elif 0x20c5c00 <= R.pc < 0x20c5d00:               # the map scroller: r0 = hofs | vofs << 16 for BG0 (and BG1 / BG3 on flags)
        scroll.append((F[0], 0, (addr & 0xF) // 4, R.r0 & 0xFFFFFFFF))


def dcb(a, s=0):
    if F[0] < first:
        return
    R = emu.memory.register_arm9; sp = R.r0
    sg = lambda v: v - 65536 if v > 32767 else v
    cur[0] = dict(f=F[0], loc=locate(u32(sp)), frame=R.r1 & 0xFF, x=sg(R.r2 & 0xFFFF), y=sg(R.r3 & 0xFFFF), fl=u32(sp + 0x14), aff=struct.unpack("b", rd(sp + 0x11, 1))[0], push=[])
    calls.append(cur[0])


def pcb(a, s=0):
    if cur[0] is not None:
        cur[0]["push"].append(emu.memory.register_arm9.r0)


emu.memory.register_write(0x04000010, wcb, size=0x10); emu.memory.register_write(0x04001010, wcb, size=0x10)
emu.memory.register_exec(0x0201ac50, dcb); emu.memory.register_exec(0x0201a67c, pcb)
regs = []; pal = []; prevpal = rd(0x05000000, 0x800)
for i in range(N):
    F[0] = i; emu.cycle()
    regs.append([[u32(b), u16(b + 0x50), u16(b + 0x52), u16(b + 0x54), u16(b + 0x6C)] for b in (0x04000000, 0x04001000)])
    p = rd(0x05000000, 0x800)
    if p != prevpal:
        for o in range(0, 0x800, 2):
            if p[o:o + 2] != prevpal[o:o + 2]:
                pal.append([i, o, p[o:o + 2].hex()])
        prevpal = p


def bright(v):
    mode, f = (v >> 14) & 3, min(16, v & 31)
    return f if mode == 1 else -f if mode == 2 else 0


def ch(sel):
    o = []; prev = None
    for f, r in enumerate(regs):
        v = sel(r)
        if v != prev:
            o.append([f, v]); prev = v
    return o


tl = {}
for si, nm in ((0, "main"), (1, "sub")):
    tl[nm] = dict(disp=ch(lambda r: r[si][0]), bld=ch(lambda r: r[si][1]), alpha=ch(lambda r: r[si][2]), bright=ch(lambda r: bright(r[si][4])))
sc = collections.defaultdict(list)
for f, sub, bg, r1 in scroll:
    sc[(sub, bg)].append([f, r1 & 0xFFFF, (r1 >> 16) & 0xFFFF])
tl["scroll"] = {f"{'sub' if k[0] else 'main'}{k[1]}": [x for i, x in enumerate(v) if i == 0 or v[i - 1][1:] != x[1:]] for k, v in sc.items()}
packs = []; pk = {}; spr = collections.defaultdict(list)
for c in calls:
    if not c["push"] or not c["loc"]:
        continue
    p, e = c["loc"]
    if p not in pk:
        pk[p] = len(packs); packs.append(p)
    fl = c["fl"]
    spr[c["f"]].append([1 if c["push"][0] >> 24 == 1 else 2, pk[p], e, c["frame"], c["x"], c["y"], (fl & 3) | (((fl >> 2) & 31) << 2) | (((fl >> 8) & 15) << 7), c["aff"], c["push"][0], fl >> 16])
json.dump(dict(end=N, timeline=tl, packs=packs, sprites={str(f): v for f, v in sorted(spr.items())}, pal=pal), open(out, "w"), separators=(",", ":"))
print(out, N, "frames,", sum(len(v) for v in spr.values()), "sprite records,", len(pal), "palette changes")
