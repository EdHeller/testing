import unittest
from rspc.engine.fade import FadeOp


class FadeTests(unittest.TestCase):
    def run_fade(self, code, frames):
        f, vals = FadeOp(code, frames), []
        while not f.done and len(vals) < 1000:
            vals.append(f.tick())
        return vals

    def test_fade_up_takes_frames_plus_one(self):
        v = self.run_fade(0, 16)                       # step 256: 0x100 .. 0x1000 then past the target
        self.assertEqual(v[:3], [1, 2, 3])
        self.assertEqual(len(v), 17)                   # 16 steps reach 0x1000, the 17th passes it
        self.assertEqual(v[-1], 16)

    def test_fade_down_and_negative(self):
        v = self.run_fade(1, 8)                        # 0x1000 -> 0
        self.assertEqual(v[0], 14)                     # 0x1000 - 0x200 = 0xe00 >> 8
        self.assertEqual(v[-1], 0)
        w = self.run_fade(2, 8)
        self.assertEqual(w[0], -2)                     # level -0x200 >> 8
        self.assertEqual(w[-1], -16)

    def test_zero_frames_is_one_step(self):
        self.assertEqual(len(self.run_fade(0, 0)), 2)  # 0x1000 reached, then passed


if __name__ == "__main__":
    unittest.main()
