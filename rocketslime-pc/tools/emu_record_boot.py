#!/usr/bin/env python3
"""emu_record_boot N OUT.json [START_FRAME] -- boot the game (no save state) and record, per frame, everything the two 2D engines show, for the opening / title replays:
  timeline : per engine the change lists of DISPCNT, BLDCNT, BLDALPHA, master brightness, plus the BG scroll writes (the game's setters 0x02021c28 / 0x020c5c9c)
  pal      : BG palette changes (frame, byte offset, hex) of both engines (sky colours, fades)
  oam      : per frame and engine the visible OAM entries [attr0, attr1, attr2, tile_source, palette] and the affine groups, where `tile_source` indexes `srcs` = [pack, entry, offset, length]
             (where the object's tile bytes came from in the ROM) and `palette` indexes `pals` = the 16 BGR555 values of the OBJ palette row *as it was in that frame*
             (so palette animation - the fireworks changing colour, monsters being tinted - is kept). Nothing of the game's graphics is stored, only references into the ROM.
Needs the rebuilt py-desmume, RSPC_ROM and RSPC_ENTRY_CACHE (rs/survey/allentries.pkl style cache)."""
import os, sys, json, pickle, struct, collections
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
from desmume.emulator import DeSmuME

N, out = int(sys.argv[1]), sys.argv[2]
first = int(sys.argv[3]) if len(sys.argv) > 3 else 0
ents = pickle.load(open(os.environ["RSPC_ENTRY_CACHE"], "rb"))
idx = collections.defaultdict(list)
for n, es in ents.items():
    for i, e in enumerate(es):
        for o in range(0, len(e) - 31, 32):
            c = e[o:o + 32]
            if any(c):
                idx[c].append((n, i, o))
emu = DeSmuME(); emu.open(os.environ["RSPC_ROM"])
# RSPC_PRESS_A=period:phase:length  presses A for `length` frames when frame % period == phase (the story walk that the recordings of the chapter use)
PRESS = [int(x) for x in os.environ["RSPC_PRESS_A"].split(":")] if os.environ.get("RSPC_PRESS_A") else None
if PRESS:
    import desmume.controls as C
    KEY_A = C.keymask(C.Keys.KEY_A)


def drive(i):
    if PRESS:
        per, ph, ln = PRESS
        if i % per == ph:
            emu.input.keypad_add_key(KEY_A)
        if i % per == ph + ln:
            emu.input.keypad_rm_key(KEY_A)

rd = lambda a, n: bytes(emu.memory.unsigned[a:a + n])
u32 = lambda a: struct.unpack("<I", rd(a, 4))[0]
u16 = lambda a: struct.unpack("<H", rd(a, 2))[0]
OBJ_DIMS = [[(8, 8), (16, 16), (32, 32), (64, 64)], [(16, 8), (32, 8), (32, 16), (64, 32)], [(8, 16), (8, 32), (16, 32), (32, 64)]]
srcs, srcmap, pals, palmap, cache = [], {}, [], {}, {}
F = [0]; scroll = []


def find(region):
    if region in cache:
        return cache[region]
    r = None
    j = next((k for k in range(0, len(region), 32) if any(region[k:k + 32])), None)
    if j is not None and region[j:j + 32] in idx:
        for (n, i, o) in idx[region[j:j + 32]]:
            st = o - j
            if st < 0:
                continue
            blob = ents[n][i][st:st + len(region)]
            if len(blob) == len(region) and all(a == b for a, b in zip(blob, region) if b):
                r = (n, i, st); break
        if r is None:
            best = 0
            for (n, i, o) in idx[region[j:j + 32]]:
                st = o - j
                if st < 0:
                    continue
                blob = ents[n][i][st:st + len(region)]
                if len(blob) < len(region):
                    continue
                score = sum(1 for a, b in zip(blob, region) if b and a == b)
                if score > best and score >= 0.9 * sum(1 for b in region if b):
                    best, r = score, (n, i, st)
    cache[region] = r
    return r


