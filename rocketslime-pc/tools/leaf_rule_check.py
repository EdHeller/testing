"""Replays the recorded dashes (tests/data_leaf_spawn.json: Rocket position/state per frame + the frames on which the real game spawned a leaf and which
background cells it rewrote) through LeafField and prints how many match. Usage (project root):  python3 tools/leaf_rule_check.py"""
import json, os, sys
sys.path.insert(0, ".")
from rspc.engine.leaves import LeafField

d = json.load(open(os.path.join("tests", "data_leaf_spawn.json")))
f = LeafField([0] * (d["w"] * d["h"]), [0] * (d["w"] * d["h"]), d["w"], d["h"], [tuple(c) for c in d["lattice"]])
got = []
for fr, x, y, st, dr in d["frames"]:
    if f.step(x / 256.0, y / 256.0, "launch", (1, 1), flying=(st == 5)):
        got.append(fr)
want = d["spawn_frames"]
print(f"leaf spawn frames: game {len(want)}, port {len(got)}, identical: {got == want}")
