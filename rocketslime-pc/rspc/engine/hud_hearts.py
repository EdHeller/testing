"""Rocket's hit points in the field: the game draws them on the main engine's BG2 as a 7 x 2 tile block at tile column 0, rows 22 / 23 (bottom-left of the lower screen), from the tile set of
cons_data.bin entry 21 (tile n = bytes n * 32 ..), palette row 1 of the BG palette. rspc/data/hearts.json (recorded from DeSmuME by poking Rocket's hit points 0..9) holds the map entries per hit
point value (4 hearts of 2 hit points each: full = tiles 0x2d..0x32, half / empty variants 0x33..0x40, end caps 0x60 / 0x61) and the palette row."""
import json
from pathlib import Path

import pygame

DATA = Path(__file__).resolve().parent.parent / "data" / "hearts.json"
PACK, ENTRY = "cons_data.bin", 21


def _rgb(v):
    r, g, b = v & 31, (v >> 5) & 31, (v >> 10) & 31
    return ((r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2))


class HeartHud:
    X, Y = 0, 176

    def __init__(self, assets):
        d = json.loads(DATA.read_text())
        self.rows = {int(k): v for k, v in d["rows"].items()}
        self.pal = [_rgb(v) for v in d["palette_row1"]]
        self.tiles = assets.pack(PACK)[ENTRY]
        self._cache = {}

    def _tile(self, n):
        t = self.tiles[n * 32:(n + 1) * 32]
        s = pygame.Surface((8, 8), pygame.SRCALPHA)
        for i, b in enumerate(t):
            for k, c in enumerate((b & 15, b >> 4)):
                if c:
                    s.set_at(((i * 2 + k) % 8, (i * 2 + k) // 8), self.pal[c] + (255,))
        return s

    def image(self, hp):
        hp = max(0, min(9, int(hp)))
        im = self._cache.get(hp)
        if im is None:
            im = pygame.Surface((56, 16), pygame.SRCALPHA)
            for ry, row in enumerate(self.rows[hp]):
                for cx, entry in enumerate(row):
                    n = entry & 0x3FF
                    t = self._tile(n)
                    if entry & 0x400:
                        t = pygame.transform.flip(t, True, False)
                    if entry & 0x800:
                        t = pygame.transform.flip(t, False, True)
                    im.blit(t, (cx * 8, ry * 8))
            self._cache[hp] = im
        return im

    def draw(self, surf, hp):
        surf.blit(self.image(hp), (self.X, self.Y))
