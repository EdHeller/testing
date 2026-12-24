#!/usr/bin/env python3
"""play [ROM] : the native port in a window. The game's own code, translated to C from your ROM (python recomp/build.py makes it).

Keys: arrows move, Z = A, X = B, Q = L, W = R, S = X, A = Y, Enter = START, right Shift = SELECT, mouse on the lower screen = stylus.
F5 / F9 = quick save / quick load, Tab (hold) = fast forward, F11 = full screen, Esc = quit. A game controller works too.
The game's own save is kept in saves/rocketslime.sav.  --scale N sets the window size."""
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import pygame as pg  # noqa: E402
import nds  # noqa: E402

KEYS = {pg.K_z: nds.A, pg.K_x: nds.B, pg.K_q: nds.L, pg.K_w: nds.R, pg.K_s: nds.X, pg.K_a: nds.Y, pg.K_RETURN: nds.START, pg.K_RSHIFT: nds.SELECT, pg.K_UP: nds.UP, pg.K_DOWN: nds.DOWN, pg.K_LEFT: nds.LEFT, pg.K_RIGHT: nds.RIGHT}
PAD = {0: nds.B, 1: nds.A, 2: nds.Y, 3: nds.X, 4: nds.L, 5: nds.R, 6: nds.SELECT, 7: nds.START}
RATE, FPS = 32728, 59.8261


def main(argv):
    scale = int(argv[argv.index("--scale") + 1]) if "--scale" in argv else 2
    roms = [a for a in argv if a.lower().endswith(".nds")] or [os.environ.get("RSPC_ROM", "")] + glob.glob(os.path.join(ROOT, "rom", "*.nds"))
    rom = next((r for r in roms if r and os.path.exists(r)), None)
    if not rom: sys.exit("Put your ROM in the rom folder.")
    os.makedirs(os.path.join(ROOT, "saves"), exist_ok=True); quick = os.path.join(ROOT, "saves", "quick.rsn")
    limit = int(os.environ.get("RSPC_FRAMES", 0))
    game = nds.Game(rom, os.path.join(ROOT, "saves", "rocketslime.sav"))
    pg.mixer.pre_init(RATE, -16, 2, 1024, allowedchanges=0); pg.init()
    win = pg.display.set_mode((256 * scale, 384 * scale), pg.RESIZABLE); pg.display.set_caption("Rocket Slime (native port)")
    ch = pg.mixer.Channel(0) if pg.mixer.get_init() else None
    pads = [pg.joystick.Joystick(i) for i in range(pg.joystick.get_count())]; clock = pg.time.Clock(); buf = b""; acc = 0.0; n = 0
    while True:
        for e in pg.event.get():
            if e.type == pg.QUIT or e.type == pg.KEYDOWN and e.key == pg.K_ESCAPE: game.l.nds_set(2, 1); game.flush(); pg.quit(); return
            if e.type == pg.KEYDOWN and e.key == pg.K_F5: open(quick, "wb").write(game.snapshot())
            if e.type == pg.KEYDOWN and e.key == pg.K_F9 and os.path.exists(quick):
                try: game.restore(open(quick, "rb").read())
                except ValueError as x: print("quick load:", x)
            if e.type == pg.KEYDOWN and e.key == pg.K_F11: pg.display.toggle_fullscreen()
        k = pg.key.get_pressed(); keys = 0
        for q, b in KEYS.items():
            if k[q]: keys |= b
        for j in pads:
            for q, b in PAD.items():
                if q < j.get_numbuttons() and j.get_button(q): keys |= b
            x, y = (j.get_axis(0), j.get_axis(1)) if j.get_numaxes() > 1 else (0, 0); hx, hy = j.get_hat(0) if j.get_numhats() else (0, 0)
            keys |= (nds.LEFT if x < -.4 or hx < 0 else 0) | (nds.RIGHT if x > .4 or hx > 0 else 0) | (nds.UP if y < -.4 or hy > 0 else 0) | (nds.DOWN if y > .4 or hy < 0 else 0)
        W, H = win.get_size(); s = min(W / 256, H / 384); ox, oy = (W - 256 * s) / 2, (H - 384 * s) / 2; touch = None
        if pg.mouse.get_pressed()[0]:
            mx, my = pg.mouse.get_pos(); tx, ty = int((mx - ox) / s), int((my - oy) / s) - 192
            if 0 <= tx < 256 and 0 <= ty < 192: touch = (tx, ty)
        fast = k[pg.K_TAB]; acc = min(acc + clock.tick(60 if not fast else 0) / 1000 * FPS, 4.0); steps = 6 if fast else int(acc)
        if not fast: acc -= steps
        for _ in range(steps):
            game.frame(keys, touch); n += 1
            if not fast: buf += game.sound()
        if ch and len(buf) >= 4096 * 2 and ch.get_queue() is None: snd = pg.mixer.Sound(buffer=buf); buf = b""; (ch.queue if ch.get_busy() else ch.play)(snd)
        if len(buf) > RATE: buf = buf[-8192:]
        if steps:
            pic = pg.image.frombuffer(game.picture(), (256, 384), "BGRA").convert(); win.fill((0, 0, 0)); win.blit(pg.transform.scale(pic, (int(256 * s), int(384 * s))), (ox, oy)); pg.display.flip()
        if limit and n >= limit: game.flush(); pg.quit(); return


if __name__ == "__main__":
    main(sys.argv[1:])
