"""Emulator half of tools/arm_difftest.py --live (py-desmume venv): capture REAL calls of ARM9 routines and their results, no routine is started by hand.

    python arm_difftest_live.py STATE.dst OUT_DIR FRAMES ADDRS.json
For each routine in ADDRS.json (a list of addresses; hooked at its entry) the first call the game makes is recorded: registers r0..r12 / sp / lr and all of main RAM at entry, then - the return
address is swapped for a RAM stub (`ldr pc, [saved lr]`) that is hooked - registers and RAM at the return. The game carries on undisturbed. One zlib-compressed JSON per routine goes to OUT_DIR."""
import base64
import json
import os
import struct
import sys
import zlib

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
from desmume.emulator import DeSmuME  # noqa: E402

BASE = 0x02000000
STUB, SAVED = 0x023FF800, 0x023FFF00       # the return stub and the word holding the saved LR (inside the excluded region 0x023F0000+)


def main(state, out, frames, addrs_file):
    os.makedirs(out, exist_ok=True)
    emu = DeSmuME()
    emu.open(os.environ["RSPC_ROM"])
    emu.savestate.load_file(state)
    R = emu.memory.register_arm9
    addrs = json.load(open(addrs_file))
    off = SAVED - (STUB + 8)                                  # ldr pc, [pc, #off]
    emu.memory.write_long(STUB, 0xE59FF000 | off)
    done, active, frame = set(), {}, [0]

    def regs():
        return [getattr(R, "r%d" % i) & 0xFFFFFFFF for i in range(13)] + [R.sp & 0xFFFFFFFF, R.lr & 0xFFFFFFFF]

    def snap_ram():
        """main RAM (4 MB) + DTCM (16 KB at 0x027e0000) + ITCM (32 KB at 0x01000000)"""
        return zlib.compress(bytes(emu.memory.unsigned[BASE:BASE + 0x400000]) + bytes(emu.memory.unsigned[0x027E0000:0x027E4000]) + bytes(emu.memory.unsigned[0x01000000:0x01008000]), 1)

    def make_entry(addr):
        def f(a, s=0):
            if addr in done or active:
                return
            active["addr"] = addr
            active["frame"] = frame[0]
            active["in"] = regs()
            active["cpsr"] = R.cpsr & 0xFFFFFFFF
            active["ram_in"] = snap_ram()
            emu.memory.write_long(SAVED, R.lr & 0xFFFFFFFF)
            R.lr = STUB
        return f

    def at_stub(a, s=0):
        if not active:
            return
        addr = active["addr"]
        rec = dict(addr=addr, cpsr=active["cpsr"], cpsr_out=R.cpsr & 0xFFFFFFFF, regs_in=active["in"], regs_out=regs(), ram_in=base64.b64encode(active["ram_in"]).decode(), ram_out=base64.b64encode(snap_ram()).decode())
        json.dump(rec, open(os.path.join(out, "%08x.json" % addr), "w"))
        done.add(addr)
        active.clear()
    emu.memory.register_exec(STUB, at_stub)
    for a in addrs:
        emu.memory.register_exec(a, make_entry(a))
    for fr in range(frames):
        frame[0] = fr
        if active and fr - active["frame"] > 1:                 # a routine that does not return (the main loop, a task switch): give it up
            done.add(active["addr"])
            active.clear()
        emu.cycle()
    print(len(done), "of", len(addrs), "routines captured in", frames, "frames")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4])
