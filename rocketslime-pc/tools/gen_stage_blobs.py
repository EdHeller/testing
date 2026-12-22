#!/usr/bin/env python3
"""gen_stage_blobs OUT.json STATE... : which stage_bg.bin entry each background layer of a versus room really draws its tiles from. For every save state inside a room: BG1CNT / BG3CNT (readable I/O
registers) give the char bases of layers 1 and 2 (BG0 is layer 0 at 0x8000); the tiles used by each layer's map are compared with the VRAM at that base against the entries around the room's own tile
entry (st.tiles - 2 .. st.tiles + 3, the IS-ACG payload). Output {stage: {"1": entry, "2": entry}} - references only. Run in the py-desmume venv with RSPC_ROM."""
import os, sys, json, struct
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from desmume.emulator import DeSmuME
from rspc import cli
from rspc.rom import stages, bgdata
rom = cli.open_rom(os.environ["RSPC_ROM"])
table = {s.id: s for s in stages.read_table(rom.arm9(), "versus")}
ents = cli._entries(rom, "stage_bg.bin")[1]
emu = DeSmuME(); emu.open(os.environ["RSPC_ROM"])
out = {}
rd = lambda a, n: bytes(emu.memory.unsigned[a:a + n])
for state in sys.argv[2:]:
    emu.savestate.load_file(state)
    for _ in range(10):
        emu.cycle()
    room = struct.unpack("<h", rd(0x213b068, 2))[0]
    st = table.get(room)
    if st is None:
        continue
    cnt = struct.unpack("<4H", rd(0x04000008, 8))
    bases = {1: ((cnt[1] >> 2) & 15) * 0x4000, 2: ((cnt[3] >> 2) & 15) * 0x4000}
    vr = rd(0x06000000, 0x20000)
    ld = stages.Loaded(st, ents)
    res = {}
    for li in (1, 2):
        if li >= len(ld.layers):
            continue
        ids = {v & 0x3FF for v in ld.layers[li]}
        best = None
        for k in range(-2, 4):
            if not 0 <= st.tiles + k < len(ents):
                continue
            e = ents[st.tiles + k]; sp = bgdata.split_is(e); e = sp[0] if sp else e
            ok = sum(1 for t in ids if t * 32 + 32 <= len(e) and vr[bases[li] + t * 32:bases[li] + t * 32 + 32] == e[t * 32:t * 32 + 32])
            if best is None or ok > best[1] or (ok == best[1] and k == 0):
                best = (st.tiles + k, ok)
        res[str(li)] = [best[0], best[1], len(ids)]
    out[str(room)] = {k: v[0] for k, v in res.items()}
    print(state, "room", room, "tiles", st.tiles, res, flush=True)
json.dump(out, open(sys.argv[1], "w"), indent=0, sort_keys=True)
