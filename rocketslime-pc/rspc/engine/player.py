"""Actors.

SpriteActor  - generic animated sprite (used by the viewer to browse any bank).
Rocket       - the player. Animation *playback* is the game's own (Animator = port of the ARM9
               SetAnim/Tick). Which animation plays for which action is inferred from the art in
               sl_data.bin (the player-logic routine has not been located in the ARM9 yet), and
               the movement numbers below are tuning values, not extracted constants.
"""
import math
import pygame
from PIL import Image
from rspc.rom.sprite import Animator
from rspc.engine import stretch as st
from rspc.engine import actor_move

DASH_THROUGH_MOVE = False           # dashes use rspc.engine.actor_move too (tools/blast_lockstep.py measures it against the real game)

FPS = 60.0

# 8 facing directions in the order the sprite banks use: 0=up, then clockwise.
DIRS = [(0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1)]


def facing(dx, dy, default=4):
    if not dx and not dy:
        return default
    ang = math.atan2(dx, -dy)                 # 0 = up, clockwise positive
    return int(round(ang / (math.pi / 4))) % 8


class SpriteActor:
    def __init__(self, spriteset, pos, anim=0):
        self.set = spriteset
        self.anim = Animator(spriteset.bank)
        self.anim_id = anim
        self.anim.set_anim(anim)
        self.x, self.y = pos
        self.pal_bank = 0
        self.flip = False
        self.angle, self.sx, self.sy = 0, 256, 256
        self.acc = 0.0

    def set_anim(self, i):
        self.anim_id = i % len(self.set.bank.anims)
        self.anim.set_anim(self.anim_id)

    def step_anim(self, dt):
        self.acc += dt
        while self.acc >= 1 / FPS:
            self.acc -= 1 / FPS
            self.anim.tick()

    def update(self, dt, keys=None):
        self.step_anim(dt)

    def draw(self, surf, cam=(0, 0), stretch=None):
        """stretch = (dir_index, s_par, s_perp) draws the frame through the directional stretch."""
        img, (ox, oy) = self.set.frame(self.anim.frame, self.pal_bank, self.flip,
                                       (self.angle, self.sx, self.sy))
        if stretch and stretch[1] > 1.001:
            pil = Image.frombytes("RGBA", img.get_size(), pygame.image.tostring(img, "RGBA"))
            pil, (ox, oy) = st.stretch_image(pil, (ox, oy), *stretch)
            img = pygame.image.frombytes(pil.tobytes(), pil.size, "RGBA")
        surf.blit(img, (int(self.x - cam[0]) + ox, int(self.y - cam[1]) + oy))


# sl_data.bin sprite-set indices -> what the art shows
WALK, ROLL, SPLAT, BEND, TUBE, BURST = 0, 1, 2, 3, 7, 8
# Traced SetAnim calls in the real game (Rocket facing d): A pressed -> SPLAT anim d; hop in the air -> ROLL anim d;
# hover -> TUBE anim 8+d; hover released -> ROLL anim d; landed -> WALK anim d.
HOVER_ANIM = 8
SHADOW_SET, SHADOW_FRAME = 6, 18             # sl_data[13] frame 18 = black oval (19 = white)


