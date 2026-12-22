#!/usr/bin/env python3
"""refresh_all [--quick] : one command that regenerates everything derived from the ROM and reports where the port stands (the automation loop of docs/PLAN.md).

  1. tools/gen_arg_layouts.py   script command argument layouts, checked against every command of ppt_data.bin
  2. tools/arm_lift.py --all / --ops / --actors   readable drafts of script handlers, actor operations, actor handlers (skipped with --quick)
  3. tools/port_status.py --write   docs/COVERAGE.md + docs/work_queue.json
  4. tools/run_scripts.py       every sub-script through the VM: commands run, unported command types / actor ops, scripts that raise or do not end
  5. unit tests (unless --quick)
Prints one summary block; the "next" lines are the top of the work queue (python tools/auto_port.py N shows the dossiers)."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def run(*args, quiet=True):
    r = subprocess.run([PY] + list(args), cwd=HERE, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def main(quick):
    out = []
    rc, o = run("tools/gen_arg_layouts.py")
    out.append("arg layouts: " + [l for l in o.splitlines() if "command types" in l][0] if rc == 0 else "arg layouts FAILED")
    if not quick:
        for flag in ("--all", "--ops", "--actors"):
            rc, o = run("tools/arm_lift.py", flag)
            out.append("lift %s: %s" % (flag, (o.strip().splitlines() or ["?"])[-1] if rc == 0 else "FAILED"))
    rc, o = run("tools/port_status.py", "--write")
    out.append("coverage: " + " | ".join(l.strip("* ") for l in o.splitlines() if l.startswith("* script") or l.startswith("* actor")))
    rc, o = run("tools/run_scripts.py")
    for l in o.splitlines():
        if l.startswith(("total commands", "scripts that", "unported")):
            out.append(l[:220])
    if not quick:
        rc, o = run("-m", "unittest", "discover", "-s", "tests")
        out.append("tests: " + (o.strip().splitlines() or ["?"])[-1])
    q = json.load(open(os.path.join(HERE, "docs", "work_queue.json")))
    out.append("next in the queue: " + ", ".join("%s %s (%d)" % (x["kind"].split()[0], x["id"], x["value"]) for x in q[:8]))
    print("\n".join(out))


if __name__ == "__main__":
    main("--quick" in sys.argv)
