"""A stretched / rotated sprite must keep its place: the game moves the doubled affine box by half the sprite size (verified on a real save)."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame
from rspc.rom.sprite import Anim, Bank
from rspc.engine.assets import SpriteSet


def make():
    pygame.init()
    pygame.display.set_mode((8, 8))
    # one 32x64 vertical OBJ (shape 2, size 3) at x=-16, y=-29: the real stretch frame's attributes; a solid, opaque 4bpp tile pattern
    tiles = bytes([0x11] * (32 * 64))                # all pixels colour 1
    frame = [(0x80E3, 0xC1F0, 0xC000)]
    bank = Bank(frames=[frame], anims=[Anim(0, 0, [(0, 5)])])
    pal = [(0, 0, 0)] + [(255, 0, 0)] * 15
    s = SpriteSet("stub", tiles, pal * 16, bank, base=0)
    s.unit = 128
    return s


class AffineAnchorTests(unittest.TestCase):
    def centre(self, s, rot):
        surf, (ox, oy) = s.frame(0, 0, False, rot)
        w, h = surf.get_size()
        return ox + w / 2.0, oy + h / 2.0

    def test_unscaled_centre_is_the_sprites_own_centre(self):
        s = make()
        cx, cy = self.centre(s, (0, 256, 256))
        self.assertAlmostEqual(cx, 0.0, delta=1.0)
        self.assertAlmostEqual(cy, 3.0, delta=1.0)          # box y -29..35

    def test_rotation_and_stretch_keep_the_centre(self):
        s = make()
        for ang in (0, 32, 64, 96, 128, 192):
            for sx, sy in ((256, 256), (376, 136), (320, 192), (416, 96)):
                cx, cy = self.centre(s, (ang, sx, sy))
                self.assertAlmostEqual(cx, 0.0, delta=1.5, msg=f"angle {ang} scale {sx}/{sy} x")
                self.assertAlmostEqual(cy, 3.0, delta=1.5, msg=f"angle {ang} scale {sx}/{sy} y")


if __name__ == "__main__":
    unittest.main()
