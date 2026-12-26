"""Drive coropata.exe's own Box2D 2.0.1 (fixed-point) under Unicorn.

Used by make_trace.py to produce golden traces for tests/test_golden.c.
Addresses and struct layouts are documented in docs/PHYSICS.md.
"""
import os, sys, struct
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 're'))
from emu import Emu, RET_MAGIC
from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_ECX, UC_X86_REG_EIP

# ---- code addresses (coropata.exe, image base 0x400000) -------------------
B2_LO, B2_HI = 0x443200, 0x458d10       # Box2D code range (ends after b2RevoluteJoint)
REV_SET_MOTOR_SPEED = 0x458c30   # b2RevoluteJoint::SetMotorSpeed (out-of-line in the exe)
REV_SET_MAX_TORQUE = 0x458c50    # b2RevoluteJoint::SetMaxMotorTorque
WORLD_PTR = 0x4b153c                     # game's global b2World*
GAME_CREATE_WORLD = 0x405d50             # new b2World + SetContactListener(&g_listener)
LISTENER_RESET = 0x406560                # zeroes the listener's per-frame counters
WORLD_STEP = 0x44eef0                    # b2World::Step(dt, iterations)
CREATE_BODY = 0x44dd50                   # b2World::CreateBody(const b2BodyDef*)
DESTROY_BODY = 0x44de10                  # b2World::DestroyBody(b2Body*)
CREATE_JOINT = 0x44dfc0                  # b2World::CreateJoint(const b2JointDef*)
CREATE_SHAPE = 0x44bbb0                  # b2Body::CreateShape(b2ShapeDef*)
DESTROY_SHAPE = 0x44bc50                 # b2Body::DestroyShape(b2Shape*)
SET_MASS_FROM_SHAPES = 0x44bd00          # b2Body::SetMassFromShapes()
SET_XFORM = 0x44bf90                     # b2Body::SetXForm(const b2Vec2&, float32)
PRISMATIC_SET_LIMITS = 0x455fb0          # b2PrismaticJoint::SetLimits(lower, upper)
PRISMATIC_GET_TRANSLATION = 0x455f10     # b2PrismaticJoint::GetJointTranslation()
REV_GET_ANGLE = 0x458bf0                 # b2RevoluteJoint::GetJointAngle()
POLY_SET_AS_BOX = 0x449520               # b2PolygonDef::SetAsBox(hx, hy)
POLY_SET_AS_OBOX = 0x4495b0              # b2PolygonDef::SetAsBox(hx, hy, center, angle)
TASK_INIT = 0x45bb10                     # task system pools
RECORD_RESET = 0x4415b0                  # stage-object record table reset (type 0x51 = free)
SPAWN_RECORD = 0x441780                  # stage editor: spawn record + task for one object
TASK_LINK = 0x4410a0                     # add task to the play-start init list (sorted)
TASK_CREATE = 0x45be50
GFX_STUBS = (0x466570, 0x466670, 0x466630)  # sprite/graphics allocators -> dummy

# ---- b2World field offsets --------------------------------------------------
W_LOCK = 0x191d4
W_BODY_LIST = 0x19230
W_JOINT_LIST = 0x19234
W_BODY_COUNT = 0x1923c
W_CONTACT_COUNT = 0x19240
W_JOINT_COUNT = 0x19244
W_GROUND = 0x19254
W_FILTER = 0x19260
W_LISTENER = 0x19264
W_DEBUGDRAW = 0x19268

# ---- b2Body field offsets (sizeof 0x94) -------------------------------------
B_FLAGS, B_TYPE = 0x00, 0x02
B_POS, B_R = 0x04, 0x0c
B_LOCALCENTER, B_C0, B_C, B_A0, B_A, B_T0 = 0x1c, 0x24, 0x2c, 0x34, 0x38, 0x3c
B_LINVEL, B_ANGVEL, B_FORCE, B_TORQUE = 0x40, 0x48, 0x4c, 0x54
B_WORLD, B_PREV, B_NEXT, B_SHAPES, B_SHAPECOUNT = 0x58, 0x5c, 0x60, 0x64, 0x68
B_JOINTS, B_CONTACTS = 0x6c, 0x70
B_MASS, B_INVMASS, B_I, B_INVI = 0x74, 0x78, 0x7c, 0x80
B_LINDAMP, B_ANGDAMP, B_SLEEPTIME, B_USERDATA = 0x84, 0x88, 0x8c, 0x90
FLAG_FROZEN, FLAG_ISLAND, FLAG_SLEEP, FLAG_ALLOWSLEEP, FLAG_BULLET, FLAG_FIXEDROT = 2, 4, 8, 0x10, 0x20, 0x40

