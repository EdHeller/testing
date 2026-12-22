#!/usr/bin/env python3
"""emu_record_bgvram_state STATE.dst PLAN.json N OUT.json -- like emu_record_bgvram (how the BG VRAM of both 2D engines changes, as references into the ROM / zero fills / literal map numbers) but
from a save state with a key plan ([[frame, length, ["KEY_A", ...]], ...]); frame 0 holds the whole VRAM. Also writes `regs0` (display / BG control and scroll registers of both engines at frame 0), `bgcnt` (every change of the four BG control registers of each engine - the game re-points BGs at other tile / map blocks)
and `pal0` (the BG palettes at frame 0), which a replay needs as its starting point. Needs the rebuilt py-desmume, RSPC_ROM and RSPC_ENTRY_CACHE."""
import os, sys, json, pickle, struct, collections
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
import numpy as np
from desmume.emulator import DeSmuME
import desmume.controls as C

STATE, PLAN, N, out = sys.argv[1], json.load(open(sys.argv[2])), int(sys.argv[3]), sys.argv[4]
ents = pickle.load(open(os.environ["RSPC_ENTRY_CACHE"], "rb"))
idx = collections.defaultdict(list)
for n, es in ents.items():
    for i, e in enumerate(es):
        for o in range(0, len(e) - 31, 32):
            c = bytes(e[o:o + 32])
            if any(c):
                idx[c].append((n, i, o))
emu = DeSmuME(); emu.open(os.environ["RSPC_ROM"]); emu.savestate.load_file(STATE)
cur = set()


def drive(i):
    global cur
    want = set()
    for st, ln, ks in PLAN:
        if st <= i < st + ln:
            want |= set(ks)
    for k in want - cur:
        emu.input.keypad_add_key(C.keymask(getattr(C.Keys, k)))
    for k in cur - want:
        emu.input.keypad_rm_key(C.keymask(getattr(C.Keys, k)))
    cur = want


rd = lambda a, n: bytes(emu.memory.unsigned[a:a + n])
BASES = ((0x06000000, 0x80000), (0x06200000, 0x20000))
prev = [np.zeros(sz // 32 * 32, dtype=np.uint8).reshape(-1, 32) for _b, sz in BASES]
events, cache = {}, {}
regs0 = {}
bgcnt = {"main": [], "sub": []}


def source(chunk):
    k = bytes(chunk)
    if k not in cache:
        h = idx.get(k)
        cache[k] = h[0] if h else None
    return cache[k]


for f in range(N):
    drive(f); emu.cycle()
    for nm, b in (("main", 0x04000008), ("sub", 0x04001008)):
        v = list(struct.unpack("<4H", rd(b, 8)))
        if not bgcnt[nm] or bgcnt[nm][-1][1] != v:
            bgcnt[nm].append([f, v])
    if f == 0:
        for nm, b in (("main", 0x04000000), ("sub", 0x04001000)):
            r = dict(dispcnt=struct.unpack("<I", rd(b, 4))[0])
            for bg in range(4):
                r[f"bgcnt{bg}"] = struct.unpack("<H", rd(b + 8 + 2 * bg, 2))[0]
                r[f"hofs{bg}"] = r[f"vofs{bg}"] = 0
            regs0[nm] = r
        allpal = rd(0x05000000, 0x800)
        pal0 = [[0, o, allpal[o:o + 2].hex()] for o in list(range(0, 0x200, 2)) + list(range(0x400, 0x600, 2)) if allpal[o:o + 2] != b"\0\0"]
    ev = []
    for eng, (base, size) in enumerate(BASES):
        cur_v = np.frombuffer(rd(base, size), dtype=np.uint8).reshape(-1, 32)
        changed = np.nonzero((cur_v != prev[eng]).any(axis=1))[0]
        run = None
        for c in changed:
            chunk = cur_v[c]
            src = ("zero",) if (not chunk.any() and f > 0) else source(chunk)
            if src and src != ("zero",):
                if run and run[0] == "rom" and run[1][0] + run[1][4] == c and run[1][1] == src[0] and run[1][2] == src[1] and run[1][3] + 32 * run[1][4] == src[2]:
                    run[1][4] += 1
                else:
                    if run:
                        ev.append((eng, run))
                    run = ["rom", [int(c), src[0], src[1], src[2], 1]]
            else:
                if run:
                    ev.append((eng, run)); run = None
                ev.append((eng, ("zero", int(c)) if src == ("zero",) else ("lit", int(c), bytes(chunk).hex())))
        if run:
            ev.append((eng, run))
        prev[eng] = cur_v.copy()
    rows = []
    for eng, r in ev:
        if r[0] == "rom":
            c, pack, entry, eoff, n = r[1]
            rows.append([eng, c * 32, pack, entry, eoff, n * 32])
        elif r[0] == "zero":
            rows.append([eng, r[1] * 32, "z", 32])
        else:
            rows.append([eng, r[1] * 32, r[2]])
    if rows:
        events[str(f)] = rows
    if f % 200 == 0:
        print(f, len(events), flush=True)
json.dump(dict(start=0, end=N, events=events, regs=regs0, pal0=pal0, bgcnt=bgcnt), open(out, "w"), separators=(",", ":"))
print(out, N, "frames,", len(events), "frames with changes")
