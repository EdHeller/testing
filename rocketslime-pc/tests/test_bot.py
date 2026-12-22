"""The input-only playthrough bot (tools/bot.py, tools/playthrough.py): it plays with key states only. Needs the ROM for the scene tests; skipped without it."""
import os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy"); os.environ.setdefault("SDL_AUDIODRIVER", "dummy"); os.environ.setdefault("RSPC_AUDIO", "0")
import pygame
import bot as B


def rom_or_none():
    try:
        from rspc import cli
        p = os.environ.get("RSPC_ROM")
        return cli.open_rom(p) if p else cli.open_rom()
    except SystemExit:
        return None


class KeyMath(unittest.TestCase):
    def test_keys_toward(self):
        self.assertEqual(B.keys_toward(10, 0), {B.RIGHT})
        self.assertEqual(B.keys_toward(-10, 5), {B.LEFT, B.DOWN})
        self.assertEqual(B.keys_toward(0.2, -0.3), set())

    def test_dir_to(self):
        self.assertEqual([B.dir_to(0, -1), B.dir_to(1, 0), B.dir_to(0, 1), B.dir_to(-1, 0), B.dir_to(1, -1)], [0, 2, 4, 6, 1])

    def test_dash_dir_holds_a_and_the_arrow(self):
        frames = list(B.dash_dir(2, charge=3, fly=2))
        self.assertEqual(frames[:3], [{B.A, B.RIGHT}] * 3)
        self.assertEqual(frames[3:], [set(), set()])


class InScene(unittest.TestCase):
    def setUp(self):
        self.rom = rom_or_none()
        if self.rom is None:
            self.skipTest("no ROM")
        pygame.init(); pygame.display.set_mode((10, 10))
        self.keys = B.Keys()
        self._old = pygame.key.get_pressed
        pygame.key.get_pressed = lambda: self.keys

    def tearDown(self):
        pygame.key.get_pressed = self._old

    def _game(self, scene):
        from rspc.engine.assets import Assets
        from rspc.engine import game
        return game.Game(Assets(self.rom), self.rom, start=scene)

    def _drive(self, sc, gen, frames):
        for _ in range(frames):
            try:
                out = next(gen)
            except StopIteration:
                break
            held, pressed = out if isinstance(out, tuple) else (out, set())
            self.keys.held = set(held)
            sc.update(pressed)
            if sc.done:
                break

    def test_walk_leaves_the_garden_by_arrow_keys_only(self):
        g = self._game("garden_free"); sc = g.scene
        x0, y0 = B.pos(sc)
        self._drive(sc, B.walk(sc, (289.0, 392.0), radius=3.0), 1500)
        self.assertEqual(sc.done, "garden_town")
        self.assertNotEqual(B.pos(sc), (x0, y0))

    def test_path_goes_round_walls_not_through_them(self):
        g = self._game("forest_trip2_room3"); sc = g.scene
        blocked = B.blocker(sc)
        path = B.find_path(sc, (948.0, 10.0), radius=6.0)
        self.assertIsNotNone(path)
        self.assertTrue(all(not blocked(x, y) for x, y in path[1:]))

    def test_path_climbs_a_ramp_to_a_raised_floor(self):
        g = self._game("forest_room3c"); sc = g.scene
        self.assertEqual(sc.rocket.layer, 0)
        path = B.find_path(sc, (sc.BOX[0] - 40.0, sc.BOX[1]), radius=12.0, goal_layer=1)
        self.assertIsNotNone(path)

    def test_leaf_policy_clears_leaves_with_real_blasts(self):
        import playthrough as P
        g = self._game("leaf_challenge"); sc = g.scene
        n0 = len(sc.field.leaf_tiles)
        self._drive(sc, P.leaf_challenge(sc), 700)
        self.assertLess(len(sc.field.leaf_tiles), n0 // 2)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(os.environ.get("RSPC_SLOW"), "set RSPC_SLOW=1: the whole playthrough takes about 10 minutes")
class WholeGame(unittest.TestCase):
    def test_bot_plays_from_the_title_to_day_three_with_keys_only(self):
        import subprocess
        out = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), "tools", "playthrough.py"), "opening", "20000"], capture_output=True, text=True, timeout=3000,
                             env=dict(os.environ, RSPC_AUDIO="0")).stdout
        self.assertNotIn("STUCK", out)
        self.assertIn("day3_town", out)