VT_POLYDEF, VT_CIRCLEDEF = 0x495520, 0x495530

DT, ITERS = 0x889, 5
AABB = (-0x1c0000, -0x1c0000, 0x380000, 0x380000)
GRAVITY = (0, 0x140000)

def s32(v):
    v &= 0xffffffff
    return v - (1 << 32) if v & 0x80000000 else v

def u32(v): return v & 0xffffffff


class Exe:
    """One emulated coropata.exe process with a game-style world."""

    def __init__(self, listener='game'):
        e = self.e = Emu()
        e.run_static_inits()
        self.dummy = e.malloc(0x4000)
        for a in GFX_STUBS:
            e.hook_func(a, lambda em: (self.dummy, 0))
        e.call(TASK_INIT)
        e.call(RECORD_RESET)
        e.call(GAME_CREATE_WORLD)
        self.world = e.rd32(WORLD_PTR)
        self.ground = e.rd32(self.world + W_GROUND)
        self.listener_ptr = e.rd32(self.world + W_LISTENER)
        self.filter_ptr = e.rd32(self.world + W_FILTER)
        self.debugdraw_ptr = e.rd32(self.world + W_DEBUGDRAW)
        if listener == 'none':
            e.wr32(self.world + W_LISTENER, 0)
        self.listener = listener
        self.scratch = e.malloc(0x400)
        self.rec = None

    # --- memory helpers ---
    def rd(self, a): return s32(self.e.rd32(a))
    def rdu16(self, a): return struct.unpack('<H', bytes(self.e.uc.mem_read(a, 2)))[0]
    def rds16(self, a): return struct.unpack('<h', bytes(self.e.uc.mem_read(a, 2)))[0]
    def rdu8(self, a): return self.e.uc.mem_read(a, 1)[0]
    def wr(self, a, v): self.e.wr32(a, u32(v))
    def wrb(self, a, v): self.e.uc.mem_write(a, bytes([v & 0xff]))
    def wrh(self, a, v): self.e.uc.mem_write(a, struct.pack('<H', v & 0xffff))
    def alloc(self, n): return self.e.malloc(n)

    def step(self, n=1):
        for _ in range(n):
            if self.listener == 'game':
                self.e.call(LISTENER_RESET)
            self.e.call(WORLD_STEP, [DT, ITERS], this=self.world, maxins=0)

    def bodies(self):
        """World body list, head first (most recently created first)."""
        out = []
        b = self.e.rd32(self.world + W_BODY_LIST)
        while b:
            out.append(b)
            b = self.e.rd32(b + B_NEXT)
        return out

    def body_state(self, b):
        r = self.rd
        flags = self.rdu16(b + B_FLAGS)
        return dict(px=r(b + B_POS), py=r(b + B_POS + 4), a=r(b + B_A),
                    vx=r(b + B_LINVEL), vy=r(b + B_LINVEL + 4), w=r(b + B_ANGVEL),
                    flags=flags, type=self.rdu16(b + B_TYPE),
                    cx=r(b + B_C), cy=r(b + B_C + 4), lcx=r(b + B_LOCALCENTER), lcy=r(b + B_LOCALCENTER + 4),
                    mass=r(b + B_MASS), I=r(b + B_I), invMass=r(b + B_INVMASS), invI=r(b + B_INVI),
                    c00=r(b + B_R), c01=r(b + B_R + 4))

    def contact_count(self): return self.rd(self.world + W_CONTACT_COUNT)

    # --- def writers (layouts of the 2.0.1 structs, 32-bit MSVC) ---
    def write_body_def(self, d):
        p = self.alloc(0x30)
        w = self.wr
        w(p + 0x00, d['mass']); w(p + 0x04, d['cx']); w(p + 0x08, d['cy']); w(p + 0x0c, d['I'])
        w(p + 0x10, 0)  # userData
        w(p + 0x14, d['px']); w(p + 0x18, d['py']); w(p + 0x1c, d['angle'])
        w(p + 0x20, d['linearDamping']); w(p + 0x24, d['angularDamping'])
        self.wrb(p + 0x28, d['allowSleep']); self.wrb(p + 0x29, d['isSleeping'])
        self.wrb(p + 0x2a, d['fixedRotation']); self.wrb(p + 0x2b, d['isBullet'])
        return p

    def write_shape_def(self, d):
        p = self.alloc(0x68)
        w = self.wr
        poly = d['kind'] == 'poly'
        w(p + 0x00, VT_POLYDEF if poly else VT_CIRCLEDEF)
        w(p + 0x04, 1 if poly else 0)
        w(p + 0x08, 0)
        w(p + 0x0c, d['friction']); w(p + 0x10, d['restitution']); w(p + 0x14, d['density'])
        self.wrb(p + 0x18, d['isSensor'])
        self.wrh(p + 0x1a, d['cat']); self.wrh(p + 0x1c, d['mask']); self.wrh(p + 0x1e, d['group'])
        if poly:
            for i, (x, y) in enumerate(d['verts']):
                w(p + 0x20 + 8 * i, x); w(p + 0x24 + 8 * i, y)
            w(p + 0x60, len(d['verts']))
        else:
            w(p + 0x20, d['lx']); w(p + 0x24, d['ly']); w(p + 0x28, d['radius'])
        return p

    def write_joint_def(self, d, body_ptr):
        p = self.alloc(0x50)
        w = self.wr
        t = d['type']
        w(p + 0x00, t); w(p + 0x04, 0)
        w(p + 0x08, body_ptr(d['b1'])); w(p + 0x0c, body_ptr(d['b2']))
        self.wrb(p + 0x10, d['collide'])
        for off, name in JOINT_FIELDS[t]:
            if name.startswith('?'):
                self.wrb(p + off, d[name[1:]])
            else:
                w(p + off, d[name])
        return p

    def oriented_box(self, hx, hy, cx, cy, angle):
        """Vertices exactly as the exe's b2PolygonDef::SetAsBox(hx,hy,center,angle) makes them."""
        p = self.alloc(0x68)
        c = self.alloc(8)
        self.wr(c, cx); self.wr(c + 4, cy)
        self.e.call(POLY_SET_AS_OBOX, [u32(hx), u32(hy), c, u32(angle)], this=p)
        n = self.rd(p + 0x60)
        return [(self.rd(p + 0x20 + 8 * i), self.rd(p + 0x24 + 8 * i)) for i in range(n)]


