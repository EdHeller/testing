#!/usr/bin/env python3
"""trace_diff EMU.json PORT.json [--tol 0.75] [--fields x,y,z] [--slots 0,8] : first divergence per (slot, field) between the emulator's and the port's traces.

Prints, for every compared field, the first frame where |emu - port| > tol and the values, plus the fraction of frames in tolerance - the fidelity number the work queue is measured by.
Exit status 1 when anything diverges."""
import json
import sys


def main(argv):
    emu = json.load(open(argv[1]))
    port = json.load(open(argv[2]))
    tol = float(argv[argv.index("--tol") + 1]) if "--tol" in argv else 0.75
    fields = argv[argv.index("--fields") + 1].split(",") if "--fields" in argv else ["x", "y", "z"]
    slots = {int(s) for s in argv[argv.index("--slots") + 1].split(",")} if "--slots" in argv else None
    n = min(len(emu), len(port))
    first, ok, total = {}, {}, {}
    for f in range(n):
        ea = {a["slot"]: a for a in emu[f]["actors"]}
        for p in port[f]["actors"]:
            if slots is not None and p["slot"] not in slots:
                continue
            e = ea.get(p["slot"])
            if e is None:
                continue
            for k in fields:
                if k not in p or k not in e:
                    continue
                key = (p["slot"], k)
                total[key] = total.get(key, 0) + 1
                if abs(e[k] - p[k]) <= tol:
                    ok[key] = ok.get(key, 0) + 1
                elif key not in first:
                    first[key] = (f, e[k], p[k])
    bad = False
    for key in sorted(total):
        pc = 100.0 * ok.get(key, 0) / total[key]
        if key in first:
            bad = True
            print("slot %d %-3s %5.1f%% in tolerance; first divergence frame %d: game %.2f port %.2f" % (key[0], key[1], pc, *first[key]))
        else:
            print("slot %d %-3s 100.0%% in tolerance over %d frames" % (key[0], key[1], total[key]))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
