#!/usr/bin/env python3
"""emu_record_bgvram N OUT.json [START] -- boot the game and record how the BG VRAM of both 2D engines changes from frame START on: the title's crowd of monsters, for one, is not made of
objects but of BG0 tiles the game re-uploads every few frames.
Per frame the changed 32-byte chunks are merged into runs and written as references into the ROM: [engine, vram_offset, pack, entry, entry_offset, length] (engine 0 = main BG VRAM
0x06000000, 1 = sub BG VRAM 0x06200000); chunks that are not found in the ROM (tile maps the game writes at run time) are kept as literal layout numbers [engine, offset, hex].
Frame START holds the whole VRAM; later frames only what changed. Needs the rebuilt py-desmume, RSPC_ROM and RSPC_ENTRY_CACHE."""
import os, sys, json, pickle, collections
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
import numpy as np
from desmume.emulator import DeSmuME

N, out = int(sys.argv[1]), sys.argv[2]
start = int(sys.argv[3]) if len(sys.argv) > 3 else 2150
ents = pickle.load(open(os.environ["RSPC_ENTRY_CACHE"], "rb"))
idx = collections.defaultdict(list)
for n, es in ents.items():
    for i, e in enumerate(es):
        for o in range(0, len(e) - 31, 32):
            c = bytes(e[o:o + 32])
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

BASES = ((0x06000000, 0x80000), (0x06200000, 0x20000))
prev = [np.zeros(sz // 32 * 32, dtype=np.uint8).reshape(-1, 32) for _b, sz in BASES]
events = {}
cache = {}
runs_total = lits_total = 0


def source(chunk):
    k = bytes(chunk)
    if k not in cache:
        h = idx.get(k)
        cache[k] = h[0] if h else None
    return cache[k]


for f in range(N):
    drive(f); emu.cycle()
    if f < start:
        continue
    ev = []
    for eng, (base, size) in enumerate(BASES):
        cur = np.frombuffer(bytes(emu.memory.unsigned[base:base + size]), dtype=np.uint8).reshape(-1, 32)
        changed = np.nonzero((cur != prev[eng]).any(axis=1))[0]
        run = None                                   # [first_chunk, pack, entry, entry_off, nchunks] or ['lit', first_chunk, hex]
        for c in changed:
            chunk = cur[c]
            if not chunk.any() and f > start:
                src = ("zero",)
            else:
                src = source(chunk)
            if src and src != ("zero",):
                if run and run[0] == "rom" and run[1][0] + run[1][4] == c and run[1][1] == src[0] and run[1][2] == src[1] and run[1][3] + 32 * run[1][4] == src[2]:
                    run[1][4] += 1
                else:
                    if run:
                        ev.append((eng, run))
                    run = ["rom", [int(c), src[0], src[1], src[2], 1]]
            else:
                lit = ("lit", int(c), bytes(chunk).hex())
                if run:
                    ev.append((eng, run)); run = None
                ev.append((eng, lit))
        if run:
            ev.append((eng, run))
        prev[eng] = cur.copy()
    if ev:
        rows = []
        for eng, r in ev:
            if r[0] == "rom":
                c, pack, entry, eoff, n = r[1]
                rows.append([eng, c * 32, pack, entry, eoff, n * 32]); runs_total += 1
            else:
                rows.append([eng, r[1] * 32, r[2]]); lits_total += 1
        events[str(f)] = rows
    if f % 300 == 0:
        print(f, runs_total, lits_total, flush=True)
json.dump(dict(start=start, end=N, events=events), open(out, "w"), separators=(",", ":"))
print(out, N, "frames,", len(events), "frames with changes,", runs_total, "ROM runs,", lits_total, "literal chunks")
