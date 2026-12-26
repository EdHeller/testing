# rec2.py - run a part's create callback inside coropata.exe (Unicorn) and
# record every Box2D call it makes, with the def structs decoded, plus the
# resulting body/shape/joint state read back from emulated memory.
#
# The game's own flow (see docs/PARTS.md): a placed part is a task object
# whose descriptor task fn (0x49a4f8 + type*0x2c, word 0) initialises the
# object; obj+0x48 points at the placement slot
# {type, x, y, angle(u16), flags, param, p2}; when play starts 0x441470
# calls obj+0x5c = create(obj, x, y, angle, flags). Parametric parts read
# their param from obj+0xa0 (strips/walls/67/68) or obj+0x78 (iron ball,
# board & string), which the part's editor-time draw fn copies from slot+0x14.
import struct, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from emu import Emu, RET_MAGIC
from unicorn import *
from unicorn.x86_const import *
import rx

CREATE_BODY = 0x44dd50; CREATE_BODY_RET = 0x44de01
CREATE_SHAPE = 0x44bbb0; CREATE_SHAPE_RET = 0x44bc48
CREATE_JOINT = 0x44dfc0; CREATE_JOINT_RET = 0x44e15e
SET_MASS_SHAPES = 0x44bd00; SET_XFORM = 0x44bf90; SET_USERDATA = 0x40fd40
DESTROY_BODY = 0x44de10
WORLD_GLOBAL = 0x4b153c
DESC = 0x49a4f8

def s32(v):
    v &= 0xffffffff
    return v - (1 << 32) if v & 0x80000000 else v

# editor-time init fns (obj+0x34 before create) that copy slot+0x14 -> obj field
PARAM_FIELD = {0x4134a0: 0xa0, 0x420a10: 0xa0, 0x4290a0: 0xa0, 0x421ad0: 0x78}

