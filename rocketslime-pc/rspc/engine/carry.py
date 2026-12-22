"""Catch / carry / toss / ride - an exact port of the game's "grabbable object" behaviour (ARM9 0x02040a4c state machine, GrabObject 0x020312c8,
ThrowHeld 0x0202fbc8, the cart handler 0x020924d8). See docs/carry_mechanic.md. All values are 24.8 fixed point integers; the numbers were checked
frame by frame against recordings of the real game (tests/test_carry.py replays them).

Frame order the data demands: (1) carriers scan for riders using the positions at the START of the frame, (2) riders / carried objects update, reading the
carrier's start-of-frame position (hence a rider trails a moving cart by exactly one frame of its velocity), (3) carriers integrate their own movement.
"""

# object states (the byte at +0xb6)
IDLE, KNOCKED, THROWN, CARRIED, FREE = 0, 128, 131, 138, 141
F_CARRIED, F_ATTACHED, F_BOB = 0x10, 0x20, 0x40          # flag bits at +0x118 that matter here
BED = 0x400                                              # cart bed height (4 px)
GRAVITY = 28                                             # Stony's type gravity (actor type record +0x24)
DIRCOMP = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))


def dir_velocity(direction, speed):
    """0x02037984: +-64 * speed per axis, x8/10 when diagonal (truncated toward zero)."""
    cx, cy = DIRCOMP[direction % 8]
    vx, vy = cx * 64 * speed, cy * 64 * speed
    if vx and vy:
        vx, vy = int(vx * 8 / 10), int(vy * 8 / 10)
    return vx, vy


def approach(pos, tx, ty, step):
    """0x02037778: move each axis toward the target by at most `step`, clamping; True when both axes are on target."""
    x, y = pos
    if x < tx:
        x = min(x + step, tx)
    elif x > tx:
        x = max(x - step, tx)
    if y < ty:
        y = min(y + step, ty)
    elif y > ty:
        y = max(y - step, ty)
    pos[0], pos[1] = x, y
    return x == tx and y == ty


class Carrier:
    """What a carried / riding object needs from its carrier (Rocket or a cart): position, velocity, height, facing, layer."""

    def __init__(self, x=0, y=0, z=0, vx=0, vy=0, direction=4, layer=0, box_z=6, slot=0):
        self.x, self.y, self.z, self.vx, self.vy = x, y, z, vx, vy
        self.dir, self.layer, self.box_z, self.slot = direction, layer, box_z, slot
        self.held = []                                    # carried objects (Rocket: up to 3)
        self.passengers = []                              # riders (cart)


