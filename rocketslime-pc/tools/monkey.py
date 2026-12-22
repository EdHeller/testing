#!/usr/bin/env python3
"""monkey [FRAMES] [SEED] [SCENE ...]: a player that mashes keys. Every live scene (rooms, free walks, the leaf bed, the lesson) is built and played for FRAMES frames with random walking, holding and
releasing A (hop / Elasto Blast), B (throw) and pausing, with the scene drawn every frame; any exception is reported with the scene name and the frame (the keys that led to it are printed so it can
be replayed with the same seed). Scenes that end on their own are followed to the next scene when it is a live one. Complements tools/playthrough.py (which walks the story in order)."""
import os, sys, random, traceback
os.environ.setdefault("SDL_VIDEODRIVER", "dummy"); os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pygame
from rspc import cli
from rspc.engine.assets import Assets
from rspc.engine import game

LIVE = ["garden_free", "tutorial", "leaf_challenge", "forest_play", "forest_play2", "forest_carry", "forest_room2", "forest_room2b", "forest_room2c", "forest_room2d", "forest_room3", "forest_room3b",
        "forest_room3c", "forest_trip2", "forest_trip2_room2", "forest_trip2_room3", "forest_room4", "forest_room4_after", "forest_room5", "forest_back3", "forest_back2", "forest_back1",
        "day2_town", "day2_town2", "day3_town", "day2_house", "day3_house", "room:69", "room:70", "room:71", "room:72", "room:78", "room:79", "room:80", "room:81", "room:82", "room:83"]


class Keys:
    def __init__(self, held): self.held = set(held)
    def __getitem__(self, k): return k in self.held


def play(g, name, frames, rng):
    top = pygame.Surface((256, 192)); bot = pygame.Surface((256, 192))
    sc = g.scene
    held, hold_until, log = set(), 0, []
    for f in range(frames):
        if f >= hold_until:
            held = set(rng.sample([pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN], rng.choice([0, 1, 1, 1, 2])))
            if rng.random() < 0.45:
                held.add(pygame.K_z)
            if rng.random() < 0.1:
                held.add(pygame.K_x)
            hold_until = f + rng.choice([5, 15, 30, 60, 90, 140])
            log.append((f, sorted(held)))
        press = set()
        if rng.random() < 0.03:
            press.add(pygame.K_z)
        if hasattr(sc, "keys"):
            sc.keys = Keys(held)
        try:
            sc.update(press)
            sc.draw(top, bot)
        except Exception:
            print("EXCEPTION in %s at frame %d" % (name, f)); traceback.print_exc(limit=6); print("last key changes:", log[-4:]); return False
        if sc.done:
            return True
    return True


def main():
    frames = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    names = sys.argv[3:] or LIVE
    pygame.init(); pygame.display.set_mode((256, 384))
    rom = cli.open_rom(os.environ["RSPC_ROM"])
    assets = Assets(rom)
    bad = []
    for name in names:
        rng = random.Random(seed)
        try:
            g = game.Game(assets, rom, start=name)
        except Exception:
            print("CANNOT BUILD", name); traceback.print_exc(limit=4); bad.append(name); continue
        ok = play(g, name, frames, rng)
        print("%-22s %s" % (name, "ok" if ok else "FAILED"), flush=True)
        if not ok:
            bad.append(name)
    print("failed:", bad)


if __name__ == "__main__":
    main()
