#!/usr/bin/env python3
"""handler_dossier ADDR|script:TYPE|actor:TYPE [...] : everything needed to port one routine, gathered from the ROM.

For a routine: size, the routines it calls (with their own sizes and whether they are already ported, from rspc/arm/ported.py), the RAM globals it reads / writes (literal-pool addresses), the
callers, and the disassembly. `script:N` resolves the start / per-frame handler of script command type N (tables 0x0212dd9c / 0x0212df18); `actor:N` the update handler of actor type N
(type record +0x08..). Use it to start a port: read the dossier, write the Python, then check it against the game with tools/emu_trace.py + tools/trace_diff.py."""
import glob
import os
import struct
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from rspc import cli                          # noqa: E402
from rspc.arm.dis import Image                # noqa: E402
from rspc.arm.ported import PORTED            # noqa: E402
from rspc.rom import actors                   # noqa: E402


def resolve(arg, a9):
    if arg.startswith("script:"):
        t = int(arg[7:])
        g = lambda base: struct.unpack_from("<I", a9, base - 0x02000000 + 4 * t)[0]
        return [("start", g(0x0212DD9C)), ("frame", g(0x0212DF18))]
    if arg.startswith("actor:"):
        ty = {t.id: t for t in actors.read_types(a9)}[int(arg[6:])]
        return [("handler %d" % i, h) for i, h in enumerate(ty.handlers)]
    return [("routine", int(arg, 0))]


def dossier(img, name, addr):
    if not addr:
        return ["### %s: none" % name]
    fs = img.functions()
    start = addr                                   # explicit address: the routine starts exactly there (small leaf routines have no push prologue)
    nxt = next((f for f in fs if f > start), img.end)
    # end at the first unconditional return (bx lr / ldm {..pc} / pop {..pc}) when it comes before the next detected function
    for a in range(start, nxt, 4):
        w = img.u32(a)
        if w == 0xE12FFF1E or (w & 0xFFFF0000) == 0xE8BD0000 and w & 0x8000 or (w & 0xFFFF0000) == 0xE89D0000 and w & 0x8000:
            if not any((img.u32(b) >> 28) < 0xE and (img.u32(b) >> 28) != 0xF for b in range(a + 4, min(a + 8, nxt), 4)):
                pass
            nxt = min(nxt, a + 4)
            break
    size = nxt - start
    words = [img.u32(a) for a in range(start, nxt - 3, 4)]
    calls, globs = [], []
    for i, w in enumerate(words):
        if w & 0x0F000000 == 0x0B000000 and w >> 28 != 0xF:
            off = w & 0xFFFFFF
            off = off - 0x1000000 if off & 0x800000 else off
            calls.append(start + 4 * i + 8 + off * 4)
        elif 0x02000000 <= w < 0x02400000 and w % 4 == 0 and i * 4 > size // 2:
            globs.append(w)
    out = ["### %s @ %08x (%d bytes)" % (name, start, size)]
    out.append("calls: " + ", ".join("%08x%s" % (c, " [ported]" if c in PORTED else "") for c in sorted(set(calls))))
    out.append("RAM literals: " + ", ".join("%08x" % g for g in sorted(set(globs))[:40]))
    out.append("callers: " + ", ".join("%08x" % c for c in sorted(set(img.callers(start)))[:20]))
    out.append("```")
    out.append(img.text(start, min(size // 4, 400)))
    out.append("```")
    return out


def main(args):
    rom = cli.open_rom(glob.glob(os.path.join(HERE, "rom", "*.nds"))[0])
    a9 = rom.arm9()
    img = Image(bytes(a9))
    for arg in args:
        print("## " + arg)
        for name, addr in resolve(arg, a9):
            print("\n".join(dossier(img, name, addr)))


if __name__ == "__main__":
    main(sys.argv[1:])
