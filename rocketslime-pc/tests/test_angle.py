import random
import unittest

from rspc.engine import angle


class AngleTests(unittest.TestCase):
    def test_known_values(self):
        self.assertEqual(angle.atan2_u16(5, 0), 0x4000)
        self.assertEqual(angle.atan2_u16(1, 1), 0x2000)
        self.assertEqual(angle.atan2_u16(-5, 0), 0xC000)
        self.assertEqual(angle.angle_byte(100, 50, 100, 100), 0)         # straight up
        self.assertEqual(angle.angle_byte(150, 100, 100, 100), 64)       # right
        self.assertEqual(angle.angle_byte(100, 150, 100, 100), 128)      # down
        self.assertEqual(angle.angle_byte(50, 100, 100, 100), 192)       # left
        self.assertEqual(angle.facing(64), 2)
        self.assertEqual(angle.walk_step(64), (64, 0))                   # right: 0.25 px per sub-step

    def test_matches_the_lifted_routine(self):
        import glob
        import os
        from pathlib import Path
        from rspc import cli
        from rspc.arm import lift as L
        from rspc.arm.dis import Image
        roms = glob.glob(os.path.join(str(Path(__file__).resolve().parent.parent / "rom"), "*.nds"))
        if not roms:
            self.skipTest("no ROM")
        img = Image(bytes(cli.open_rom(roms[0]).arm9()))

        def div(rt):                                     # the hardware divider (0x04000290 / 0x04000298): replaced by its result, rounded at bit 20
            rt.R[0] = (((rt.R[0] << 32) // rt.R[1]) + 0x80000) >> 20 & 0xFFFFFFFF
        rt = L.Runtime(img, hooks={0x02000E10: div})
        rng = random.Random(5)
        for _ in range(600):
            n, d = rng.randint(-60000, 60000), rng.randint(-60000, 60000)
            if rng.random() < 0.1:
                d = n if rng.random() < 0.5 else -n          # the 45 degree cases
            rt.R[0], rt.R[1] = n & 0xFFFFFFFF, d & 0xFFFFFFFF
            rt.R[13], rt.R[14] = 0x023F0000, 0xFFFF0000
            rt.call(0x02000E28)
            self.assertEqual(rt.R[0] & 0xFFFF, angle.atan2_u16(n, d), (n, d))
        for _ in range(400):                              # the direction byte of 0x02037adc (positions in 24.8)
            ax, ay, bx, by = (rng.randint(0, 0x3FFFF) for _ in range(4))
            rt.R[:4] = [ax, ay, bx, by]
            rt.R[13], rt.R[14] = 0x023F0000, 0xFFFF0000
            rt.call(0x02037ADC)
            self.assertEqual(rt.R[0] & 0xFF, angle.angle_byte(ax, ay, bx, by), (ax, ay, bx, by))


if __name__ == "__main__":
    unittest.main()
