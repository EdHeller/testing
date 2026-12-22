#!/usr/bin/env python3
"""decode_event_script ENTRY [PACK]: list the commands of a story event script (default pack ppt_data.bin).
The game runs these with a small bytecode VM (ARM9 0x020ac660 .. 0x020acfdc: the script pointer is at state+8, each command is [type u8][length u8][args ...], length includes the 2 header bytes,
the handler for a type comes from a table of function pointers). The town scene (Rocket leaves his house, Bo's two messages) is ppt_data.bin entry 6."""
import sys, os, glob
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rspc import cli
from rspc.engine.assets import Assets

NAMES = {5: "wait", 12: "message", 4: "?(10 bytes)", 23: "?(14)", 50: "?(15)", 2: "?(16)", 10: "?(8)", 11: "?(4)", 13: "?(17)", 17: "?(4)", 36: "?(8)", 56: "?(11)", 9: "?(3)"}
HANDLERS = {5: 0x20a9d78, 12: 0x20a9860, 4: 0x20a9dc4, 23: 0x20a9040, 50: 0x20a7dc8, 2: 0x20a9fb8, 10: 0x20a9ab8, 11: 0x20a99f0, 13: 0x20a9734, 17: 0x20a938c, 36: 0x20a8534, 56: 0x20a7a3c, 9: 0x20a9b30,
            16: 0x20a93c8, 51: 0x20a7d14, 55: 0x20a7ae8, 45: 0x20a81b4, 54: 0x20a7b68, 47: 0x20a79f0}


def decode(blob, start=0xeb):
    pos = start
    while pos + 2 <= len(blob):
        t, n = blob[pos], blob[pos + 1]
        if n < 2:
            break
        yield pos, t, blob[pos + 2:pos + n]
        pos += n


if __name__ == "__main__":
    ent = int(sys.argv[1]); pack = sys.argv[2] if len(sys.argv) > 2 else "ppt_data.bin"
    a = Assets(cli.open_rom(glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rom", "*.nds"))[0]))
    blob = a.pack(pack)[ent]
    for pos, t, args in decode(blob, int(sys.argv[3], 0) if len(sys.argv) > 3 else 0xeb):
        extra = ""
        if t == 5:
            extra = "  wait %d frames" % int.from_bytes(args[2:4], "big") if len(args) >= 4 else ""
        print("+%04x  type %2d %-12s handler %s  args %s%s" % (pos, t, NAMES.get(t, ""), hex(HANDLERS.get(t, 0)), args.hex(), extra))
