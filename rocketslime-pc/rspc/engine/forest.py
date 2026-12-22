"""Forewood Forest, level 1, after the box scene: Swotsy has to be knocked into the air, caught, carried to the entrance and thrown towards town.

What is ported here (everything measured on the real game, ARM9 0x0209c044 = the level's scene director, room 0x40, and the scripts of ppt_data.bin[12]):

* `Talk` - the game's message box over a running scene: one message of msgdata.bin[53], typed by the ported message step, A turns the page, the scene waits.
* `Swotsy` - actor type 156 (sprite pack npc0A_dorao.bin): the grabbable-object behaviour of carry.py (knocked up by a dash, caught, carried, thrown) with his animations
  (SetAnim traces: set 0, anim 3 = hit / flight / idle facing left, anim 8 + facing = carried).
* `Director` - the flag logic of the level: which script starts when (flags 0x11b..0x11f, the timers, the zones in 24.8 fixed point).
* `step_toward` - how scripts move the camera / actors (0x02037e4c: 256 angles, the velocity is sin / cos >> 2 times the speed byte).

Positions below are pixels; the director's zone constants are the game's 24.8 values / 256.
"""
import math

DIRS = (0, 1, 2, 3, 4, 5, 6, 7)

# director zones (x0, x1, y0, y1) in pixels, flags and script offsets of ppt_data.bin[12]
ZONE_LEFT = (0, 160, 0, 224)                 # 0x0209c2a0: x < 0xa000, y < 0xe000 (flag 0x128 clear): "too early to go back" (msg 3, 17 when carrying Swotsy)
ZONE_THROW = (0, 192, 0, 256)                # 0x0209c688: x < 0xc000, y < 0x10000 with Swotsy in the arms: msg 19 once
ZONE_NE = (656, 720, 0, 48)                  # 0x0209c38c: x 0x29000..0x2d000, y < 0x3000: msg 6 / 16 (leaving without Swotsy / taking him along)
ZONE_LETTER = (640, 736, 0, 96)              # 0x0209c808: x 0x28000..0x2e000, y < 0x6000 after Swotsy is gone: the letter (msg 15)
LAND_X, LAND_Z = 152.0, 4.0                  # 0x0209c6dc / 0x0209c70c: thrown Swotsy x < 0x9800 and z <= 0x400
IDLE_FRAMES = 3600                           # 0x0209c42c / 0x0209c4f4: 0xe10 frames of nothing -> Swotsy's hint (msg 10 first, then 11)


def inside(zone, x, y):
    x0, x1, y0, y1 = zone
    return x0 <= x < x1 and y0 <= y < y1


def step_toward(pos, target, speed):
    """One frame of a scripted move (0x02037e4c): the direction is one of 256 angles, the velocity sin / cos >> 2 (24.8) times `speed`; True on arrival (the actor snaps onto the target
    when the step would reach it)."""
    dx, dy = target[0] - pos[0], target[1] - pos[1]
    if dx == 0 and dy == 0:
        return True
    if math.hypot(dx, dy) <= speed * 0.25 + 1e-9:
        pos[0], pos[1] = float(target[0]), float(target[1])
        return True
    a = round(math.atan2(dx, -dy) / (2 * math.pi) * 256) % 256
    vx = int(round(256 * math.sin(2 * math.pi * a / 256))) >> 2
    vy = -(int(round(256 * math.cos(2 * math.pi * a / 256))) >> 2)
    pos[0] += vx * speed / 256.0
    pos[1] += vy * speed / 256.0
    return False


class Talk:
    """One message of msgdata.bin[entry] in the game's box over a live scene. `update(pressed)` after each frame's key-downs; `draw(surface)` on the lower screen."""

    def __init__(self, msgs, index, box, y=2):
        from rspc.engine.text import Typewriter
        self.m = msgs[index]
        self.box, self.y = box, y
        self.page = 0
        self.tw = None
        self.done = False
        self._Typewriter = Typewriter
        self.waiting = False

    def lines(self):
        return self.m["pages"][self.page]

    def update(self, pressed):
        if self.done:
            return
        adv = bool(pressed)
        if self.tw is None:
            self.tw = self._Typewriter([len(l) for l in self.lines()])
            adv = False
        if not self.tw.done:
            self.tw.step(adv)
            return
        if adv:
            from rspc.engine.audio import play_se
            play_se(100)
            if self.page + 1 < len(self.m["pages"]):
                self.page += 1
                self.tw = None
            else:
                self.done = True

    def draw(self, dst):
        import pygame
        from rspc.engine.text import window
        if self.done:
            return
        self.box.scr.regs["vofs2"] = 512 - self.y
        shown = self.tw.glyphs if self.tw is not None else 0
        self.box.draw(dst, self.m["speaker"], window(self.lines(), shown), 10 ** 6)
        if self.tw is not None and self.tw.done and self.page + 1 < len(self.m["pages"]):
            y = self.y + 48
            pygame.draw.polygon(dst, (0, 107, 206), [(121, y), (135, y), (128, y + 8)])
            pygame.draw.polygon(dst, (255, 255, 255), [(123, y + 1), (133, y + 1), (128, y + 6)])


