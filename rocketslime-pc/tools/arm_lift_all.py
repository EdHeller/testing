#!/usr/bin/env python3
"""arm_lift_all [--list CATEGORY] : how much of the ARM9 lifts with the exact lifter (rspc/arm/lift.py).

Builds every routine the catalogue finds (arm_catalog) and counts the `raise Unsupported(...)` it had to leave, grouped by reason. A routine with none is fully lifted (callable through
rspc.arm.lift.Runtime and checkable with tools/arm_difftest.py)."""
import collections
import glob
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from rspc import cli                      # noqa: E402
from rspc.arm.dis import Image            # noqa: E402
from rspc.arm import lift as L            # noqa: E402


def main(argv):
    rom = cli.open_rom(glob.glob(os.path.join(HERE, "rom", "*.nds"))[0])
    img = Image(bytes(rom.arm9()))
    fs = img.functions()
    cats, bad_build, clean = collections.Counter(), [], 0
    per = collections.defaultdict(list)
    t0 = time.time()
    for a in fs:
        try:
            src = L.lift(img, a)
        except Exception as e:                      # the generator itself failed
            bad_build.append((a, repr(e)[:80])); per["generator error"].append(a); cats["generator error"] += 1
            continue
        # only a raise that ends its block (12 spaces: the instruction itself is not translated) is a gap; deeper ones are run-time guards (an interworking return, a bad jump)
        reasons = set()
        for line in src.splitlines():
            m = re.match(r"^ {12}raise Unsupported\((['\"])(.*?)(?: at [0-9a-f]+)?\1", line)
            if m and not m.group(2).startswith(("bad jump", "fell off")):
                reasons.add(m.group(2))
        if not reasons:
            clean += 1
        for r in reasons:
            r = re.sub(r"[0-9a-f]{8}", "N", r).strip()
            cats[r] += 1
            per[r].append(a)
    print("%d routines, %d fully lifted (%.1f%%) in %.0fs" % (len(fs), clean, 100.0 * clean / len(fs), time.time() - t0))
    for r, n in cats.most_common(30):
        print("%5d  %s" % (n, r))
    if "--list" in argv:
        key = argv[argv.index("--list") + 1]
        for k, v in per.items():
            if key in k:
                print(k, [hex(x) for x in v[:40]])


if __name__ == "__main__":
    main(sys.argv[1:])
