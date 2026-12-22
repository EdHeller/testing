#!/usr/bin/env python3
"""gen_arg_layouts : derive every script command's argument layout from the game's own start handler and check it against the real scripts.

For each command type the start handler (table 0x0212dd9c) is scanned linearly up to its first return; calls to the argument-reader helpers give the layout, in order:
  0x020aa294 header (type, length: 2 bytes)   0x020aa264 actor id u8   0x020aa254 flag u8   0x020aa1c4 u8   0x020aa1dc u16   0x020aa1f4 u32   0x020aa1a4 / 0x020aa15c: variable block
The layout is then checked against ppt_data.bin: the command lengths of every use must equal 2 + the layout's size. Writes rspc/data/script_arg_layouts.json ({type: {"layout": [...], "ok": bool, "uses": n}}) -
numbers and names only; scripts.decode() uses it to turn any command into named fields."""
import collections
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM          # noqa: E402
from rspc import cli                                        # noqa: E402

READERS = {0x20AA264: ("actor", 1), 0x20AA254: ("flag", 1), 0x20AA1C4: ("u8", 1), 0x20AA1DC: ("u16", 2), 0x20AA1F4: ("u32", 4)}
HEADER, BLOCKS = 0x20AA294, (0x20AA1A4, 0x20AA15C)
BASE = 0x02000000


def scan(a9, start):
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    out, blocks = [], False
    for off in range(start, start + 0x400, 4):
        w = a9[off - BASE:off - BASE + 4]
        ins = next(md.disasm(w, off), None)
        if ins is None:
            continue
        if ins.mnemonic in ("bl", "blx") and ins.op_str.startswith("#"):
            tgt = int(ins.op_str[1:], 0)
            if tgt in READERS:
                out.append(READERS[tgt][0])
            elif tgt in BLOCKS:
                out.append("block"); blocks = True
        if (ins.mnemonic == "bx" and ins.op_str == "lr") or (ins.mnemonic in ("pop", "ldm", "ldmia") and "pc" in ins.op_str):      # unconditional (a condition shows in the mnemonic)
            break
    return out, blocks


def main():
    rom = cli.open_rom()
    a9 = bytes(rom.arm9())
    ents = cli._entries(rom, "ppt_data.bin")[1]
    lengths = collections.defaultdict(collections.Counter)
    for blob in ents:
        pos = 0
        while pos + 2 <= len(blob):
            t, n = blob[pos], blob[pos + 1]
            if n < 2:
                break
            lengths[t][n] += 1
            pos += n
    res = {}
    for t in range(100):
        start = struct.unpack_from("<I", a9, 0x212DD9C - BASE + 4 * t)[0]
        if not start or not lengths[t]:
            continue
        lay, blocks = scan(a9, start)
        size = {"actor": 1, "flag": 1, "u8": 1, "u16": 2, "u32": 4}
        fixed = 2 + sum(size.get(k, 0) for k in lay)
        ok = (not blocks) and set(lengths[t]) == {fixed}
        inferred = False
        if not ok and not blocks and len(lengths[t]) == 1:
            (L,) = lengths[t]
            if 0 < L - fixed <= 8:                       # bytes the handler steps over inline (add r0, r0, #n) instead of calling a reader: kept as raw u8 fields
                lay = lay + ["u8"] * (L - fixed)
                ok, inferred = True, True
        res[t] = {"layout": lay, "fixed_length": None if blocks else fixed, "lengths": dict(sorted(lengths[t].items())), "ok": ok, "inferred": inferred, "uses": sum(lengths[t].values())}
    out = os.path.join(HERE, "rspc", "data", "script_arg_layouts.json")
    json.dump(res, open(out, "w"), indent=1, sort_keys=True)
    good = [t for t, v in res.items() if v["ok"]]
    print("%d of %d command types in use have a layout that matches every real command: %s" % (len(good), len(res), good))
    print("not matched:", {t: (v["layout"], v["lengths"]) for t, v in res.items() if not v["ok"]})


if __name__ == "__main__":
    main()
