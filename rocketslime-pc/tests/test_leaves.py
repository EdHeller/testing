"""Leaf challenge logic (no ROM): per-cell clearing rules measured on the real game."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rspc.engine import leaves as lv

W, H = 32, 24


def field():
    """Same layout as the real arena: terrain 0x40 on a checkerboard (x + y even) over tiles 10..20 x 6..16; every even/even lattice tile owns a 2x2 BG0 ground cell,
    every odd/odd one a 2x2 BG1 leaf cell."""
    bg0 = [0x9000] * (W * H)                       # grass
    bg1 = [0] * (W * H)
    tiles = set()
    for ty in range(6, 17):
        for tx in range(10, 21):
            if (tx + ty) % 2:
                continue
            tiles.add((tx, ty))
            for dy in (0, 1):
                for dx in (0, 1):
                    i = (ty + dy) * W + tx + dx
                    if tx % 2 == 0:
                        bg0[i] = 0x9300 | (0x340 + dy * 0x20 + dx)
                    else:
                        bg1[i] = 0x93C0 | 1
    return lv.LeafField(bg0, bg1, W, H, tiles)


def lf(f, tx, ty):
    return f.step(tx * 8 + 3.0, ty * 8 + 3.0, "launch", (1, 0))


class LeafTests(unittest.TestCase):
    def test_even_even_tiles_repaint_the_ground(self):
        f = field()
        f.step(0.0, 0.0, "launch")
        lf(f, 12, 8)                                                      # Rocket's previous position is what the game reads
        out = lf(f, 12, 8)
        self.assertEqual(out, [(12, 8)])                                  # (12,8) even sum: the only lattice tile of its plus
        cell = [f.bg0[(8 + dy) * W + 12 + dx] for dy in (0, 1) for dx in (0, 1)]
        self.assertTrue(all(v in (lv.DIRT,) + lv.DIRT_ALTS for v in cell))

    def test_odd_odd_tiles_blank_the_leaf_cell(self):
        f = field()
        f.step(0.0, 0.0, "launch")
        lf(f, 13, 9)
        out = lf(f, 13, 9)                                                # centre (13,9): even sum 22 -> itself is the lattice tile
        self.assertEqual(out, [(13, 9)])
        self.assertEqual([f.bg1[(9 + dy) * W + 13 + dx] for dy in (0, 1) for dx in (0, 1)], [0, 0, 0, 0])

    def test_a_centre_with_an_odd_sum_clears_up_to_four_tiles_but_spawns_one_leaf(self):
        f = field()
        f.step(0.0, 0.0, "launch")
        lf(f, 13, 8)                                                      # (13,8): odd sum -> its four neighbours are all lattice tiles
        out = set(lf(f, 13, 8))
        self.assertEqual(out, {(13, 7), (12, 8), (14, 8), (13, 9)})
        self.assertEqual(len([p for p in f.particles if p.kind == "leaf"]), 1)    # one leaf however many tiles went

    def test_a_frame_that_clears_nothing_spawns_nothing(self):
        f = field()
        for _ in range(5):
            f.step(2 * 8.0, 2 * 8.0, "launch")                              # far from the bed
        self.assertEqual([p for p in f.particles if p.kind == "leaf"], [])
        f.step(0.0, 0.0, "launch")
        lf(f, 14, 10)
        lf(f, 14, 10)
        n = len([p for p in f.particles if p.kind == "leaf"])
        lf(f, 14, 10)                                                     # everything around is already cleared
        self.assertEqual(len([p for p in f.particles if p.kind == "leaf"]), n)

    def test_walking_burst_and_pauses_never_clear_leaves(self):
        f = field()
        for i in range(30):
            f.step(100.0 + i, 80.0, "walk")
            f.step(100.0 + i, 80.0, "launch", flying=False)                 # the burst and the wall pause are not the fly state
        self.assertEqual(f.remaining(), f.total)

    def test_everything_expires(self):
        f = field()
        f.step(0.0, 0.0, "launch")
        lf(f, 13, 8)
        lf(f, 13, 8)
        for _ in range(900):
            f.step(2.0, 2.0, "walk")
        self.assertEqual(f.particles, [])

    def test_dust_cadence_and_big_puffs(self):
        f = field()
        kinds = []
        for i in range(12):
            f.step(100.0 + 5 * i, 100.0, "launch")
            kinds.append([p.kind for p in f.particles if p.age == 0 and p.kind != "leaf"])
        self.assertTrue(any("bigdust" in k for k in kinds[:2]))        # big puff at the release
        small = [i for i, k in enumerate(kinds) if "dust" in k]
        self.assertTrue(all((b - a) == 2 for a, b in zip(small[1:], small[2:])))   # every 2nd frame

    def test_a_frame_that_clears_nothing_spawns_nothing(self):
        f = field()
        for _ in range(5):
            f.step(2 * 8.0, 2 * 8.0, "launch")                              # far from the bed
        self.assertEqual([p for p in f.particles if p.kind == "leaf"], [])

    def test_walking_burst_and_pauses_never_clear_leaves(self):
        f = field()
        for i in range(30):
            f.step(100.0 + i, 80.0, "walk")
            f.step(100.0 + i, 80.0, "launch", flying=False)                 # the burst and the wall pause are not the fly state
        self.assertEqual(f.remaining(), f.total)

    def test_a_tile_is_cleared_once(self):
        f = field()
        f.step(0.0, 0.0, "launch")
        for _ in range(6):
            f.step(14 * 8 + 1.0, 10 * 8 + 1.0, "launch")
        n = len([p for p in f.particles if p.kind == "leaf"])
        for _ in range(6):
            f.step(14 * 8 + 1.0, 10 * 8 + 1.0, "launch")
        self.assertEqual(len([p for p in f.particles if p.kind == "leaf"]), n)

    def test_everything_expires(self):
        f = field()
        f.step(0.0, 0.0, "launch")
        f.step(14 * 8 + 1.0, 10 * 8 + 1.0, "launch")
        f.step(14 * 8 + 1.0, 10 * 8 + 1.0, "launch")
        for _ in range(900):
            f.step(2.0, 2.0, "walk")
        self.assertEqual(f.particles, [])

    def test_dust_cadence_and_big_puffs(self):
        f = field()
        kinds = []
        for i in range(12):
            f.step(100.0 + 5 * i, 100.0, "launch")
            kinds.append([p.kind for p in f.particles if p.age == 0 and p.kind != "leaf"])
        self.assertTrue(any("bigdust" in k for k in kinds[:2]))        # big puff at the release
        small = [i for i, k in enumerate(kinds) if "dust" in k]
        self.assertTrue(all((b - a) == 2 for a, b in zip(small[1:], small[2:])))   # every 2nd frame

    def test_fraction_cleared_reaches_one(self):
        f = field()
        for y in range(0, 200, 4):
            for x in range(0, 270, 4):
                f.step(float(x), float(y), "launch")
                f.step(float(x), float(y), "launch")
        self.assertEqual(f.remaining(), 0)
        self.assertEqual(f.fraction_cleared(), 1.0)


if __name__ == "__main__":
    unittest.main()


class RecordedDashesTests(unittest.TestCase):
    """12 dashes recorded from the real game (2190 frames): the exact rule must reproduce every spawn frame and every changed background cell."""

    def test_spawn_frames_and_cells_match_the_game(self):
        import json, os
        d = json.load(open(os.path.join(os.path.dirname(__file__), "data_leaf_spawn.json")))
        f = lv.LeafField([0] * (d["w"] * d["h"]), [0] * (d["w"] * d["h"]), d["w"], d["h"], [tuple(c) for c in d["lattice"]])
        got_spawn, got0, got1 = [], {}, {}
        for fr, x, y, st, dr in d["frames"]:
            out = f.step(x / 256.0, y / 256.0, "launch", (1, 1), flying=(st == 5))
            if out:
                got_spawn.append(fr)
                got0[fr + 1] = sorted(list(t) for t in out if t[0] % 2 == 0 and t[1] % 2 == 0)      # the game rewrites the tiles one frame later
                got1[fr + 1] = sorted(list(t) for t in out if t[0] % 2 == 1 and t[1] % 2 == 1)
        self.assertEqual(got_spawn, d["spawn_frames"])
        for fr, c0, c1 in d["bg_changes"]:
            self.assertEqual(got0.get(fr, []), c0, f"BG0 cells on frame {fr}")
            self.assertEqual(got1.get(fr, []), c1, f"BG1 cells on frame {fr}")


class BlinkReplayTests(unittest.TestCase):
    """A removed leaf turns into a still leaf that blinks (pool entry, set efc_data[156] anims 3/4); recorded from three removals in the real game."""

    def test_blink_matches_the_recorded_frames(self):
        import json, os
        from rspc.engine.leaves import Blink
        data = json.load(open(os.path.join(os.path.dirname(__file__), "data_blink_trace.json")))
        for name, rec in data.items():
            sprite = rec["frames"][0]
            b = Blink(0, 0, 1 if sprite == 65 else 0)
            got = [b.sprite if b.visible else 19]
            while b.step():
                got.append(b.sprite if b.visible else 19)
            got.append(19)                                   # the last tick (19, 0) is still drawn, blank, before the entry is freed
            self.assertEqual(got, rec["frames"], name)

    def test_removed_leaf_is_drawn_once_more_and_leaves_a_blink(self):
        import random
        from rspc.engine.leaves import LeafField, Leaf
        f = LeafField([0] * 64, [0] * 64, 8, 8, ())
        lf = Leaf(40, 40, 4, random.Random(3), None)
        f.particles.append(lf)
        for _ in range(400):
            f.step(0, 0, "idle")
            if lf.final:
                break
        self.assertTrue(lf.final)
        self.assertTrue(any(p.kind == "blink" for p in f.particles))
        f.step(0, 0, "idle")
        self.assertNotIn(lf, f.particles)


class BottomRowTests(unittest.TestCase):
    def test_arena_is_not_clean_while_bg0_cells_remain(self):
        w = h = 4
        bg0 = [0x340 if (i % 4) < 2 and i < 8 else 0 for i in range(16)]    # only the 2x2 cell at (0, 0) is leaf bed
        bg1 = [0] * 16
        bg1[5] = 7
        from rspc.engine.leaves import LeafField
        f = LeafField(bg0, bg1, w, h, [(1, 1), (0, 0)])
        f._paint(1, 1)                                 # the BG1 pile is gone, the BG0 cell at (0, 0) is not
        self.assertGreater(f.remaining(), 0)
        f._paint(0, 0)
        self.assertEqual(f.remaining(), 0)


class SweepRuleTests(unittest.TestCase):
    def test_sweep_needs_every_cell(self):
        from rspc.engine.leaves import LeafField
        f = LeafField([0] * 16, [0] * 16, 4, 4, [(0, 0), (1, 1)])
        self.assertFalse(f.swept())
        f.leaf_tiles.discard((0, 0)); self.assertFalse(f.swept())
        f.leaf_tiles.discard((1, 1)); self.assertTrue(f.swept())
