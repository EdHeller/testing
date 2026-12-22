"""Emulator half of tools/arm_difftest.py (runs in the py-desmume venv, which has no capstone): runs routines on the real CPU and records what they did.

    python arm_difftest_emu.py STATE.dst JOBS.json OUT.json
JOBS = [[addr, [r0, r1, r2, r3]], ...]. OUT = {"ram": hex of main RAM when the test starts, "runs": [{addr, args, done, regs (r0..r11, sp, cpsr), changes {offset: hex of each 4-byte word that differs}}]}.

How a routine is started: py-desmume cannot set the program counter, so a small ARM stub is written into free RAM (0x023F8000) and the first instruction of a routine the game calls every frame
(0x020ace20, "is a script running") is replaced by a branch to it. The stub switches IRQs off, loads r0..r3 and a stack, zeroes r4..r11, calls the routine with blx and stores r0..r11, sp and CPSR
into a result block; then it spins. RAM is snapshotted by a hook the moment the patched instruction is reached, i.e. exactly what the routine sees. 0x023F0000..0x023FFFFF (stub, data, stack)
is excluded from the comparison."""
import json
import os
import struct
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
from desmume.emulator import DeSmuME  # noqa: E402

HOT = 0x020ACE20
STUB, DATA, RES, STACK = 0x023F8000, 0x023F9000, 0x023F9100, 0x023FF000
BASE = 0x02000000


def assemble(target):
    """The stub: 3 words of set-up, the argument loads, the call, the result stores and a spin loop, then a literal pool."""
    code = []
    pool = {}                      # name -> value
    order = ["data", "stack", "target", "res"]
    vals = {"data": DATA, "stack": STACK, "target": target, "res": RES}

    def ldr_pool(reg, name):       # placeholder, patched once the code length is known
        code.append(("ldr", reg, name))

    code.append(0xE321F0DF)                                   # msr cpsr_c, #0xdf   (system mode, IRQ + FIQ off, ARM state)
    ldr_pool(12, "data")
    code.append(0xE89C000F)                                   # ldmia r12, {r0-r3}
    for r in range(4, 12):
        code.append(0xE3A00000 | (r << 12))                   # mov rN, #0
    ldr_pool(13, "stack")
    ldr_pool(12, "target")
    code.append(0xE12FFF3C)                                   # blx r12
    ldr_pool(12, "res")
    code.append(0xE88C0FFF)                                   # stmia r12, {r0-r11}
    code.append(0xE58CD030)                                   # str sp, [r12, #0x30]
    code.append(0xE10F0000)                                   # mrs r0, cpsr
    code.append(0xE58C0034)                                   # str r0, [r12, #0x34]
    code.append(0xE3A00001)                                   # mov r0, #1
    code.append(0xE58C0038)                                   # str r0, [r12, #0x38]
    code.append(0xEAFFFFFE)                                   # b .
    n = len(code)
    pool_at = {name: STUB + 4 * (n + i) for i, name in enumerate(order)}
    words = []
    for k, c in enumerate(code):
        if isinstance(c, tuple):
            _, reg, name = c
            off = pool_at[name] - (STUB + 4 * k + 8)
            words.append(0xE59F0000 | (reg << 12) | off)      # ldr rN, [pc, #off]
        else:
            words.append(c)
    words += [vals[name] for name in order]
    return struct.pack("<%dI" % len(words), *words)


def main(state, jobs_file, out):
    emu = DeSmuME()
    emu.open(os.environ["RSPC_ROM"])
    emu.savestate.load_file(state)
    emu.cycle()
    snap = {}
    armed = [False]

    def at_hot(a, s=0):
        if armed[0] and "ram" not in snap:
            snap["ram"] = bytes(emu.memory.unsigned[BASE:BASE + 0x400000])
    emu.memory.register_exec(HOT, at_hot)
    ram0 = None
    runs = []
    rd = lambda a, n: bytes(emu.memory.unsigned[a:a + n])
    noise = None
    jobs = [[0x020ACE34, [0, 0, 0, 0]]] + json.load(open(jobs_file))          # job 0: a bare `bx lr` - whatever changes meanwhile is the other CPU / DMA, not the routine
    for addr, args in jobs:
        emu.savestate.load_file(state)
        emu.cycle()
        stub = assemble(addr)
        for k in range(0, len(stub), 4):
            emu.memory.write_long(STUB + k, struct.unpack_from("<I", stub, k)[0])
        for k, v in enumerate(args):
            emu.memory.write_long(DATA + 4 * k, v & 0xFFFFFFFF)
        for k in range(0, 0x40, 4):
            emu.memory.write_long(RES + k, 0)
        snap.clear()
        armed[0] = True
        b = 0xEA000000 | (((STUB - (HOT + 8)) >> 2) & 0xFFFFFF)
        emu.memory.write_long(HOT, b)
        done = False
        for _ in range(4):
            emu.cycle()
            if struct.unpack("<I", rd(RES + 0x38, 4))[0] == 1:
                done = True
                break
        armed[0] = False
        if not done or "ram" not in snap:
            runs.append(dict(addr=addr, args=args, done=False))
            continue
        r = struct.unpack("<14I", rd(RES, 0x38))
        after = bytes(emu.memory.unsigned[BASE:BASE + 0x400000])
        base = snap["ram"]
        lo, hi = 0x023F0000 - BASE, 0x02400000 - BASE
        ch = {i: after[i:i + 4].hex() for i in range(0, lo, 4) if after[i:i + 4] != base[i:i + 4] and not (HOT - BASE <= i < HOT - BASE + 4)}
        if noise is None:
            noise = set(ch)
            continue
        ch = {i: v for i, v in ch.items() if i not in noise}
        if ram0 is None:
            ram0 = base
        runs.append(dict(addr=addr, args=args, done=True, regs=list(r[:12]) + [r[12], r[13]], ram=base.hex() if base != ram0 else None, changes=ch))
    json.dump(dict(ram=(ram0 or bytes(0)).hex(), noise=sorted(noise or ()), runs=runs), open(out, "w"))
    print(out, len(runs), "runs")


if __name__ == "__main__":
    main(*sys.argv[1:4])
