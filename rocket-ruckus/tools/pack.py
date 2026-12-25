#!/usr/bin/env python3
"""Puts the output of the Curator tests into the game. See tools/curate.sh.

pack.py add DIR     adds the levels in DIR/part*.txt to the end of LevelPack.kt
pack.py record DIR  replaces recorded wins with those in DIR/solved*.txt
pack.py order DIR   sorts the campaign by the ratings in DIR/rated*.txt
"""
import glob, os, random, re, sys

command, src = sys.argv[1:]
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "src")
code = os.path.join(root, "main/java/io/rocketruckus/game")
PACK, ORDER = os.path.join(code, "LevelPack.kt"), os.path.join(code, "LevelOrder.kt")
WINS, RATINGS = os.path.join(root, "test/resources/solutions.txt"), os.path.join(root, "test/resources/ratings.txt")
LEVEL = re.compile(r'Level\("([^"]+)", "(\w+)", (\d+), """(.*?)"""', re.S)

FIRST = """Rusty Creaky Crooked Lofty Wobbly Dusty Hollow Lonely Rowdy Sleepy Grumpy Sunken Tilted Hidden Narrow Broken Lucky
Nervous Stubborn Leaning Windy Shaky Smoky Quiet Crowded Borrowed Spare Double Humble Patchy""".split()
LAST = """Gantry Balcony Scaffold Pantry Outpost Lookout Cellar Depot Parapet Trestle Loft Kennel Bridge Garage Attic Pier
Quarry Silo Corner Barracks Gallery Hangar Foundry Veranda Arcade Station Workshop Landing Turret Warehouse""".split()


def lines(pattern):
    return [l.rstrip("\n").split("|") for p in sorted(glob.glob(os.path.join(src, pattern))) for l in open(p)]


def stored():
    """(name, shots, par, map) of every level, by id."""
    text = open(os.path.join(code, "Levels.kt")).read() + open(PACK).read()
    return [(n, s, int(p), "/".join(r.strip() for r in m.strip().split("\n"))) for n, s, p, m in LEVEL.findall(text)]


def wins():
    return {int(l.split("|")[0]): l.rstrip("\n").split("|")[1] for l in open(WINS)}


def save_wins(w):
    open(WINS, "w").write("".join(f"{i}|{w[i]}\n" for i in sorted(w)))


def add():
    have = stored()
    names, maps, w = {l[0] for l in have}, {l[3] for l in have}, wins()
    free = [f"{a} {b}" for a in FIRST for b in LAST if f"{a} {b}" not in names]
    random.Random(len(have)).shuffle(free)
    text, added = [], 0
    for tier, shots, par, solution, grid in sorted(lines("part*.txt"), key=lambda f: int(f[0])):
        if grid in maps:
            continue
        maps.add(grid)
        body = "\n".join(" " * 12 + row for row in grid.split("/"))
        text.append(f'        Level("{free.pop()}", "{shots}", {par}, """\n{body}"""),\n')
        w[len(have) + added] = solution
        added += 1
    old = open(PACK).read()
    end = old.rindex("    )\n}")
    open(PACK, "w").write(old[:end] + "".join(text) + old[end:])
    save_wins(w)
    print(f"added {added}, now {len(have) + added}")


def record():
    w = wins()
    for i, s in lines("solved*.txt"):
        if s == "NONE":
            sys.exit(f"level id {i} can no longer be won in par: change it or raise its par")
        w[int(i)] = s
    save_wins(w)


# The first campaign position at which each thing may appear, so that players meet them one at a time.
GATES = [
    (6, lambda l: "Q" in l[3]), (10, lambda l: "G" in l[1]), (18, lambda l: "F" in l[3]),
    (26, lambda l: "C" in l[1]), (34, lambda l: "A" in l[3]), (42, lambda l: "V" in l[1]),
]


def order():
    levels = stored()
    rating = {int(i): int(r) for i, r in lines("rated*.txt")}
    assert len(rating) == len(levels), "rate every level first"
    left = sorted(rating, key=lambda i: (-rating[i], levels[i][3].translate({ord(c): None for c in "./.=I"}).__len__(), i))
    ids = []
    while left:
        ok = [i for i in left if all(len(ids) >= at or not test(levels[i]) for at, test in GATES)]
        ids.append((ok or left)[0])
        left.remove(ids[-1])
    rows = "\n".join("        " + ", ".join(map(str, ids[i:i + 20])) + "," for i in range(0, len(ids), 20))
    open(ORDER, "w").write(f"""package io.rocketruckus.game

/** Level ids from easiest to hardest, as rated by a clumsy bot. Made by tools/curate.sh, so do not edit by hand. */
object LevelOrder {{
    val ids = listOf(
{rows}
    )
}}
""")
    open(RATINGS, "w").write("".join(f"{i}|{rating[i]}\n" for i in sorted(rating)))
    print("clumsy win rate by twenty:", [sum(rating[i] for i in ids[a:a + 20]) // len(ids[a:a + 20]) for a in range(0, len(ids), 20)])
    print("first twenty:", [(levels[i][0], rating[i]) for i in ids[:20]])


{"add": add, "record": record, "order": order}[command]()
