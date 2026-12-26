"""Input-only bot engine for tools/playthrough.py.

The bot never moves Rocket, sets a flag or edits a scene: every frame it chooses which keys are held (what the DS buttons are) and which ones were just pressed, and the game does the rest.
Live rooms are walked with a path search over the scene's own terrain test (`solid` / `_free`), so the bot finds its way round walls the way a player would; puzzles are small generator
policies (see tools/playthrough.py) that yield one key state per frame.

A policy is a generator: `yield held` or `yield held, pressed` once per frame (held = set of pygame keys, pressed = keys that go down this frame)."""
import heapq
import math
import pygame

K = pygame
UP, DOWN, LEFT, RIGHT = K.K_UP, K.K_DOWN, K.K_LEFT, K.K_RIGHT
A, B = K.K_z, K.K_x                   # DS A (hop / charge / dash) and B (throw)
START = K.K_RETURN
DIRS = {0: (0, -1), 1: (1, -1), 2: (1, 0), 3: (1, 1), 4: (0, 1), 5: (-1, 1), 6: (-1, 0), 7: (-1, -1)}


class Keys:
    """What pygame.key.get_pressed() returns while the bot plays."""
    def __init__(self):
        self.held = set()

    def __getitem__(self, k):
        return k in self.held


def keys_toward(dx, dy, dead=1.0):
    """Arrow keys for a step of (dx, dy) pixels."""
    held = set()
    if dx > dead:
        held.add(RIGHT)
    elif dx < -dead:
        held.add(LEFT)
    if dy > dead:
        held.add(DOWN)
    elif dy < -dead:
        held.add(UP)
    return held


def pos(sc):
    r = getattr(sc, "rocket", None)
    if r is not None:
        return float(r.x), float(r.y)
    return float(sc.x), float(sc.y)


def blocker(sc):
    """f(x, y) -> True where Rocket cannot stand, from the scene's own terrain test (the one his steps use)."""
    r = getattr(sc, "rocket", None)
    if hasattr(sc, "_free"):
        return lambda x, y: not sc._free(x, y)
    if hasattr(sc, "solid"):
        if r is not None:
            def f(x, y):
                z, r.z = r.z, 0                                  # the path is for walking on the ground
                try:
                    return bool(sc.solid(x, y))
                finally:
                    r.z = z
            return f
        return sc.solid
    col = getattr(sc, "col", None)
    if col is not None:
        return lambda x, y: bool(col.solid(x, y))
    return lambda x, y: False


def room_size(sc):
    s = getattr(sc, "size", None)
    if s:
        return int(s[0]), int(s[1])
    st = getattr(sc, "stage", None)
    if st is not None:
        return st.get_size()
    return 256, 192


def _layer_fns(sc):
    """(blocked(x, y, layer), layer_after(x, y, layer)) for scenes whose Rocket stands on terrain layers (plane-1 codes 0x23 / 0x24 switch them); layer-free scenes get layer 0 throughout."""
    r = getattr(sc, "rocket", None)
    col = getattr(sc, "col", None)
    if r is None or col is None or not hasattr(col, "layer_code") or not hasattr(r, "layer") or not hasattr(sc, "solid"):
        b = blocker(sc)
        return (lambda x, y, lay: b(x, y)), (lambda x, y, lay: lay)
    from rspc.engine import terrain

    def blocked(x, y, lay):
        z, l0 = r.z, r.layer
        r.z, r.layer = 0, lay
        try:
            return bool(sc.solid(x, y))
        finally:
            r.z, r.layer = z, l0

    def after(x, y, lay):
        code = col.layer_code_on(x, y, lay) if hasattr(col, "layer_code_on") else col.layer_code(x, y)
        v = terrain.effect(code).get("layer")
        return lay if v is None else v
    return blocked, after


