#!/usr/bin/env python3
"""stuck_state.py FILE [--window]: rebuild the scene a bot run got stuck in (playthrough.py writes stuck_<scene>.json next to its screenshot) and play its recorded inputs back, so the stuck place can be
looked at, debugged or taken over. Headless it prints where Rocket ends up; with --window the game opens at that moment and the keyboard is yours. The file holds only the scene name and the key presses
(no game data). Needs RSPC_ROM."""
import json, os, sys
os.environ.setdefault("RSPC_AUDIO", "0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
window = "--window" in sys.argv
if not window:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy"); os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame
import bot as B
from rspc import cli
from rspc.engine.assets import Assets
from rspc.engine import game


def load(fn):
    d = json.load(open(fn))
    pygame.init(); pygame.display.set_mode((256, 384))
    keys = B.Keys()
    if not window:
        pygame.key.get_pressed = lambda: keys
    rom = cli.open_rom(os.environ["RSPC_ROM"])
    g = game.Game(Assets(rom), rom, start=d["start_from"])
    if d.get("arrival"):
        g.arrival = tuple(d["arrival"])
    g.player_name = d.get("player_name") or "Rocket"
    sc = g.scene
    for held, pressed, n in d["inputs"]:
        for _ in range(n):
            keys.held = {pygame.key.key_code(k) for k in held}
            sc.update({pygame.key.key_code(k) for k in pressed})
    keys.held = set()
    return g, sc, d


if __name__ == "__main__":
    g, sc, d = load([a for a in sys.argv[1:] if not a.startswith("--")][0])
    print("scene %s after %d frames: Rocket at (%.1f, %.1f), recorded end (%.1f, %.1f)" % (d["scene"], d["frames"], *B.pos(sc), d["at"]["x"], d["at"]["y"]))
    if window:
        g.scene = sc
        g.run()
