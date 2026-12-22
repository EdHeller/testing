"""The game's actor walk (ARM9 0x02032474), as a pure function of the terrain.

Every walking actor (Rocket, townsfolk, enemies) moves through this routine. It reads the terrain plane at map + 8 (one byte per 8x8 cell); a cell blocks when the low nibble of its byte is
1, 2 or 8..15 (0, 3..7 and the high nibble do not matter; cells outside the map read 0xFF = blocked). The actor's box is x -7.625..+7.625, y -2..+12 around its position (pixels; measured edge by edge with the game's routine in the garden, 1/256 px). Other rooms may pass their own box (forest rooms were fitted with +-8).

* cardinal step: the two probes on the leading edge at the new position: both free -> step; both blocked -> stand; one blocked -> the actor slips round the corner: it steps forward AND
  sideways (away from the blocked probe) by the same length (this is why Rocket slides along walls and round hedge corners).
* diagonal step (x0.8 per axis): the four corners of the box at the new position; any blocked -> the whole step is cancelled (no sliding), except when exactly two OPPOSITE corners are blocked (the
  game's routine lets that through).
Verified against the game's own routine (exact lifter on a RAM image) on 1500 random garden samples (0 differences) and random terrain; see tests/test_actor_move.py and tools/walk_rule_fit.py.
"""
import math

BOX = (-7.625, 7.625, -2.0, 12.0)            # left, right, top, bottom
DIRS = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))   # 0 up, clockwise
BLOCKING_LOW_NIBBLES = frozenset((1, 2, 8, 9, 10, 11, 12, 13, 14, 15))


def cell_blocks(value):
    return (value & 15) in BLOCKING_LOW_NIBBLES


def step_length(direction, speed=1.5):
    """Per-axis length of one step (diagonals x0.8)."""
    dx, dy = DIRS[direction & 7]
    return int(speed * 256 * 0.8) / 256.0 if dx and dy else speed        # 24.8 fixed point: 384 * 8 / 10 = 307.2 -> 307 (1.1992 px)


def move_by(x, y, vx, vy, blocked, box=BOX):
    """-> (x', y') after one walking frame with step (vx, vy) px (diagonals already scaled). `blocked(px, py)` is the terrain test of the pixel (px, py)."""
    if not vx and not vy:
        return x, y
    l, r, t, b = box
    nx, ny = x + vx, y + vy

    def col(px, py, sx):                    # the two probes on the leading vertical edge
        X = px + (r if sx > 0 else l)
        return [blocked(X, py + t), blocked(X, py + b)]

    def row(px, py, sy):                    # the two probes on the leading horizontal edge
        Y = py + (b if sy > 0 else t)
        return [blocked(px + l, Y), blocked(px + r, Y)]

    if vx and vy:
        tl, bl = col(nx, ny, -1)
        tr, br = col(nx, ny, 1)
        if (tl or tr or bl or br) and not (tr and bl and not tl and not br) and not (tl and br and not tr and not bl):
            return x, y                      # (two opposite corners alone do not stop the step: what the game's routine does)
        return nx, ny
    if vx:
        c = col(nx, y, vx)
        if not any(c):
            return nx, y
        if all(c):
            return x, y
        return nx, y + (abs(vx) if c[0] else -abs(vx))
    c = row(x, ny, vy)
    if not any(c):
        return x, ny
    if all(c):
        return x, y
    return x + (abs(vy) if c[0] else -abs(vy)), ny


def move(x, y, direction, attr, speed=1.5, box=BOX):
    """-> (x', y') after one walking frame in `direction` (0 up, clockwise). `attr(cx, cy)` gives the terrain byte of 8x8 cell (cx, cy) (255 outside the map)."""
    dx, dy = DIRS[direction & 7]
    k = step_length(direction, speed)
    return move_by(x, y, dx * k, dy * k, lambda px, py: cell_blocks(attr(math.floor(px / 8), math.floor(py / 8))), box)