class Physics:
    """Rocket's movement tuning, in pixels and frames at the game's 60 Hz. These are *tuning
    values*, not constants read from the ROM (see TASKS.md: port the real actor physics)."""
    # Walking, measured in DeSmuME on the real ROM (savestate trace, ARM9 0x02037984): the d-pad sets the
    # velocity directly (no ramp): speed byte 6 -> 6*0x40 = 384/256 = 1.5 px/frame; both axes non-zero ->
    # x8/10 (1.2 px/frame). In the air the speed byte is 4 (1.0 px/frame).
    MAX_WALK = 1.5           # px / frame
    AIR_WALK = 1.0
    ACCEL = 1.5              # instant: velocity jumps straight to the target
    FRICTION = 1.5
    # Charge / dash / wall bounce - measured in DeSmuME on the real ROM (see docs/arm9_notes.md), 24.8 values / 256.
    CHARGE_START = 16        # frames of A before the charge (state 0x71) really starts; shorter = a tap / hop
    GLOW_FRAMES = 116        # held at least this long: the "glow" dash (speed 2816, 15 frames)
    GLOW_PALETTE_FRAME = 120 # palette cycling begins (one of 4 palettes every 4 frames)
    POWER_MAX = 8192.0
    DASH_BASE, DASH_GLOW = 768.0 / 256, 2816.0 / 256       # fly speed = 768 + power/8 (24.8), or 2816 when glowing
    FLY_BY_HELD = {17: 8, 18: 9, 19: 9, 21: 10, 23: 11, 25: 12, 33: 13, 41: 14, 49: 15}                                      # held frames -> frames at fly speed where the real game differs from the power formula (measured)
    FLY_MIN, FLY_MAX, FLY_GLOW = 10, 16, 16                # frames at fly speed (T), see _dash_params
    BOUNCE_PAUSE = 15        # state 6: frozen with the direction mirrored: 15 rows of it, and the dash moves again 16 frames after the hit (measured, leaf arena)
    MAX_BOUNCES = 4
    HIT_STOP = 10            # frames frozen after the dash touches a category-1 actor (ARM 0x0203d36c: actor+0xc2 = 10, sound 0x65)
    HIT_PAL = 1              # palette variant shown during the hit-stop (sprite flags bits 2-5 = 1)
    DECEL_STOP = 0.25        # px/frame: the slow-down halves the speed each frame (down to 1/4 px steps) until it drops below this
    # Jump: Rocket's update (ARM9 0x020805b8, state 0x40) sets vz = 0x300; every frame z += vz; vz -= gravity.
    # Gravity is Rocket's actor-type record value (type 115, record+0x24 = 40, copied to actor+0x18 on
    # spawn). All in the game's 24.8 fixed point (256 = 1 px).
    # Measured on the real game: after the A press, vz = 760 on the first frame (z 0, 760, 1480, ...), gravity
    # 40/frame, ~35 frames in the air (peak ~30 px). A *fresh* A press in the air (once per hop) = hover: vz = 120
    # (state 3), gravity is 6 per frame for as long as A stays held; letting go -> state 4, gravity 40 again.
    JUMP_VZ = 760
    HOVER_VZ = 120
    HOVER_GRAVITY = 6
    LAND_FRAMES = 18
    GRAVITY = 40
    # The game samples terrain at a single point (the actor origin + velocity, see ARM 0x0203056c);
    # Rocket's sprite is centred on that origin (24x24: x -11..+11, y -12..+11).
    HALF_W, FOOT = 0, 0
    DASH_BOX = (-7.625, 7.625, -2, 12)   # left, right, up, down reach of the box a dash is tested with


def read_axes(keys):
    """The arrow keys steer (A and S are the DS X and Y buttons now: minimap zoom). -> (ix, iy) in {-1, 0, 1}."""
    ix = keys[pygame.K_RIGHT] - keys[pygame.K_LEFT]
    iy = keys[pygame.K_DOWN] - keys[pygame.K_UP]
    return int(ix), int(iy)


P_MAX, P_KEEP = 1.8, 0.5      # stretch: max extra length (x2.8 at full charge) and volume-keeping exponent


SE_HOP, SE_DASH, SE_THROW = 100, 101, 106      # PlaySE (0x0202fdc0) ids measured from the real game: A hop, Elasto Blast release and wall bounce, B throw


def _se(sid):
    try:
        from rspc.engine.audio import play_se
        play_se(sid)
    except Exception:
        pass


