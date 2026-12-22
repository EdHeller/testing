"""Actor physics primitives, ported from the ARM9 (all positions/velocities are 24.8 fixed point,
i.e. 256 = 1 pixel; one tick = one 60 Hz frame).

Actor layout in the game (the global actors at 0x0213af98 / 0x0213b00c use it):
    +0x00 x   +0x04 y   +0x08 vx   +0x0c vy   +0x10 vz   +0x14 z   +0x1e angle   +0x1f dir (0..7)
    +0x23 terrain layer (s8)

Ported routines:
    0x0203752c  move_step           x += vx, y += vy
    0x02037654  set_velocity_dir    velocity from the 8-way direction; diagonals are scaled *8/10
    0x02037550  approach            step x/y/z toward a target, clamping (returns True when there)
    0x02084c78  ballistic_step      z += vz; vz -= gravity[idx]; on landing: bounce halves vz/vx/vy
    0x0202b5d8  terrain_at          fixed-point (x, y) -> terrain code of the 8x8 cell (0xff = outside)
"""
from dataclasses import dataclass

# bytes at 0x02126c98: gravity per frame, 24.8 fixed point, indexed by ctx[0x5a]
GRAVITY = [80, 72, 64, 80, 42, 36, 24, 40, 80, 72, 64, 80, 42, 36, 24, 40]

# (sign_x, sign_y) per direction 0..7 = up, up-right, right, down-right, down, down-left, left, up-left
DIR_SIGNS = [(0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1)]


def c_div(a: int, b: int) -> int:
    """C-style integer division (truncate toward zero), as the ARM code's smull trick does."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def asr1(v: int) -> int:
    """`add v, v, v lsr 31; asr 1` : divide by two rounding toward zero."""
    return v // 2 if v >= 0 else -((-v) // 2)


@dataclass
class Actor:
    x: int = 0
    y: int = 0
    vx: int = 0
    vy: int = 0
    z: int = 0
    vz: int = 0
    dir: int = 0
    layer: int = 0

    # 0x0203752c
    def move_step(self):
        self.x += self.vx
        self.y += self.vy

    # 0x02037654 ; `speed` is 24.8 (1024 = 4 px/frame)
    def set_velocity_dir(self, speed: int):
        sx, sy = DIR_SIGNS[self.dir & 7]
        self.vx, self.vy = sx * speed, sy * speed
        if self.vx and self.vy:                      # diagonal: (v * 8) / 10, not 1/sqrt(2)
            self.vx = c_div(self.vx * 8, 10)
            self.vy = c_div(self.vy * 8, 10)
        self.move_step()                             # the ARM routine also applies the move

    # 0x02037550 ; returns True when all three axes are on target
    def approach(self, tx: int, ty: int, tz: int, step: int) -> bool:
        def one(v, t):
            if v < t:
                v = min(v + step, t)
            elif v > t:
                v = max(v - step, t)
            return v
        self.x, self.y, self.z = one(self.x, tx), one(self.y, ty), one(self.z, tz)
        return (self.x, self.y, self.z) == (tx, ty, tz)

    # 0x02084c78 ; returns "stopped" (bounce counter exhausted)
    def ballistic_step(self, grav_index: int, bounces_left: int):
        """-> (stopped, bounces_left). Mirrors the routine's order of operations exactly."""
        self.z += self.vz
        self.vz -= GRAVITY[grav_index]
        if self.z >= 0:
            return False, bounces_left
        c = bounces_left
        bounces_left -= 1
        if c == 0:
            return True, bounces_left
        self.vz = -asr1(self.vz)                     # bounce: reflect, keep half
        self.z = 1
        self.vx = asr1(self.vx)
        self.vy = asr1(self.vy)
        return False, bounces_left


def terrain_at(planes, width, height, x_fx: int, y_fx: int, layer: int = 0):
    """0x0202b5d8: (x, y) in 24.8 -> terrain code of plane `layer` (0xff when out of range).
    NOTE the ARM table lookup is [ctx + 0x10 + 4*max(layer, 0)], i.e. layers 0/1 read the stage's
    second terrain plane and 2/3 the third; plane 0 is read by other code."""
    cx, cy = x_fx >> 11, y_fx >> 11
    if cx < 0 or cy < 0 or cx >= width or cy >= height:
        return 0xFF
    plane = planes[1 + (max(layer, 0) >> 1)]
    return plane[cy * width + cx]