# (offset, field) per joint type; '?' prefix = bool byte
JOINT_FIELDS = {
    1: [(0x14, 'la1x'), (0x18, 'la1y'), (0x1c, 'la2x'), (0x20, 'la2y'), (0x24, 'refAngle'),
        (0x28, '?enableLimit'), (0x2c, 'lower'), (0x30, 'upper'), (0x34, '?enableMotor'),
        (0x38, 'motorSpeed'), (0x3c, 'maxMotorTorque')],
    2: [(0x14, 'la1x'), (0x18, 'la1y'), (0x1c, 'la2x'), (0x20, 'la2y'), (0x24, 'axx'), (0x28, 'axy'),
        (0x2c, 'refAngle'), (0x30, '?enableLimit'), (0x34, 'lower'), (0x38, 'upper'),
        (0x3c, '?enableMotor'), (0x40, 'maxMotorForce'), (0x44, 'motorSpeed')],
    3: [(0x14, 'la1x'), (0x18, 'la1y'), (0x1c, 'la2x'), (0x20, 'la2y'), (0x24, 'length'),
        (0x28, 'frequencyHz'), (0x2c, 'dampingRatio')],
    4: [(0x14, 'ga1x'), (0x18, 'ga1y'), (0x1c, 'ga2x'), (0x20, 'ga2y'), (0x24, 'la1x'), (0x28, 'la1y'),
        (0x2c, 'la2x'), (0x30, 'la2y'), (0x34, 'length1'), (0x38, 'maxLength1'), (0x3c, 'length2'),
        (0x40, 'maxLength2'), (0x44, 'ratio')],
    5: [(0x14, 'tx'), (0x18, 'ty'), (0x1c, 'maxForce'), (0x20, 'frequencyHz'), (0x24, 'dampingRatio'),
        (0x28, 'timeStep')],
}
JOINT_NAMES = {1: 'revolute', 2: 'prismatic', 3: 'distance', 4: 'pulley', 5: 'mouse'}


