"""The game's angle / direction maths, exact (ARM9 0x02000e28 atan2, 0x02037adc direction byte, 0x02120884 sine table), tested against the lifted routines.

* ATAN: round(atan(i / 128) * 8192 / (pi / 4)) for i = 0..128 (the table at 0x021201fc); atan2_u16 follows the octant logic of 0x02000e28 (result 0..0xffff = one turn, 0x4000 = 90 degrees; the ratio
  of the smaller to the larger |argument| comes from the hardware divider: (small << 32) / large rounded at bit 20, i.e. round(small * 4096 / large), the table is indexed by ratio >> 5).
* angle_byte(ax, ay, bx, by) (0x02037adc): the direction from b to a as one byte (256 = a turn, 0 = up (-y), 64 = right, 128 = down, 192 = left); the facing used by actors is that byte >> 5 (0..7).
* SIN: trunc(256 * sin(2 pi i / 256)); cos(i) = SIN[i + 64]. walk_step(angle) = (SIN[a], -SIN[a + 64]) >> 2 = the 0.25 px sub-step of the script walk command (0x02037e4c).
"""
import math

ATAN = [round(math.atan(i / 128) * 8192 / (math.pi / 4)) for i in range(129)]
SIN = [int(256 * math.sin(2 * math.pi * i / 256)) for i in range(320)]


def _ratio(small, large):
    return ((small << 32) // large + 0x80000) >> 20


def _tab(small, large):
    return ATAN[_ratio(small, large) >> 5]


def atan2_u16(num, den):
    """0x02000e28 (num = r0, den = r1, both signed): the angle of the vector (den, num) measured from +den towards +num, one turn = 0x10000."""
    if num > 0:
        if den > 0:
            if den > num:
                base, add, small, large = 0, 1, num, den
            elif den < num:
                base, add, small, large = 0x4000, 0, den, num
            else:
                return 0x2000
        elif den < 0:
            d = -den
            if d < num:
                base, add, small, large = 0x4000, 1, d, num
            elif d > num:
                base, add, small, large = 0x8000, 0, num, d
            else:
                return 0x6000
        else:
            return 0x4000
    elif num < 0:
        n = -num
        if den < 0:
            d = -den
            if d > n:
                base, add, small, large = -0x8000, 1, n, d
            elif d < n:
                base, add, small, large = -0x4000, 0, d, n
            else:
                return 0xA000
        elif den > 0:
            if den < n:
                base, add, small, large = -0x4000, 1, den, n
            elif den > n:
                base, add, small, large = 0, 0, n, den
            else:
                return 0xE000
        else:
            return 0xC000
    else:
        return 0 if den >= 0 else 0x8000
    if large == 0:
        return 0
    t = _tab(small, large)
    return (base + t if add else base - t) & 0xFFFF


def angle_byte(ax, ay, bx, by):
    """0x02037adc: direction byte from b to a (positions in the same units; the routine scales both differences by 16 first, which only matters for overflow)."""
    dy, dx = ay - by, ax - bx
    a = (atan2_u16(abs(dy << 4), abs(dx << 4)) >> 8) & 0xFF
    if dx >= 0:
        return (0x40 - a) & 0xFF if dy < 0 else (a + 0x40) & 0xFF
    return (0xC0 - a) & 0xFF if dy >= 0 else (a + 0xC0) & 0xFF


def facing(angle):
    return (angle >> 5) & 7


def walk_step(angle):
    """The 24.8 sub-step (vx, vy) of one iteration of the script walk command towards angle `angle` (0x02037e4c): sin / -cos, then >> 2."""
    return SIN[angle & 255] >> 2, (-SIN[(angle & 255) + 64]) >> 2