class Rec2:
    def __init__(self):
        e = Emu(); e.run_static_inits(); self.e = e
        e.call(0x405d50)  # the game's world creation
        self.world = e.rd32(WORLD_GLOBAL)
        self.ground = e.rd32(self.world + 0x19254)   # m_groundBody
        uc = e.uc
        self.log = []
        self.bodies = []; self.shapes = []; self.joints = []
        self.pending = None
        def entry(addr, fn):
            def h(uc, a, s, ud):
                if a == addr: fn()
            uc.hook_add(UC_HOOK_CODE, h, begin=addr, end=addr)
        self.sp = lambda i: e.rd32(uc.reg_read(UC_X86_REG_ESP) + 4 + 4 * i)
        self.ecx = lambda: uc.reg_read(UC_X86_REG_ECX)
        self.eax = lambda: uc.reg_read(UC_X86_REG_EAX)
        self.depth = 0   # only record calls made by the part code itself
        def on_body():
            if self.depth: return
            self.log.append(['body', self.body_def(self.sp(0))]); self.depth += 1
        def on_body_ret():
            if self.depth == 1 and self.log and self.log[-1][0] == 'body' and len(self.log[-1]) == 2:
                self.bodies.append(self.eax()); self.log[-1].append(len(self.bodies) - 1); self.depth = 0
        def on_shape():
            if self.depth: return
            self.log.append(['shape', self.bidx(self.ecx()), self.shape_def(self.sp(0))]); self.depth += 1
        def on_shape_ret():
            if self.depth == 1 and self.log[-1][0] == 'shape' and len(self.log[-1]) == 3:
                self.shapes.append((self.eax(), self.log[-1][1])); self.log[-1].append(len(self.shapes) - 1); self.depth = 0
        def on_joint():
            if self.depth: return
            self.log.append(['joint', self.joint_def(self.sp(0))]); self.depth += 1
        def on_joint_ret():
            if self.depth == 1 and self.log[-1][0] == 'joint' and len(self.log[-1]) == 2:
                self.joints.append(self.eax()); self.log[-1].append(len(self.joints) - 1); self.depth = 0
        entry(CREATE_BODY, on_body); entry(CREATE_BODY_RET, on_body_ret)
        entry(CREATE_SHAPE, on_shape); entry(CREATE_SHAPE_RET, on_shape_ret)
        entry(CREATE_JOINT, on_joint); entry(CREATE_JOINT_RET, on_joint_ret)
        entry(SET_MASS_SHAPES, lambda: self.depth or self.log.append(['mass', self.bidx(self.ecx())]))
        entry(SET_XFORM, lambda: self.depth or self.log.append(['xform', self.bidx(self.ecx()),
                                                      [s32(x) for x in self.rd(self.sp(0), 8)], s32(self.sp(1))]))
        entry(SET_USERDATA, lambda: self.depth or self.log.append(['userdata', self.bidx(self.ecx())]))
        entry(DESTROY_BODY, lambda: self.depth or self.log.append(['destroy', self.bidx(self.sp(0))]))
        # sprite / graphics entry points: return a dummy object
        self.dummy = e.malloc(0x4000)
        for a in (0x466570, 0x466670, 0x466630):
            e.hook_func(a, lambda em: (self.dummy, 0))
        self.cbret = None

    # ---- memory helpers
    def rd(self, a, n):
        return list(struct.unpack('<%dI' % (n // 4), bytes(self.e.uc.mem_read(a, n))))
    def i32(self, a): return s32(self.e.rd32(a))
    def u16(self, a): return struct.unpack('<H', bytes(self.e.uc.mem_read(a, 2)))[0]
    def s16(self, a): return struct.unpack('<h', bytes(self.e.uc.mem_read(a, 2)))[0]
    def u8(self, a): return self.e.uc.mem_read(a, 1)[0]
    def vec(self, a): return [self.i32(a), self.i32(a + 4)]
    def bidx(self, p):
        if p == self.ground: return -1
        if p in self.bodies: return self.bodies.index(p)
        if p == 0: return None
        return 'unk:%x' % p

    # ---- def decoders (Box2D 2.0.1 layouts, 32-bit MSVC)
    def body_def(self, a):
        return dict(mass=self.i32(a), center=self.vec(a + 4), I=self.i32(a + 0xc),
                    userData=self.e.rd32(a + 0x10), position=self.vec(a + 0x14), angle=self.i32(a + 0x1c),
                    linearDamping=self.i32(a + 0x20), angularDamping=self.i32(a + 0x24),
                    allowSleep=self.u8(a + 0x28), isSleeping=self.u8(a + 0x29),
                    fixedRotation=self.u8(a + 0x2a), isBullet=self.u8(a + 0x2b))
    def shape_def(self, a):
        d = dict(type=self.i32(a + 4), userData=self.e.rd32(a + 8), friction=self.i32(a + 0xc),
                 restitution=self.i32(a + 0x10), density=self.i32(a + 0x14), isSensor=self.u8(a + 0x18),
                 category=self.u16(a + 0x1a), mask=self.u16(a + 0x1c), group=self.s16(a + 0x1e))
        if d['type'] == 0:
            d.update(localPosition=self.vec(a + 0x20), radius=self.i32(a + 0x28))
        else:
            n = self.i32(a + 0x60)
            d.update(vertexCount=n, vertices=[self.vec(a + 0x20 + 8 * i) for i in range(max(0, min(n, 8)))])
        return d
    def joint_def(self, a):
        t = self.i32(a)
        d = dict(type=t, userData=self.e.rd32(a + 4), body1=self.bidx(self.e.rd32(a + 8)),
                 body2=self.bidx(self.e.rd32(a + 0xc)), collideConnected=self.u8(a + 0x10))
        if t == 1:
            d.update(localAnchor1=self.vec(a + 0x14), localAnchor2=self.vec(a + 0x1c), referenceAngle=self.i32(a + 0x24),
                     enableLimit=self.u8(a + 0x28), lowerAngle=self.i32(a + 0x2c), upperAngle=self.i32(a + 0x30),
                     enableMotor=self.u8(a + 0x34), motorSpeed=self.i32(a + 0x38), maxMotorTorque=self.i32(a + 0x3c))
        elif t == 2:
            d.update(localAnchor1=self.vec(a + 0x14), localAnchor2=self.vec(a + 0x1c), localAxis1=self.vec(a + 0x24),
                     referenceAngle=self.i32(a + 0x2c), enableLimit=self.u8(a + 0x30), lowerTranslation=self.i32(a + 0x34),
                     upperTranslation=self.i32(a + 0x38), enableMotor=self.u8(a + 0x3c), maxMotorForce=self.i32(a + 0x40),
                     motorSpeed=self.i32(a + 0x44))
        elif t == 3:
            d.update(localAnchor1=self.vec(a + 0x14), localAnchor2=self.vec(a + 0x1c), length=self.i32(a + 0x24),
                     frequencyHz=self.i32(a + 0x28), dampingRatio=self.i32(a + 0x2c))
        elif t == 4:
            d.update(groundAnchor1=self.vec(a + 0x14), groundAnchor2=self.vec(a + 0x1c), localAnchor1=self.vec(a + 0x24),
                     localAnchor2=self.vec(a + 0x2c), length1=self.i32(a + 0x34), maxLength1=self.i32(a + 0x38),
                     length2=self.i32(a + 0x3c), maxLength2=self.i32(a + 0x40), ratio=self.i32(a + 0x44))
        else:
            d['raw'] = [s32(x) for x in self.rd(a + 0x14, 0x40)]
        return d

    # ---- state readback (b2Body / b2Shape / b2Joint members, 2.0.1)
    def body_state(self, b):
        return dict(flags=self.u16(b), type=self.s16(b + 2), position=self.vec(b + 4),
                    R=[self.i32(b + 0xc), self.i32(b + 0x10), self.i32(b + 0x14), self.i32(b + 0x18)],
                    localCenter=self.vec(b + 0x1c), c0=self.vec(b + 0x24), c=self.vec(b + 0x2c),
                    a0=self.i32(b + 0x34), a=self.i32(b + 0x38), t0=self.i32(b + 0x3c),
                    linearVelocity=self.vec(b + 0x40), angularVelocity=self.i32(b + 0x48),
                    shapeCount=self.i32(b + 0x68), mass=self.i32(b + 0x74), invMass=self.i32(b + 0x78),
                    I=self.i32(b + 0x7c), invI=self.i32(b + 0x80), linearDamping=self.i32(b + 0x84),
                    angularDamping=self.i32(b + 0x88), userDataSet=int(self.e.rd32(b + 0x90) != 0))
    def shape_state(self, s):
        # exe member order: vt, type, next, body, sweepRadius, density, friction,
        # restitution, proxyId(u16), filter(cat,mask,group), isSensor(+0x28), userData(+0x2c)
        d = dict(type=self.i32(s + 4), body=self.bidx(self.e.rd32(s + 0xc)), sweepRadius=self.i32(s + 0x10),
                 density=self.i32(s + 0x14), friction=self.i32(s + 0x18), restitution=self.i32(s + 0x1c),
                 category=self.u16(s + 0x22), mask=self.u16(s + 0x24), group=self.s16(s + 0x26),
                 isSensor=self.u8(s + 0x28), userDataSet=int(self.e.rd32(s + 0x2c) != 0))
        if d['type'] == 0:
            d.update(localPosition=self.vec(s + 0x30), radius=self.i32(s + 0x38))
        else:
            n = self.i32(s + 0x118)
            d.update(centroid=self.vec(s + 0x30), vertexCount=n,
                     vertices=[self.vec(s + 0x58 + 8 * i) for i in range(n)],
                     normals=[self.vec(s + 0x98 + 8 * i) for i in range(n)],
                     coreVertices=[self.vec(s + 0xd8 + 8 * i) for i in range(n)])
        return d
    def joint_state(self, j):
        e = self.e
        vt = e.rd32(j)
        buf = e.malloc(16)
        e.call(e.rd32(vt + 0), [buf], this=j); a1 = self.vec(buf)
        e.call(e.rd32(vt + 4), [buf], this=j); a2 = self.vec(buf)
        return dict(type=self.i32(j + 4), body1=self.bidx(e.rd32(j + 0x30)), body2=self.bidx(e.rd32(j + 0x34)),
                    collideConnected=self.u8(j + 0x44), anchor1=a1, anchor2=a2)

    # ---- run one part
    def make(self, t, x, y, ang, flags, param, p2=0):
        e = self.e
        task = e.rd32(DESC + t * 0x2c)
        obj = e.malloc(0x400)
        slot = e.malloc(0x20)
        for i, v in enumerate([t, x, y, ang & 0xffff, flags, param, p2]):
            e.wr32(slot + 4 * i, v)
        e.call(task, [obj])
        e.wr32(obj + 0x48, slot)
        init = e.rd32(obj + 0x34)
        if init in PARAM_FIELD:
            e.wr32(obj + PARAM_FIELD[init], param)
        cb = e.rd32(obj + 0x5c)
        self.log = []; self.bodies = []; self.shapes = []; self.joints = []; self.depth = 0
        if cb:
            e.call(cb, [obj, x, y, ang & 0xffff, flags])
        state = dict(bodies=[self.body_state(b) for b in self.bodies],
                     shapes=[self.shape_state(s) for s, _ in self.shapes],
                     joints=[self.joint_state(j) for j in self.joints])
        return dict(log=self.log, state=state)

def run(t, x, y, ang, flags, param):
    return Rec2().make(t, x, y, ang, flags, param)

if __name__ == '__main__':
    import json, time
    t0 = time.time()
    t = int(sys.argv[1]); args = [int(a, 0) for a in sys.argv[2:7]]
    r = run(t, *args)
    print(json.dumps(r, indent=1)[:6000])
    print('time', time.time() - t0, file=sys.stderr)
