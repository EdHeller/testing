"""actor_move: hand-made terrain cases (no ROM). The big comparison against the game's own routine is tools/walk_rule_fit.py (needs the ROM)."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rspc.engine.actor_move import move, cell_blocks


def grid(rows):
    def attr(cx, cy):
        if 0 <= cy < len(rows) and 0 <= cx < len(rows[0]):
            return rows[cy][cx]
        return 255
    return attr


class ActorMove(unittest.TestCase):
    def test_blocking_nibbles(self):
        self.assertEqual([v for v in range(16) if cell_blocks(v)], [1, 2, 8, 9, 10, 11, 12, 13, 14, 15])
        self.assertFalse(cell_blocks(0x10)); self.assertTrue(cell_blocks(0x1a))

    def test_free_steps(self):
        a = grid([[0] * 20 for _ in range(20)])
        self.assertEqual(move(80, 80, 2, a), (81.5, 80))
        self.assertEqual(move(80, 80, 3, a), (80 + 307 / 256, 80 + 307 / 256))
        self.assertEqual(move(80, 80, 6, a), (78.5, 80))

    def test_wall_stops_and_corner_slips(self):
        rows = [[0] * 20 for _ in range(20)]
        for y in range(20):
            rows[y][12] = 10                      # a wall column at x 96..104
        a = grid(rows)
        x, y = 96 - 7.5 - 0.5, 80.0                # right edge 0.5 px from the wall
        self.assertEqual(move(x, y, 2, a), (x, y))           # both probes blocked: stand
        rows2 = [r[:] for r in rows]
        for yy in range(0, 10): rows2[yy][12] = 0      # wall only below y 80
        a2 = grid(rows2)
        nx, ny = move(x, 78.0, 2, a2)                         # only the bottom probe meets it: slip up
        self.assertEqual((nx, ny), (x + 1.5, 76.5))

    def test_diagonal_is_cancelled_whole(self):
        rows = [[0] * 20 for _ in range(20)]
        for x in range(20):
            rows[12][x] = 10                       # a floor of wall at y 96..
        a = grid(rows)
        self.assertEqual(move(80, 96 - 12 - 0.5, 3, a), (80, 96 - 12 - 0.5))
        self.assertEqual(move(80, 96 - 12 - 0.5, 4, a), (80, 96 - 12 - 0.5))

    def test_outside_the_map_blocks(self):
        a = grid([[0] * 4 for _ in range(4)])
        self.assertEqual(move(30, 8, 2, a), (30, 8))


if __name__ == "__main__":
    unittest.main()
