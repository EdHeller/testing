#!/usr/bin/env python3
"""room_diff MANIFEST.json OUT_DIR [ONLY_SCENE]: picture comparison of every playable (live) room with the real game.
MANIFEST = [{"scene": port scene name, "state": real save state (.dst) inside the room, "points": [[x, y], ...]}, ...]. For each point Rocket is poked there in DeSmuME (actor 0 x / y), a few frames
run and the lower screen saved; the port's scene is built, Rocket put at the same point, a few frames updated and the lower screen drawn. Per point: share of differing pixels (sprites that the
port does not draw yet - enemies, carts - show up here), the best shift and the camera the real picture sits at. Pictures go to OUT_DIR (real | port | diff), nothing of them is kept in the project."""
import os, sys, json
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)


def real_shots(state, points, outdir, tag):
    from desmume.emulator import DeSmuME
    import desmume.controls as C
    from emu_shot import screen
    emu = DeSmuME(); emu.open(os.environ["RSPC_ROM"]); emu.savestate.load_file(state)
    for k in ("KEY_A", "KEY_B", "KEY_UP", "KEY_DOWN", "KEY_LEFT", "KEY_RIGHT"):
        emu.input.keypad_rm_key(C.keymask(getattr(C.Keys, k)))
    for i, (x, y) in enumerate(points):
        emu.memory.write_long(0x02143b20, int(x * 256) & 0xFFFFFFFF); emu.memory.write_long(0x02143b24, int(y * 256) & 0xFFFFFFFF)
        for _ in range(10):
            emu.cycle()
        screen(emu).crop((0, 192, 256, 384)).save(os.path.join(outdir, "%s_real_%02d.png" % (tag, i)))


def port_shots(scene, points, outdir, tag):
    import pygame
    from rspc import cli
    from rspc.engine.assets import Assets
    from rspc.engine import game
    pygame.init(); pygame.display.set_mode((10, 10))
    rom = cli.open_rom(os.environ["RSPC_ROM"])
    out = []; cams = []
    for i, (x, y) in enumerate(points):
        g = game.Game(Assets(rom), rom, start=scene); sc = g.scene
        if hasattr(sc, "fade_in"):
            sc.fade_in = 0
        if hasattr(sc, "rocket"):
            sc.rocket.x, sc.rocket.y = float(x), float(y)
        else:
            sc.x, sc.y = float(x), float(y)
        class NoKeys:
            def __getitem__(self, k): return False
        if hasattr(sc, "keys"):
            sc.keys = NoKeys()
        sc.cam = [float(c) for c in sc._target()] if hasattr(sc, "_target") else getattr(sc, "cam", None)
        top = pygame.Surface((256, 192)); bot = pygame.Surface((256, 192))
        for _ in range(10):
            sc.update(set())
        sc.draw(top, bot)
        pygame.image.save(bot, os.path.join(outdir, "%s_port_%02d.png" % (tag, i)))
        if hasattr(sc, "camera"):
            cams.append(tuple(sc.camera()))
        else:
            cams.append(None)
        out.append(getattr(sc, "stage", None))
        stg = sc.stage
    import numpy as np
    stage = np.frombuffer(pygame.image.tobytes(stg.convert(), "RGB"), dtype=np.uint8).reshape(stg.get_height(), stg.get_width(), 3).astype(np.int16)
    return cams, stage


def main():
    if sys.argv[1] == "--real":
        _, _, state, outdir, tag, pts = sys.argv
        real_shots(state, json.loads(pts), outdir, tag)
        return
    man = json.load(open(sys.argv[1])); outdir = os.path.abspath(sys.argv[2])
    only = sys.argv[3] if len(sys.argv) > 3 else None
    os.makedirs(outdir, exist_ok=True)
    import subprocess
    import numpy as np
    from PIL import Image, ImageChops
    emu_py = os.environ.get("RSPC_EMU_PYTHON", "python3")
    sys.path.insert(0, HERE)
    from scene_diff import shift, find_camera
    rows = []
    for ent in man:
        if only and ent["scene"] != only:
            continue
        tag = ent["scene"]
        subprocess.run([emu_py, os.path.abspath(__file__), "--real", os.path.abspath(ent["state"]), outdir, tag, json.dumps(ent["points"])], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ))
        cams, stage = port_shots(ent["scene"], ent["points"], outdir, tag)
        for i, (x, y) in enumerate(ent["points"]):
            r = Image.open(os.path.join(outdir, "%s_real_%02d.png" % (tag, i))).convert("RGB")
            p = Image.open(os.path.join(outdir, "%s_port_%02d.png" % (tag, i))).convert("RGB")
            d = ImageChops.difference(r, p)
            bad = np.asarray(d.convert("L")) > 24
            bad[176:] = False                                        # the hearts row is drawn by both, not compared here
            pct = 100.0 * bad.mean()
            sx, sy, left = shift(r, p, 400, reach=24)
            W = Image.new("RGB", (768, 192)); W.paste(r, (0, 0)); W.paste(p, (256, 0)); W.paste(d.point(lambda v: min(255, v * 3)), (512, 0))
            W.save(os.path.join(outdir, "%s_cmp_%02d.png" % (tag, i)))
            cam = cams[i] or (0, 0)
            rcx, rcy, agree = find_camera(r, stage, cam, 400, reach=260) if pct > 8 else (cam[0], cam[1], 1.0)
            rows.append((tag, (x, y), pct, (sx, sy), left, cam, (rcx, rcy)))
            extra = "" if (rcx, rcy) == tuple(cam) else "   CAMERA: port %s, the real picture sits at (%d, %d) (%.0f %% agree)" % (cam, rcx, rcy, 100 * agree)
            print("%-22s at %-12s differing %5.1f %%   shift dx %+d dy %+d (%.1f %% left)%s" % (tag, "%d,%d" % (x, y), pct, sx, sy, left, extra), flush=True)
    json.dump(rows, open(os.path.join(outdir, "report.json"), "w"))


if __name__ == "__main__":
    main()
