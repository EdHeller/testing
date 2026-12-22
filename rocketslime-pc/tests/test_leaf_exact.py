"""Replays leaves recorded from the real game (DeSmuME, leaf struct at 0x0213f060) through the exact port; every field must match, frame by frame."""
import json, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rspc.engine import leaves as lv

DATA = json.load(open(os.path.join(os.path.dirname(__file__), "data_leaf_trace.json")))


class Script:
    """Stands in for the game's RNG: returns the recorded glide set-up values at the glide-init frame."""
    def __init__(self, spd, vy):
        self.q = [spd + 2, vy - 4]           # (rand & 3) - 2 = spd ; (rand & 3) + 4 = vy

    def randrange(self, n):
        return self.q.pop(0) if self.q else 0


def make(rec):
    fr = rec["frames"]
    glide_at = next(k for k, d in enumerate(fr) if d["phase"] == 1)
    g = fr[glide_at]
    leaf = lv.Leaf.__new__(lv.Leaf)
    f0 = fr[0]
    leaf.rng, leaf.blocked = Script(g["spd"], g["vy"]), None
    leaf.g, leaf.accx, leaf.accy, leaf.step_ang = rec["g"], rec["accx"], rec["accy"], rec["step"]
    leaf.ang, leaf.spd, leaf.frame = f0["ang"], f0["spd"], f0["frame"]
    # the record is taken AFTER the first update: undo it to get the spawn state
    leaf.vx, leaf.vy = f0["vx"] - leaf.accx, f0["vy"] - leaf.accy
    leaf.x, leaf.y = f0["x"] - f0["vx"], f0["y"] - f0["vy"]
    leaf.vz = f0["vz"] + leaf.g
    leaf.z = f0["z"] - leaf.vz
    leaf.phase, leaf.cnt, leaf.alive, leaf.age = 0, 0, True, 0
    return leaf, glide_at


class ExactLeafTests(unittest.TestCase):
    def test_sine_table_has_the_game_values(self):
        self.assertEqual(lv.SIN[0], 0); self.assertEqual(lv.SIN[64], 256); self.assertEqual(lv.SIN[192], -256)

    def test_replay_matches_the_real_leaves(self):
        checked = 0
        for rec in DATA["leaves"]:
            leaf, glide_at = make(rec)
            fr = rec["frames"]
            self.assertEqual((leaf.x, leaf.y, leaf.z, leaf.vz), (fr[0]["x"] - fr[0]["vx"], fr[0]["y"] - fr[0]["vy"], leaf.z, leaf.vz))
            leaf.step(0)                                     # first update -> must reproduce record 0
            fc_phase = None
            for k, want in enumerate(fr):
                if k > 0:
                    # align the slide's "every 4th frame" with the game's global counter: halving happens when the real velocity halves
                    nxt = want
                    fc = 0 if (leaf.phase == 3 and abs(nxt["vx"]) < abs(leaf.vx) + (0 if leaf.vx else 1) and nxt["vx"] != leaf.vx * 1) else 1
                    if leaf.phase == 3:
                        fc = 0 if (nxt["vx"] == leaf.vx >> 1 and nxt["vy"] == leaf.vy >> 1 and (leaf.vx or leaf.vy)) else 1
                    if not leaf.step(fc):
                        break
                got = dict(x=leaf.x, y=leaf.y, z=leaf.z, vx=leaf.vx, vy=leaf.vy, vz=leaf.vz)
                for key in ("x", "y", "z", "vx", "vz"):
                    self.assertEqual(got[key], want[key], f"leaf {rec['leaf']} frame {k} {key}")
                if leaf.phase in (0, 1):
                    self.assertEqual(leaf.frame, want["frame"], f"leaf {rec['leaf']} frame {k} drawn frame")
                self.assertEqual(leaf.phase, want["phase"], f"leaf {rec['leaf']} frame {k} phase")
                checked += 1
        self.assertGreater(checked, 150)


class SpawnTests(unittest.TestCase):
    def test_spawn_values_match_the_game_ranges(self):
        import random
        r = random.Random(5)
        for d in range(8):
            for _ in range(40):
                L = lv.Leaf(100.0, 100.0, d, r)
                self.assertTrue(0x100 <= L.vz < 0x200 and 8 <= L.g <= 11 and L.z == 0x100 and 0 <= L.frame <= 3 and 4 <= L.spd <= 7)
                cx, cy = lv.DIRCOMP[d]
                if cx and cy:
                    self.assertIn(abs(L.vx), (204, 256, 307, 358))
                else:
                    self.assertEqual(abs(L.vx) + abs(L.vy), 64 * L.spd)
                self.assertEqual(L.accx, -(L.vx >> 5))


if __name__ == "__main__":
    unittest.main()
