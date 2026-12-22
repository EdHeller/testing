#!/usr/bin/env python3
"""build_story_scene REC.json BLDY.json CAMERA.json SPEC.json OUT.json : data for a StoryScene (engine/game.py).
REC = tools/emu_record_boot.py of the story walk (OBJ output per frame with ROM tile sources and palettes, display / blend / brightness registers), BLDY = the BLDY register changes of the same run,
CAMERA = {"frame": [x, y, score]} where the room's map was scrolled to (found by matching the real frames against the room image) or [[frame, x, y], ...],
SPEC = {"stage": ["versus", 1], "first": F0, "last": F1, "pages": [[message, page, box opens, last glyph, A press, box top y], ...]}.
Only references, registers and positions are kept: no tiles, no maps."""
import sys, json
rec = json.load(open(sys.argv[1])); bldy = json.load(open(sys.argv[2])); cam = json.load(open(sys.argv[3])); spec = json.load(open(sys.argv[4]))
A, B = spec["first"], spec["last"]
tl = {}
for nm in ("main", "sub"):
    t = rec["timeline"][nm]
    tl[nm] = dict(disp=t["disp"], bld=t["bld"], alpha=t["alpha"], bright=t["bright"], bldy=bldy[nm])
oam = [fr if A <= i <= B else None for i, fr in enumerate(rec["oam"][:B + 1])]
camera = cam if isinstance(cam, list) else [[int(f), v[0], v[1]] for f, v in sorted(cam.items(), key=lambda kv: int(kv[0]))]
out = dict(end=B + 1, first=A, last=B, stage=spec["stage"], pages=spec["pages"], timeline=tl, oam=oam, srcs=rec["srcs"], pals=rec["pals"], camera=camera)
if "bg" in rec:                                     # recorded with RSPC_VRAM=1: the upper screen (the game's own HUD, built by its tile writes) is replayed as well
    bg = rec["bg"]
    packs, pk, events = [], {}, {}
    for f, rows in bg["events"].items():
        res = []
        for r in rows:
            if len(r) == 6:
                if r[2] not in pk:
                    pk[r[2]] = len(packs); packs.append(r[2])
                res.append([r[0], r[1], pk[r[2]], r[3], r[4], r[5]])
            else:
                res.append(r)
        events[f] = res
    out["vram"] = dict(start=0, packs=packs, events=events, regs=bg["regs"])
    out["pal"] = [[0, o, hx] for _f, o, hx in bg["pal0"]] + [p for p in rec["pal"] if p[0] > 0]
    tl["scroll"] = rec["timeline"]["scroll"]
    tl["bgcnt"] = bg["bgcnt"]
json.dump(out, open(sys.argv[5], "w"), separators=(",", ":"))
