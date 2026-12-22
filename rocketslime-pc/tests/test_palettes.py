import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rspc.rom import palettes


class PaletteOverrideTests(unittest.TestCase):
    def test_harvested_pack_palette_is_applied_at_its_oam_bank(self):
        pal, base, ok = palettes.apply("toy_bottle", [], 2)
        self.assertTrue(ok); self.assertEqual(base, 0); self.assertEqual(len(pal), 16 * 16)
        bank12 = pal[12 * 16:13 * 16]
        self.assertEqual(bank12[1], (240, 240, 224))           # cream highlight
        self.assertEqual(bank12[6], (96, 16, 8))               # darkest red
        self.assertEqual(bank12[15], (48, 40, 40))             # outline (raw 5-bit * 8)

    def test_goldbar_shares_the_bottles_ramp(self):
        gold, _, _ = palettes.apply("toy_goldbar", [], 2)
        bottle, _, _ = palettes.apply("toy_bottle", [], 2)
        for i in (1, 2, 3, 4, 5, 6, 15):
            self.assertEqual(gold[12 * 16 + i], bottle[12 * 16 + i])

    def test_never_observed_entries_become_grey_not_black(self):
        pal, _, _ = palettes.apply("toy_goldbar", [], 2)
        self.assertEqual(pal[12 * 16 + 9], (9 * 17,) * 3)

    def test_unknown_pack_has_no_override(self):
        pal, base, ok = palettes.apply("toy_nonexistent", [], 2)
        self.assertTrue(ok); self.assertEqual(base, 0)       # falls back to the ROM's default banks 12-14
        self.assertEqual(pal[13 * 16 + 4], (96, 152, 248))

    def test_packs_with_their_own_palette_are_untouched(self):
        own = [(1, 2, 3)] * 32
        pal, base, ok = palettes.apply("obj_ikke", own, 2)
        self.assertFalse(ok); self.assertEqual((pal, base), (own, 2))


if __name__ == "__main__":
    unittest.main()
