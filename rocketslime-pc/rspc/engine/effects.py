"""Impact starburst of the knockable props (effect actor spawned by the game when Rocket's blast hits an actor, 0x02017a8c).
The stars are 8x8 tiles at byte offsets 640/672/736/768/800 of ds_data.bin entry 1 with the palette row at byte 384 of ds_data.bin entry 0, read from the ROM at run time.
Layout and timing recorded from the real game (offsets from the burst centre, age in frames after the spawn)."""
import struct

import pygame

TILES = (640, 672, 736, 768, 800)
CROSS_S = [(-5, 1), (-1, -5), (1, 5), (5, -1)]
CROSS_L = [(-12, 0), (0, -12), (12, 0), (0, 12)]
DIAG = [(-8, -8), (8, -8), (8, 8), (-8, 8)]
RING_A = [(-24, -15), (15, -24), (-8, -25), (25, -8), (25, 16), (-14, 25), (9, 26), (-24, 9)]
RING_B = [(-25, -15), (15, -25), (-9, -25), (25, -9), (25, 15), (-15, 25), (9, 25), (-25, 9)]
# (first age, last age, tile, offsets)
STAGES = [(0, 0, 672, CROSS_S), (1, 1, 640, CROSS_L), (2, 3, 672, DIAG),
          (15, 16, 736, RING_A), (17, 20, 768, RING_B), (21, 22, 800, RING_B)]
LIFE = 23


def _tile(raw, pal):
    s = pygame.Surface((8, 8), pygame.SRCALPHA)
    for k, v in enumerate(b for byte in raw for b in (byte & 15, byte >> 4)):
        if v:
            s.set_at((k % 8, k // 8), pal[v] + (255,))
    return s


class Stars:
    def __init__(self, rom):
        from rspc import cli
        ds = cli._entries(rom, "ds_data.bin")[1]
        pal = [(((c & 31) * 255 // 31), (((c >> 5) & 31) * 255 // 31), (((c >> 10) & 31) * 255 // 31))
               for c in struct.unpack("<16H", bytes(ds[0][384:416]))]
        self.tiles = {t: _tile(bytes(ds[1][t:t + 32]), pal) for t in TILES}
        self.fx = []                                   # [x, y, age]

    def spawn(self, x, y):
        self.fx.append([x, y, 0])

    def step(self):
        for e in self.fx:
            e[2] += 1
        self.fx = [e for e in self.fx if e[2] < LIFE]

    def draw(self, surf):
        for x, y, age in self.fx:
            for a, b, t, offs in STAGES:
                if a <= age <= b:
                    for dx, dy in offs:
                        surf.blit(self.tiles[t], (int(x) + dx, int(y) + dy))
