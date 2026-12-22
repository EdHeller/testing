#!/usr/bin/env python3
"""side_by_side_report REAL_DIR PORT_DIR [REPORT.md] [WINDOW]: line up the real game's pictures (tools/side_by_side.py) with the port's (BOT_CAPTURE, same EVERY) frame by frame.

For every captured frame: the picture distance (4x4 grey, 0..255) of the real and port pictures at the SAME frame, and the best match within +-WINDOW captures (so a timing lag shows as an offset
in frames). Writes a table per port scene (median / worst distance, median lag in frames, first frame it exceeds 40) to REPORT.md; no pictures are stored in the report."""
import glob, os, re, sys
import numpy as np
from PIL import Image


def small(fn):
    return np.asarray(Image.open(fn).convert("L").resize((16, 24), Image.BILINEAR), dtype=np.float32)


def load(real_dir, port_dir):
    real = {int(re.search(r"real_(\d+)", f).group(1)): small(f) for f in glob.glob(os.path.join(real_dir, "real_*.png"))}
    port = {}
    for f in glob.glob(os.path.join(port_dir, "*.png")):
        m = re.match(r"(\d+)_(.+)_(\d+)\.png", os.path.basename(f))
        port[int(m.group(1))] = (m.group(2), small(f))
    return real, port


def main(real_dir, port_dir, report=None, window=12):
    real, port = load(real_dir, port_dir)
    frames = sorted(set(real) & set(port))
    if not frames:
        print("no common frames"); return
    step = sorted(real)[1] - sorted(real)[0]
    rows = {}
    for f in frames:
        name, pim = port[f]
        d0 = float(np.abs(real[f] - pim).mean())
        best = min(((float(np.abs(real[g] - pim).mean()), g) for g in real if abs(g - f) <= window * step), default=(d0, f))
        rows.setdefault(name, []).append((f, d0, best[0], best[1] - f))
    lines = ["# Side by side: real game vs port, frame for frame", "", "| port scene | frames | pictures | median distance | worst | median lag (frames) | first > 40 |", "|---|---|---|---|---|---|---|"]
    for name, rs in sorted(rows.items(), key=lambda kv: kv[1][0][0]):
        d = [r[1] for r in rs]
        lag = [r[3] for r in rs if r[2] < 30]
        first = next((r[0] for r in rs if r[1] > 40), None)
        lines.append("| %s | %d..%d | %d | %.1f | %.1f | %s | %s |" % (name, rs[0][0], rs[-1][0], len(rs), float(np.median(d)), max(d), int(np.median(lag)) if lag else "-", first if first is not None else "-"))
    text = "\n".join(lines) + "\n"
    print(text)
    if report:
        open(report, "w").write(text)


if __name__ == "__main__":
    a = sys.argv
    main(a[1], a[2], a[3] if len(a) > 3 else None, int(a[4]) if len(a) > 4 else 12)
