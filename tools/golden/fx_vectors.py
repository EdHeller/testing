#!/usr/bin/env python3
"""Generate tests/data/fx_vectors.txt by running coropata.exe's own
fixed-point primitives under Unicorn.

Each output line is:  <op> <inputs...> <outputs...>   (signed decimal)
  mul  a b  r          Fixed operator*       0x44d690 (cdecl)
  div  a b  r          Fixed operator/       0x406bc0 (cdecl, b != 0)
  sqrt a    r          Fixed sqrt            0x406bf0 (cdecl)
  rot  a    c s        b2Mat22::Set(angle)   0x415e10 (thiscall) -> col1 = (c, s)
  dsang u   r          inline DS-angle conversion ((int64)u * 0x3243f) >> 15
                       (emulated from the snippet at 0x410759..0x410778)
  dot  ax ay bx by r   game-modified b2Dot           0x41e010 (cdecl, 4 ints)
  cross ax ay bx by r  game-modified b2Cross(v,v)    0x40f970 (cdecl, 4 ints)
  len  x y  r          b2Vec2::Length                0x408970 (thiscall)
  norm x y  r nx ny    b2Vec2::Normalize             0x4089c0 (thiscall; returns
                       length, rewrites the vector)

usage: fx_vectors.py [out_path] [n_random]
"""
import os, sys, random, struct
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 're'))
from emu import Emu
from unicorn.x86_const import UC_X86_REG_EAX

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
out_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'tests', 'data', 'fx_vectors.txt')
NRAND = int(sys.argv[2]) if len(sys.argv) > 2 else 2500

def s32(v):
    v &= 0xffffffff
    return v - (1 << 32) if v & 0x80000000 else v

e = Emu()
e.run_static_inits()
scratch = e.malloc(64)

def mul(a, b): return s32(e.call(0x44d690, [a, b]))
def div(a, b): return s32(e.call(0x406bc0, [a, b]))
def sqrt(a): return s32(e.call(0x406bf0, [a]))
def rot(a):
    e.call(0x415e10, [a], this=scratch)
    c, s, nx, c2 = struct.unpack('<4i', bytes(e.uc.mem_read(scratch, 16)))
    assert nx == -s or (s == -0x80000000), (a, c, s, nx)
    assert c2 == c
    return c, s

# The DS-angle conversion is inlined in every part creator. Emulate the
# exact instruction sequence (movzx/cdq/push 0/push 0x3243f/__allmul/
# cl=15/__allshr) by assembling it into scratch memory.
snip = e.malloc(64)
code = bytes.fromhex(
    '8b442404'      # mov eax,[esp+4]
    '25ffff0000'    # and eax,0xffff
    '99'            # cdq
    '6a00'          # push 0
    '683f240300'    # push 0x3243f
    '52'            # push edx
    '50'            # push eax
)
# call rel32 __allmul (0x4734b0), mov cl,0xf, call __allshr (0x4735d0), ret
def rel(src, dst): return struct.pack('<i', dst - (src + 5))
base = snip
code += b'\xe8' + rel(base + len(code), 0x4734b0)
code += b'\xb1\x0f'
code += b'\xe8' + rel(base + len(code), 0x4735d0)
code += b'\xc3'
e.uc.mem_write(snip, code)
def dsang(u): return s32(e.call(snip, [u]))
def dot(ax, ay, bx, by): return s32(e.call(0x41e010, [ax, bx, ay, by]))
def cross(ax, ay, bx, by): return s32(e.call(0x40f970, [ax, by, ay, bx]))
vec = e.malloc(16)
def vlen(x, y):
    e.uc.mem_write(vec, struct.pack('<ii', x, y))
    return s32(e.call(0x408970, [], this=vec))
def vnorm(x, y):
    e.uc.mem_write(vec, struct.pack('<ii', x, y))
    r = s32(e.call(0x4089c0, [], this=vec, maxins=2_000_000))
    nx, ny = struct.unpack('<ii', bytes(e.uc.mem_read(vec, 8)))
    return r, nx, ny

rng = random.Random(0xC0A0)
def rnd_any(): return s32(rng.getrandbits(32))
def rnd_logu():
    # log-uniform magnitude 2^0 .. 2^31, random sign
    m = int(2 ** rng.uniform(0, 31))
    return -m if rng.random() < 0.5 else m
