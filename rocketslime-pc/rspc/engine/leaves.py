"""Leaf challenge ("Stretch 'n' Shoot Sweepstakes", versus arena 33): the leaf bed clearing, the loose leaves and the dust.

The clearing and the spawning are the game's exact rules (see LeafField and docs/backgrounds_and_layers.md); the leaf physics are an exact port of the leaf's update code.
Leaf bed tiles that get repainted: BG0 -> dirt tile 0x51e2 (about 1 in 13 the variants 0x5241 / 0x5242; only leaf-bed ground tiles), BG1 -> tile 0.
"""
import math
import random

DIRT, DIRT_ALTS, ALT_ONE_IN = 0x51E2, (0x5241, 0x5242), 13
# the BG0 tiles that get replaced: the 4x4-tile leaf-bed texture (ids 0x340-0x343, 0x360-0x363, 0x380-0x383, 0x3A0-0x3A3, any palette/flip);
# grass, walls and hedge tiles are never touched
LEAFBED = frozenset(0x340 + r * 0x20 + c for r in range(4) for c in range(4))
ACTIVE_STATES = ("launch", "bounce")      # the dash (burst / fly / slow-down); walking never clears leaves


# --- Loose leaves: an exact port of the game's leaf update (ARM9 0x020c3028, init 0x020c368c; 24.8 fixed point, all integers) -------------------------------
# The leaf is an actor-like body (x y vx vy vz z g, angle byte, signed speed byte) plus a small context (phase byte, type, drawn frame, angle step, counter, accel).
#   phase 0 TOSS : if vz < 0 -> counter = 2, phase 2.  else: if z > 0x800: angle += step, z += sin[angle] >> 2.   z += vz; vz -= g;
#                  if the terrain under (x+vx, y+vy) is blocked: vx = -vx, vy = -vy;   vx += accx; vy += accy;   x += vx; y += vy.
#   phase 2 HANG : counter > 0 -> counter -= 1.  else glide set-up: speed = (rand & 3) - 2 (0 becomes +-1), vy = (rand & 3) + 4, phase 1.
#   phase 1 GLIDE: angle += speed; vx = sin[angle]; if terrain at (x+vx) blocked: vx = 0; x += vx;  vz += vy if angle bit 6 else vz -= vy;
#                  drawn frame = 0 if angle > 0x80 else 1 (the single leaf <-> three-leaf bundle swap);  vz -= 1; z += vz;  z <= 0 -> landed: z = 0, phase 3.
#   phase 3 SLIDE: every 4th frame vx >>= 1, vy >>= 1;  x += vx; y += vy;  when |vx| < 2 and |vy| < 2 the leaf is removed (with a small puff).
# Spawn (one leaf per cleared leaf cell): x += (8 - rand&15) px, y -= (8 - rand&15) px, vz = 0x100 + rand&0xff, g = 8 + rand&3, z = 0x100, frame = rand & 3 (0 = single leaf,
# 1 = three-leaf bundle, 2 and 3 = bigger bundles), angle = rand byte, speed = 4 + rand&3, angle step = +-(rand & 7); (vx, vy) = the walking-velocity formula for the dash
# direction (+-64 * speed per axis, x 8/10 when diagonal, i.e. 204/256/307/358 for diagonals); accx = -(vx >> 5), accy = -(vy >> 5).
SIN = (0, 6, 12, 18, 25, 31, 37, 43, 49, 56, 62, 68, 74, 80, 86, 92, 97, 103, 109, 115, 120, 126, 131, 136, 142, 147, 152, 157, 162, 167, 171, 176, 181, 185, 189, 193, 197, 201, 205, 209, 212, 216, 219, 222, 225, 228, 231, 234, 236, 238, 241, 243, 244, 246, 248, 249, 251, 252, 253, 254, 254, 255, 255, 255, 256, 255, 255, 255, 254, 254, 253, 252, 251, 249, 248, 246, 244, 243, 241, 238, 236, 234, 231, 228, 225, 222, 219, 216, 212, 209, 205, 201, 197, 193, 189, 185, 181, 176, 171, 167, 162, 157, 152, 147, 142, 136, 131, 126, 120, 115, 109, 103, 97, 92, 86, 80, 74, 68, 62, 56, 49, 43, 37, 31, 25, 18, 12, 6, 0, -6, -12, -18, -25, -31, -37, -43, -49, -56, -62, -68, -74, -80, -86, -92, -97, -103, -109, -115, -120, -126, -131, -136, -142, -147, -152, -157, -162, -167, -171, -176, -181, -185, -189, -193, -197, -201, -205, -209, -212, -216, -219, -222, -225, -228, -231, -234, -236, -238, -241, -243, -244, -246, -248, -249, -251, -252, -253, -254, -254, -255, -255, -255, -256, -255, -255, -255, -254, -254, -253, -252, -251, -249, -248, -246, -244, -243, -241, -238, -236, -234, -231, -228, -225, -222, -219, -216, -212, -209, -205, -201, -197, -193, -189, -185, -181, -176, -171, -167, -162, -157, -152, -147, -142, -136, -131, -126, -120, -115, -109, -103, -97, -92, -86, -80, -74, -68, -62, -56, -49, -43, -37, -31, -25, -18, -12, -6)
DIRCOMP = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))
DUST_LIFE = {"dust": 18, "bigdust": 34}           # anim 0 = 17 frames, anim 3 = 33 frames


