"""Water ripples replayed against the real game (DeSmuME, water.dst: Rocket walking over a puddle)."""
import base64, json, os, sys, unittest, zlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rspc.engine.water import WaterFx, GameRng, Ripple, RIPPLE_STEPS

HERE = os.path.dirname(__file__)
DATA = json.load(open(os.path.join(HERE, "data_water_trace.json")))
RNG = json.load(open(os.path.join(HERE, "data_rng_trace.json")))
PLANES = [zlib.decompress(base64.b64decode(p)) for p in DATA["planes"]]


class WaterTests(unittest.TestCase):
    def test_game_rng_matches_90_recorded_draws(self):
        r = GameRng()
        for s, res, ns in RNG:
            r.state = s
            self.assertEqual((r.next(), r.state), (res, ns))

    def test_ripple_animation(self):
        r = Ripple(0, 0)
        seq = [r.frame]
        while r.step():
            seq.append(r.frame)
        self.assertEqual(len(seq), 53)
        self.assertEqual(seq[:8], [1, 1, 1, 2, 2, 2, 2, 3])          # recorded: the first step has one tick less
        self.assertEqual(seq[-7:], [12, 0, 0, 0, 0, 0, 0])

    def replay(self, name):
        run = DATA[name]
        w = WaterFx(PLANES[0], PLANES[1], DATA["w"], DATA["h"])
        w.fc = 16                                               # the game's counter was 16 frames short of a multiple of 32 when the save loaded
        got = []
        for i in range(len(run["pos"])):
            x, y = run["pos"][max(i - 1, 0)]           # the effect runs with the position of the frame before (Rocket's move is applied afterwards)
            before = len(w.log)
            w.step(x / 256.0, y / 256.0, walking=True)
            for e in w.log[before:]:
                if e[1] == "ripple":
                    got.append((i, int(round(e[2] * 256)), int(round(e[3] * 256))))
        return got, [tuple(s) for s in run["spawns"]]

    def test_walking_ripples_match_right_left_up(self):
        for name in ("right", "left", "up"):
            got, want = self.replay(name)
            self.assertEqual(got, want, name)

    def test_idle_makes_no_ripple(self):
        w = WaterFx(PLANES[0], PLANES[1], DATA["w"], DATA["h"])
        for i in range(200):
            w.step(441.0, 149.0, walking=False)
        self.assertEqual(w.log, [])

    def test_cart_trail_only_on_water_and_only_below_full_speed(self):
        w = WaterFx(PLANES[0], PLANES[1], DATA["w"], DATA["h"])
        n = sum(1 for _ in range(3200) if w.cart_trail(441.0, 149.0, 4))
        self.assertTrue(100 < n < 300)                           # about 1 in 16
        self.assertIsNone(WaterFx(PLANES[0], PLANES[1], DATA["w"], DATA["h"]).cart_trail(441.0, 149.0, 0x18))
        self.assertIsNone(WaterFx(PLANES[0], PLANES[1], DATA["w"], DATA["h"]).cart_trail(8.0, 8.0, 4))


if __name__ == "__main__":
    unittest.main()
