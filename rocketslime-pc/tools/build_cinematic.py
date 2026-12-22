#!/usr/bin/env python3
"""build_cinematic REC.json BG.json|- BLDY.json OUT.json [SHIFT] : data for a CinematicScene (engine/game.py): the OBJ output / registers / palettes of tools/emu_record_drive.py, the BG VRAM changes
of tools/emu_record_bgvram_state.py (pack names -> indexes) and the BLDY changes of the same run (frames minus SHIFT, to put a longer run's numbers on this recording's clock).
Only references into the ROM, registers, positions and map layout numbers are kept."""
import sys, json
rec = json.load(open(sys.argv[1])); bg = rec["bg"] if sys.argv[2] == "-" else json.load(open(sys.argv[2])); bldy = json.load(open(sys.argv[3]))
shift = int(sys.argv[5]) if len(sys.argv) > 5 else 0
N = min(rec["end"], bg["end"])
tl = {}
for nm in ("main", "sub"):
    t = rec["timeline"][nm]
    ch = [[max(0, f - shift), v] for f, v in bldy[nm] if f - shift >= 0]
    before = [v for f, v in bldy[nm] if f - shift < 0]
    ch = ([[0, before[-1]]] if before and (not ch or ch[0][0] > 0) else []) + ch
    tl[nm] = dict(disp=t["disp"], bld=t["bld"], alpha=t["alpha"], bright=t["bright"], bldy=ch or [[0, 0]])
tl["scroll"] = rec["timeline"]["scroll"]
tl["bgcnt"] = bg["bgcnt"]
packs, pk = [], {}
events = {}
for f, rows in bg["events"].items():
    out = []
    for r in rows:
        if len(r) == 6:
            if r[2] not in pk:
                pk[r[2]] = len(packs); packs.append(r[2])
            out.append([r[0], r[1], pk[r[2]], r[3], r[4], r[5]])
        else:
            out.append(r)
    events[f] = out
pal = [[0, o, hx] for _f, o, hx in bg["pal0"]] + [p for p in rec["pal"] if p[0] > 0]
data = dict(end=N, timeline=tl, pal=pal, oam=rec["oam"][:N], srcs=rec["srcs"], pals=rec["pals"],
            vram=dict(start=0, packs=packs, events=events, regs=bg["regs"]))
json.dump(data, open(sys.argv[4], "w"), separators=(",", ":"))
print(sys.argv[4], N, "frames,", len(events), "frames with BG changes,", len(packs), "packs")