def _sb(v):
    v &= 0xFF
    return v - 256 if v >= 128 else v


class Leaf:
    kind = "leaf"

    def __init__(self, x, y, direction, rng, blocked=None):
        """x, y in px (the spawn point, e.g. the cleared cell's centre); direction 0..7 = the dash direction; rng: random.Random-like."""
        r = rng
        self.rng, self.blocked = r, blocked
        self.x = int(x * 256) + (8 - r.randrange(16)) * 256
        self.y = int(y * 256) - (8 - r.randrange(16)) * 256
        self.vz = r.randrange(256) + 0x100
        self.g = r.randrange(4) + 8
        self.z = 0x100
        r.randrange(512)                                   # ctx+0x64 (unused here)
        self.frame = r.randrange(4)
        self.ang = r.randrange(256)
        self.spd = r.randrange(4) + 4
        self.step_ang = r.randrange(8) if r.randrange(2) else -r.randrange(8)
        cx, cy = DIRCOMP[direction]
        vx, vy = cx * 64 * self.spd, cy * 64 * self.spd
        if vx and vy:
            vx, vy = int(vx * 8 / 10), int(vy * 8 / 10)       # truncated toward zero, as the ARM code does
        self.vx, self.vy = vx, vy
        self.accx, self.accy = -(vx >> 5), -(vy >> 5)
        self.phase, self.cnt, self.alive, self.age = 0, 0, True, 0

    final = False

    # px views for drawing
    @property
    def px(self):
        return self.x / 256.0

    @property
    def py(self):
        return self.y / 256.0

    @property
    def screen_y(self):
        return (self.y - self.z) / 256.0

    def _blocked(self, x, y):
        return bool(self.blocked and self.blocked(x >> 11, y >> 11))      # (pos << 5) >> 16 = tile coordinates

    def step(self, fc=0):
        """One 60 Hz frame; fc = a global frame counter (the slide halves its speed when fc & 3 == 0). Returns False when the leaf is gone."""
        self.age += 1
        ph = self.phase
        if ph == 0:
            if self.vz < 0:
                self.cnt, self.phase = 2, 2
                return True
            if self.z > 0x800:
                self.ang = (self.ang + self.step_ang) & 0xFF
                self.z += SIN[self.ang] >> 2
            self.z += self.vz
            self.vz -= self.g
            if self._blocked(self.x + self.vx, self.y + self.vy):
                self.vx, self.vy = -self.vx, -self.vy
            self.vx += self.accx
            self.vy += self.accy
            self.x += self.vx
            self.y += self.vy
        elif ph == 2:
            if self.cnt > 0:
                self.cnt -= 1
            else:
                self.spd = (self.rng.randrange(4)) - 2
                self.vy = self.rng.randrange(4) + 4
                if self.spd == 0:
                    self.spd = 1 if self.rng.randrange(2) else -1
                self.phase = 1
        elif ph == 1:
            self.ang = (self.ang + self.spd) & 0xFF
            self.vx = SIN[self.ang]
            if self._blocked(self.x + self.vx, self.y):
                self.vx = 0
            self.x += self.vx
            self.vz = self.vz + self.vy if (self.ang >> 6) & 1 else self.vz - self.vy
            self.frame = 0 if self.ang > 0x80 else 1
            self.vz -= 1
            self.z += self.vz
            if self.z <= 0:
                self.z, self.phase = 0, 3
        else:
            if (fc & 3) == 0:
                self.vx >>= 1
                self.vy >>= 1
            self.x += self.vx
            self.y += self.vy
            if abs(self.vx) < 2 and abs(self.vy) < 2:
                self.alive = False
        return self.alive


