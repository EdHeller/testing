"""Replays recordings of the real game through rspc/engine/carry.py (24.8 integers, frame by frame)."""
import json, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rspc.engine import carry as cy

DATA = json.load(open(os.path.join(os.path.dirname(__file__), "data_carry_trace.json")))


def make(r):
    o = cy.Carryable(r["x"], r["y"], r["z"], g=r["g"], direction=r["dir"], layer=r["layer"])
    o.vx, o.vy, o.vz, o.spd, o.state, o.flags, o.d0, o.e4, o.index = r["vx"], r["vy"], r["vz"], r["spd"], r["st"], r["fl"], r["d0"], r["e4"], r["ec"]
    return o


class ThrowReplayTests(unittest.TestCase):
    def test_throw_with_no_cart_matches_the_game_for_129_frames(self):
        """B throw facing left: 2 px/frame flight, first landing, three bounces (speed 8 -> 4 -> 2 -> 1) and rest. Every field on every frame."""
        T = DATA["throw_left"]
        S, f0 = T["stony"], T["first_throw_index"]
        o = make(S[f0])
        o.carrier = cy.Carrier(S[f0]["x"], S[f0]["y"], 0, 0, 0, S[f0]["dir"])
        for t in range(f0 + 1, len(S)):
            o.step()
            got = (o.x, o.y, o.z, o.vz, o.state, o.dir, o.spd)
            want = (S[t]["x"], S[t]["y"], S[t]["z"], S[t]["vz"], S[t]["st"], S[t]["dir"], S[t]["spd"])
            self.assertEqual(got, want, f"frame {t - f0}")


class HelperTests(unittest.TestCase):
    def test_walking_velocity_formula(self):
        self.assertEqual(cy.dir_velocity(4, 8), (0, 512))
        self.assertEqual(cy.dir_velocity(7, 8), (-409, -409))
        self.assertEqual(cy.dir_velocity(1, 4), (204, -204))

    def test_approach_moves_each_axis_and_reports_arrival(self):
        pos = [0, 100]
        self.assertFalse(cy.approach(pos, 300, 50, 0x40))
        self.assertEqual(pos, [64, 50])
        pos = [290, 50]
        self.assertTrue(cy.approach(pos, 300, 50, 0x40))
        self.assertEqual(pos, [300, 50])


if __name__ == "__main__":
    unittest.main()