class SwotsyActor:
    """Swotsy (actor type 156): a grabbable object (carry.Carryable) drawn with his own sprite set."""
    SET = 0
    IDLE_ANIM, CARRIED_ANIM = 0, 8                # anim = base + facing // 2 (up, right, down, left)

    def __init__(self, sets, x, y, direction=6, g=20):
        from rspc.engine import carry
        from rspc.engine.player import SpriteActor
        self.c = carry.Carryable(x * 256, y * 256, 0, g=g, direction=direction)   # Swotsy's gravity 20 was measured on his flight, Stony's is 28
        self.c.on_effect = None
        self.sets = sets
        self.sprite = SpriteActor(sets[self.SET], (x, y), self._anim())
        self.gone = False
        self._shown = self._anim()

    @property
    def x(self):
        return self.c.x / 256.0

    @property
    def y(self):
        return self.c.y / 256.0

    @property
    def z(self):
        return self.c.z / 256.0

    def _anim(self):
        from rspc.engine import carry
        base = self.CARRIED_ANIM if self.c.state == carry.CARRIED else self.IDLE_ANIM
        return base + (self.c.dir % 8) // 2

    def tick(self):
        a = self._anim()
        if a != self._shown:
            self._shown = a
            self.sprite.set_anim(a)
        self.sprite.anim.tick()

    def draw(self, surf, cam, shadow=None):
        if self.gone:
            return
        sx, sy = self.x, self.y
        if self.z > 0.5 and shadow is not None:
            surf.blit(shadow, (int(sx - cam[0]) - shadow.get_width() // 2, int(sy - cam[1]) + 4))
        self.sprite.x, self.sprite.y = sx, sy - self.z
        self.sprite.draw(surf, cam)


class CartLoop:
    """The carts of room 3 (versus stage 66): actors of type 4 that roll along the rail tiles of terrain plane 1 at 1 px per frame - 0x32 down, 0x31 right, 0x30 up, 0x33 left - and start again at
    the top of the first stretch when they reach the left end (x 82). Measured from the actor table; one lap = 149 + 272 + 400 + 710 = 1531 frames. `phase` = frames already travelled along the lap."""
    SEGMENTS = (((520, 355), (0, 1), 149), ((520, 504), (1, 0), 272), ((792, 504), (0, -1), 400), ((792, 104), (-1, 0), 710))
    LAP = sum(sg[2] for sg in SEGMENTS)
    STOP_X = 162                                   # the end-of-line tile (plane 1 value 0x34 at 160,104): a rider is stopped here (script 0x13a9)

    def __init__(self, phase):
        self.phase = phase

    @classmethod
    def at(cls, phase):
        s = phase % cls.LAP
        for (x, y), (dx, dy), n in cls.SEGMENTS:
            if s < n:
                return x + dx * s, y + dy * s, (dx, dy)
            s -= n
        return 520, 355, (0, 1)

    def pos(self, t):
        return self.at(self.phase + t)[:2]


class BombActor:
    """The rockbomb (actor type 5, toy_bomb.bin, gravity 24; room 4 has one asleep at 64,112). Measured on the real game:
    * (its ROM palette is the true colour: blue - the emulator screenshots used for the measurements have red and blue swapped)
    * asleep (state 0, anim 0) until a dash hits it: knocked (state 0x80, anim 4, speed 6 along the dash) like any grabbable object - Rocket catches it in the air (carry.try_catch);
    * left alone it lies there ~42 frames, then is back at its bed asleep;
    * thrown with B (state 0x83) it goes off 40 frames after the throw (anim 17); the blast opens the boulder, the bomb is back asleep ~38 frames later."""
    HOME = (64.0, 112.0)
    FUSE = 40
    REST = 38
    RETURN = 42

    def __init__(self, sets):
        from rspc.engine import carry
        from rspc.engine.player import SpriteActor
        self.carry = carry
        self.c = carry.Carryable(int(self.HOME[0] * 256), int(self.HOME[1] * 256), 0, g=24, direction=0)
        self.c.on_effect = None
        self.sprite = SpriteActor(sets[0], self.HOME, 0)
        self.mode = "asleep"                  # asleep, awake, fuse, boom
        self.timer = 0
        self.gone = False
        self._img = {}

    x = property(lambda s: s.c.x / 256.0)
    y = property(lambda s: s.c.y / 256.0)
    z = property(lambda s: s.c.z / 256.0)

    def hit(self, direction):
        self.c.knock(direction, 6)
        self.mode, self.timer = "awake", 0
        self.sprite.set_anim(4)

    def thrown(self):
        self.mode, self.timer = "fuse", 0

    def tick(self):
        """-> 'boom' on the frame it explodes."""
        c, carry = self.c, self.carry
        ev = None
        if self.mode == "awake" and c.state == carry.IDLE:
            self.timer += 1
            if self.timer >= self.RETURN:
                self._home()
        elif self.mode == "fuse":
            self.timer += 1
            if self.timer >= self.FUSE:
                self.mode, self.timer, self.gone = "boom", 0, True
                self.sprite.set_anim(17)
                ev = "boom"
        elif self.mode == "boom":
            self.timer += 1
            if self.timer >= self.REST:
                self._home()
        self.sprite.anim.tick()
        return ev

    def _home(self):
        c = self.c
        c.x, c.y, c.z = int(self.HOME[0] * 256), int(self.HOME[1] * 256), 0
        c.vx = c.vy = c.vz = 0
        c.state, c.carrier = self.carry.IDLE, None
        self.mode, self.timer, self.gone = "asleep", 0, False
        self.sprite.set_anim(0)

    def draw(self, surf, cam, shadow=None):
        if self.gone:
            return
        import pygame
        if self.z > 0.5 and shadow is not None:
            surf.blit(shadow, (int(self.x - cam[0]) - shadow.get_width() // 2, int(self.y - cam[1]) + 4))
        tmp = pygame.Surface((96, 96), pygame.SRCALPHA)
        self.sprite.x, self.sprite.y = 48 + (self.x - int(self.x)), 56 - self.z
        self.sprite.draw(tmp, (0, 0))
        surf.blit(tmp, (int(self.x - cam[0]) - 48, int(self.y - cam[1]) - 56))


class ItemActor:
    """A grabbable item of the generic object family (update handler 0x020961f8: apples, arrows, clubs, ...): a carry.Carryable with the gravity of its type record, drawn with the first animation
    of its sprite pack. Dash -> knocked up, Rocket catches it in the air, B throws it (the shared state machine, carry.py). What eating / using it does is not ported."""
    def __init__(self, sets, x, y, g):
        from rspc.engine import carry
        from rspc.engine.player import SpriteActor
        self.c = carry.Carryable(int(x * 256), int(y * 256), 0, g=g, direction=0)
        self.c.on_effect = None
        self.sprite = SpriteActor(sets[0], (x, y), 0)

    x = property(lambda s: s.c.x / 256.0)
    y = property(lambda s: s.c.y / 256.0)
    z = property(lambda s: s.c.z / 256.0)

    def tick(self):
        self.sprite.anim.tick()

    def draw(self, surf, cam, shadow=None):
        if self.z > 0.5 and shadow is not None:
            surf.blit(shadow, (int(self.x - cam[0]) - shadow.get_width() // 2, int(self.y - cam[1]) + 4))
        self.sprite.x, self.sprite.y = self.x, self.y - self.z
        self.sprite.draw(surf, cam)


class MoleActor:
    """Mole (actor type 8, obj_mogu.bin). Burrowed moles sit still (state 5, anim 4) until a dash hits them: hit points 4 -> 3 (combat.take_hit), the dash is held 10 frames with the mole (anim 2),
    then the mole is thrown along the dash and lands standing (state 0, anim 0); the flight is replayed from the recording rspc/data/mole_hit.json (x offset along the dash, height 24.8). Not ported:
    the chasing state machine (walk / wind-up 61 frames / jump / recover, see docs/forest_notes.md), hits on a standing mole, what happens at 0 hit points."""
    def __init__(self, sets, pos, state=5):
        import json
        from pathlib import Path
        from rspc.engine.player import SpriteActor
        self.frames = json.loads((Path(__file__).resolve().parent.parent / "data" / "mole_hit.json").read_text())["frames"]
        self.sprite = SpriteActor(sets, pos, 4 if state == 5 else 0)
        self.x, self.y = pos
        self.hp, self.flags, self.state, self.z, self.stop = 4, 3, state, 0, 0
        self.t = None
        self.dir = (1, 0)

    def hit(self, direction):
        from rspc.engine import combat
        if self.t is not None or self.state not in (5, 0):
            return False
        combat.take_hit(self, 1)
        self.t, self.dir, self.start = 0, direction, (self.x, self.y)
        self.sprite.set_anim(2)
        return True

    # ---- the attack cycle: states 1 (wind-up), 2 (jump), 3 (landing) of the state machine 0x0205f0a4, read from the code and checked against the 1500-frame trace
    WIND_UP = 61            # state 1: counter +0xe0 := 0x3c, counted down one per frame, the frame after 0 switches to state 2 (61 frames in the trace)
    JUMP_VZ, GRAVITY = 512, 32      # state 2: vz (24.8) := 0x200, z := 1; each frame z += vz, vz -= 0x20 until z <= 0 (34 air frames)
    JUMP_SPEED = 0.75       # px per frame along the facing direction (25.5 px per jump, measured)
    LANDING = 50            # state 3 waits for the landing animation to finish (50 frames in the trace), then state 0

    def attack(self, direction):
        """Start the wind-up towards `direction` (dx, dy). The game starts it when the contact sensor (+0xae bit 1) fires."""
        if self.t is not None or self.state not in (0,) or getattr(self, "atk", None):
            return False
        self.atk = {"phase": 1, "n": self.WIND_UP, "dir": direction}
        self.state = 1
        self.sprite.set_anim(6)
        return True

    def _attack_step(self):
        a = self.atk
        if a["phase"] == 1:
            a["n"] -= 1
            if a["n"] <= 0:
                a.update(phase=2, vz=self.JUMP_VZ)
                self.state, self.z = 2, 1
        elif a["phase"] == 2:
            self.z += a["vz"]
            a["vz"] -= self.GRAVITY
            self.x += a["dir"][0] * self.JUMP_SPEED
            self.y += a["dir"][1] * self.JUMP_SPEED
            if self.z <= 0:
                self.z = 0
                a.update(phase=3, n=self.LANDING)
                self.state = 3
        else:
            a["n"] -= 1
            if a["n"] <= 0:
                self.state, self.atk = 0, None
                self.sprite.set_anim(0)

    START_DELAY = 50        # frames after the room is entered before the brain switches from mode 216 (idle, counter 60) to the chase mode 0xd9 (measured)
    SPEED = 2               # speed byte +0x20: 64 * 2 = 128 / 256 = 0.5 px per frame

    def think(self, target, frame, slot, rng):
        """The chase brain of a standing mole (ai.ChaseBrain, checked against the real brain): walks towards `target` (x, y) and, when the brain's sensor fires, starts the attack. Called once a frame."""
        from rspc.engine import ai
        if self.state != 0 or self.t is not None or getattr(self, "atk", None):
            return
        if not hasattr(self, "brain"):
            self.brain, self.age = ai.ChaseBrain(rng), 0
        self.age += 1
        if self.age <= self.START_DELAY:
            return
        pad = self.brain.step((self.x, self.y), target, frame)
        d = self.brain.direction()
        if d is not None:
            vx, vy = ai.walk_velocity(d, self.SPEED)
            self.x += vx / 256.0
            self.y += vy / 256.0
        # the sensor: once every 32 frames (frame & 31 == the actor's slot) the brain presses A when the target is within 32 px and aligned within 16 px on one axis
        dx, dy = target[0] - self.x, target[1] - self.y
        if (frame & 31) == (slot & 31) and max(abs(dx), abs(dy)) < 32 and min(abs(dx), abs(dy)) < 16:
            vec = ai.DIR_VEC[d] if d is not None else (0, 1)
            self.attack(vec if (vec[0] == 0 or vec[1] == 0) else (vec[0], 0))

    def update(self):
        self.sprite.step_anim(1 / 60)
        if getattr(self, "atk", None):
            self._attack_step()
            return
        if self.t is None:
            return
        dx, z = self.frames[min(self.t, len(self.frames) - 1)]
        dx += 1.5                                         # the hit itself moves the mole 1.5 px (the recording's offsets start after it)
        self.x, self.y = self.start[0] + dx * self.dir[0], self.start[1] + dx * self.dir[1]
        self.z = z
        self.t += 1
        if self.t >= len(self.frames):
            self.t, self.state, self.z = None, 0, 0
            self.sprite.set_anim(0)

    def draw(self, surf, cam):
        self.sprite.x, self.sprite.y = self.x, self.y - self.z / 256.0
        self.sprite.draw(surf, cam)
