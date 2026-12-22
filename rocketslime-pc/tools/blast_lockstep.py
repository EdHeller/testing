#!/usr/bin/env python3
"""blast_lockstep STATE [TRIALS] [SEED]: random Elasto Blasts (8 directions, charges 17..63 frames, random spots of the leaf arena, so walls and bounces too) in the real game and in the port, compared
by final position and per-frame path (py-desmume venv; STATE = the save state at the leaf challenge's start, kept outside the project).
Prints one line per trial (max drift in px, first frame over 0.05) and a summary."""
import os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import pygame
import real_bot as R
import bot as B

DIRS = {"up": (pygame.K_UP,), "upright": (pygame.K_UP, pygame.K_RIGHT), "right": (pygame.K_RIGHT,), "downright": (pygame.K_DOWN, pygame.K_RIGHT), "down": (pygame.K_DOWN,),
        "downleft": (pygame.K_DOWN, pygame.K_LEFT), "left": (pygame.K_LEFT,), "upleft": (pygame.K_UP, pygame.K_LEFT)}


XR, YR = (40, 215), (48, 150)
PRE = 20
DEBUG = bool(os.environ.get('DEBUG'))


def main(state, trials=24, seed=1, tail=70):
    real = R.Real(os.environ["RSPC_ROM"], state)
    R.mash(real, 600)
    x0 = real.pos()
    while real.pos() == x0:
        real.frame({pygame.K_RIGHT})
    ctl = os.path.join(os.environ.get("RSPC_WORK", "/tmp"), "blast_ctl.dst")
    real.save(ctl)
    g, rom = R.port_game()
    keys = B.Keys()
    pygame.key.get_pressed = lambda: keys
    rnd = random.Random(seed)
    bad = 0
    for t in range(trials):
        name = rnd.choice(sorted(DIRS)); ks = set(DIRS[name]); n = rnd.randrange(17, 64)
        x, y = round(rnd.uniform(*XR), 2), round(rnd.uniform(*YR), 2)
        real.load(ctl)
        real.frame(set()); _poke(real, x, y)
        for _ in range(5):
            real.frame(set())
        rp = []
        for _ in range(PRE):                                 # walk 20 frames in the direction first, as a player does
            real.frame(set(ks))
        real_p0 = real.pos()
        for _ in range(n):
            real.frame(ks | {pygame.K_z}); rp.append(real.pos())
        for _ in range(tail):
            real.frame(set()); rp.append(real.pos())
        sc = g._make("leaf_challenge")
        sc.rocket.x, sc.rocket.y = x, y
        pp = []
        for _ in range(6):
            keys.held = set(); sc.update(set())
        for _ in range(PRE):
            keys.held = set(ks); sc.update(set())
        port_p0 = (sc.rocket.x, sc.rocket.y)
        for _ in range(n):
            keys.held = ks | {pygame.K_z}; sc.update(set()); pp.append((sc.rocket.x, sc.rocket.y))
        for _ in range(tail):
            keys.held = set(); sc.update(set()); pp.append((sc.rocket.x, sc.rocket.y))
        if DEBUG: print('   start real', real_p0, 'port', port_p0, 'mid real', rp[n // 2], 'port', pp[n // 2], 'end real', rp[n - 1], 'port', pp[n - 1])
        worst, first = 0.0, None
        for i, (a, b) in enumerate(zip(rp, pp)):
            d = max(abs(a[0] - b[0]), abs(a[1] - b[1]))
            worst = max(worst, d)
            if first is None and d > 0.05:
                first = i
        if DEBUG and first is not None:
            for i in range(max(0, first - 12), min(len(pp), first + 6)):
                print('     f%3d real (%.2f, %.2f) port (%.2f, %.2f)' % (i, rp[i][0], rp[i][1], pp[i][0], pp[i][1]))
        end = max(abs(rp[-1][0] - pp[-1][0]), abs(rp[-1][1] - pp[-1][1]))
        bad += end > 0.3
        print("%-10s n=%2d from (%6.1f,%6.1f): worst drift %.2f px, first >0.05 at frame %s, final diff %.2f" % (name, n, x, y, worst, first, end), flush=True)
    print("trials", trials, "final position differs by > 0.3 px:", bad)


def _poke(real, x, y):
    real.emu.memory.write_long(R.ROCKET_X, int(x * 256))
    real.emu.memory.write_long(R.ROCKET_Y, int(y * 256))


if __name__ == "__main__":
    if len(sys.argv) > 6:
        XR, YR = (float(sys.argv[4]), float(sys.argv[5])), (float(sys.argv[6]), float(sys.argv[7]))
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 24, int(sys.argv[3]) if len(sys.argv) > 3 else 1)
