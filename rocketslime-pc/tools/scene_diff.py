#!/usr/bin/env python3
"""scene_diff SCENE STATE.dst OUT_DIR [PLAN.json] [MAX_FRAMES] -- compare a recorded story scene with the real game, page by page.
Real side: the save state is run in DeSmuME (plan = [[frame, length, [keys]]] first, e.g. walking into the scene's trigger), then A is pressed whenever a message page has been typed and nothing
has been printed for 20 frames (the hook on the text routine 0x020e0364, like tools/pipeline/pass1.py); at each such moment the lower screen is saved.
Port side: the scene is built (rspc.engine.game.Game(start=SCENE)) and rendered at the frame it shows while it waits for A on that page, with the text fully typed.
For every page the two pictures are written side by side (OUT_DIR/page_NN.png: real | port | diff) and the share of differing pixels outside the text box is printed.
Everything stays in OUT_DIR (pictures of the game are never part of the project). Needs the py-desmume venv, RSPC_ROM, SDL dummy drivers."""
import os, sys, json, struct
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)


def real_pages(state, plan, maxf):
    from desmume.emulator import DeSmuME
    import desmume.controls as C
    from emu_shot import screen
    emu = DeSmuME(); emu.open(os.environ["RSPC_ROM"]); emu.savestate.load_file(state)
    K = C.Keys
    for k in ("KEY_A", "KEY_B", "KEY_UP", "KEY_DOWN", "KEY_LEFT", "KEY_RIGHT"):
        emu.input.keypad_rm_key(C.keymask(getattr(K, k)))
    calls = []; F = [0]
    emu.memory.register_exec(0x020e0364, lambda a, s=0: calls.append(F[0]))
    shots, last_press, seen = [], -99, 0
    pressed_until = -1
    for f in range(maxf):
        F[0] = f
        for st, ln, ks in plan:
            if ks and ks[0] == "POKE":                              # ["POKE", x, y]: put Rocket there on frame st
                if f == st:
                    emu.memory.write_long(0x02143b20, int(ks[1] * 256) & 0xFFFFFFFF); emu.memory.write_long(0x02143b24, int(ks[2] * 256) & 0xFFFFFFFF)
                continue
            for k in ks:
                if f == st:
                    emu.input.keypad_add_key(C.keymask(getattr(K, k)))
                if f == st + ln:
                    emu.input.keypad_rm_key(C.keymask(getattr(K, k)))
        if calls and len(calls) > seen and f - calls[-1] >= 20 and f - last_press >= 30:
            shots.append(screen(emu).crop((0, 192, 256, 384)).copy())          # a typed page, quiet: the game is waiting for A
            seen = len(calls); last_press = f; pressed_until = f + 4
            emu.input.keypad_add_key(C.keymask(K.KEY_A))
        if f == pressed_until:
            emu.input.keypad_rm_key(C.keymask(K.KEY_A))
        emu.cycle()
    return shots


def port_pages(scene):
    import pygame
    from rspc import cli
    from rspc.engine.assets import Assets
    from rspc.engine import game
    from rspc.engine.text import Typewriter
    pygame.init(); pygame.display.set_mode((10, 10))
    rom = cli.open_rom(os.environ["RSPC_ROM"])
    g = game.Game(Assets(rom), rom, start=scene); sc = g.scene
    out = []
    for i, pg in enumerate(sc.pages):
        sc.page, sc.released = i, False
        sc.f = sc._wait_frame(pg)
        sc.tw = Typewriter([len(l) for l in sc._lines(pg)]); sc._tw_page = i
        while not sc.tw.done:
            sc.tw.step(False)
        top = pygame.Surface((256, 192)); bot = pygame.Surface((256, 192))
        sc.draw(top, bot)
        out.append((pygame.image.tobytes(bot, "RGB"), pg[5], sc._camera(sc.f)))
    import numpy as np
    stage = np.frombuffer(pygame.image.tobytes(sc.stage.convert(), "RGB"), dtype=np.uint8).reshape(sc.stage.get_height(), sc.stage.get_width(), 3).astype(np.int16)
    return out, stage


