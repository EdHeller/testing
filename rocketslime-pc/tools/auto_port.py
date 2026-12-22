#!/usr/bin/env python3
"""auto_port [N] : the loop driver of docs/PLAN.md - prints the next N items of the work queue with everything needed to port each one.

1. regenerates the coverage (tools/port_status.py),
2. takes the top items of docs/work_queue.json (script commands and actor types ranked by how much of the game they unlock),
3. for each prints its handler dossier (tools/handler_dossier.py: size, callees, RAM globals, disassembly), where it occurs (rooms / scripts) and the capture + compare commands
   (emu_trace -> trace_diff) that decide when it is done.
Port it, register it in rspc/engine/registry.py, add the trace as tests/data/*.json + a test, rerun this."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(n):
    subprocess.run([sys.executable, os.path.join(HERE, "tools", "port_status.py"), "--write"], stdout=subprocess.DEVNULL, check=True)
    queue = json.load(open(os.path.join(HERE, "docs", "work_queue.json")))
    for i, q in enumerate(queue[:n], 1):
        arg = ("script:%d" if q["kind"] == "script command" else "actor:%d") % q["id"]
        print("=" * 100)
        print("%d. %s %s  (%d uses) - %s" % (i, q["kind"], q["id"], q["value"], q["note"]))
        print("-" * 100)
        subprocess.run([sys.executable, os.path.join(HERE, "tools", "handler_dossier.py"), arg])
        print("\ncapture / compare:")
        print("  python tools/pipeline/probe.py STATE.dst PROBE.py      # poke the situation in the emulator (see docs/PIPELINE.md)")
        print("  python tools/emu_trace.py STATE.dst PLAN.json 300 emu.json")
        print("  python -c 'from rspc.engine import trace; ...'          # port side, then: python tools/trace_diff.py emu.json port.json")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 3)
