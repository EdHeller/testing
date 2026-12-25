#!/usr/bin/env python3
"""Turns the curator's output into LevelPack.kt and solutions.txt. Usage: pack.py CURATED_DIR [LEVELS]"""
import glob, os, random, sys

src, want = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 80
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "src")
FIRST = """Rusty Creaky Crooked Lofty Wobbly Dusty Hollow Lonely Rowdy Sleepy Grumpy Sunken Tilted Hidden Narrow Broken Lucky
Nervous Stubborn Leaning Windy Shaky Smoky Quiet Crowded Borrowed Spare Double Humble Patchy""".split()
LAST = """Gantry Balcony Scaffold Pantry Outpost Lookout Cellar Depot Parapet Trestle Loft Kennel Bridge Garage Attic Pier
Quarry Silo Corner Barracks Gallery Hangar Foundry Veranda Arcade Station Workshop Landing Turret Warehouse""".split()

chapters = {}
for path in sorted(glob.glob(os.path.join(src, "audited*.txt"))):
    for line in open(path):
        index, shots, par, luck, forgiving, solution, grid = line.rstrip("\n").split("|")
        chapters.setdefault(int(index), {})[grid] = (shots, int(par), int(luck), int(forgiving), solution, grid)

# Fill evenly from every chapter, most forgiving first, then order each chapter from easy to hard.
pools = {k: sorted(v.values(), key=lambda l: -l[3]) for k, v in sorted(chapters.items())}
take = {k: 0 for k in pools}
while sum(take.values()) < want:
    open_ = [k for k in pools if take[k] < len(pools[k])]
    if not open_:
        sys.exit(f"only {sum(take.values())} levels available")
    for k in sorted(open_, key=lambda k: (take[k], k)):
        if sum(take.values()) < want:
            take[k] += 1
levels = [l for k in pools for l in sorted(pools[k][:take[k]], key=lambda l: (l[1], -l[2], -l[3]))]

rng = random.Random(4)
names = [f"{a} {b}" for a in FIRST for b in LAST]
rng.shuffle(names)
used_first, chosen = [], []
for n in names:  # no word twice within a stretch of levels
    a, b = n.split()
    if len(chosen) < want and not any(a in c or b in c for c in chosen[-12:]):
        chosen.append(n)

helps = {"A": "R.string.brute_help", "F": "R.string.floater_help"}
out = ["package io.rocketruckus.game\n", "/** Generated levels that passed curation. Made by tools/curate.sh, so do not edit by hand. */",
       "object LevelPack {", "    val all = listOf("]
handmade = 20
for name, (shots, par, luck, forgiving, solution, grid) in zip(chosen, levels):
    tip = next((h for c, h in helps.items() if c in grid), None)
    if tip:
        helps = {c: h for c, h in helps.items() if h != tip}
    out.append(f'        Level("{name}", "{shots}", {par}, """')
    out.append("\n".join(" " * 12 + row for row in grid.split("/")) + '"""' + (f", {tip}" if tip else "") + "),")
out += ["    )", "}", ""]
open(os.path.join(root, "main/java/io/rocketruckus/game/LevelPack.kt"), "w").write("\n".join(out))

solutions = {}
for path in glob.glob(os.path.join(src, "solved*.txt")):
    for line in open(path):
        i, s = line.rstrip("\n").split("|")
        solutions[int(i)] = s
for i, l in enumerate(levels):
    solutions[handmade + i] = l[4]
os.makedirs(os.path.join(root, "test/resources"), exist_ok=True)
open(os.path.join(root, "test/resources/solutions.txt"), "w").write("".join(f"{i}|{solutions[i]}\n" for i in sorted(solutions)))
print(f"{len(levels)} generated levels, {len(solutions)} solutions; per chapter {list(take.values())}")
