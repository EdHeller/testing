#!/usr/bin/env python3
"""shot_diff: compare the port with the real game by pictures, and find the parts of the screen that do not animate or do not look the same. Pictures are never part of the project:
everything goes to a work directory (default $RSPC_WORK/shots).

  shot_diff.py real  OUT_DIR FRAMES [EVERY] [PLAN.json]   boot DeSmuME and press A (a few frames in every 24; START every 90 after frame 1500, or the plan's keys) for FRAMES frames,
                                                          saving both screens every EVERY (6) frames. Run with the py-desmume venv (LD_LIBRARY_PATH=.../py_desmume.libs).
  BOT_CAPTURE=OUT_DIR BOT_CAPTURE_EVERY=6 tools/playthrough.py ...      the port side: the input-only bot plays and saves the same kind of pictures.
  shot_diff.py match REAL_DIR PORT_DIR [REPORT.md [PAIRS_DIR]]       for every port picture find the real picture that looks most like it (4x4-averaged grey, both screens), then for each port scene write
                                                          the median / worst distance (PAIRS_DIR gets scene_worst.png / scene_median.png: real | port | 3x difference), the 32x32 blocks that differ most (screen, x, y), and the blocks that ANIMATE in the real game over the
                                                          matched stretch but stay still in the port (or the other way round).
Needs numpy + PIL for `match` (system python); `real` needs the py-desmume venv and RSPC_ROM."""
import os, sys, glob, json, collections


def real(out, frames, every=6, plan=None):
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from desmume.emulator import DeSmuME
    import desmume.controls as C
    from emu_shot import screen
    os.makedirs(out, exist_ok=True)
    emu = DeSmuME(); emu.open(os.environ["RSPC_ROM"])
    held = {}

    def key(k, on):
        if held.get(k) != on:
            held[k] = on
            (emu.input.keypad_add_key if on else emu.input.keypad_rm_key)(C.keymask(getattr(C.Keys, k)))
    for f in range(frames):
        if plan:
            want = set()
            for st, ln, ks in plan:
                if st <= f < st + ln:
                    want |= set(ks)
            for k in ("KEY_A", "KEY_B", "KEY_START", "KEY_UP", "KEY_DOWN", "KEY_LEFT", "KEY_RIGHT"):
                key(k, k in want)
        else:
            key("KEY_A", (f % 24) < 3)
            key("KEY_START", f > 1500 and (f % 90) < 3)
        emu.cycle()
        if f % every == 0:
            screen(emu).save(os.path.join(out, "%06d.png" % f))


def _load(d):
    import numpy as np
    from PIL import Image
    names, mats, fulls = [], [], []
    for fn in sorted(glob.glob(os.path.join(d, "*.png"))):
        im = Image.open(fn).convert("L")
        a = np.asarray(im, dtype=np.float32)
        names.append(os.path.basename(fn)); fulls.append(a)
        mats.append(a.reshape(96, 4, 64, 4).mean(axis=(1, 3)).ravel())
    return names, np.array(mats), fulls


def match(real_dir, port_dir, report=None, pairs=None):
    if pairs:
        os.makedirs(pairs, exist_ok=True)
    import numpy as np
    rn, rm, rf = _load(real_dir)
    pn, pm, pf = _load(port_dir)
    d = ((pm ** 2).sum(1)[:, None] + (rm ** 2).sum(1)[None, :] - 2 * pm @ rm.T) / pm.shape[1]
    best = d.argmin(1)
    rows = collections.OrderedDict()
    for i, n in enumerate(pn):
        scene = n.split("_", 1)[1].rsplit("_", 1)[0]
        rows.setdefault(scene, []).append(i)
    out = ["# port vs real (nearest picture, grey 4x4; distance = rms of the grey difference)", ""]
    out.append("| scene | pictures | median dist | worst dist | where it differs most (screen x,y of 32x32 blocks) | still in port, animated in real |")
    out.append("|---|---|---|---|---|---|")
    for scene, idx in rows.items():
        dist = np.sqrt(np.maximum(d[idx, best[idx]], 0))
        worst = idx[int(dist.argmax())]
        diff = np.abs(pf[worst] - rf[best[worst]])
        blocks = diff.reshape(12, 32, 8, 32).mean(axis=(1, 3))
        top = np.dstack(np.unravel_index(np.argsort(-blocks.ravel())[:3], blocks.shape))[0]
        where = ", ".join("%s %d,%d" % ("upper" if by < 6 else "lower", bx * 32, (by % 6) * 32) for by, bx in top)
        # animation: temporal change of each block over the scene in the port vs over the matched real pictures
        still = []
        if len(idx) > 4:
            pv = np.stack([pf[i] for i in idx]).reshape(len(idx), 12, 32, 8, 32).std(axis=0).mean(axis=(1, 3))
            ridx = sorted(set(int(best[i]) for i in idx))
            if len(ridx) > 4:
                rv = np.stack([rf[i] for i in ridx]).reshape(len(ridx), 12, 32, 8, 32).std(axis=0).mean(axis=(1, 3))
                for by, bx in zip(*np.where((rv > 6.0) & (pv < 1.5))):
                    still.append("%s %d,%d" % ("upper" if by < 6 else "lower", bx * 32, (by % 6) * 32))
        if pairs:
            from PIL import Image
            for tag, i in (("worst", worst), ("median", idx[int(np.argsort(dist)[len(dist) // 2])])):
                a, b = Image.open(os.path.join(real_dir, rn[best[i]])).convert("RGB"), Image.open(os.path.join(port_dir, pn[i])).convert("RGB")
                dd = Image.fromarray(np.clip(np.abs(np.asarray(a, dtype=np.int16) - np.asarray(b, dtype=np.int16)) * 3, 0, 255).astype("uint8"))
                W = Image.new("RGB", (256 * 3 + 8, 384), (255, 0, 255)); W.paste(a, (0, 0)); W.paste(b, (260, 0)); W.paste(dd, (520, 0))
                W.save(os.path.join(pairs, "%s_%s.png" % (scene, tag)))
        out.append("| %s | %d | %.1f | %.1f | %s | %s |" % (scene, len(idx), float(np.median(dist)), float(dist.max()), where, "; ".join(still[:6]) or "-"))
    text = "\n".join(out)
    if report:
        open(report, "w").write(text + "\n")
    print(text)


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__); sys.exit(1)
    if a[0] == "real":
        real(a[1], int(a[2]), int(a[3]) if len(a) > 3 else 6, json.load(open(a[4])) if len(a) > 4 else None)
    elif a[0] == "match":
        match(a[1], a[2], a[3] if len(a) > 3 else None, a[4] if len(a) > 4 else None)
