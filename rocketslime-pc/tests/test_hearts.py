import unittest
from tests.test_text import Room4BombTests


class HeartTests(Room4BombTests):
    def test_hearts_follow_hit_points(self):
        from rspc.engine.hud_hearts import HeartHud
        import pygame
        h = HeartHud(self.g.assets)
        a, b = pygame.image.tobytes(h.image(8), "RGBA"), pygame.image.tobytes(h.image(7), "RGBA")
        self.assertNotEqual(a, b)                            # the 4th heart is full at 8, half at 7
        self.assertNotEqual(b, pygame.image.tobytes(h.image(0), "RGBA"))
        self.assertEqual(h.image(5).get_size(), (56, 16))

    def test_room_draws_hearts_and_loses_one_per_hit(self):
        s = self.G.ForestRoom5(self.g)
        s.update(set())
        s.draw(self.g.top, self.g.bottom)
        s.start_knock((0, 1))
        self.assertEqual(s.hp, 6)
        s.draw(self.g.top, self.g.bottom)