class Rocket:
    """Fixed-step (60 Hz) player. `step()` is pure game logic with no pygame input, so it can be
    unit-tested; `update()` turns keyboard state into step() calls."""

    carry_dir = None        # the facing Rocket had when the last scene ended: the next scene's Rocket keeps it (the game's actor persists across text boxes / cut scenes), None = face down

    def __init__(self, sets, pos):
        self.sets = sets
        self.x, self.y = float(pos[0]), float(pos[1])
        self.vx = self.vy = 0.0
        self.dir = 4 if Rocket.carry_dir is None else Rocket.carry_dir
        self.state = "idle"
        self.timer = 0
        self.charge = 0.0
        self.bounces = 0
        self.hold_n = 0
        self.aim, self.pwr = 0, 0.0      # charge: the stretch's angle (0..255) and stored power, both stateful as in the game
        self.glow = False
        self.pal_flash = False
        self.aff = (0, 256, 256)         # (angle 0..255, sx, sy) for SetAffine, as the game calls it
        self.dash = None
        self.pal_bank = 0
        self.acc = 0.0
        self.z = 0              # height above the ground, 24.8 fixed point
        self.vz = 0
        self._jump_held = False
        self._hold_prev = False
        self._throw_held = False
        self.post_step = None            # callable(rocket) after every step (the room tracks his terrain layer)
        self.layer = 0                   # terrain layer (actor +0x23): 0 ground, 1 on the raised floors
        self.on_throw = None             # B: callable() the room installs to toss what Rocket carries
        self._hovered, self._hover_left = False, 0
        self.land_timer = 0
        self._shadow = None
        self.actor = SpriteActor(sets[WALK], pos, 4)
        self._shown = None
        self._play("idle", WALK, self.dir)

    # animation selection -------------------------------------------------------------
    def _play(self, key, set_ix, anim_id):
        """Switch to (set, anim) only when it changes, so cycles aren't restarted every frame."""
        if self._shown == (key, set_ix, anim_id):
            return
        self._shown = (key, set_ix, anim_id)
        a = self.actor
        a.set = self.sets[set_ix]
        a.anim = Animator(a.set.bank)
        a.anim_id = anim_id
        a.anim.set_anim(anim_id)

    # collision -----------------------------------------------------------------------
    def _blocked(self, x, y, solid, box=None):
        P = Physics
        if box is None and self.state in ("launch", "bounce") and self.dash is not None:
            box = (self.dash["dx"], self.dash["dy"])
        if box:
            # a dash is tested at the edges of Rocket's box that lead in its direction, not at a point (measured in the leaf arena against its walls, DeSmuME): free while the leading
            # edge x-8 / x+7 (moving left / right) and y-2 / y+12 (up / down) is clear; on the other axis only the centre line counts, so a 7 px corridor lets him through
            x0, x1, y0, y1 = P.DASH_BOX
            dx, dy = box
            px = x + (x1 if dx > 0 else x0) if dx else x
            py = y + (y1 if dy > 0 else y0) if dy else y
            if dx and solid(px, y):
                return True
            if dy and solid(x, py):
                return True
            return bool(dx and dy and solid(px, py))
        fy = y + P.FOOT
        return solid(x + P.HALF_W, fy) or solid(x - P.HALF_W, fy)

    def _move(self, solid):
        """Axis-separated move. Returns (hit_x, hit_y) so launches can bounce."""
        hx = hy = False
        if solid and self.state == "launch" and self.dash is not None and self.vx and not self.vy:
            home = self.dash.setdefault("home_y", self.y)
            # a dash along a line keeps that line: when the way is blocked it shifts to the nearest free y (measured in a 7 px corridor of room 1: 144 -> 148.25 and back), and returns when it can
            nx0 = self.x + self.vx
            if self.y != home and not self._blocked(nx0, home, solid):
                self.y = home
            if self._blocked(nx0, self.y, solid):
                for k in range(1, 25):
                    for sy in (k * 0.25, -k * 0.25):
                        if not self._blocked(nx0, self.y + sy, solid):
                            self.y += sy
                            self.x = nx0
                            return False, False
        probe = getattr(getattr(solid, "__self__", None), "probe", None) if solid else None
        if probe is not None and self.state in ("launch", "bounce") and self.dash is not None and self.vx is not None and (self.vx or self.vy) and DASH_THROUGH_MOVE:
            # a dash is the same actor move with a bigger step (the game's routine takes any speed; verified against the lifted routine at 3 / 3.75 / 6 px)
            x0, y0 = self.x, self.y
            self.x, self.y = actor_move.move_by(x0, y0, self.vx, self.vy, probe, Physics.DASH_BOX)
            hx = bool(self.vx) and abs(self.x - x0) < abs(self.vx) - 1e-6
            hy = bool(self.vy) and abs(self.y - y0) < abs(self.vy) - 1e-6
            if self.vx and self.vy and (self.x, self.y) == (x0, y0):          # a diagonal step cancelled whole: which edge met the wall
                l, r, t, b = Physics.DASH_BOX
                nx, ny = x0 + self.vx, y0 + self.vy
                hx = any(probe(nx + (r if self.vx > 0 else l), ny + c) for c in (t, b))
                hy = any(probe(nx + a, ny + (b if self.vy > 0 else t)) for a in (l, r))
                if not (hx or hy):
                    hx = hy = True
            return hx, hy
        if probe is not None and self.state == "walk":
            # walking: the game's own actor move (rspc/engine/actor_move.py: leading-edge probes, corner slip, diagonals cancelled whole)
            self.x, self.y = actor_move.move_by(self.x, self.y, self.vx, self.vy, probe, getattr(solid.__self__, "WALK_BOX", actor_move.BOX))
            return False, False
        nx = self.x + self.vx
        if solid and self._blocked(nx, self.y, solid):
            hx = True
            if self.state == "walk" and self.vx and not self.vy:
                # corner slip (found with tools/trace_diff.py against the game): walking into the edge of a solid cell, the game shifts Rocket along it by his walking speed per frame
                # (1.5 px, three frames at the hedge in room 4) and lets the horizontal step through
                step = abs(self.vx)
                best = None
                for sy in (-step, step):
                    for k in range(1, 5):                # free within four steps: slide that way
                        if not self._blocked(nx, self.y + sy * k, solid):
                            if best is None or k < best[0]:
                                best = (k, sy)
                            break
                if best is not None:
                    self.y += best[1]
                    self.x = nx
                    hx = False
        else:
            self.x = nx
        ny = self.y + self.vy
        if solid and self._blocked(self.x, ny, solid):
            hy = True
        else:
            self.y = ny
        return hx, hy

    # jump (ported from ARM9 0x02074310 state 0 and 0x0206b3b4) -------------------------------
    def _vertical(self, jump, hold=False):
        P = Physics
        airborne = self.z > 0 or self.vz > 0
        if jump and not airborne and self.state in ("idle", "walk"):
            self.vz = P.JUMP_VZ                      # A pressed on the ground
            _se(SE_HOP)
            airborne = True
        elif jump and airborne and not self._hovered and self.vz < P.JUMP_VZ:
            self.vz = P.HOVER_VZ                     # second A in the air: hover
            self._hovered, self._hover_left = True, 1
        if airborne:
            self.z += self.vz                        # same order as the ARM code: move, then gravity
            g = P.GRAVITY
            if self._hover_left and (hold or jump):
                g = P.HOVER_GRAVITY                  # hovering: floats down slowly while A is held
            else:
                self._hover_left = 0                 # released: normal fall
            self.vz -= g
            if self.z <= 0:                          # landed
                self.z, self.vz = 0, 0
                self._hovered, self._hover_left = False, 0
                self.land_timer = P.LAND_FRAMES

    # charge / dash (measured on the real game) -------------------------------------------
    @staticmethod
    def charge_power(i):
        """Stored dash power (24.8 px/frame) on hold frame i (frame 0 = A pressed): 0 until the charge starts at
        frame 16, +512/frame for 8 frames, then +256 every 2 frames, capped at 8192 (frame 56)."""
        P = Physics
        if i <= P.CHARGE_START:
            return 0.0
        if i <= P.CHARGE_START + 8:
            return 512.0 * (i - P.CHARGE_START)
        return min(P.POWER_MAX, 4096.0 + 256.0 * ((i - (P.CHARGE_START + 8)) // 2))

    @staticmethod
    def dash_params(n, power=None):
        """-> (power, fly_speed px/frame, fly_frames, burst_frames) for a release after n held frames."""
        P = Physics
        if power is None:
            power = Rocket.charge_power(n - 1)
        if n >= P.GLOW_FRAMES:
            speed, fly = P.DASH_GLOW, P.FLY_GLOW
        else:
            speed = math.floor((P.DASH_BASE + power / 8.0 / 256) * 4.0) / 4.0        # the real speed is a multiple of 1/4 px (measured, charges 18..56)
            fly = int(min(P.FLY_MAX, max(P.FLY_MIN, P.FLY_MIN + math.floor((power - 1536) / 1024 + 0.5))))
            fly = P.FLY_BY_HELD.get(n, fly)
        burst = 1 + int(power) // 2048          # measured against the real game for charges of 18..60 frames: 1 below 2048, 2 below 4096, 3 below 6144, 4 below 8192, else 5
        return power, speed, fly, burst

    def _free_run(self, dx, dy, solid, limit=64.0):
        """How far (px, 1/4 px steps) Rocket's dash box can go along a straight axis line before a wall."""
        n = 0.0
        offs = [0.0] + [k * sg * 0.25 for k in range(1, 25) for sg in (1, -1)]      # a dash slides sideways round a corner (see _move): a line counts as free when one within 6 px is

        def free(m):
            return any(not self._blocked(self.x + dx * m + (o if dy else 0.0), self.y + dy * m + (o if dx else 0.0), solid, (dx, dy)) for o in offs)
        while n < limit and free(n + 0.25):
            n += 0.25
        return n

    BOUNCE_NEAR = 3.5      # a dash that ends a step closer than this to the wall turns round (measured: left, up and down walls of the leaf arena, DeSmuME)

    def _start_dash(self, n):
        dx, dy = DIRS[self.dir]
        diag = bool(dx and dy)
        pwr = math.floor(self.pwr / 256.0) * 256.0         # the stored power runs in steps of 128 but a blast uses it in whole 256s (measured: charge 27 and 26 blast alike)
        solid = getattr(self, "_solid", None)
        if solid and not diag and self._free_run(dx, dy, solid, 0.25) < 0.25:
            self.state = "idle"                              # blasting straight into a wall that is already touched: the real game does not move at all (blast_lockstep.py)
            return
        if solid and not diag:
            # the burst's first step (power / 2) is cut to half the free run: the whole burst (v + v/2 + ...) must fit before the wall (real: 11 px of 22.5 left, 10 of 20.5)
            run = math.floor(self._free_run(dx, dy, solid, 8192.0 / 256) / 2.0)
            pwr = min(pwr, run * 2 * 256.0)
        capped = pwr < math.floor(self.pwr / 256.0) * 256.0
        power, speed, fly, burst = self.dash_params(min(n, Physics.GLOW_FRAMES - 1) if capped else n, pwr)      # a wall-limited dash is never the glow dash
        burst = self.dash_params(n, math.floor(self.pwr / 256.0) * 256.0)[3]         # the burst's length comes from the stored power, the speeds from the wall-limited one (measured)
        self.dash = dict(mode="burst", k=1, power=power / 256.0, speed=speed, fly=fly, burst=burst, left=fly,
                         dx=dx, dy=dy, kd=0.7071 if diag else 1.0, ks=0.8 if diag else 1.0, v=0.0, pause=0,
                         hit=0, glow=n >= Physics.GLOW_FRAMES and not capped)
        self.state, self.timer, self.bounces = "launch", 0, 0
        _se(SE_DASH)

    def _dash_step(self):
        """One frame of the dash: burst (state 0x72: the stored power halves every frame), fly (state 5: constant
        speed for `fly` frames), slow-down (speed halves until it is under DECEL_STOP), and the wall bounce
        (state 6: frozen for BOUNCE_PAUSE frames facing the opposite way, then the remaining fly frames)."""
        P, d = Physics, self.dash
        if d.get("freeze", 0) > 0:                         # hit-stop: nothing advances (not even the fly timer)
            d["freeze"] -= 1
            self.vx = self.vy = 0.0
            self.pal_flash = d["freeze"] > 0
            return
        self.pal_flash = False
        self.timer += 1
        mode, v = d["mode"], 0.0
        if mode == "burst":
            k = d["k"]
            if k >= 1:
                v = d["power"] * d["kd"] / (2 ** k)
            d["k"] = k + 1
            if k >= d["burst"]:
                mode = d["mode"] = "fly"
        if mode == "fly":
            v += d["speed"] * d["ks"]
            d["left"] -= 1
            if d["left"] <= 0:
                d["mode"], d["v"] = "slow", d["speed"]
                d["fly_end"] = self.timer                  # the last fly step: when it is blocked the dash still bounces (measured)
        elif mode == "slow":
            d["v"] = math.floor(d["v"] * 0.5 * 4.0) / 4.0       # the speed halves and drops to a multiple of 1/4 px (measured: 3.75, 1.75, 0.75, 0.25)
            v = d["v"]
            if v < P.DECEL_STOP:
                self.state, self.dash, self.timer = "idle", None, 0
                self.vx = self.vy = 0.0
                return
        elif mode == "pause":
            d["pause"] -= 1
            if d["pause"] <= 0:
                d["mode"] = "fly" if d["left"] > 0 else "slow"
                if d["mode"] == "slow":
                    d["v"] = d["speed"]
            self.state = "bounce" if d["pause"] > 0 else "launch"
            self.vx = self.vy = 0.0
            self._dash_anim()
            return
        if mode == "slow":
            v *= d["ks"]                                  # the speed halves unscaled (3.75, 1.75, 0.75, 0.25) and the diagonal factor 0.8 is applied to each step (real: 1.4, 0.6, 0.2)
        self.vx, self.vy = d["dx"] * v, d["dy"] * v
        self._dash_anim()

    TURN_MIN = 640.0           # below this the stretch can no longer turn gradually: it snaps to the held direction (measured)

    def _aim_step(self, target):
        """Measured in DeSmuME (affine matrices over a long input: A held, direction changed, direction released, pressed again).
        Direction held != the stretch angle: the angle turns 4/256 of a turn per frame the short way round and the stored power drains 512/frame;
        when the power is down at its floor the angle snaps to the held direction instead. Held direction == angle: the power builds
        (+512/frame up to 4096, then +128/frame, capped). The actor's facing is angle // 32."""
        P = Physics
        if self.aim != target % 256:
            if self.pwr > self.TURN_MIN:
                diff = (target - self.aim + 128) % 256 - 128
                self.aim = target % 256 if abs(diff) <= 4 else (self.aim + (4 if diff > 0 else -4)) % 256
                self.pwr = self.pwr - 512.0
            else:
                self.aim = target % 256
        else:
            self.pwr = min(P.POWER_MAX, self.pwr + (512.0 if self.pwr < 4096 else 128.0))
        self.dir = (self.aim // 32) % 8

    def _drain(self):
        """A held, direction let go: the stretch stays put and its power runs down by 512/frame; when that would reach 0 the game drops
        back to waiting (state 1). Measured: power 6272 -> ... -> 640 -> 128, then state 1 (also after only two charge frames)."""
        self.pwr -= 512.0
        if self.pwr <= 0:
            self.pwr = 0.0
            return False
        return True

    def _charge_visual(self):
        """Real game (SetAnim/SetAffine trace): A pressed -> the flat set (id dir) for 17 frames; from frame 17 the stretch set's tube
        frame (set 7, anim dir; anim 24+dir once held >= 116 = the glow) drawn through ONE affine matrix per frame:
        angle = dir*32, sx = 384 - power/64, sy = 512 - sx  (376/136 on frame 17, relaxing to 256/256 at full charge)."""
        P = Physics
        i = self.hold_n - 1                                  # frame index of this step (0 = A pressed)
        if i < 17:
            self.aff = (0, 256, 256)
            self._play("charge0", SPLAT, self.dir)
            return
        sx = 384.0 - self.pwr / 64.0
        self.aff = (self.aim, int(sx), int(512 - sx))
        self._play("tube%d" % (i >= P.GLOW_FRAMES), TUBE, (24 if i >= P.GLOW_FRAMES else 0) + self.dir)

    BUSH_SPEED = 1088 / 256.0      # measured: after a bush hit the dash velocity is 1088 (24.8) = 4.25 px/frame

    def bush_hit(self, frames=9):
        """Dash through tall grass: freeze `frames`, then the dash carries on at BUSH_SPEED (measured)."""
        if self.state == "launch" and self.dash and self.dash["mode"] in ("fly", "slow"):
            self.dash["speed"] = min(self.dash["speed"], self.BUSH_SPEED)
            if self.dash["mode"] == "slow":
                self.dash["v"] = min(self.dash["v"], self.BUSH_SPEED)
            self.hit_stop(frames)

    def hit_stop(self, frames=None):
        """Called by the room when the dash overlaps a solid actor (the tutorial signs, ...): freeze `frames` (10) with palette
        variant 1, then carry on in the same direction. Measured in DeSmuME; the other actor's reaction is up to the caller."""
        if self.state == "launch" and self.dash and self.dash["mode"] in ("burst", "fly", "slow"):
            self.dash["freeze"] = Physics.HIT_STOP if frames is None else frames
            self.pal_flash = True

    def _dash_anim(self):
        """Sprite sets the real game plays (SetAnim trace): burst = the stretch (tube) set facing the dash; fly = the rolling
        ball set (the blast-burst set for the first, glowing leg); wall pause = the bent set facing the mirrored direction."""
        d = self.dash
        self.aff = (0, 256, 256)
        if d["mode"] == "pause":
            self._play("bounce", BEND, self.dir)
        elif d["mode"] == "burst":
            sx = 256 + 32 * (d["k"] - 1)                  # SetAffine on release: sx +32 / frame, sy = 512 - sx
            self.aff = (self.dir * 32, sx, 512 - sx)
            self._play("burst", TUBE, self.dir)
        elif d["glow"] and not d["hit"]:
            self._play("blast", BURST, self.dir)
        else:
            self._play("roll", ROLL, self.dir)

    def _wall_hit(self, hx, hy, near=False):
        """Reflect only the blocked axis (measured: up-right hitting a right wall -> up-left; then the top wall -> down-left)."""
        P, d = Physics, self.dash
        flip_x, flip_y = bool(hx and d["dx"]), bool(hy and d["dy"])
        if not (flip_x or flip_y):
            return
        self.bounces += 1
        _se(SE_DASH)
        if self.bounces > P.MAX_BOUNCES:
            d["left"] = 0
            d["mode"], d["v"] = "slow", 0.0
            return
        if flip_x:
            d["dx"] = -d["dx"]
        if flip_y:
            d["dy"] = -d["dy"]
        self.dir = facing(d["dx"], d["dy"], self.dir)      # mirrored facing
        d["hit"] += 1
        d["mode"], d["pause"] = "pause", P.BOUNCE_PAUSE
        self.state = "bounce"
        self.vx = self.vy = 0.0

    # one 60 Hz tick --------------------------------------------------------------------
    def step(self, ix, iy, hold, solid=None, jump=False):
        P = Physics
        self._vertical(jump, hold)
        if self.state in ("idle", "walk"):
            if ix or iy:
                self.dir = facing(ix, iy)
            k = 0.8 if (ix and iy) else 1.0          # ARM: diagonal components are x8/10
            sp = P.AIR_WALK if (self.z > 0 or self.vz > 0) else P.MAX_WALK
            tx, ty = ix * k * sp, iy * k * sp
            rate = P.ACCEL if (ix or iy) else P.FRICTION
            for axis, target in (("vx", tx), ("vy", ty)):
                v = getattr(self, axis)
                setattr(self, axis, target if abs(target - v) <= rate
                        else v + math.copysign(rate, target - v))
            self.state = "walk" if (ix or iy) else "idle"
            if self.z > 0 or self.vz > 0:                       # in the air: the flattened JUMP set
                if self._hover_left:
                    self._play("hover", TUBE, HOVER_ANIM + self.dir)
                else:
                    self._play("hop", ROLL, self.dir)
            elif self.land_timer > 0:                           # landing recovery
                self.land_timer -= 1
                self._play("land", WALK, self.dir)
            else:
                self._play(self.state, WALK, self.dir)
            if hold and not self._hold_prev and not (self.z > 0 or self.vz > 0):
                self.state, self.charge, self.hold_n, self.glow = "press", 0.0, 1, False   # A pressed: stand still (state 1)
                self._stop_after_move = True               # ... but the walking step of this very frame is still taken (real game: 1.5 px on the press frame)
        elif self.state == "press":
            # Measured in DeSmuME: A alone never charges. While A is held Rocket stands still; releasing A hops (state 2);
            # from hold frame 16 on, a held direction starts the charge (state 0x71).
            self.vx = self.vy = 0.0
            if ix or iy:
                self.dir = facing(ix, iy, self.dir)
            if hold:
                self.hold_n += 1
                if self.hold_n - 1 >= P.CHARGE_START and (ix or iy):
                    self.state, self.charge = "charge", 0.0
                    self.aim, self.pwr = self.dir * 32, 0.0       # the charge always starts from zero power (also when the direction is added late)
                self._play("charge0", SPLAT, self.dir)
            else:
                self.state = "idle"
                self._vertical(True)                       # the hop starts on release
                self._play("charge0", SPLAT, self.dir)
        elif self.state == "charge":
            self.vx = self.vy = 0.0                        # Rocket stands still while A is held
            if hold and (ix or iy):
                self._aim_step(facing(ix, iy, self.dir) * 32)
            if hold and not (ix or iy):
                if self._drain():
                    self.hold_n += 1
                    self.charge = min(1.0, self.pwr / P.POWER_MAX)
                else:
                    self.state = "press"                   # nothing left: back to waiting (state 1)
                    self.aff = (0, 256, 256)
                    self.hold_n += 1
            elif hold:
                i = self.hold_n
                self.hold_n += 1
                self.charge = min(1.0, self.pwr / P.POWER_MAX)
                self.glow = i >= P.GLOW_PALETTE_FRAME
            else:
                n = self.hold_n
                self.glow = False
                if n > P.CHARGE_START:
                    self._start_dash(n)
                else:
                    self.state = "idle"
                    self._vertical(True)                   # released too early: hop
            self._charge_visual()
        elif self.state in ("launch", "bounce"):
            self._dash_step()
        if self.state not in ("charge", "launch"):
            self.aff = (0, 256, 256)
        self._hold_prev = hold
        Rocket.carry_dir = self.dir
        self._solid = solid
        near = False
        px0, py0 = self.x, self.y
        hx, hy = self._move(solid)
        if (hx or hy) and self.state == "launch" and self.dash and self.dash["dx"] and self.dash["dy"] and self.dash["mode"] in ("fly", "burst"):
            self.x, self.y = px0, py0                       # a diagonal step that meets a wall is cancelled whole (real: no sliding along the wall before the bounce)
        d = self.dash
        if (solid and self.state == "launch" and d and d["mode"] == "burst" and not (hx or hy) and (self.vx or self.vy) and not (d["dx"] and d["dy"])
                and self._free_run(d["dx"], d["dy"], solid, self.BOUNCE_NEAR) < self.BOUNCE_NEAR):
            hx, hy, near = bool(d["dx"]), bool(d["dy"]), True        # in the burst the dash turns round when a step ends within BOUNCE_NEAR of the wall (measured); in the fly phase it waits for the blocked step
        if getattr(self, "_stop_after_move", False):
            self._stop_after_move = False
            self.vx = self.vy = 0.0
        if self.state == "launch" and (hx or hy) and self.dash and self.dash["mode"] == "slow" and self.dash.get("fly_end") == self.timer:
            self.dash["mode"], self.dash["left"] = "fly", 0       # undo the switch: the blocked last fly step is not a fly frame (counted back below)
        if self.state == "launch" and (hx or hy) and self.dash and self.dash["mode"] in ("fly", "burst"):
            if not near and self.dash["mode"] == "fly":
                self.dash["left"] += 1                       # the blocked step is no fly frame: the 10 / 16 frames of the dash are only counted when it moved (measured)
            self._wall_hit(hx, hy, near)
        elif self.state not in ("launch", "bounce"):
            if hx:
                self.vx = 0.0
            if hy:
                self.vy = 0.0
        self.actor.x, self.actor.y = self.x, self.y
        self.actor.pal_bank = self.pal_bank
        self.actor.anim.tick()
        if self.post_step:
            self.post_step(self)

    def update(self, dt, keys, solid=None):
        """Real-time entry point: run as many fixed 60 Hz steps as dt covers."""
        ix, iy = read_axes(keys)
        hold = bool(keys[pygame.K_z])                 # DS A: hop (alone) / charge (with a direction) / hover (pressed again in the air)
        throw = bool(keys[pygame.K_x])                # DS B: toss what Rocket carries (B is never a hop)
        airborne = self.z > 0 or self.vz > 0
        jump = hold and not self._jump_held and airborne       # a fresh A press in the air = the hover
        self._jump_held = hold
        if throw and not self._throw_held and self.on_throw:
            _se(SE_THROW)
            self.on_throw()
        self._throw_held = throw
        self.acc += dt
        while self.acc >= 1 / FPS:
            self.acc -= 1 / FPS
            self.step(ix, iy, hold, solid, jump)
            jump = False

    def _shadow_surface(self):
        """sl_data[13] frame 18 (a tall black oval), squashed to a flat ellipse and made translucent."""
        if self._shadow is None:
            try:
                img, _ = self.sets[SHADOW_SET].frame(SHADOW_FRAME, 0)
                w = max(8, img.get_width())
                img = pygame.transform.scale(img, (w, max(4, w // 2)))
                img.set_alpha(150)
                self._shadow = img
            except Exception:
                self._shadow = False
        return self._shadow or None

    def draw(self, surf, cam=(0, 0)):
        if self.z > 0:                                   # the game's black oval shadow stays on the ground
            sh = self._shadow_surface()
            if sh:
                surf.blit(sh, (int(self.x - cam[0]) - sh.get_width() // 2, int(self.y - cam[1]) + 4))
        self.actor.x, self.actor.y = self.x, self.y - self.z / 256.0
        self.actor.pal_bank = Physics.HIT_PAL if self.pal_flash else self.pal_bank
        if self.state == "charge" and self.glow:        # palette cycling: 4 palettes, 4 frames each
            self.actor.pal_bank = 100 + ((self.hold_n - 1 - Physics.GLOW_PALETTE_FRAME) // 4) % 4
        stretch = None
        self.actor.angle, self.actor.sx, self.actor.sy = self.aff
        self.actor.draw(surf, cam, stretch)
        self.actor.pal_bank = self.pal_bank
        self.actor.x, self.actor.y = self.x, self.y
