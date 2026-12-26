# Record how coropata.exe draws each part: creates the part in the emulated
# exe (with its real Box2D world), calls its draw callback and captures
#  - every call to the sprite-quad renderer 0x461380 (cell-level semantics)
#  - every glDrawElements with transformed vertices (catches non-sprite draws)
# Output: JSON on stdout or to argv[1].
import sys, os, struct, json, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glemu import *

DATA = os.environ.get('COROPATA_EXTRACTED', __import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', '..', 'gamedata/extracted'))
STAGES = os.path.join(DATA, '00/data/stage')

CREATE_BODY = 0x44dd50
SPRITE_QUAD = 0x461380
TEXMGR = 0x4bb4c8
TEXNAMES = 0x4aef20
NTEX = 105

def s32(v): return v - (1 << 32) if v & 0x80000000 else v

def tex_sizes():
    sizes = {}
    for f in glob.glob(os.path.join(DATA, '*/tex/*.img')):
        d = open(f, 'rb').read(32)
        sizes.setdefault(os.path.basename(f).lower(), struct.unpack_from('<II', d, 12))
    return sizes

def cstr(e, a):
    b = bytes(e.uc.mem_read(a, 96)); return b[:b.index(0)].decode('latin1')

class SpriteRec:
    def __init__(self):
        e = GLEmu(); self.e = e
        e.run_static_inits()
        e.call(0x466520)            # sprite pool init
        e.call(0x461aa0)            # anim durations / loop flags
        e.call(0x405d50)            # Box2D world
        self.world = e.rd32(0x4b153c)
        sizes = tex_sizes()
        self.texname = []
        for i in range(NTEX):
            n = cstr(e, e.rd32(TEXNAMES + 4 * i))
            self.texname.append(n)
            w, h = sizes.get(os.path.basename(n).lower(), (0, 0))
            base = TEXMGR + i * 0x14
            e.wr32(base, 1000 + i); e.wr32(base + 4, w); e.wr32(base + 8, h)
        e.wr32(0x4bb208, 640); e.wr32(0x4bb20c, 480)
        e.wr32(0x4b196c, 0x1000)    # zoom 1.0
        e.wr32(0x4b1968, 0); e.wr32(0x4b1964, 0)
        e.wr32(0x4b16dc, 0x1000)    # anim dt
        self.quads = []
        uc = e.uc
        def sp(i): return e.rd32(uc.reg_read(UC_X86_REG_ESP) + 4 + 4 * i)
        def quad_hook(uc, a, s, ud):
            if a != SPRITE_QUAD: return
            args = [s32(sp(i)) for i in range(13)]
            k = ['tex', 'sx', 'sy', 'ox', 'oy', 'u', 'v', 'w', 'h', 'angle', 'scx', 'scy', 'flip']
            d = dict(zip(k, args)); d['angle'] &= 0xffff; d['ndraw'] = len(e.draws)
            self.quads.append(d)
        uc.hook_add(UC_HOOK_CODE, quad_hook, begin=SPRITE_QUAD, end=SPRITE_QUAD)
        self.bodies = []
        self._pending_ret = set()
        def body_hook(uc, a, s, ud):
            if a == CREATE_BODY:
                ret = e.rd32(uc.reg_read(UC_X86_REG_ESP))
                if ret not in self._pending_ret:
                    self._pending_ret.add(ret)
                    def ret_hook(uc, a2, s2, ud2, ret=ret):
                        if a2 == ret and self._expect:
                            self._expect -= 1
                            self.bodies.append(uc.reg_read(UC_X86_REG_EAX))
                    uc.hook_add(UC_HOOK_CODE, ret_hook, begin=ret, end=ret)
                self._expect += 1
        self._expect = 0
        uc.hook_add(UC_HOOK_CODE, body_hook, begin=CREATE_BODY, end=CREATE_BODY)
        # render-list insert: make it a no-op (we call draw directly)
        e.hook_func(0x45b950, lambda em: (0, 0))
        self.sounds = 0

    def make(self, t, x, y, ang, flags, param, param2=0):
        e = self.e
        desc = 0x49a4f8 + t * 0x2c
        task = e.rd32(desc)
        obj = e.malloc(0x400)
        rec = e.malloc(0x20)
        for i, v in enumerate([t, x, y, ang, flags, param, param2]): e.wr32(rec + 4 * i, v)
        e.wr32(obj + 0x48, rec)
        e.call(task, [obj])
        self.edit_draw = e.rd32(obj + 0x44)
        cb = e.rd32(obj + 0x5c)
        if cb:
            e.call(cb, [obj, x, y, ang, flags])
        return obj

    def bodies_of(self, obj):
        """List of b2Body* the world holds (in creation order) and their xforms."""
        e = self.e
        out = []
        b = e.rd32(self.world + 0x38) if False else None
        return out

    def draw(self, obj, fn_off=0x44):
        e = self.e
        self.quads = []; e.draws = []
        fn = e.rd32(obj + fn_off)
        e.mv = ident(); e.stack = []
        e.call(fn, [obj])
        return self.quads, e.draws

def stage_instances():
    inst = {}
    for f in sorted(glob.glob(os.path.join(STAGES, 'stagedata*.dat'))):
        d = open(f, 'rb').read(); c = struct.unpack_from('<I', d, 8)[0]; pc = 0x20 + c * 4
        cnt = struct.unpack_from('<I', d, pc)[0]
        for i in range(cnt):
            t, x, y, ang, fl, par, p2 = struct.unpack_from('<IiiIIII', d, pc + 4 + 28 * i)
            inst.setdefault(t, []).append((x, y, ang & 0xffff, fl, par, p2, os.path.basename(f)))
    return inst

if __name__ == '__main__':
    types = [int(a) for a in sys.argv[1:]] or list(range(80))
    for t in types:
        r = SpriteRec()
        # place at a round position with angle 0 so offsets are easy to read
        obj = r.make(t, 0x80000, 0x60000, 0, 0, 0)
        try:
            q, d = r.draw(obj)
        except Exception as ex:
            print(t, 'draw fail', ex, hex(r.e.uc.reg_read(UC_X86_REG_EIP))); continue
        print(t, 'draw=%x' % r.e.rd32(obj + 0x44), 'quads', q, 'ndraws', len(d))

def overview():
    inst = stage_instances()
    for t in range(80):
        x, y, a, fl, p, p2, f = inst.get(t, [(0x80000, 0x60000, 0, 0, 0, 0, '-')])[0]
        r = SpriteRec()
        try:
            obj = r.make(t, x, y, a, fl & ~1, p, p2)
        except Exception as ex:
            print(t, 'make fail', ex, hex(r.e.uc.reg_read(UC_X86_REG_EIP))); continue
        try:
            q, d = r.draw(obj)
        except Exception as ex:
            print(t, 'draw fail', ex, hex(r.e.uc.reg_read(UC_X86_REG_EIP))); continue
        print(t, f, 'p=%x' % p, 'bodies', len(r.bodies), 'draw=%x edit=%x' % (r.e.rd32(obj + 0x44), r.edit_draw),
              'quads', len(q), 'gl', len(d), [(qq['tex'], qq['u'], qq['v'], qq['w'], qq['h']) for qq in q][:6],
              [ (dd['mode'], dd['tex'], len(dd['verts'])) for dd in d if dd['tex'] < 1000 or dd['mode'] != 6][:4])

# ---- per-body attribution -------------------------------------------------
def body_xf(e, b):
    return s32(e.rd32(b + 4)), s32(e.rd32(b + 8)), s32(e.rd32(b + 0x38))

def set_xf(r, b, x, y, a):
    e = r.e
    p = e.malloc(8); e.wr32(p, x); e.wr32(p + 4, y)
    e.call(0x44bf90, [p, a], this=b)

import math
def analyse(t, x=0x80000, y=0x60000, ang=0, flags=0, param=0, param2=0):
    r = SpriteRec()
    obj = r.make(t, x, y, ang, flags, param, param2)
    base, gl = r.draw(obj)
    bodies = list(r.bodies)
    xf0 = [body_xf(r.e, b) for b in bodies]
    res = dict(type=t, draw=r.e.rd32(obj + 0x44), bodies=[dict(x=a, y=b_, a=c) for a, b_, c in xf0], quads=[])
    # perturbation runs
    moved = []
    rot = []
    TH = 0x8000  # 0.5 rad
    for k, b in enumerate(bodies):
        bx, by, ba = xf0[k]
        set_xf(r, b, bx + 0x100000, by + 0x80000, ba)   # +16 px x, +8 px y  (0x10000 = 1px*16? see note)
        q1, _ = r.draw(obj)
        set_xf(r, b, bx, by, ba + TH)
        q2, _ = r.draw(obj)
        set_xf(r, b, bx, by, ba + 0x50)   # tiny angle: tests right-angle snapping
        q3, _ = r.draw(obj)
        set_xf(r, b, bx, by, ba)
        moved.append(q1); rot.append((q2, q3))
    for i, q in enumerate(base):
        d = dict((k_, q[k_]) for k_ in ('tex', 'u', 'v', 'w', 'h', 'ox', 'oy', 'flip', 'angle', 'scx', 'scy'))
        d['sx'], d['sy'] = q['sx'], q['sy']
        owner = []
        for k in range(len(bodies)):
            q1 = moved[k][i] if i < len(moved[k]) else None
            if q1 and (q1['sx'], q1['sy']) != (q['sx'], q['sy']): owner.append(k)
        d['owners'] = owner
        if owner:
            k = owner[0]
            bx, by, ba = xf0[k]
            # position offset in body frame (fx32 px == 16.16 m raw)
            th = ba / 65536.0
            dx, dy = q['sx'] - bx, q['sy'] - by
            d['local'] = (round(( math.cos(th)*dx + math.sin(th)*dy) / 4096.0, 3),
                          round((-math.sin(th)*dx + math.cos(th)*dy) / 4096.0, 3))
            q2, q3 = rot[k][0][i], rot[k][1][i]
            dq = (q2['angle'] - q['angle']) & 0xffff
            exp = int(round(TH / 65536.0 / (2*math.pi) * 65536)) & 0xffff
            d['rotates'] = abs(((dq - exp + 0x8000) & 0xffff) - 0x8000) < 8
            d['snaps'] = d['rotates'] and q3['angle'] == q['angle']
            # does position follow rotation (offset rigid in body frame)?
            th2 = (ba + TH) / 65536.0
            dx2, dy2 = q2['sx'] - bx, q2['sy'] - by
            l2 = (( math.cos(th2)*dx2 + math.sin(th2)*dy2) / 4096.0, (-math.sin(th2)*dx2 + math.cos(th2)*dy2) / 4096.0)
            d['rigid'] = abs(l2[0] - d['local'][0]) < 0.6 and abs(l2[1] - d['local'][1]) < 0.6
        res['quads'].append(d)
    res['gl'] = [dict(mode=g['mode'], tex=g['tex'] - 1000, verts=[(round(a, 2), round(b_, 2)) for a, b_ in g['verts']],
                      tc=[(round(a, 4), round(b_, 4)) for a, b_ in g['tc']], color=g['color']) for g in gl]
    return res