def read_body_def(x, p):
    r, b = x.rd, x.rdu8
    return dict(mass=r(p), cx=r(p + 4), cy=r(p + 8), I=r(p + 0xc), px=r(p + 0x14), py=r(p + 0x18),
                angle=r(p + 0x1c), linearDamping=r(p + 0x20), angularDamping=r(p + 0x24),
                allowSleep=b(p + 0x28), isSleeping=b(p + 0x29), fixedRotation=b(p + 0x2a), isBullet=b(p + 0x2b))

def read_shape_def(x, p):
    r = x.rd
    t = r(p + 4)
    d = dict(friction=r(p + 0xc), restitution=r(p + 0x10), density=r(p + 0x14), isSensor=x.rdu8(p + 0x18),
             cat=x.rdu16(p + 0x1a), mask=x.rdu16(p + 0x1c), group=x.rds16(p + 0x1e))
    if t == 1:
        n = r(p + 0x60)
        d.update(kind='poly', verts=[(r(p + 0x20 + 8 * i), r(p + 0x24 + 8 * i)) for i in range(n)])
    elif t == 0:
        d.update(kind='circle', lx=r(p + 0x20), ly=r(p + 0x24), radius=r(p + 0x28))
    else:
        raise ValueError('shape type %d' % t)
    return d

def read_joint_def(x, p):
    t = x.rd(p)
    d = dict(type=t, b1ptr=x.e.rd32(p + 8), b2ptr=x.e.rd32(p + 0xc), collide=x.rdu8(p + 0x10))
    if t not in JOINT_FIELDS:
        raise ValueError('joint type %d not supported' % t)
    for off, name in JOINT_FIELDS[t]:
        if name.startswith('?'):
            d[name[1:]] = x.rdu8(p + off)
        else:
            d[name] = x.rd(p + off)
    return d


class Recorder:
    """Logs every Box2D API call made from outside the Box2D code range.

    Results (new body/shape/joint pointers) are resolved lazily: a new body is
    the head of the world's body list, a new shape the head of its body's
    shape list, a new joint the head of the world's joint list."""

    def __init__(self, x):
        self.x = x
        self.ops = []
        self.body_idx = {x.ground: 0}
        self.nbodies = 1
        self.shape_idx = {}
        self.nshapes = 0
        self.joint_idx = {}
        self.njoints = 0
        self.pending = None
        self.unknown = []
        uc = x.e.uc
        for addr, fn in [(CREATE_BODY, self._create_body), (CREATE_SHAPE, self._create_shape),
                         (SET_MASS_FROM_SHAPES, self._mass_from_shapes), (SET_XFORM, self._set_xform),
                         (CREATE_JOINT, self._create_joint), (DESTROY_BODY, self._destroy_body),
                         (DESTROY_SHAPE, self._destroy_shape), (PRISMATIC_SET_LIMITS, self._set_limits),
                         (REV_SET_MOTOR_SPEED, self._motor_speed), (REV_SET_MAX_TORQUE, self._max_torque)]:
            uc.hook_add(UC_HOOK_CODE, self._wrap(addr, fn), begin=addr, end=addr)

    def _wrap(self, addr, fn):
        def h(uc, a, size, ud):
            if a != addr:
                return
            esp = uc.reg_read(UC_X86_REG_ESP)
            ret = self.x.e.rd32(esp)
            if B2_LO <= ret < B2_HI:
                return  # nested call inside Box2D
            self.finalize()
            args = [self.x.e.rd32(esp + 4 + 4 * i) for i in range(4)]
            fn(uc.reg_read(UC_X86_REG_ECX), args, ret)
        return h

    def bi(self, ptr):
        if ptr not in self.body_idx:
            raise KeyError('unknown body pointer %#x' % ptr)
        return self.body_idx[ptr]

    def finalize(self):
        p = self.pending
        self.pending = None
        if not p:
            return
        kind, op = p
        x = self.x
        if kind == 'body':
            b = x.e.rd32(x.world + W_BODY_LIST)
            self.body_idx[b] = op['idx']
            op['ptr'] = b
        elif kind == 'shape':
            body = op['bodyptr']
            s = x.e.rd32(body + B_SHAPES)
            self.shape_idx[s] = op['idx']
        elif kind == 'joint':
            j = x.e.rd32(x.world + W_JOINT_LIST)
            self.joint_idx[j] = op['idx']

    def _create_body(self, this, a, ret):
        op = dict(op='body', idx=self.nbodies, d=read_body_def(self.x, a[0]), caller=ret)
        self.nbodies += 1
        self.ops.append(op)
        self.pending = ('body', op)

    def _create_shape(self, this, a, ret):
        op = dict(op='shape', idx=self.nshapes, body=self.bi(this), bodyptr=this,
                  d=read_shape_def(self.x, a[0]), caller=ret)
        self.nshapes += 1
        self.ops.append(op)
        self.pending = ('shape', op)

    def _mass_from_shapes(self, this, a, ret):
        self.ops.append(dict(op='massfromshapes', body=self.bi(this), caller=ret))

    def _set_xform(self, this, a, ret):
        self.ops.append(dict(op='setxform', body=self.bi(this), px=self.x.rd(a[0]), py=self.x.rd(a[0] + 4),
                             angle=s32(a[1]), caller=ret))

    def _create_joint(self, this, a, ret):
        d = read_joint_def(self.x, a[0])
        d['b1'] = self.bi(d.pop('b1ptr'))
        d['b2'] = self.bi(d.pop('b2ptr'))
        op = dict(op='joint', idx=self.njoints, d=d, caller=ret)
        self.njoints += 1
        self.ops.append(op)
        self.pending = ('joint', op)

    def _destroy_body(self, this, a, ret):
        idx = self.bi(a[0])
        del self.body_idx[a[0]]
        self.ops.append(dict(op='destroybody', body=idx, caller=ret))

    def _destroy_shape(self, this, a, ret):
        self.ops.append(dict(op='destroyshape', body=self.bi(this), shape=self.shape_idx.pop(a[0]), caller=ret))

    def _set_limits(self, this, a, ret):
        self.ops.append(dict(op='setlimits', joint=self.joint_idx[this], lower=s32(a[0]), upper=s32(a[1]), caller=ret))

    def _motor_speed(self, this, a, ret):
        self.ops.append(dict(op='motorspeed', joint=self.joint_idx[this], v=s32(a[0]), caller=ret))

    def _max_torque(self, this, a, ret):
        self.ops.append(dict(op='maxmotortorque', joint=self.joint_idx[this], v=s32(a[0]), caller=ret))