def wcb(addr, size):
    R = emu.memory.register_arm9
    if 0x2021c00 <= R.pc < 0x2021e00:
        scroll.append((F[0], 1 if addr & 0x1000 else 0, (addr & 0xF) // 4, R.r1 & 0xFFFFFFFF))
    elif 0x20c5c00 <= R.pc < 0x20c5d00:
        scroll.append((F[0], 0, (addr & 0xF) // 4, R.r0 & 0xFFFFFFFF))


emu.memory.register_write(0x04000010, wcb, size=0x10); emu.memory.register_write(0x04001010, wcb, size=0x10)
regs, pal, oam = [], [], []
prevpal = None
for f in range(N):
    F[0] = f; drive(f); emu.cycle()
    regs.append([[u32(b), u16(b + 0x50), u16(b + 0x52), u16(b + 0x54), u16(b + 0x6C)] for b in (0x04000000, 0x04001000)])
    allpal = rd(0x05000000, 0x800)
    if prevpal is not None and allpal != prevpal:
        for o in list(range(0, 0x200, 2)) + list(range(0x400, 0x600, 2)):          # BG palettes of both engines
            if allpal[o:o + 2] != prevpal[o:o + 2]:
                pal.append([f, o, allpal[o:o + 2].hex()])
    prevpal = allpal
    if f < first:
        oam.append(None)
        continue
    row = []
    for si, (base, vram, vsize, pbase, regb) in enumerate(((0x07000000, 0x06400000, 0x40000, 0x05000200, 0x04000000), (0x07000400, 0x06600000, 0x20000, 0x05000600, 0x04001000))):
        o = rd(base, 0x400); mem = rd(vram, vsize); pl = rd(pbase, 0x200)
        disp = struct.unpack("<I", rd(regb, 4))[0]
        mult = 32 << ((disp >> 20) & 3)
        ent, mats = [], {}
        for k in range(128):
            a0, a1, a2 = struct.unpack_from("<3H", o, k * 8)
            rot = (a0 >> 8) & 1
            if (not rot and (a0 >> 9) & 1) or (a0 >> 14) == 3:
                continue
            y = a0 & 255
            w, h = OBJ_DIMS[a0 >> 14][a1 >> 14]
            if 192 <= y and y + h <= 256:
                continue                                           # parked below the screen
            c256 = (a0 >> 13) & 1
            nbytes = w * h // 64 * (64 if c256 else 32)
            t = a2 & 0x3FF
            region = mem[t * mult:t * mult + nbytes]
            src = find(region) if len(region) == nbytes else None
            sid = None
            if src is not None:
                key = (src, nbytes)
                if key not in srcmap:
                    srcmap[key] = len(srcs); srcs.append([src[0], src[1], src[2], nbytes])
                sid = srcmap[key]
            bank = a2 >> 12
            prow = struct.unpack("<16H", pl[bank * 32:bank * 32 + 32]) if not c256 else struct.unpack("<256H", pl)
            if prow not in palmap:
                palmap[prow] = len(pals); pals.append(list(prow))
            ent.append([a0, a1, a2, sid, palmap[prow]])
            if rot:
                g = (a1 >> 9) & 31
                mats[g] = list(struct.unpack("<4h", o[g * 32 + 6:g * 32 + 8] + o[g * 32 + 14:g * 32 + 16] + o[g * 32 + 22:g * 32 + 24] + o[g * 32 + 30:g * 32 + 32]))
        row.append([ent, mats, mult])
    oam.append(row)
    if f % 200 == 0:
        print(f, len(srcs), len(pals), flush=True)


def bright(v):
    mode, fv = (v >> 14) & 3, min(16, v & 31)
    return fv if mode == 1 else -fv if mode == 2 else 0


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
json.dump(dict(end=N, timeline=tl, pal=pal, oam=oam, srcs=srcs, pals=pals), open(out, "w"), separators=(",", ":"))
print(out, N, "frames,", len(srcs), "tile sources,", len(pals), "palette rows,", len(pal), "BG palette changes,", sum(len(r[0][0]) + len(r[1][0]) for r in oam if r), "OAM entries")