# The landed leaf is replaced (ARM 0x020c3558 -> pool spawn 0x02017a8c, sprite set efc_data[156] anim 3 + frame) by a still, single leaf that blinks
# and then vanishes: anim 3 (frame 64, after a single leaf) or anim 4 (frame 65, after a three-leaf bundle) = (shown, blank frame 19) pairs.
# Durations from the ROM script; the first one counts one tick less because the pool entry is already ticked in the frame it is created.
BLINK_TICKS = (6, 2, 6, 2, 4, 3, 3, 3, 2, 3, 2)      # even index = leaf shown, odd = blank (frame 19); the script ends on (19, 0)


class Blink:
    """The blinking leaf left behind by a removed leaf. Static; x, y in px; frame = the removed leaf's drawn frame (0 single, 1 bundle)."""
    kind = "blink"
    z = 0.0

    def __init__(self, x, y, frame):
        self.x, self.y, self.src = x, y, frame
        self.sprite = 64 + (1 if frame else 0)
        self.age = 0
        self.stage, self.timer = 0, BLINK_TICKS[0]
        self._tick()                                  # pool update runs in the frame of creation

    def _tick(self):
        self.timer -= 1
        if self.timer == 0:
            self.stage += 1
            self.timer = BLINK_TICKS[self.stage] if self.stage < len(BLINK_TICKS) else 0

    @property
    def visible(self):
        return self.stage < len(BLINK_TICKS) and self.stage % 2 == 0

    @property
    def screen_y(self):
        return self.y

    def step(self, fc=0):
        self.age += 1
        if self.stage >= len(BLINK_TICKS):
            return False
        self._tick()
        return self.stage < len(BLINK_TICKS)


class Particle:
    """Dust puffs ('dust' = small, 'bigdust' = big). They do not move; they only play their animation."""
    __slots__ = ("x", "y", "z", "age", "kind", "anim")

    def __init__(self, x, y, kind):
        self.x, self.y, self.z, self.age, self.kind, self.anim = x, y, 0.0, 0, kind, None

    def step(self, fc=0):
        self.age += 1
        if self.anim is not None:
            self.anim.tick()
        return self.age < DUST_LIFE[self.kind]

    @property
    def screen_y(self):
        return self.y