def replay(x, ops):
    """Execute recorded/synthetic ops on an Exe through the exe's own API.
    Returns body pointer list indexed like the ops (0 = ground)."""
    bodies = {0: x.ground}
    shapes = {}
    joints = {}
    e = x.e
    for op in ops:
        k = op['op']
        if k == 'body':
            p = x.write_body_def(op['d'])
            b = e.call(CREATE_BODY, [p], this=x.world)
            assert b, 'CreateBody returned NULL'
            bodies[op['idx']] = b
        elif k == 'shape':
            p = x.write_shape_def(op['d'])
            s = e.call(CREATE_SHAPE, [p], this=bodies[op['body']])
            shapes[op['idx']] = s
        elif k == 'massfromshapes':
            e.call(SET_MASS_FROM_SHAPES, [], this=bodies[op['body']])
        elif k == 'setxform':
            v = x.alloc(8)
            x.wr(v, op['px']); x.wr(v + 4, op['py'])
            e.call(SET_XFORM, [v, u32(op['angle'])], this=bodies[op['body']])
        elif k == 'joint':
            p = x.write_joint_def(op['d'], lambda i: bodies[i])
            j = e.call(CREATE_JOINT, [p], this=x.world)
            joints[op['idx']] = j
        elif k == 'destroybody':
            e.call(DESTROY_BODY, [bodies.pop(op['body'])], this=x.world)
        elif k == 'destroyshape':
            e.call(DESTROY_SHAPE, [shapes.pop(op['shape'])], this=bodies[op['body']])
        elif k == 'setlimits':
            e.call(PRISMATIC_SET_LIMITS, [u32(op['lower']), u32(op['upper'])], this=joints[op['joint']])
        elif k == 'setvel':
            # b2Body::SetLinearVelocity / SetAngularVelocity are inline in
            # 2.0.1 (plain member stores, no wake-up): write the members.
            b = bodies[op['body']]
            x.wr(b + B_LINVEL, op['vx']); x.wr(b + B_LINVEL + 4, op['vy']); x.wr(b + B_ANGVEL, op['w'])
        elif k == 'motorspeed':
            e.call(REV_SET_MOTOR_SPEED, [u32(op['v'])], this=joints[op['joint']])
        elif k == 'maxmotortorque':
            e.call(REV_SET_MAX_TORQUE, [u32(op['v'])], this=joints[op['joint']])
        else:
            raise ValueError(k)
    x.replayed_joints = joints
    return bodies


