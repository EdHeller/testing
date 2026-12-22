"""Script command 16 (start 0x020a93c8, per-frame 0x020ab374): a screen fade driven by a script.

Arguments [async u8][code u8][frames u16]. code % 4 picks the direction, code // 4 the register group the level is written to
(0, 2: blend register of engine 0 / 1 at 0x04000050 / 0x04001050 with mask 0x3f; 1, 3: master brightness 0x0400006c / 0x0400106c):
  code % 4 == 0  level runs 0 -> 0x1000 (up),  1: 0x1000 -> 0 (down),  2: 0 -> -0x1000,  3: -0x1000 -> 0
The step per frame is 0x1000 / frames (0x020152c8, a signed divide; frames 0 = a single step of 0x1000), negated for codes 1 and 2. The value written is level >> 8 (0..16).
Each frame: level += step, the register is written, and the command ends in the frame the target is passed (the level is then clamped to it)."""

TARGET = 0x1000


class FadeOp:
    def __init__(self, code, frames):
        self.code, self.group = code % 4, code // 4
        step = TARGET if frames == 0 else int(TARGET / frames)
        self.step = step
        self.level = {0: 0, 1: TARGET, 2: 0, 3: -TARGET}[self.code]
        if self.code in (1, 2):
            self.step = -step
        self.done = False

    def tick(self):
        """One frame; returns the register value (level >> 8) written this frame."""
        self.level += self.step
        c = self.code
        if c == 0 and self.level > TARGET:
            self.level, self.done = TARGET, True
        elif c == 1 and self.level < 0:
            self.level, self.done = 0, True
        elif c == 2 and self.level < -TARGET:
            self.level, self.done = -TARGET, True
        elif c == 3 and self.level > 0:
            self.level, self.done = 0, True
        return self.level >> 8
