"""Checks of the ARM-ported primitives against hand-traced values from the disassembly."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rspc.engine.actor import Actor, GRAVITY, terrain_at, asr1, c_div


class ActorTests(unittest.TestCase):
    def test_velocity_dir_cardinal(self):
        for d, (vx, vy) in enumerate([(0, -1024), (1024, -1024), (1024, 0), (1024, 1024),
                                      (0, 1024), (-1024, 1024), (-1024, 0), (-1024, -1024)]):
            a = Actor(dir=d); a.set_velocity_dir(1024)
            if d in (1, 3, 5, 7):                       # diagonals x8/10
                vx, vy = c_div(vx * 8, 10), c_div(vy * 8, 10)
            self.assertEqual((a.vx, a.vy), (vx, vy), f"dir {d}")
            self.assertEqual((a.x, a.y), (vx, vy))       # routine also moves the actor

    def test_diagonal_is_point_eight_not_sqrt_half(self):
        a = Actor(dir=1); a.set_velocity_dir(1000)
        self.assertEqual((a.vx, a.vy), (800, -800))

    def test_negative_division_truncates_toward_zero(self):
        self.assertEqual(c_div(-1024 * 8, 10), -819)     # not -820 (floor)
        self.assertEqual(asr1(-5), -2)
        self.assertEqual(asr1(5), 2)

    def test_approach_clamps_and_reports(self):
        a = Actor(x=0, y=1000, z=-300)
        self.assertFalse(a.approach(500, 900, 0, 400))
        done = False
        for _ in range(10):
            done = a.approach(500, 900, 0, 400)
        self.assertTrue(done)
        self.assertEqual((a.x, a.y, a.z), (500, 900, 0))

    def test_ballistic_flight_and_bounce(self):
        a = Actor(z=0, vz=1280, vx=512, vy=-256)
        bounces, stopped, landed_at = 2, False, None
        for t in range(1, 200):
            stopped, bounces = a.ballistic_step(0, bounces)
            if a.z == 1 and landed_at is None:
                landed_at = t
                self.assertEqual((a.vx, a.vy), (256, -128))      # horizontal velocity halved
                self.assertGreater(a.vz, 0)                        # reflected upward
            if stopped:
                break
        self.assertTrue(stopped)
        self.assertEqual(bounces, -1)
        self.assertIsNotNone(landed_at)

    def test_gravity_table(self):
        self.assertEqual(GRAVITY[:8], [80, 72, 64, 80, 42, 36, 24, 40])

    def test_terrain_lookup_cells_and_bounds(self):
        w, h = 4, 3
        planes = [bytes(range(12)), bytes(range(10, 22)), bytes(range(100, 112))]
        self.assertEqual(terrain_at(planes, w, h, 8 * 256 + 3, 8 * 256 + 3, 0), planes[1][1 * w + 1])
        self.assertEqual(terrain_at(planes, w, h, 8 * 256, 0, 2), planes[2][1])
        self.assertEqual(terrain_at(planes, w, h, -1, 0), 0xFF)
        self.assertEqual(terrain_at(planes, w, h, 4 * 8 * 256, 0), 0xFF)


if __name__ == "__main__":
    unittest.main()