class LeafField:
    """The leaf bed. Exact rule (ARM9 0x020c434c, the dash's per-frame terrain effect; replayed against 12 recorded dashes with no mismatch):
    every frame Rocket is in the fly state (state 5, which includes the slow-down and the return legs) and on the ground, the 8-px tile under his position of the
    PREVIOUS frame and its four neighbours (up, left, right, down) are examined. Every tile whose terrain value (stage terrain plane 1) is 0x40 'leaf' is cleared:
    an even/even tile repaints the 2x2 ground cell at that tile with dirt (BG0), an odd/odd tile blanks the 2x2 leaf cell at that tile (BG1). The lattice of 0x40
    tiles is a checkerboard, so that is the whole bed. If anything was cleared this frame ONE loose leaf is spawned (never one per tile) at Rocket's position.
    """
    NEIGHBOURS = ((0, -1), (-1, 0), (0, 0), (1, 0), (0, 1))

    def __init__(self, bg0, bg1, w, h, leaf_tiles=(), seed=1):
        """bg0/bg1: lists of w*h tilemap entries (BG0 ground, BG1 leaves); leaf_tiles: the (tx, ty) tiles whose terrain value is 0x40."""
        self.w, self.h = w, h
        self.bg0, self.bg1 = list(bg0), list(bg1)
        self.leaf_tiles = set(leaf_tiles)
        from rspc.engine.rng import GameRng
        self.rng = GameRng(seed if seed not in (None, 1) else 0x773BCE02)       # the game's own generator (0x02019b28)
        self.hist = []                    # recent Rocket positions
        self.particles = []
        self._state, self.frames_active, self._fx = None, 0, None
        self.fc = 0
        self.leaf_blocked = None                          # optional callable(tile_x, tile_y) -> True where the terrain blocks a leaf
        self.total = self.remaining()
        self.dirty = []                   # (layer, tx, ty) cells to repaint
        self.spawn_log = []               # frame numbers on which a leaf was spawned (for tests / tools)

    @classmethod
    def from_loaded(cls, ld, st, seed=1):
        plane = ld.terrain[1] if len(ld.terrain) > 1 else []
        tiles = [(i % st.w, i // st.w) for i, v in enumerate(plane) if v == 0x40]
        bg1 = list(ld.layers[1]) if len(ld.layers) > 1 else [0] * (st.w * st.h)        # rooms with a single map layer have no leaf piles
        return cls(list(ld.layers[0]), bg1, st.w, st.h, tiles, seed=seed)

    # -- the clearing --------------------------------------------------------------------------
    def _paint(self, tx, ty):
        """Rewrite the 2x2 cell of a cleared tile: BG0 dirt (only leaf-bed ground tiles are replaced) for even/even tiles, BG1 blank for odd/odd tiles."""
        layer = 0 if (tx % 2 == 0 and ty % 2 == 0) else 1
        arr = self.bg0 if layer == 0 else self.bg1
        changed = False
        for dy in (0, 1):
            for dx in (0, 1):
                x, y = tx + dx, ty + dy
                if not (0 <= x < self.w and 0 <= y < self.h):
                    continue
                i = y * self.w + x
                new = 0
                if layer == 0:
                    if (arr[i] & 0x3FF) not in LEAFBED:
                        continue
                    new = self.rng.choice(DIRT_ALTS) if self.rng.randrange(ALT_ONE_IN) == 0 else DIRT
                if arr[i] != new:
                    arr[i] = new
                    changed = True
        if changed:
            self.dirty.append((layer, tx, ty))

    def step(self, x, y, state, direction=None, flying=None):
        """Call once per 60 Hz frame after Rocket moved. `flying` = Rocket is in the game's fly state (default: state == 'launch').
        Returns the tiles cleared this frame."""
        self.hist.append((x, y))
        del self.hist[:-4]
        out = []
        self.fc += 1
        alive = []
        for p in self.particles:
            if p.kind == "leaf" and p.final:
                continue                                      # the game deletes a removed leaf the frame after its last update
            if p.step(self.fc):
                alive.append(p)
            elif p.kind == "leaf":
                p.final = True                                # its last update still draws, together with the blink that replaces it
                alive.append(p)
                alive.append(Blink(p.x / 256.0, p.y / 256.0, p.frame))
        self.particles = alive
        prev = self._state
        self._state = state
        dx = dy = 0.0
        if len(self.hist) > 1:
            dx, dy = x - self.hist[-2][0], y - self.hist[-2][1]
        if direction is not None:
            dx, dy = direction
        if state in ACTIVE_STATES:
            if prev not in ACTIVE_STATES or (state == "bounce" and prev != "bounce"):
                self.spawn_dust(x, y, big=True)              # big puff at the release and at every wall hit
            elif self.frames_active % 2 == 0 and (dx or dy):
                self.spawn_dust(x, y)                        # a small puff every 2nd frame while moving (measured)
            self.frames_active += 1
        else:
            self.frames_active = 0
        if flying is None:
            flying = state == "launch"
        if not flying or len(self.hist) < 2:
            return out
        px, py = self.hist[-2]                                # the position Rocket's update saw when it ran this frame
        tx, ty = int(px) >> 3, int(py) >> 3
        for ox, oy in self.NEIGHBOURS:
            t = (tx + ox, ty + oy)
            if t in self.leaf_tiles:
                self.leaf_tiles.discard(t)
                self._paint(*t)
                out.append(t)
        if out:
            self.spawn_log.append(self.fc)
            self.spawn_leaf(px, py, dx, dy)
        return out

    def attach_fx(self, effect_sets):
        """effect_sets: Assets.sprite_sets('efc_data.bin') - lets particles carry real Animators (blinking leaves, growing dust)."""
        from rspc.rom.sprite import Animator
        by = {x.name: x for x in effect_sets}
        self._fx = (by.get("efc_data[156]"), by.get("efc_data[12]"), Animator)

    def _anim_for(self, p):
        if not getattr(self, "_fx", None):
            return
        leaf, dust, Animator = self._fx
        if p.kind == "leaf":
            return                                       # leaves are single frames chosen by Leaf.frame
        sset, aid = dust, 3 if p.kind == "bigdust" else 0
        if sset is None:
            return
        p.anim = Animator(sset.bank)
        p.anim.set_anim(aid)

    def spawn_leaf(self, cx, cy, dx, dy):
        """One loose leaf per cleared leaf cell, thrown along the dash direction (exact game rules, see Leaf)."""
        sx = (dx > 0) - (dx < 0)
        sy = (dy > 0) - (dy < 0)
        if not (sx or sy):
            return
        self.particles.append(Leaf(cx, cy, DIRCOMP.index((sx, sy)), self.rng, self.leaf_blocked))

    def spawn_dust(self, x, y, big=False):
        p = Particle(x, y, "bigdust" if big else "dust")
        self._anim_for(p)
        self.particles.append(p)

    # -- state ---------------------------------------------------------------------------------
    def remaining(self):
        """Leaf tiles left (0 = the arena is clean): the BG1 leaf piles plus the BG0 leaf-bed texture. The even/even cells (the bottom rows among them) only live on BG0, so counting BG1 alone
        declared the arena clean while those rows were still covered."""
        return sum(1 for v in self.bg1 if v & 0x3FF) + sum(1 for v in self.bg0 if (v & 0x3FF) in LEAFBED)

    def swept(self):
        """The game's own clean-sweep rule: its counter (0x0213af68, +1 for every cleared leaf cell, even/even BG0 cells and odd/odd BG1 cells alike) reaches the number of 0x40 cells (61 in
        arena 33); checked in the real game by poking the counter: 60 keeps playing, 61 shows CLEAN SWEEP."""
        return not self.leaf_tiles

    def fraction_cleared(self):
        return 1.0 - self.remaining() / float(self.total) if self.total else 1.0

    def composite(self, ld, st):
        """RGBA image of all stage layers with the current leaf state (BG0 and BG1 replaced by the live maps)."""
        from rspc.rom import bgdata
        base = None
        for li, lay in enumerate(ld.layers):
            entries = self.bg0 if li == 0 else self.bg1 if li == 1 else lay
            im = bgdata.render_map(entries, st.w, ld.layer_tiles(li), ld.pal)
            base = im if base is None else (base.alpha_composite(im) or base)
        return base


class FxRenderer:
    """Draws LeafField particles with the game's own sprites (palette = the ROM default OBJ bank 12)."""

    def __init__(self, effect_sets, palette):
        by = {x.name: x for x in effect_sets}
        self.sets = {"leaf": by.get("efc_data[156]"), "dust": by.get("efc_data[12]")}
        self.ripple_set = by.get("efc_data[14]")
        for sset in self.sets.values():
            if sset is not None:
                sset.pal, sset.base, sset._cache = list(palette) * 16, 0, {}

    def draw(self, surf, particles, cam=(0, 0), layer="all"):
        """layer: 'low' = leaves at or below 16 px (OBJ priority 2, drawn behind Rocket), 'high' = leaves above 16 px (priority 1) and the dust
        (in front of Rocket); 'all' draws everything. The game's draw tail (0x020c35b4) sets the priority from the leaf's height (z > 0x1000)."""
        for p in particles:
            if p.kind == "leaf":
                is_low = p.z <= 0x1000
                if layer == "low" and not is_low or layer == "high" and is_low:
                    continue
            elif layer == "low":
                continue
            if p.kind == "blink":
                sset = self.sets["leaf"]
                if sset is not None and p.visible:
                    img, (ox, oy) = sset.frame(p.sprite, 0)
                    surf.blit(img, (int(p.x - cam[0]) + ox, int(p.y - cam[1]) + oy))
                continue
            sset = self.sets["leaf" if p.kind == "leaf" else "dust"]
            if sset is None or (p.kind != "leaf" and p.anim is None):
                continue
            img, (ox, oy) = sset.frame(p.frame if p.kind == "leaf" else p.anim.frame, 0)
            px = p.px if p.kind == "leaf" else p.x
            surf.blit(img, (int(px - cam[0]) + ox, int(p.screen_y - cam[1]) + oy))

    _white = {}

    @staticmethod
    def _whiten(img):
        """The game draws the ring in a stage palette (white on the lava puddle); the ROM's own bank is dark, so it is tinted white here (palette row not yet identified)."""
        import pygame
        out = img.copy()
        out.fill((255, 255, 255), special_flags=pygame.BLEND_RGB_MAX)
        return out

    def draw_ripples(self, surf, ripples, cam=(0, 0)):
        sset = self.ripple_set
        if sset is None:
            return
        for r in ripples:
            img, (ox, oy) = sset.frame(r.frame, 0)
            img = self._white.get(r.frame) or self._white.setdefault(r.frame, self._whiten(img))
            surf.blit(img, (int(r.x - cam[0]) + ox, int(r.y - cam[1]) + oy))
