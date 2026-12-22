#!/usr/bin/env python3
"""walk_oracle: run the game's own actor-move routine (ARM9 0x02032474: direction byte -> step vector -> terrain test -> slide / cancel; 20 callers, Rocket's is 0x0207fa1c) with the exact lifter
(rspc/arm/lift.py) on a RAM image, so any walking situation can be answered without the emulator. The image comes from a save state of the stage you care about
(`dump(state, base)` writes base.ram / base.dtcm: keep them OUTSIDE the project, they are game data).

    oracle = WalkOracle(base)           # reads base.ram / base.dtcm and the ROM's code
    x, y = oracle.step(x, y, direction)  # one walking frame from (x, y) with direction 0..7 (0 up, clockwise); positions in px
"""
import glob
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

ACTOR = 0x02143B20                       # Rocket's actor record (x +0, y +4, step +8 / +12, direction +31, speed multiplier +32; 24.8 fixed point)
WALK = 0x02032474
DIRS = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))


class WalkOracle:
    def __init__(self, base, rom_path=None, actor=ACTOR):
        from rspc import cli
        from rspc.arm.dis import Image
        from rspc.arm import lift as L
        rom = cli.open_rom(rom_path or glob.glob(os.path.join(HERE, "rom", "*.nds"))[0])
        self.img = Image(bytes(rom.arm9()))
        self.L = L
        self.ram = open(base + ".ram", "rb").read()
        self.dtcm = open(base + ".dtcm", "rb").read()
        self.actor = actor
        self.rt = L.Runtime(self.img, L.Mem(self.ram, self.dtcm))
        self.calls = 0

    def reset(self):
        self.rt.mem = self.L.Mem(self.ram, self.dtcm)

    def step(self, x, y, direction, speed=None, fresh=True):
        rt, m = self.rt, self.rt.mem
        if fresh:
            self.reset(); m = self.rt.mem
        a = self.actor
        m.w32(a, int(round(x * 256)) & 0xFFFFFFFF)
        m.w32(a + 4, int(round(y * 256)) & 0xFFFFFFFF)
        m.w8(a + 31, direction & 7)
        if speed is None:
            speed = m.r8(a + 32)
        else:
            m.w8(a + 32, speed)
        dx, dy = DIRS[direction & 7]
        vx, vy = dx * 64 * speed, dy * 64 * speed          # 0x02037984: 64 x speed per axis, x 8/10 (truncated towards 0) on diagonals
        if dx and dy:
            vx, vy = int(vx * 8 / 10), int(vy * 8 / 10)
        m.w32(a + 8, vx & 0xFFFFFFFF)
        m.w32(a + 12, vy & 0xFFFFFFFF)
        rt.R = [0] * 16
        rt.R[0], rt.R[1], rt.R[2], rt.R[3], rt.R[13], rt.R[14] = a, 0, 0x130, a, 0x027E3F00, 0x02000000
        rt.call(WALK)
        self.calls += 1
        sx = lambda v: v - (1 << 32) if v & 0x80000000 else v
        return sx(m.r32(a)) / 256.0, sx(m.r32(a + 4)) / 256.0


def dump(state, base):
    """Write base.ram / base.dtcm from a DeSmuME save state (needs the py-desmume venv)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import real_bot as R
    run = R.Real(os.environ["RSPC_ROM"], state)
    m = run.emu.memory.unsigned
    open(base + ".ram", "wb").write(bytes(m[0x02000000:0x02400000]))
    open(base + ".dtcm", "wb").write(bytes(m[0x027E0000:0x027E4000]))


if __name__ == "__main__":
    if sys.argv[1] == "dump":
        dump(sys.argv[2], sys.argv[3])
    else:
        o = WalkOracle(sys.argv[1])
        x, y, d = float(sys.argv[2]), float(sys.argv[3]), int(sys.argv[4])
        print(o.step(x, y, d))
