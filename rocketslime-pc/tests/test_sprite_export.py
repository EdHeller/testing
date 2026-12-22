"""Sprite export rules (rspc/cli.py export): palette bank mapping, placeholder palettes, tile-grid bases. Synthetic data, no ROM needed."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rspc import cli
from rspc.rom import sprite, bgdata


class ExportRuleTests(unittest.TestCase):
    def test_single_bank_palette_serves_every_object(self):
        self.assertEqual(sprite.map_bank(13, 0, 0, 1), 0)         # hangar_data objects ask for banks 13/14 but the pack ships one bank
        self.assertEqual(sprite.map_bank(2, 0, 2, 1), 0)

    def test_placeholder_banks_become_a_grey_ramp(self):
        pal = [(0, 0, 0)] * 16 + [(10, 20, 30)] * 16 + [bgdata.KEY] * 16
        out = cli.fill_blank_banks(pal)
        self.assertEqual(out[16:32], pal[16:32])                  # real bank untouched
        self.assertEqual(out[0:16], [(i * 17,) * 3 for i in range(16)])
        self.assertEqual(out[32:48], [(i * 17,) * 3 for i in range(16)])

    def test_grid_palette_bank_base_follows_the_banks_the_frames_use(self):
        frames = [(2, 1, [(7 << 12) | 5, (9 << 12) | 6])]         # banks 7 and 9, a 4-bank palette (minimaps_data)
        tiles = bytes(32 * 8)
        pal = [(1, 1, 1)] * 64
        _f, bbase = cli.grid_setup(frames, tiles, pal)
        self.assertEqual(bbase, 7)

    def test_tile_blob_is_rebased_to_the_vram_cluster_it_covers(self):
        tiles = bytes(32 * 4)                                      # 4 tiles loaded at VRAM tile 100
        frames = [(4, 1, [100, 101, 102, 103])]
        f, _b = cli.grid_setup(frames, tiles, [(1, 1, 1)] * 16)
        self.assertEqual([v & 0x3FF for v in f[0][2]], [0, 1, 2, 3])

    def test_anim_before_its_tiles_is_paired_forward(self):
        anim = bytes.fromhex("0400" "0000")                        # not used: monkeypatch the predicate instead
        entries = [b"A", bytes(256), bytes(32 * 0 + 32), bytes(128)]
        orig = cli._try_anim, cli.is_palette
        cli._try_anim = lambda e: e == b"A"
        cli.is_palette = lambda e: len(e) == 32
        try:
            self.assertEqual(cli.find_forward_pairs(entries, set()), [(1, 0, 2), (3, 0, 2)])
        finally:
            cli._try_anim, cli.is_palette = orig


if __name__ == "__main__":
    unittest.main()
