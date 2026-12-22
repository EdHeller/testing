#!/usr/bin/env python3
"""script_messages [ENTRY]: which message each message command of a story script shows. The chapter's script (ppt_data.bin entry 6) holds all 64 messages of msgdata.bin[38] in order
(command type 12, args 00 00 <msgdata entry> <byte offset of the message in that entry, u16 big-endian> 00 ..); this prints script position -> message number (offset table: one
message ends at every 0xf8 byte, the first starts at +4)."""
import sys, os, glob
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rspc import cli
from decode_event_script import decode

rom = cli.open_rom(glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rom", "*.nds"))[0])
ent = int(sys.argv[1]) if len(sys.argv) > 1 else 6
blob = cli._entries(rom, "ppt_data.bin")[1][ent]
raw = cli._entries(rom, "msgdata.bin")[1][38]
offs = [4] + [i + 1 for i in range(4, len(raw)) if raw[i] == 0xF8]
by = {o: k for k, o in enumerate(offs)}
for pos, t, a in decode(blob):
    if t == 12:
        off = int.from_bytes(a[3:5], "big")
        print("+%04x  message %s" % (pos, by.get(off, "?(offset 0x%x)" % off)))