def load_stage(path):
    d = open(path, 'rb').read()
    c = struct.unpack_from('<I', d, 8)[0]
    pc = 0x20 + c * 4
    cnt = struct.unpack_from('<I', d, pc)[0]
    objs = []
    for i in range(cnt):
        t, x, y, ang, fl, par, p2 = struct.unpack_from('<IiiIIII', d, pc + 4 + 28 * i)
        objs.append(dict(type=t, x=x, y=y, angle=ang & 0xffff, flags=fl, param=par, param2=p2))
    return objs


# per-frame (edit mode) task functions that copy record.param (+0x14) into the
# task before Play: length/size parameters of ground strips, walls, ropes...
EDIT_PARAM_FIELD = {0x4134a0: 0xa0, 0x420a10: 0xa0, 0x4290a0: 0xa0, 0x421ad0: 0x78}


def spawn_stage(x, objs, log=print):
    """Spawn a stage exactly like the game's Play button: records + tasks
    (0x441780 per object, as the stage loader 0x43b7c0 does), then the
    play-start init (0x441910 / 0x441470) which runs every object's physics
    creation callback in the init list's priority order. Re-implemented in
    Python only so that one crashing callback can be skipped and logged."""
    e = x.e
    for i, o in enumerate(objs):
        # a part the player placed goes through 0x43b8f0: flags as given,
        # param and param2 0, last argument 0 (the loader passes flags | 2, 1)
        placed = o.get('placed', False)
        r = e.call(SPAWN_RECORD, [o['type'], u32(o['x']), u32(o['y']), o['angle'],
                                  u32(o['flags'] if placed else o['flags'] | 2),
                                  0 if placed else u32(o['param']),
                                  0 if placed else o['param2'] & 0xff, 0 if placed else 1])
        if not r:
            log('  spawn record failed for object %d (type %d)' % (i, o['type']))
    # In the game the stage sits in the editor for at least one frame before
    # Play, and the task manager (0x45be90) calls every task's per-frame
    # function at task+0x34. Those functions mostly draw, but some first copy
    # record fields the create callbacks depend on. They cannot run here (no
    # graphics state), so their data effects are applied directly:
    for i in range(0x5f):
        t = e.rd32(0x4b1a8c + 32 * i)
        if not t:
            continue
        rec = e.rd32(t + 0x48)
        fn = e.rd32(t + 0x34)
        if fn in EDIT_PARAM_FIELD:            # task->field = record.param
            e.wr32(t + EDIT_PARAM_FIELD[fn], e.rd32(rec + 0x14))
        elif fn == 0x42c400:                  # type 0: start position globals
            e.wr32(0x4babb0, e.rd32(rec + 4))
            e.wr32(0x4babb4, e.rd32(rec + 8))
    # 0x441910
    e.uc.mem_write(0x4b17d4, struct.pack('<H', 1))
    for i in range(0x5f):
        t = e.rd32(0x4b1a8c + 32 * i)
        if t:
            e.call(TASK_LINK, [t])
            e.wr32(t + 0x6c, e.rd32(0x4b1a80 + 32 * i))
            e.uc.mem_write(t + 0x72, bytes(e.uc.mem_read(0x4b1a88 + 32 * i, 1)))
            e.wr32(0x4b1a8c + 32 * i, 0)
    # 0x441470
    e.wr32(0x4b2654, e.call(TASK_CREATE, [0x4412f0, 0, 0, 0x100000a, 0x48eee8]))
    order = []
    failed = []
    node = e.rd32(0x4b1a6c)
    while node:
        task = e.rd32(node)
        rec = e.rd32(task + 0x48)
        typ = s32(e.rd32(rec)) if rec else -1
        cb = e.rd32(task + 0x5c)
        try:
            e.call(cb, [task, e.rd32(rec + 4), e.rd32(rec + 8), x.rdu16(rec + 0xc), e.rd32(rec + 0x10)])
            order.append(typ)
        except Exception as ex:
            eip = e.uc.reg_read(UC_X86_REG_EIP)
            failed.append((typ, str(ex), eip))
            log('  init callback for type %d failed: %s at %#x' % (typ, ex, eip))
        e.wr32(task + 0x48, 0)
        node = e.rd32(node + 4)
    return order, failed
