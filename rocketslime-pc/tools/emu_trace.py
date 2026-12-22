#!/usr/bin/env python3
"""emu_trace STATE.dst PLAN.json N OUT.json : the emulator's side of the lock-step differ.

Loads a save state, plays the key plan ([[frame, length, ["KEY_A", ...]], ...]) and writes, for every frame, the room id and the actor table (slot, type, x, y, z in pixels, state byte +0xb6,
layer +0x23, hit points +0xb8) of every live slot. The port's side is rspc/engine/trace.py; tools/trace_diff.py compares the two.
Needs py-desmume (see docs/emulator_notes.md) and RSPC_ROM."""
import json
import os
import struct
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
from desmume.emulator import DeSmuME  # noqa: E402
import desmume.controls as C          # noqa: E402

ACTORS, SIZE, SLOTS = 0x02143B20, 0x11C, 64


def main(state, plan_file, n, out):
    emu = DeSmuME()
    emu.open(os.environ["RSPC_ROM"])
    emu.savestate.load_file(state)
    plan = json.load(open(plan_file))
    K = C.Keys
    for k in dir(K):
        if k.startswith("KEY_"):
            emu.input.keypad_rm_key(C.keymask(getattr(K, k)))
    rd = lambda a, c: bytes(emu.memory.unsigned[a:a + c])
    frames = []
    for f in range(n):
        for item in plan:
            if len(item) == 3 and item[1] == "poke":              # [frame, "poke", [x, y]]: put Rocket there (24.8) at that frame
                if f == item[0]:
                    emu.memory.write_long(ACTORS, int(item[2][0] * 256) & 0xFFFFFFFF)
                    emu.memory.write_long(ACTORS + 4, int(item[2][1] * 256) & 0xFFFFFFFF)
                continue
            st, ln, ks = item
            for k in ks:
                if f == st:
                    emu.input.keypad_add_key(C.keymask(getattr(K, k)))
                if f == st + ln:
                    emu.input.keypad_rm_key(C.keymask(getattr(K, k)))
        emu.cycle()
        acts = []
        for s in range(SLOTS):
            b = ACTORS + s * SIZE
            t = rd(b + 0xB4, 1)[0]
            if not t:
                continue
            x, y, z = struct.unpack("<iii", rd(b, 12))
            acts.append(dict(slot=s, type=t, x=x / 256.0, y=y / 256.0, z=struct.unpack("<i", rd(b + 0x14, 4))[0] / 256.0, state=rd(b + 0xB6, 1)[0], layer=rd(b + 0x23, 1)[0],
                             hp=struct.unpack("<h", rd(b + 0xB8, 2))[0]))
        frames.append(dict(f=f, room=struct.unpack("<h", rd(0x213B068, 2))[0], actors=acts))
    json.dump(frames, open(out, "w"), separators=(",", ":"))
    print(out, len(frames), "frames")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4])