def shift(real, port, boxtop, reach=48):
    """The (dx, dy) that, applied to the port picture, matches the real one best on the part of the screen outside the text box (the camera error of the replay) and the share of pixels still different."""
    import numpy as np
    R = np.asarray(real, dtype=np.int16); P = np.asarray(port, dtype=np.int16)
    rows = np.ones(192, bool); rows[max(0, boxtop - 8):min(192, boxtop + 60)] = False
    best = (0, 0, 1e9)
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            y0, y1, x0, x1 = max(0, dy), min(192, 192 + dy), max(0, dx), min(256, 256 + dx)
            a = R[y0:y1, x0:x1]; b = P[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
            m = rows[y0:y1]
            if m.sum() < 40 or (x1 - x0) < 100:
                continue
            e = (np.abs(a[m] - b[m]).max(axis=2) > 24).mean() * 100
            if e < best[2]:
                best = (dx, dy, e)
    return best


def find_camera(real, stage_rgb, around, boxtop, reach=220, samples=700):
    """Where the real lower screen sits in the room picture: the (cx, cy) of the 256 x 192 window of `stage_rgb` (H x W x 3 array) that most of `real`'s pixels (outside the text box) agree with,
    searched within `reach` px of `around`; and the share of agreeing sampled pixels (sprites and the box are the disagreeing rest)."""
    import numpy as np
    R = np.asarray(real, dtype=np.int16)
    rng = np.random.RandomState(1)
    ys = rng.randint(0, 192, samples * 2); xs = rng.randint(0, 256, samples * 2)
    keep = ~((ys >= max(0, boxtop - 8)) & (ys < boxtop + 60))
    ys, xs = ys[keep][:samples], xs[keep][:samples]
    ref = R[ys, xs]
    H, W = stage_rgb.shape[:2]
    best = (around[0], around[1], 0.0)
    for cy in range(max(0, around[1] - reach), min(H - 192, around[1] + reach) + 1):
        rows = stage_rgb[cy + ys]
        for cx in range(max(0, around[0] - reach), min(W - 256, around[0] + reach) + 1):
            px = rows[np.arange(len(ys)), cx + xs]
            m = (np.abs(px - ref).max(axis=1) <= 16).mean()
            if m > best[2]:
                best = (cx, cy, m)
    return best


def main():
    if sys.argv[1] == "--real":                                   # the emulator half (runs in the py-desmume venv): writes real_NN.png
        _, _, state, outdir, planf, maxf = sys.argv
        os.makedirs(outdir, exist_ok=True)
        for i, im in enumerate(real_pages(state, json.load(open(planf)) if planf != "-" else [], int(maxf))):
            im.save(os.path.join(outdir, "real_%02d.png" % i))
        return
    scene, state, outdir = sys.argv[1:4]
    plan = sys.argv[4] if len(sys.argv) > 4 else "-"
    maxf = sys.argv[5] if len(sys.argv) > 5 else "6000"
    import subprocess
    emu_py = os.environ.get("RSPC_EMU_PYTHON", "python3")
    env = dict(os.environ)
    subprocess.run([emu_py, os.path.abspath(__file__), "--real", state, outdir, plan, maxf], check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    from PIL import Image, ImageChops
    port, stage = port_pages(scene)
    nreal = len([f for f in os.listdir(outdir) if f.startswith("real_")])
    print("pages: real %d, port %d" % (nreal, len(port)))

    def cmp_pair(i, k):
        pb, boxy, cam = port[k]
        p = Image.frombytes("RGB", (256, 192), pb)
        r = Image.open(os.path.join(outdir, "real_%02d.png" % i)).convert("RGB")
        d = ImageChops.difference(r, p)
        mask = Image.new("L", (256, 192), 255)
        top = max(0, boxy - 2) if boxy < 96 else max(0, boxy - 8)
        mask.paste(0, (0, top, 256, min(192, top + 60)))
        dm = d.convert("L").point(lambda v: 255 if v > 24 else 0)
        bad = sum(1 for a, m in zip(dm.getdata(), mask.getdata()) if a and m)
        total = sum(1 for m in mask.getdata() if m)
        return r, p, d, top, cam, 100.0 * bad / total

    # a save state in the middle of a scene starts at a later page: find the page offset with the smallest total difference
    best_off, best_tot = 0, None
    for off in range(0, max(1, len(port) - nreal + 1)):
        tot = sum(cmp_pair(i, i + off)[5] for i in range(min(nreal, len(port) - off)))
        if best_tot is None or tot < best_tot:
            best_off, best_tot = off, tot
    if best_off:
        print("the real run starts at page %d of the replay" % best_off)
    for i in range(min(nreal, len(port) - best_off)):
        r, p, d, top, cam, pct = cmp_pair(i, i + best_off)
        sx, sy, best = shift(r, p, top)
        cx, cy, agree = find_camera(r, stage, cam, top)
        print("          camera: replay %s, the real picture sits at (%d, %d) (%.0f %% of the sampled pixels agree)" % (cam, cx, cy, 100 * agree))
        W = Image.new("RGB", (768, 192)); W.paste(r, (0, 0)); W.paste(p, (256, 0)); W.paste(d.point(lambda v: min(255, v * 3)), (512, 0))
        W.save(os.path.join(outdir, "page_%02d.png" % (i + best_off)))
        print("page %2d  differing pixels outside the box: %5.1f %%   best shift of the port picture onto the real one: dx %+d dy %+d (%.1f %% left)" % (i + best_off, pct, sx, sy, best))


if __name__ == "__main__":
    main()
