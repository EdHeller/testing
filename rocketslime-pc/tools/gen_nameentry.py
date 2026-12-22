#!/usr/bin/env python3
"""gen_nameentry STATE.dst PLAN.json OUT.json : the name entry screen of a new game (fresh save, empty name field) as a scene plan: the vram_plan references (ROM tile runs and palettes) plus the
tile-map blocks of every enabled background ("lits": layout numbers, not graphics) of both engines. Run in the py-desmume venv after tools/vram_plan.py."""
import os, sys, json, struct
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
from desmume.emulator import DeSmuME
state, planf, out = sys.argv[1:4]
plan = json.load(open(planf))
emu = DeSmuME(); emu.open(os.environ["RSPC_ROM"]); emu.savestate.load_file(state)
for _ in range(5):
    emu.cycle()
rd = lambda a, n: bytes(emu.memory.unsigned[a:a + n])
lits = {}
for nm, vbase, io in (("main", 0x06000000, 0x04000000), ("sub", 0x06200000, 0x04001000)):
    disp = struct.unpack("<I", rd(io, 4))[0]
    cnt = struct.unpack("<4H", rd(io + 8, 8))
    chunks = []
    for b in range(4):
        if not (disp >> (8 + b)) & 1:
            continue
        base = ((cnt[b] >> 8) & 31) * 0x800
        size = {0: 0x800, 1: 0x1000, 2: 0x1000, 3: 0x2000}[cnt[b] >> 14]
        chunks.append([base, rd(vbase + base, size).hex()])
    lits[nm] = chunks
plan["lits"] = lits
json.dump(plan, open(out, "w"))
print("wrote", out, {k: len(v) for k, v in lits.items()})