def rnd_phys():
    # typical physics magnitudes: |x| < 2^24 (256 m/s etc)
    return rng.randint(-(1 << 24), 1 << 24)
def rnd():
    r = rng.random()
    if r < 0.3: return rnd_any()
    if r < 0.7: return rnd_logu()
    return rnd_phys()

edges = [0, 1, -1, 2, -2, 0x7fff, 0x8000, 0x8001, -0x8000, -0x8001, 0xffff, 0x10000, -0x10000,
         0x10001, -0x10001, 0x20000, 0x7fffffff, -0x7fffffff, -0x80000000, 0x40000000, -0x40000000,
         0x3243f, 0x6487f, 0xc90fd, -0x3243f, 0x1921f, 0x889, 0x28f, 0xa3c, 0x8ef, 0x23bf, 0x140000]

lines = []
# mul / div
pairs = [(a, b) for a in edges for b in edges]
pairs += [(rnd(), rnd()) for _ in range(NRAND)]
for a, b in pairs:
    lines.append('mul %d %d %d' % (a, b, mul(a, b)))
for a, b in pairs:
    if b == 0: continue
    q = (a * 65536)
    # skip cases where the exe's 64-bit __alldiv would trap (none: |a<<16| < 2^47)
    lines.append('div %d %d %d' % (a, b, div(a, b)))
# sqrt
sq = list(edges) + [rnd() for _ in range(NRAND)] + [rng.randint(0, 1 << 20) for _ in range(2000)]
for a in sq:
    lines.append('sqrt %d %d' % (a, sqrt(a)))
# rotations: edges, every DS angle converted, random radians (incl. large)
angs = list(edges)
angs += [rng.randint(-0x80000, 0x80000) for _ in range(NRAND // 2)]
angs += [rnd() for _ in range(NRAND // 4)]
for a in angs:
    c, s = rot(a)
    lines.append('rot %d %d %d' % (a, c, s))
for u in list(range(0, 65536, 13)) + [0xffff, 0x4000, 0x8000, 0xc000]:
    r = dsang(u)
    lines.append('dsang %d %d' % (u, r))
    c, s = rot(r)
    lines.append('rot %d %d %d' % (r, c, s))
# dot / cross: physics magnitudes (unit normals, positions, velocities) + raw
def rv():
    r = rng.random()
    if r < 0.25: return rng.randint(-0x10000, 0x10000)        # unit-ish
    if r < 0.6: return rng.randint(-(1 << 22), 1 << 22)        # 64 m
    if r < 0.8: return rnd_logu()
    return rnd_any()
vedges = [0, 1, -1, 0x10000, -0x10000, 0x7fffffff, -0x80000000, 0x8000, -0x8000, 3, -3]
quads = [(a, b, c, d) for a in vedges for b in vedges[:4] for c in vedges for d in vedges[:4]]
quads += [(rv(), rv(), rv(), rv()) for _ in range(NRAND)]
for ax, ay, bx, by in quads:
    lines.append('dot %d %d %d %d %d' % (ax, ay, bx, by, dot(ax, ay, bx, by)))
    lines.append('cross %d %d %d %d %d' % (ax, ay, bx, by, cross(ax, ay, bx, by)))
# Length / Normalize: avoid magnitudes where x*x overflows int32 in Fixed
# (|v| > ~181 m) only partially -- include some to pin the wrap behaviour.
def rlv():
    r = rng.random()
    if r < 0.3: return rng.randint(-0x1000, 0x1000)            # tiny (shift branch)
    if r < 0.8: return rng.randint(-(1 << 22), 1 << 22)
    return rng.randint(-(1 << 24), 1 << 24)
lvs = [(x, y) for x in vedges[:6] + [5, -5, 0xfff, 0x1000, 0x100001] for y in [0, 1, -1, 4, 0x10000, 0xfff]]
lvs += [(rlv(), rlv()) for _ in range(NRAND)]
for x, y in lvs:
    lines.append('len %d %d %d' % (x, y, vlen(x, y)))
    r, nx, ny = vnorm(x, y)
    lines.append('norm %d %d %d %d %d' % (x, y, r, nx, ny))

os.makedirs(os.path.dirname(out_path), exist_ok=True)
with open(out_path, 'w') as f:
    f.write('# fixed-point vectors from coropata.exe (see tools/golden/fx_vectors.py)\n')
    f.write('\n'.join(lines) + '\n')
print('wrote', len(lines), 'vectors to', out_path)
