import unittest
from rspc.engine.rng import GameRng


class RngTests(unittest.TestCase):
    def test_step_and_output(self):
        r = GameRng(1)
        v = r.next()
        s = (1 * 0x6C078965 + 7) & 0xFFFFFFFF
        self.assertEqual(r.state, s)
        self.assertEqual(v, ((s >> 16) & 0xFFFF) | ((s & 0x7FFF) << 16))

    def test_power_of_two_ranges_mask(self):
        r = GameRng(5); q = GameRng(5)
        self.assertEqual(r.randrange(16), q.next() & 15)


if __name__ == "__main__":
    unittest.main()
