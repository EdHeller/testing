#!/usr/bin/env python3
"""walk_lockstep STATE [SEQUENCES] [FRAMES]: the walking of the port against the real game, key for key (py-desmume venv).

STATE is a DeSmuME save state in the garden with Rocket free to walk (kept outside the project). For each sequence the real game and the port's garden scene start at the same position, get
the same random key holds (8 directions, 8-40 frames each, pauses), and the positions are compared every frame. Prints the largest drift per sequence and the first frame it exceeds 0.05 px."""
import os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import pygame
import real_bot as R
import bot as B

KEYS = [{pygame.K_UP}, {pygame.K_UP, pygame.K_RIGHT}, {pygame.K_RIGHT}, {pygame.K_DOWN, pygame.K_RIGHT}, {pygame.K_DOWN}, {pygame.K_DOWN, pygame.K_LEFT}, {pygame.K_LEFT}, {pygame.K_UP, pygame.K_LEFT}, set()]


def main(state, nseq=6, frames=240, seed=1):
    real = R.Real(os.environ["RSPC_ROM"], state)
    g, rom = R.port_game()
    g.go("garden_free") if hasattr(g, "go") else None
    sc = g._make("garden_free")
    keys = B.Keys()
    pygame.key.get_pressed = lambda: keys
    rnd = random.Random(seed)
    start = real.save_mem() if hasattr(real, "save_mem") else None
    out = []
    for s in range(nseq):
        real.load(state)
        for _ in range(3):
            real.frame(set())
        sc.x, sc.y = real.pos()
        sc.msg = None; sc.walk_back = 0; sc.t = 0; sc.hop = 0
        worst, first = 0.0, None
        n = 0
        while n < frames:
            held = rnd.choice(KEYS)
            for _ in range(rnd.randrange(8, 40)):
                keys.held = set(held)
                real.frame(held)
                sc.update(set())
                rx, ry = real.pos()
                d = max(abs(rx - sc.x), abs(ry - sc.y))
                if d > worst:
                    worst = d
                if first is None and d > 0.05:
                    first = (n, held, (round(rx, 3), round(ry, 3)), (round(sc.x, 3), round(sc.y, 3)))
                n += 1
        print("sequence", s, "worst drift %.3f px" % worst, "first >0.05:", first)
        out.append(worst)
    return out


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 6, int(sys.argv[3]) if len(sys.argv) > 3 else 240)
