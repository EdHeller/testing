"""Part of the automation pipeline (docs/PIPELINE.md): coverage-guided reading of a big routine.

    python tools/arm_lift.py 0x02032474 > mover.py          # lift it (block-dispatch fallback prints `if pc == 0x...:` blocks)
    RSPC_WORK=. RSPC_ROM=... python tools/pipeline/pc_coverage.py STATE.dst PLAN.json N 0x02032474 mover.py OUT.json
runs the emulator on a key plan ([[frame, len, [keys]]] or [frame, "poke", [x, y]]), hooks the entry and every block head of the lifted routine, and records for each frame which blocks ran for the
actor pointed to by r0 at entry (default: Rocket, 0x02143b20). Blocks that run only in the frames you care about (the dash, the catch ...) are the ones to read in the draft - a 7.6 KB routine
becomes a dozen blocks."""
import json
import os
import re
import struct
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
from desmume.emulator import DeSmuME  # noqa: E402
import desmume.controls as C          # noqa: E402


def main(state, plan_file, n, entry, draft, out, actor=0x02143B20):
    entry = int(entry, 0)
    leaders = sorted({int(m, 16) for m in re.findall(r"if pc == (0x[0-9a-f]+):", open(draft).read())})
    emu = DeSmuME()
    emu.open(os.environ["RSPC_ROM"])
    emu.savestate.load_file(state)
    K = C.Keys
    for k in dir(K):
        if k.startswith("KEY_"):
            emu.input.keypad_rm_key(C.keymask(getattr(K, k)))
    plan = json.load(open(plan_file))
    fr, cur, seq = [0], [None], {}

    def on_entry(a, s=0):
        cur[0] = emu.memory.register_arm9.r0

    def make(addr):
        def f(a, s=0):
            if cur[0] == actor:
                seq.setdefault(fr[0], []).append(addr)
        return f
    emu.memory.register_exec(entry, on_entry)
    for a in leaders:
        if a != entry:
            emu.memory.register_exec(a, make(a))
    for f in range(n):
        fr[0] = f
        for item in plan:
            if len(item) == 3 and item[1] == "poke":
                if f == item[0]:
                    emu.memory.write_long(actor, int(item[2][0] * 256) & 0xFFFFFFFF)
                    emu.memory.write_long(actor + 4, int(item[2][1] * 256) & 0xFFFFFFFF)
                continue
            st, ln, ks = item
            for k in ks:
                if f == st:
                    emu.input.keypad_add_key(C.keymask(getattr(K, k)))
                if f == st + ln:
                    emu.input.keypad_rm_key(C.keymask(getattr(K, k)))
        emu.cycle()
    json.dump({str(k): v for k, v in seq.items()}, open(out, "w"))
    print(out, len(seq), "frames with blocks of", hex(entry))


if __name__ == "__main__":
    main(*sys.argv[1:7])
