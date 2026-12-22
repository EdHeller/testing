#!/usr/bin/env python3
"""walk_rule_fit [STATE_BASE] [N]: compare rspc.engine.actor_move.move with the game's own walk routine (0x02032474 through the exact lifter, tools/walk_oracle.py) on N random
(position, direction) samples, on the real terrain of the RAM image (see walk_oracle.dump) and on random terrain (every byte value, random patterns). Prints the number of differences."""
import os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from walk_oracle import WalkOracle
from rspc.engine.actor_move import move


def main(base, n=1500, seed=1):
    o = WalkOracle(base)
    m = o.rt.mem
    t = m.r32(0x213B01C); h = m.r32(t); W = m.r16(h); H = m.r16(h + 2); P8 = m.r32(t + 8)
    real = bytes(m.r8(P8 + i) for i in range(W * H))
    rnd = random.Random(seed)
    out = {}
    for name in ("real", "random"):
        bad = 0
        grid = real
        for i in range(n):
            if name == "random" and i % 25 == 0:
                grid = bytes(rnd.choice((0, 0, 0, 1, 2, 3, 8, 10, 16, 17, 0x1a, 0x40, 255)) if rnd.random() < 0.5 else 0 for _ in range(W * H))
                # long runs so walls are not salt and pepper
                grid = bytes(grid[(j // 3) * 3 % len(grid)] for j in range(len(grid)))
            x = round(rnd.uniform(24, W * 8 - 24) * 256) / 256
            y = round(rnd.uniform(24, H * 8 - 24) * 256) / 256
            d = rnd.randrange(8)
            o.reset(); mm = o.rt.mem
            for j, v in enumerate(grid):
                mm.w8(P8 + j, v)
            ox, oy = o.step(x, y, d, fresh=False)
            at = lambda cx, cy: grid[cy * W + cx] if 0 <= cx < W and 0 <= cy < H else 255
            px, py = move(x, y, d, at)
            if abs(px - ox) > 0.02 or abs(py - oy) > 0.02:
                bad += 1
                if bad <= 3:
                    print(name, "diff dir", d, "at", (x, y), "game", (round(ox - x, 3), round(oy - y, 3)), "port", (round(px - x, 3), round(py - y, 3)))
        out[name] = bad
        print(name, "terrain:", bad, "differences in", n)
    return out


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 1500)
