import unittest
from rspc.engine import ai
from rspc.engine.rng import GameRng


class AiTests(unittest.TestCase):
    def test_walk_velocity_matches_the_trace(self):
        self.assertEqual(ai.walk_velocity(4, 2), (0, 128))        # the mole walking down: vy 128 = 0.5 px/frame (trace)
        self.assertEqual(ai.walk_velocity(6, 2), (-128, 0))       # walking left: vx -128 (trace)
        self.assertEqual(ai.walk_velocity(3, 2), (102, 102))      # diagonal: 128 * 8 / 10

    def test_pad_codes_roundtrip(self):
        b = ai.AiBrain(GameRng(1), direction=4)
        b._set_dir_pad(4)
        self.assertEqual(b.pad & 0xF0, 0x80)
        self.assertEqual(b.direction(), 4)

    def test_wander_redraws_after_n_frames(self):
        r1, r2 = GameRng(7), GameRng(7)
        b = ai.AiBrain(r1, direction=4)
        b.counter = 0x3B
        b.wander(0x3C)                                            # counter 0x3c >= n: new counter and a turn of +-2
        c = r2.next() & 0x1F
        turn = 2 if r2.next() & 1 else -2
        self.assertEqual((b.counter, b.dir), (c, (4 + turn) & 7))
        b2 = ai.AiBrain(GameRng(7), direction=2)
        b2.wander(100)                                            # nothing to redraw: the direction stays
        self.assertEqual((b2.counter, b2.dir), (1, 2))


if __name__ == "__main__":
    unittest.main()


class ChaseBrainTests(unittest.TestCase):
    def test_follows_the_real_mole_brain(self):
        """tests/data/mole_brain_trace.json: the walking mole of room 70 against a standing Rocket, one row per frame (the RNG state recorded after the frame)."""
        import json
        from pathlib import Path
        rows = json.loads((Path(__file__).parent / "data" / "mole_brain_trace.json").read_text())
        rng = GameRng(0)
        b = ai.ChaseBrain(rng)
        prev_rng = rows[0]["rng"]
        checked = 0
        for r in rows:
            if r["mode"] != 217:
                prev_rng = r["rng"]
                continue
            rng.state = prev_rng                                  # other actors / effects draw from the same generator: start from the recorded state
            me, tgt = (r["x"] / 256.0, r["y"] / 256.0), (r["rx"] / 256.0, r["ry"] / 256.0)
            if r["state"] != 0 or r["i"] >= 140:
                break
            pad = b.step(me, tgt, r["i"] + 6)
            self.assertEqual((pad, b.sub, b.counter & 0xFFFF), (r["pad"], r["sub"], r["cnt"]), r["i"])
            prev_rng = r["rng"]
            checked += 1
        self.assertGreater(checked, 80)
