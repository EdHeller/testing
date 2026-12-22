#!/usr/bin/env python3
"""gen_stage_patches OUT.json STATE... : which background tiles the game rewrites at run time. For every save state inside a versus room the real BG tile memory (the char base at 0x06008000) is compared
with the tiles the port builds from the room's own tile pack (rspc.rom.stages.Loaded); where a tile id used by a map holds other pixels in the game, the new pixels are looked up in the ROM
(RSPC_ENTRY_CACHE = rs/survey/allentries.pkl: every 32-byte tile of every pack) and only the reference [pack, entry, byte offset] is stored: {stage: {layer: {tile id: [pack, entry, offset]}}}.
Run in the py-desmume venv with RSPC_ROM and RSPC_ENTRY_CACHE set."""
import os, sys, json, pickle, struct, collections
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from desmume.emulator import DeSmuME
from rspc import cli
from rspc.rom import stages

BASE = 0x8000
rom = cli.open_rom(os.environ["RSPC_ROM"])
table = {s.id: s for s in stages.read_table(rom.arm9(), "versus")}
ents = cli._entries(rom, "stage_bg.bin")[1]
cache = pickle.load(open(os.environ["RSPC_ENTRY_CACHE"], "rb"))
idx = collections.defaultdict(list)
for name, es in cache.items():
    for i, e in enumerate(es):
        for o in range(0, len(e) - 31, 32):
            c = e[o:o + 32]
            if any(c) and len(idx[c]) < 3:
                idx[c].append((name, i, o))
emu = DeSmuME(); emu.open(os.environ["RSPC_ROM"])
out = {}
for state in sys.argv[2:]:
    emu.savestate.load_file(state)
    for _ in range(10):
        emu.cycle()
    room = struct.unpack("<h", bytes(emu.memory.unsigned[0x213b068:0x213b06a]))[0]
    st = table.get(room)
    if st is None:
        continue
    vr = bytes(emu.memory.unsigned[0x06000000:0x06020000])
    ld = stages.Loaded(st, ents)
    res = {}
    for li, lay in enumerate(ld.layers):
        blob = ld.layer_tiles(li)
        for t in {v & 0x3FF for v in lay}:
            mine = blob[t * 32:t * 32 + 32]
            real = vr[BASE + t * 32:BASE + t * 32 + 32]
            if len(mine) == 32 and real != mine and any(real):
                src = idx.get(real)
                if src:
                    res.setdefault(str(li), {})[str(t)] = list(src[0])
    out.setdefault(str(room), {})
    for k, v in res.items():
        out[str(room)].setdefault(k, {}).update(v)
    print(state, "room", room, {k: len(v) for k, v in res.items()}, flush=True)
json.dump(out, open(sys.argv[1], "w"), indent=0, sort_keys=True)
