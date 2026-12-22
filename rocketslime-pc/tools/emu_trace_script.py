#!/usr/bin/env python3
"""emu_trace_script STATE.dst N OUT.json PLAN.json -- load a save state, press keys by PLAN ([[frame, length, ["KEY_A", ...]], ...]) and log every command the story-script interpreter starts
(hook on the dispatch `blx` at 0x020ac7e8): [frame, script position in its entry, type, slot]. The script base is the state's +4 (0x02210fe0), the position is made relative to it - add the
offset the director requested (0xb03 for the garden after the clean sweep) to get positions in ppt_data.bin[6]. Needs the rebuilt py-desmume and RSPC_ROM."""
import os, sys, json, struct
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
from desmume.emulator import DeSmuME
import desmume.controls as C

emu = DeSmuME(); emu.open(os.environ["RSPC_ROM"])
emu.savestate.load_file(sys.argv[1]); N = int(sys.argv[2]); out = sys.argv[3]; PLAN = json.load(open(sys.argv[4]))
R = emu.memory.register_arm9; F = [0]; log = []
rd = lambda a, n: bytes(emu.memory.unsigned[a:a + n])
u32 = lambda a: struct.unpack("<I", rd(a, 4))[0]


def cb(addr, size=0):
    vm = 0x2210fdc
    base, ptr = u32(vm + 4), u32(vm + 8)
    log.append([F[0], ptr - base, rd(ptr, 1)[0], (R.r8 - u32(vm + 0x14)) // 0x48])


emu.memory.register_exec(0x020ac7e8, cb)
for j in range(N):
    F[0] = j
    for st, ln, ks in PLAN:
        for k in ks:
            if j == st:
                emu.input.keypad_add_key(C.keymask(getattr(C.Keys, k)))
            if j == st + ln:
                emu.input.keypad_rm_key(C.keymask(getattr(C.Keys, k)))
    emu.cycle()
json.dump(log, open(out, "w")); print(len(log), "commands")
