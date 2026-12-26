#!/usr/bin/env python3
"""game_trace.py - game-logic golden traces from coropata.exe.

Runs the exe's own running-scene frame in the emulator, with the game logic
on and rendering/sound stubbed out:

    0x405f80  listener reset, b2World::Step(1/30 s, 5), contact dispatch
    0x49b310[cond]  the stage's clear test (cond == stage id)
    0x45be90  task tree: every part's frame function, then the part manager
    0x45bf50  delete the tasks the manager unlinked (bodies destroyed)

The stage is set up like the Play button does (b2exe.spawn_stage), with
Himawari's mood/stamina taken from the stage's first two info words.

Output, one line per step (tests/data/game/*.gtrace, read by
tests/test_game.c):

    g <step> <digest> <nbodies> <himawari state> <clear> <c0> .. <c15>

digest = 64-bit FNV-1a over, for every body in world-list order (newest
first): sweep.c.x, sweep.c.y, sweep.a, linearVelocity.x/y, angularVelocity,
flags & 0xa (frozen, sleeping), as 32-bit little-endian words.
c0..c15 are the game event counters at 0x4bc3c0.

usage: game_trace.py STAGE STEPS [OUT]      (COROPATA_EXE, CORO_STAGE_DIR)
       game_trace.py --dump STAGE STEP      print every body at that step
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 're'))
import b2exe
from b2exe import Exe, load_stage, spawn_stage, TASK_INIT, RECORD_RESET, GAME_CREATE_WORLD, \
    WORLD_PTR, W_GROUND
from emu import Emu

STUBS = [0x461380, 0x45b950, 0x470500, 0x470710, 0x470750, 0x4704e0,  # draw / sound
         0x458d10]  # GL line (ray debug draw)
FLAG_CMP = 0x2 | 0x8

class GameExe(Exe):
    def __init__(self):
        e = self.e = Emu()
        e.run_static_inits()
        e.call(0x466520)              # sprite pool
        e.call(0x461aa0)              # animation totals
        self.dummy = e.malloc(0x4000)
        e.call(TASK_INIT)
        e.call(RECORD_RESET)
        e.call(GAME_CREATE_WORLD)
        self.world = e.rd32(WORLD_PTR)
        self.ground = e.rd32(self.world + W_GROUND)
        self.listener = 'game'
        self.scratch = e.malloc(0x400)
        self.rec = None
        for a in STUBS:
            e.hook_func(a, lambda em: (0, 0))

def stage_path(n):
    d = os.environ.get('CORO_STAGE_DIR')
    if not d:
        sys.exit('set CORO_STAGE_DIR to the extracted data/stage directory')
    return os.path.join(d, 'stagedata%03d.dat' % n)

def setup(n, log=lambda *a: None):
    x = GameExe()
    e = x.e
    path = stage_path(n)
    objs = load_stage(path)
    raw = open(path, 'rb').read()
    ii = struct.unpack_from('<I', raw, 0)[0]
    mood, energy = struct.unpack_from('<ii', raw, 0x20 + ii * 4)
    e.uc.mem_write(0x4b170c, struct.pack('<H', mood & 0xffff))
    e.uc.mem_write(0x4b16ec, struct.pack('<H', energy & 0xffff))
    spawn_stage(x, objs, log)
    e.uc.mem_write(0x4bc528, struct.pack('<H', n))
    e.wr32(0x4b19dc, 4)               # mode: running
    e.call(0x436a90)                  # reset counters
    return x

def frame(x, n):
    e = x.e
    e.call(0x405f80, maxins=0)
    c = e.call(e.rd32(0x49b310 + 4 * n))
    e.call(0x45be90, maxins=0)
    e.call(0x45bf50, maxins=0)
    return c & 0xff

def digest(x):
    h = 0xcbf29ce484222325
    def word(v):
        nonlocal h
        for k in range(4):
            h ^= (v >> (8 * k)) & 0xff
            h = (h * 0x100000001b3) & 0xffffffffffffffff
    bs = x.bodies()
    for b in bs:
        st = x.body_state(b)
        for v in (st['cx'], st['cy'], st['a'], st['vx'], st['vy'], st['w'], st['flags'] & FLAG_CMP):
            word(v & 0xffffffff)
    return h, len(bs)

def counters(e):
    return [struct.unpack('<h', bytes(e.uc.mem_read(0x4bc3c0 + 2 * k, 2)))[0] for k in range(16)]

def run(n, steps, out):
    x = setup(n)
    e = x.e
    out.write('# game trace: stagedata%03d.dat, %d steps (tools/golden/game_trace.py)\n' % (n, steps))
    out.write('stage %d\nsteps %d\n' % (n, steps))
    cleared = 0
    for i in range(1, steps + 1):
        c = frame(x, n)
        if c and not cleared:
            cleared = i
        h, nb = digest(x)
        st = e.rd32(0x4b1728)
        out.write('g %d %016x %d %d %d %s\n' % (i, h, nb, st, cleared,
                                                ' '.join(str(v) for v in counters(e))))
    out.write('end\n')

def dump(n, step):
    x = setup(n)
    for i in range(1, step + 1):
        frame(x, n)
    for k, b in enumerate(x.bodies()):
        st = x.body_state(b)
        print('b %d %d %d %d %d %d %d %d' % (k, st['cx'], st['cy'], st['a'], st['vx'], st['vy'],
                                             st['w'], st['flags'] & FLAG_CMP))
    e = x.e
    print('hima state %#x t %d air %d mood %d energy %d' % (
        e.rd32(0x4b1728), struct.unpack('<i', bytes(e.uc.mem_read(0x4b1770, 4)))[0],
        struct.unpack('<i', bytes(e.uc.mem_read(0x4b1754, 4)))[0],
        struct.unpack('<h', bytes(e.uc.mem_read(0x4b17b0, 2)))[0],
        struct.unpack('<h', bytes(e.uc.mem_read(0x4b1784, 2)))[0]))

if __name__ == '__main__':
    a = sys.argv[1:]
    if a and a[0] == '--dump':
        dump(int(a[1]), int(a[2]))
    else:
        n, steps = int(a[0]), int(a[1])
        if len(a) > 2:
            with open(a[2], 'w') as f:
                run(n, steps, f)
        else:
            run(n, steps, sys.stdout)
