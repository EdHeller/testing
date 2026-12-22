"""Water surface ripples (ARM9 0x020c434c walking branch -> 0x020c4184, and the cart trail in the toy handler 0x0208f8f8 at 0x02090c98).

Terrain plane 0 (the collision plane, bit 3 = solid) marks water with bit 6 (value 0x40): 506 cells in stage 66. A ripple is a pool entry (spawn 0x02017a8c, sprite set
efc_data[14], anim 0) = frames 1..12 shown 4 ticks each (the first one 3: the entry is ticked in the frame it is created) then frame 0 for 6 ticks: 53 frames.

Rocket (walking only - 0x020b... calls 0x020c434c(8) each frame while 0x0203781c says he is walking): every frame
    leaf plane (terrain plane 1) value at his tile == 0x40  and  counter & 15 == 0  -> a loose leaf (effect 0x10)
    counter & 31 == 0 and water bit on his tile (cell flags from 0x0202b6b4, bit 6)
        and plane-1 value not in 0x60..0x63                                       -> ripple at his exact position (+ sound 0x99)
Idle, hopping, dashing and charging make none. Carts (actor type 4, speed byte != 0x18) over a water cell: 1 frame in 16 (game RNG & 15 == 0) a ripple at
(x + 0x400 - (rand & 0x7ff), y + (rand & 0xfff)) in 24.8 units - random, not a fixed interval.
"""
WATER = 0x40
SOLID = 8
RIPPLE_STEPS = [(f, 4) for f in range(1, 13)] + [(0, 6)]


from rspc.engine.rng import GameRng      # noqa: E402  (the game's LCG, shared)


class Ripple:
    """A pool entry playing RIPPLE_STEPS at (x, y) px. Same tick rule as Blink: timer = first duration, ticked once in the frame of creation."""
    kind = "ripple"
    z = 0.0

    def __init__(self, x, y):
        self.x, self.y = x, y
        self.age = 0
        self.stage, self.timer = 0, RIPPLE_STEPS[0][1]
        self._tick()

    def _tick(self):
        self.timer -= 1
        if self.timer == 0:
            self.stage += 1
            self.timer = RIPPLE_STEPS[self.stage][1] if self.stage < len(RIPPLE_STEPS) else 0

    @property
    def frame(self):
        return RIPPLE_STEPS[min(self.stage, len(RIPPLE_STEPS) - 1)][0]

    @property
    def screen_y(self):
        return self.y

    def step(self, fc=0):
        self.age += 1
        if self.stage >= len(RIPPLE_STEPS):
            return False
        self._tick()
        return self.stage < len(RIPPLE_STEPS)


class WaterFx:
    """Terrain effects for one stage: plane0 / plane1 = terrain planes (w*h bytes each), ripples = live Ripple list."""

    def __init__(self, plane0, plane1, w, h, seed=0x773bce02):
        self.p0, self.p1, self.w, self.h = plane0, plane1, w, h
        self.rng = GameRng(seed)
        self.fc = 0
        self.ripples = []
        self.leaf_spawn = None            # optional callback(x, y) for the walking-on-leaves effect
        self.log = []                     # (fc, kind, x, y)

    def _at(self, plane, tx, ty):
        if 0 <= tx < self.w and 0 <= ty < self.h and plane:
            return plane[ty * self.w + tx]
        return 0xFF

    def cell(self, x, y):
        """Cell flags at a pixel position (the game's 0x0202b6b4; outside the map the dummy cell is solid)."""
        tx, ty = int(x) >> 3, int(y) >> 3
        if not (0 <= tx < self.w and 0 <= ty < self.h):
            return 0x0B
        return self._at(self.p0, tx, ty)

    def is_water(self, x, y):
        return bool(self.cell(x, y) & WATER)

    def step(self, x=None, y=None, walking=False):
        """Once per frame. Ripples age; Rocket's walking effects run when walking is true."""
        self.ripples = [r for r in self.ripples if r.step()]
        if walking and x is not None:
            tx, ty = int(x) >> 3, int(y) >> 3
            fp = self._at(self.p1, tx, ty)
            if fp == 0x40 and (self.fc & 0xF) == 0 and self.leaf_spawn:
                self.leaf_spawn(x, y)
                self.log.append((self.fc, "leaf", x, y))
            if (self.fc & 0x1F) == 0 and self.cell(x, y) & WATER and not (0x60 <= fp <= 0x63):
                self.ripples.append(Ripple(x, y))
                self.log.append((self.fc, "ripple", x, y))
        self.fc += 1

    def cart_trail(self, x, y, speed=4):
        """A cart (or any toy on the 0x0208f8f8 handler) at pixel (x, y): over water and not at speed 0x18 it throws a ripple 1 frame in 16."""
        if speed == 0x18 or not self.is_water(x, y):
            return None
        if self.rng.next() & 0xF:
            return None
        rx, ry = self.rng.next(), self.rng.next()
        r = Ripple(x + (0x400 - (rx & 0x7FF)) / 256.0, y + (ry & 0xFFF) / 256.0)
        self.ripples.append(r)
        self.log.append((self.fc, "trail", r.x, r.y))
        return r
