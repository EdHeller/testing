"""The game's random number generator (ARM9 0x02019b28 / 0x02019b6c; the state is the u32 at 0x021487c0, 0x02019b64 seeds it).

state = state * 0x6c078965 + 7 (mod 2**32);  result = ((state >> 16) & 0xffff) | ((state & 0x7fff) << 16)

Checked against DeSmuME: over 200 frames of a room the state only ever advanced by whole steps of this function (0..10 calls per frame). The actors call it `rand() & mask` for their choices
(mole walk, leaf spawns, ...), so a port that wants the game's exact choices has to share the seed and the call order.
"""
MULT = 0x6C078965


class GameRng:
    def __init__(self, state=0x773BCE02):               # the default is the state water.py's recorded draws start from
        self.state = state & 0xFFFFFFFF

    def seed(self, s):
        self.state = s & 0xFFFFFFFF

    def next(self):
        self.state = (self.state * MULT + 7) & 0xFFFFFFFF
        s = self.state
        return ((s >> 16) & 0xFFFF) | ((s & 0x7FFF) << 16)

    # random.Random-like helpers used by the ported actors (the game masks the result: rand & 3, rand & 0xff ...)
    def randrange(self, n):
        return self.next() % n if n & (n - 1) else self.next() & (n - 1)

    def choice(self, seq):
        return seq[self.randrange(len(seq))]
