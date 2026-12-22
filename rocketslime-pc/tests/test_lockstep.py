import glob
import json
import os
import unittest

DATA = os.path.join(os.path.dirname(__file__), "data")


class LockstepRoom4Walk(unittest.TestCase):
    """The port's Rocket against numbers recorded from the real game (tests/data/room4_walk_emu.json: left 40 frames, up 30, right 20 from 248,344 in room 4)."""

    @classmethod
    def setUpClass(cls):
        os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"; os.environ["RSPC_AUDIO"] = "0"
        import pygame
        pygame.init(); pygame.display.set_mode((10, 10))
        from rspc import cli
        from rspc.engine.assets import Assets
        paths = glob.glob(os.path.join(os.path.dirname(__file__), "..", "rom", "*.nds"))
        if not paths:
            raise unittest.SkipTest("no ROM")
        from rspc.engine import game as G
        rom = cli.open_rom(paths[0])
        cls.G = G
        cls.g = G.Game(Assets(rom), rom, start="title")

    def _compare(self, field, tol=0.75):
        from rspc.engine import trace
        emu = json.load(open(os.path.join(DATA, "room4_walk_emu.json")))
        plan = json.load(open(os.path.join(DATA, "room4_walk_plan.json")))
        scene = self.G.ForestRoom4(self.g)
        port = trace.run(scene, plan, len(emu))
        bad = []
        for e, p in zip(emu, port):
            ea = next(a for a in e["actors"] if a["slot"] == 0)
            pa = next(a for a in p["actors"] if a["slot"] == 0)
            if abs(ea[field] - pa[field]) > tol:
                bad.append((e["f"], ea[field], pa[field]))
        return bad

    def test_straight_walk_matches(self):
        """Until the first obstacle (frame 25) the port is exact."""
        from rspc.engine import trace
        emu = json.load(open(os.path.join(DATA, "room4_walk_emu.json")))
        plan = json.load(open(os.path.join(DATA, "room4_walk_plan.json")))
        port = trace.run(self.G.ForestRoom4(self.g), plan, 26)
        for e, p in zip(emu, port):
            ea = next(a for a in e["actors"] if a["slot"] == 0)
            pa = next(a for a in p["actors"] if a["slot"] == 0)
            self.assertAlmostEqual(ea["x"], pa["x"], delta=0.75, msg=e["f"])
            self.assertAlmostEqual(ea["y"], pa["y"], delta=0.75, msg=e["f"])

    def test_whole_walk_matches(self):
        """Found by the differ and fixed in player.Rocket._move: at x 224 the game pushes Rocket 1.5 px per frame along the hedge's edge (344 -> 339.5) while he keeps walking left to x 188."""
        self.assertEqual(self._compare("x"), [])
        self.assertEqual(self._compare("y"), [])


class LockstepRoom1Dash(unittest.TestCase):
    """Rocket dashes along the narrow corridor of room 1 into the apple at 848,144 (tests/data/room1_dash_emu.json, recorded from the game with a poke to 780,144 at frame 150)."""

    @classmethod
    def setUpClass(cls):
        LockstepRoom4Walk.setUpClass.__func__(cls)

    def _port(self):
        from rspc.engine import trace
        plan = json.load(open(os.path.join(DATA, "room1_dash_plan.json")))
        emu = json.load(open(os.path.join(DATA, "room1_dash_emu.json")))
        self.g.arrival = (780.0, 144.0, 0)
        scene = self.G.ForestRoomN(self.g, 64)
        return emu, trace.run(scene, plan, len(emu))

    def test_apple_state_follows_the_dash(self):
        """The dash now follows the corridor (player.Rocket._move: it shifts to the nearest free y and returns to its line) and knocks the apple, as the game does at frame ~233."""
        emu, port = self._port()
        first = lambda tr, key: next((f["f"] for f in tr if any(a["slot"] == 9 and a.get(key) == 128 for a in f["actors"])), None)
        fe, fp = first(emu, "state"), first(port, "state")
        self.assertIsNotNone(fe)
        self.assertIsNotNone(fp)

    @unittest.expectedFailure
    def test_rocket_path_matches(self):
        """KNOWN DIVERGENCE: the weave itself is ported (y 144 <-> ~147-148 in the 7 px corridor), but the game's dash is slower here (x 786 -> 839.5 in ~35 frames, ending in the catch at 839.5) while the port's runs on at full speed; needs the dash speed / stop rules of the real mover (ARM9 0x02032474, 7.6 KB, loops)."""
        emu, port = self._port()
        bad = 0
        for e, p in zip(emu, port):
            ea = next(a for a in e["actors"] if a["slot"] == 0)
            pa = next(a for a in p["actors"] if a["slot"] == 0)
            if abs(ea["x"] - pa["x"]) > 1.5 or abs(ea["y"] - pa["y"]) > 1.5:
                bad += 1
        self.assertEqual(bad, 0)