class Carryable:
    def __init__(self, x, y, z=0, g=GRAVITY, direction=4, layer=0):
        self.x, self.y, self.z = x, y, z
        self.vx = self.vy = self.vz = 0
        self.g, self.dir, self.layer, self.spd = g, direction, layer, 4
        self.state, self.flags = IDLE, 0
        self.d0 = 0                                       # +0xd0: hover height above the carrier
        self.e4 = 0                                       # +0xe4: homing step
        self.index = 0                                    # +0xec: place in the carrier's stack
        self.carrier = None                               # +0xc5 / +0xc3 link
        self.cooldown = 0                                 # +0xb0 / +0xef: no catch for a few frames after a throw
        self.freeze = 0                                   # hit-stop frames left
        self.on_effect = None                             # callable(name, obj) for dust puffs etc.

    # ---- events ------------------------------------------------------------------------------------
    def grab(self, carrier, index=0):
        """GrabObject: Rocket's catch scan marked this object; on its next update it becomes carried."""
        self.state = CARRIED
        self.carrier = carrier
        self.flags = (self.flags & ~(F_ATTACHED | F_BOB)) | F_CARRIED
        self.d0 = index * 0xE00 + (carrier.box_z << 9)
        self.vz >>= 1
        self.e4 = 0x100
        self.index = index
        carrier.held.append(self)

    def throw(self, carrier):
        """ThrowHeld (B): launched along the carrier's facing."""
        if self in carrier.held:
            carrier.held.remove(self)
        self.spd, self.vz = 8, 0x180
        self.flags = (self.flags | 2) & ~(F_CARRIED | F_ATTACHED)       # a thrown object is no longer glued to the carrier (the cart scan wants bits 4 and 5 clear)
        self.x, self.y, self.dir, self.layer = carrier.x, carrier.y, carrier.dir, carrier.layer
        self.cooldown = 10
        self.state, self.carrier = THROWN, carrier

    def knock(self, direction, speed=5):
        """The dash hit it: up and away (state 128): vz 0x300, speed 5, along the dash direction. Takes one normal step at once."""
        self.state, self.dir, self.spd, self.vz = KNOCKED, direction, speed, 0x300
        self.carrier = None
        self.flags &= ~(F_ATTACHED | F_BOB | F_CARRIED)

    def attach_to(self, cart):
        """Cart side of the landing: link, restack (hover offset = cart bed height), clear the bob phase."""
        self.carrier = cart
        self.index = len(cart.passengers)
        cart.passengers.append(self)
        self.cooldown = 4
        self.flags &= ~F_BOB
        self.d0 = BED + sum(0xC00 for _ in range(self.index))

    # ---- per frame ---------------------------------------------------------------------------------
    def step(self, blocked=None):
        """One frame. `blocked(x, y)` -> True where the terrain stops a thrown / knocked object (24.8 coordinates)."""
        if self.freeze > 0:
            self.freeze -= 1
            return
        if self.cooldown > 0:
            self.cooldown -= 1
        st = self.state
        if st == CARRIED:
            self._carried()
        elif st in (THROWN, KNOCKED):
            if self.carrier is not None and getattr(self.carrier, "passengers", None) is not None and self in self.carrier.passengers:
                self._set_free()                           # a cart took us on board
                self._riding()
            else:
                self._flight(blocked)
        elif st == FREE:
            self._riding() if self.carrier is not None else self._free_fall()

    def _set_free(self):
        """0x02030fac"""
        self.state = FREE
        self.flags = (self.flags | F_CARRIED) & ~2 & ~F_ATTACHED & ~F_BOB
        self.vz = 0x200

    def _carried(self):
        c = self.carrier
        self.flags &= ~2
        if self.flags & F_ATTACHED:
            self.x, self.y = c.x, c.y
        else:
            self.e4 += 0x10
            pos = [self.x, self.y]
            reached = approach(pos, c.x, c.y, self.e4)
            self.x, self.y = pos
            if reached:
                self.flags |= F_ATTACHED
                if self.flags & F_BOB and self.on_effect:
                    self.on_effect("puff", self)
        if c.layer != -1:
            self.layer = c.layer
        target = c.z + self.d0
        if not self.flags & F_BOB:                         # phase A: rise toward the head
            self.z += self.vz
            self.vz += 0x40
            if self.z > target:
                self.vz >>= 2
                self.flags |= F_BOB
        else:                                              # phase B: bounce on the head
            self.z += self.vz
            self.vz -= self.g
            if self.z < target:
                self.z, self.vz = target, 0xC0
        self.dir = c.dir

    def _flight(self, blocked):
        """States 0x83 (thrown) and 0x80 (knocked / bouncing): fly along `dir` at speed*64 per axis, gravity, bounce on the ground, reverse at walls."""
        if self.state == KNOCKED and self.spd < 2:
            self.state = IDLE                              # the last bounce was the quiet one: come to rest
            return
        vx, vy = dir_velocity(self.dir, self.spd)
        if blocked and blocked(self.x + vx, self.y + vy):
            self.dir = (self.dir + 4) % 8
            vx, vy = dir_velocity(self.dir, self.spd)
        self.vx, self.vy = vx, vy
        self.x += vx
        self.y += vy
        vz0 = self.vz
        self.z += self.vz
        self.vz -= self.g
        if self.z <= 0:
            self.z = 0
            if self.state == THROWN:
                self.vz = -vz0 - self.g                    # first landing: bounce with the speed it arrived with, less one gravity step
                self.state = KNOCKED
            else:
                self.vz = (-self.vz) >> 1                  # later landings lose half
            self.spd >>= 1

    def _riding(self):
        """State 0x8d on a carrier: follow its velocity, home in on it, then stay glued; settle on its bed."""
        c = self.carrier
        self.x += c.vx
        self.y += c.vy
        if self.flags & F_ATTACHED:
            self.x, self.y = c.x, c.y
        else:
            pos = [self.x, self.y]
            if approach(pos, c.x, c.y, 0x100):
                self.flags |= F_ATTACHED
            self.x, self.y = pos
        target = c.z + self.d0
        if not self.flags & F_BOB:
            self.z += self.vz
            self.vz += 0x40
            if self.z > target:
                self.vz >>= 2
                self.flags |= F_BOB
        elif self.z <= target:
            self.z, self.vz = target, 0xC0
        else:
            self.z += self.vz
            self.vz -= self.g

    def _free_fall(self):
        self.z += self.vz
        self.vz -= self.g
        if self.z <= 0:
            self.z, self.vz = 0, 0


class Cart(Carrier):
    """The cart handler's rider scan (0x020924d8): every frame, look for an airborne object over the bed."""
    MAX_PASSENGERS = 3

    def scan(self, objects):
        for o in objects:
            if o.carrier is self or o.state not in (THROWN, KNOCKED, IDLE) or o.flags & (F_CARRIED | F_ATTACHED):
                continue
            if len(self.passengers) >= self.MAX_PASSENGERS or o.layer != self.layer:
                continue
            if abs(o.x - self.x) >= 0x2800 or abs(o.y - self.y) >= 0x2800:
                continue
            if not (0x1000 < o.z < 0x3000):
                continue
            o.attach_to(self)


def try_catch(rocket, objects, rocket_z=None):
    """Rocket's catch scan (0x0203d79c): an airborne, bouncing object near him jumps into his arms (it takes one frame to start homing)."""
    if len(rocket.held) >= 3:
        return None
    rz = rocket.z if rocket_z is None else rocket_z
    for o in objects:
        if o.state != KNOCKED or o.cooldown or o.carrier is not None or o.flags & F_CARRIED:
            continue
        if abs(o.x - rocket.x) > 0x1800 or abs(o.y - rocket.y) > 0x1400:
            continue
        if abs(o.z - (rz + 0xA00)) > 0x1000:
            continue
        o.grab(rocket, len(rocket.held))
        return o
    return None
