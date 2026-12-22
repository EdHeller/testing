"""The AI "pad" of non-player actors (ARM9 0x0202f1f4 / 0x0202f384 / 0x0202f430 / 0x0203781c / 0x02037984), read from the code and checked against the mole trace.

Enemies are steered like a player: a brain routine (the type record's +0x14 handler, e.g. 0x02060bd8 -> 0x02060434 for moles) fills a 16-bit pad word, the actor's own update then reads it:
  pad (brain +4)       held bits; the high nibble is the direction (table below), bit 1 = 'A' (the mole starts its wind-up when it is pressed, 0x0203781c / state 0 of 0x0205f0a4)
  wander(n)  0x0202f384: counter (+6) += 1; when it has reached n (or the direction is unset, -1): counter := rand & 0x1f, then direction (+0xc) := (direction +- 2) & 7 (rand & 1: + / -)
                          (two draws of the game's RNG in this order); then the direction is turned into pad bits (0x0202f1f4)
  press(bits) 0x0202f430: pad |= bits
Pad direction codes -> walking direction 0..7 (0x0203781c reads the high nibble of the actor's own pad copy): 0x40 0, 0x50 1, 0x10 2, 0x90 3, 0x80 4, 0xa0 5, 0x20 6, 0x60 7.
Walking velocity (0x02037984): the direction's axis components are 0 / +-0x40 (24.8), multiplied by the speed byte (+0x20); when both axes move (diagonals) each is then * 8 / 10 (truncating)."""
DIR_TO_PAD = (0x40, 0x50, 0x10, 0x90, 0x80, 0xA0, 0x20, 0x60)
PAD_TO_DIR = {v: i for i, v in enumerate(DIR_TO_PAD)}
# direction -> (x, y) unit components (the case table of 0x02037984: 0 up, 1 up-right, 2 right, 3 down-right, 4 down, 5 down-left, 6 left, 7 up-left)
DIR_VEC = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))
PAD_A = 0x02


class AiBrain:
    def __init__(self, rng, direction=-1):
        self.rng = rng
        self.pad, self.counter, self.dir = 0, 0, direction

    def press(self, bits):
        self.pad |= bits

    def _set_dir_pad(self, d):
        self.pad &= ~0xF0
        if 0 <= d <= 7:
            self.pad |= DIR_TO_PAD[d]

    def wander(self, n):
        self.counter += 1
        if self.counter >= n or self.dir == -1:
            self.counter = self.rng.next() & 0x1F
            self.dir = (self.dir + (2 if self.rng.next() & 1 else -2)) & 7
        self._set_dir_pad(self.dir)

    def direction(self):
        """What 0x0203781c makes of the pad: the walking direction, or None (no direction held)."""
        return PAD_TO_DIR.get(self.pad & 0xF0)


def walk_velocity(direction, speed):
    """(vx, vy) in 24.8 units per frame for `direction` (0..7) and the speed byte (0x02037984)."""
    x, y = DIR_VEC[direction]
    vx, vy = x * 0x40 * speed, y * 0x40 * speed
    if vx and vy:
        vx, vy = int(vx * 8 / 10), int(vy * 8 / 10)          # truncation towards zero (the code adds the sign bit back)
    return vx, vy


def dir4(self_xy, target_xy):
    """0x020381d4: the 4-way direction from the actor to the target along the larger axis difference (2 right, 6 left, 4 down, 0 up; ties go vertical)."""
    dx, dy = target_xy[0] - self_xy[0], target_xy[1] - self_xy[1]
    if abs(dx) > abs(dy):
        return 2 if dx > 0 else 6
    return 4 if dy > 0 else 0


class ChaseBrain(AiBrain):
    """The approach routine of brain mode 0xd9 (0x0202e2d8, sub-mode byte +0x11), checked against the real mole (tests/data/mole_brain_trace.json: pad, direction, sub-mode and counter every frame).

    sub 0  pick dir4 toward the target, sub := 1, counter := 16 + (rand & 0x1f); no pad this frame
    sub 1  counter -= 1 (a counter that was already 0 goes back to sub 0); walking dir is turned across when the actor is within 2 px (0x200 in 24.8) of the target on the walking axis' cross axis
           (vertical walkers compare |dy|... see below), or when the collision code reported a blocked direction (blocked 0/4 -> turn horizontal, 2/6 -> vertical): dir := toward the target on the
           other axis, counter := 0x78 + (rand & 0x7f), sub := 3 (resp. 2); the pad shows the direction
    sub 2  every 16th frame (frame & 15 == 0) with a blocked direction: dir := blocked; counter -= 1; stops (sub 0) when it is 0, or below 0x3c without a blocked direction
    sub 3  counter -= 1; 0 -> sub 0; keeps walking while nothing is blocked, else sub 0
    The pad word is rebuilt every frame: step() returns it (0 when no direction is pressed)."""
    TURN = 0x200 / 256.0           # 2 px

    def __init__(self, rng):
        super().__init__(rng, direction=4)
        self.sub, self.counter, self.blocked = 0, 0, -1

    def step(self, me, target, frame, blocked=-1):
        self.pad = 0
        self.blocked = blocked
        s = self.sub
        if s == 0:
            self.dir = dir4(me, target)
            self.sub = 1
            self.counter = 16 + (self.rng.next() & 0x1F)
            return self.pad
        if s == 1:
            old = self.counter
            self.counter = (self.counter - 1) & 0xFFFF
            if old == 0:
                self.sub = 0
                return self.pad
            d = self.dir
            if d & 3 == 0:                                       # walking up / down: has it reached the target's row?
                if abs(target[1] - me[1]) < self.TURN:
                    self.dir = 2 if me[0] < target[0] else 6
                    self._turned(3)
            else:                                                # walking sideways: has it reached the target's column?
                if abs(target[0] - me[0]) < self.TURN:
                    self.dir = 4 if me[1] < target[1] else 0
                    self._turned(3)
            if blocked in (0, 4):
                self.dir = 2 if me[0] < target[0] else 6
                self._turned(2)
            elif blocked in (2, 6):
                self.dir = 4 if me[1] < target[1] else 0
                self._turned(2)
            self._set_dir_pad(self.dir)
            return self.pad
        if s == 2:
            if frame & 0xF == 0 and blocked != -1:
                self.dir = blocked
                return self.pad
            self.counter = (self.counter - 1) & 0xFFFF
            if self.counter < 0x3C and (self.counter == 0 or blocked == -1):
                self.sub = 0
                return self.pad
            self._set_dir_pad(self.dir)
            return self.pad
        old = self.counter                                       # sub 3
        self.counter = (self.counter - 1) & 0xFFFF
        if old == 0 or blocked != -1:
            self.sub = 0
            return self.pad
        self._set_dir_pad(self.dir)
        return self.pad

    def _turned(self, sub):
        self.sub = sub
        self.counter = 0x78 + (self.rng.next() & 0x7F)