def find_path(sc, goal, cell=4, radius=6.0, extra_block=(), limit=150000, goal_layer=None):
    """A* over a `cell`-pixel grid from Rocket's position to within `radius` px of `goal` (on layer `goal_layer` if given) -> [(x, y), ...] (cell centres), or None.
    States are (cell, layer): walking over a layer-switch tile (a ramp) changes the layer, so the search finds the ramps up to a raised floor."""
    blocked, after = _layer_fns(sc)
    w, h = room_size(sc)
    sx, sy = pos(sc)
    r = getattr(sc, "rocket", None)
    lay0 = getattr(r, "layer", 0) if r is not None else 0
    start = (int(sx // cell), int(sy // cell), lay0)
    gx, gy = goal
    cache = {}

    def bad(c, lay):
        k = (c, lay)
        v = cache.get(k)
        if v is None:
            v = cache[k] = c in extra_block or blocked(c[0] * cell + cell / 2, c[1] * cell + cell / 2, lay)
        return v

    def hh(c):
        return math.hypot(c[0] * cell + cell / 2 - gx, c[1] * cell + cell / 2 - gy)
    openq, came, g = [(hh(start), start)], {start: None}, {start: 0.0}
    n = 0
    while openq and n < limit:
        _f, cur = heapq.heappop(openq)
        n += 1
        if hh(cur) <= radius and (goal_layer is None or cur[2] == goal_layer):
            out = []
            while cur is not None:
                out.append((cur[0] * cell + cell / 2, cur[1] * cell + cell / 2))
                cur = came[cur]
            return out[::-1]
        lay = cur[2]
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            c2 = (cur[0] + dx, cur[1] + dy)
            if c2[0] < 0 or c2[1] < 0 or c2[0] * cell >= w or c2[1] * cell >= h:
                continue
            if bad(c2, lay) or (dx and dy and (bad((cur[0] + dx, cur[1]), lay) or bad((cur[0], cur[1] + dy), lay))):
                continue
            nb = (c2[0], c2[1], after(c2[0] * cell + cell / 2, c2[1] * cell + cell / 2, lay))
            ng = g[cur] + (1.414 if dx and dy else 1.0)
            if nb not in g or ng < g[nb]:
                g[nb], came[nb] = ng, cur
                heapq.heappush(openq, (ng + hh(nb) / cell, nb))
    return None


def walk(sc, goal, radius=6.0, timeout=2400, until=None, cell=4, layer=None):
    """Policy: walk to `goal` (x, y) with the arrow keys, planning round the walls; re-plans when Rocket stops moving. Ends when there (or `until()` is true, or the scene is over)."""
    t, path, extra, last, still, axis_left, axis_n = 0, None, set(), pos(sc), 0, 0, 0
    while t < timeout and not sc.done:
        if until is not None and until():
            return True
        x, y = pos(sc)
        if math.hypot(x - goal[0], y - goal[1]) <= radius:
            return True
        if path is None or still >= 24:
            if still >= 24:
                extra.add((int(x // cell), int(y // cell)))
                if len(extra) > 400:
                    extra.clear()
            path = find_path(sc, goal, cell, radius, extra_block=extra, goal_layer=layer)
            still = 0
            if path is None:
                path = [goal]
        # next waypoint: the farthest of the next few cells that is still a straight run
        while len(path) > 1 and math.hypot(path[0][0] - x, path[0][1] - y) < 3.0:
            path.pop(0)
        tx, ty = path[min(2, len(path) - 1)] if len(path) > 2 else (goal if radius >= 3.0 and len(path) <= 2 and not extra else path[-1])
        if len(path) <= 2 and math.hypot(path[-1][0] - x, path[-1][1] - y) < 2.5:
            return True                                           # on the last cell of the way: close enough to what the path could reach
        held = keys_toward(tx - x, ty - y, dead=0.8)
        moved = math.hypot(x - last[0], y - last[1])
        last = (x, y)
        still = still + 1 if moved < 0.2 else 0
        horiz, vert = held & {LEFT, RIGHT}, held & {UP, DOWN}
        if still == 10 and horiz and vert:
            axis_left, axis_n = 16, axis_n + 1                    # the real game cancels a diagonal step that meets a wall corner: press one axis only for a while (x, y, x ...)
        if axis_left > 0:
            axis_left -= 1
            held = horiz if axis_n % 2 else vert
            still = max(still, 10) if axis_left else 0
        t += 1
        yield held
    return False


def hold(keys, frames):
    for _ in range(frames):
        yield set(keys)


def idle(frames):
    for _ in range(frames):
        yield set()


def dash_dir(dirn, charge=24, fly=40):
    """Policy: an Elasto Blast: hold A with the arrow of direction `dirn` (0..7 clockwise from up) for `charge` frames, let go, wait `fly` frames."""
    dx, dy = DIRS[dirn]
    arrows = keys_toward(dx, dy, 0.5)
    for _ in range(charge):
        yield {A} | arrows
    for _ in range(fly):
        yield set()


def dir_to(dx, dy):
    a = math.degrees(math.atan2(dx, -dy)) % 360
    return int(round(a / 45.0)) % 8


def aim_dash(sc, target, charge=24, fly=40, from_dist=60.0, timeout=1500):
    """Policy: walk to a spot `from_dist` px from `target` on the side Rocket already is, then dash straight at it."""
    x, y = pos(sc)
    d = math.hypot(target[0] - x, target[1] - y) or 1.0
    spot = (target[0] - (target[0] - x) / d * from_dist, target[1] - (target[1] - y) / d * from_dist)
    ok = yield from walk(sc, spot, radius=4.0, timeout=timeout)
    x, y = pos(sc)
    yield from dash_dir(dir_to(target[0] - x, target[1] - y), charge, fly)
    return ok
