import os, sys, unittest
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pygame
from rspc.engine import ds2d


class Rom:
    def __init__(self, entries):
        self.e = entries

    def pack(self, name):
        return self.e


class Ds2dTests(unittest.TestCase):
    def setUp(self):
        pygame.init(); pygame.display.set_mode((8, 8))

    def test_plan_rebuilds_vram_from_entries(self):
        mem = ds2d.vram_from_plan([[0x20, "p.bin", 1, 4, 8]], Rom([b"", b"abcdefghijkl"]), 0x40)
        self.assertEqual(bytes(mem[0x20:0x28]), b"efghijkl")

    def test_text_background_draws_a_tile_with_its_palette_row_and_flip(self):
        vram = bytearray(0x10000)
        vram[0x4000:0x4000 + 32] = bytes([0x21] * 32)                  # tile 0 of char block 1: columns alternate colours 1,2
        vram[0x4000 + 32:0x4000 + 64] = bytes([0x10] * 4 + [0x00] * 28)  # tile 1: top row colour 0,1,0,1..
        # map at screen block 0: entry (0,0)=tile 0 pal row 1 ; entry (1,0)=tile 1 hflip
        vram[0:2] = (0 | (1 << 12)).to_bytes(2, "little")
        vram[2:4] = (1 | (1 << 10)).to_bytes(2, "little")
        pal = [(0, 0, 0)] * 256
        pal[16 + 1], pal[16 + 2] = (255, 0, 0), (0, 255, 0)
        scr = ds2d.Screen(vram, pal, {"dispcnt": 0x100, "bgcnt0": 0x0004, "hofs0": 0, "vofs0": 0})   # char base block 1, 16 colours
        s = pygame.Surface((256, 192)); scr.draw(s)
        self.assertEqual(tuple(s.get_at((0, 0)))[:3], (255, 0, 0))     # low nibble first = colour 1
        self.assertEqual(tuple(s.get_at((1, 0)))[:3], (0, 255, 0))

    def test_scroll_wraps(self):
        vram = bytearray(0x10000)
        vram[0x4000:0x4000 + 32] = bytes([0x11] * 32)
        for k in range(1, 1024):
            vram[2 * k:2 * k + 2] = (1).to_bytes(2, "little")        # every other cell: tile 1 (empty)
        pal = [(0, 0, 0)] * 256; pal[1] = (9, 9, 9)
        scr = ds2d.Screen(vram, pal, {"dispcnt": 0x100, "bgcnt0": 0x0004, "hofs0": 4, "vofs0": 0})
        s = pygame.Surface((256, 192)); scr.draw(s)
        self.assertEqual(tuple(s.get_at((3, 0)))[:3], (9, 9, 9))       # the tile now spans x -4..3
        self.assertNotEqual(tuple(s.get_at((4, 0)))[:3], (9, 9, 9))


if __name__ == "__main__":
    unittest.main()
