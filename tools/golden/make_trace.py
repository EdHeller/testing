#!/usr/bin/env python3
"""Generate golden physics traces from coropata.exe's own Box2D (Unicorn).

usage:
  make_trace.py stage N [--steps S] [--out FILE]     real stage N, spawned by
                                                      the game's own part code
  make_trace.py scene NAME [--steps S] [--out FILE]  synthetic scene (see SCENES;
                                                      randN = scene_random seed N)
  make_trace.py all                                   regenerate the default set
  make_trace.py allstages [--steps S] [--jobs J]      every stage as a digest trace
                                                      (tests/data/golden/stages/)
  make_trace.py check FIRST LAST                      spawn/replay self-check only
  --digest: per step only the contact count and a 64-bit hash of the body and
            joint state ('h' lines) instead of the full 'b'/'j' lines.

The trace holds (1) the exact Box2D API calls the exe made while building the
scene and (2) per-step body states, so tests/test_golden.c can replay the
calls through src/b2/b2.h and compare bit-exactly. Format: docs/PHYSICS.md.

Before stepping, the recorded calls are replayed in a *fresh* emulated exe and
its world memory is compared with the game-spawned one; the trace is only
written when they agree (so inline field writes the hooks cannot see would be
caught). The steps are then run on the replayed world.
"""
import os, sys, struct, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import b2exe
from b2exe import Exe, Recorder, replay, load_stage, spawn_stage, s32, u32

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA = os.path.join(ROOT, 'tests', 'data', 'golden')
STAGE_DIR = os.environ.get('CORO_STAGE_DIR',
    __import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', 'gamedata/extracted/data/stage'))

DEFAULT_STAGES = [1, 2, 3, 7, 20, 50, 102, 138]
DEFAULT_STEPS = 300
DEFAULT_RANDOM = [1, 2, 3]   # seeds of scene_random kept in the default set

# ---------------------------------------------------------------------------
# synthetic scenes: lists of ops in the Recorder's format
# ---------------------------------------------------------------------------
def bdef(px, py, angle=0, **kw):
    d = dict(mass=0, cx=0, cy=0, I=0, px=px, py=py, angle=angle, linearDamping=0,
             angularDamping=0, allowSleep=1, isSleeping=0, fixedRotation=0, isBullet=0)
    d.update(kw)
    return d

def sdef_poly(verts, density=0x10000, friction=0x3333, restitution=0, **kw):
    d = dict(kind='poly', verts=verts, friction=friction, restitution=restitution, density=density,
             isSensor=0, cat=1, mask=0xffff, group=0)
    d.update(kw)
    return d

def sdef_circle(r, lx=0, ly=0, density=0x10000, friction=0x3333, restitution=0, **kw):
    d = dict(kind='circle', lx=lx, ly=ly, radius=r, friction=friction, restitution=restitution,
             density=density, isSensor=0, cat=1, mask=0xffff, group=0)
    d.update(kw)
    return d

def box(hx, hy):
    return [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]

class SceneBuilder:
    def __init__(self, x):
        self.x = x
        self.ops = []
        self.nb = 1
        self.ns = 0
        self.nj = 0
    def body(self, d):
        self.ops.append(dict(op='body', idx=self.nb, d=d)); self.nb += 1
        return self.nb - 1
    def shape(self, b, d):
        self.ops.append(dict(op='shape', idx=self.ns, body=b, d=d)); self.ns += 1
    def mass(self, b):
        self.ops.append(dict(op='massfromshapes', body=b))
    def joint(self, d):
        self.ops.append(dict(op='joint', idx=self.nj, d=d)); self.nj += 1
        return self.nj - 1
    def obox(self, hx, hy, cx, cy, a):
        return self.x.oriented_box(hx, hy, cx, cy, a)

def F(v): return int(round(v * 65536))

def _ground(s):
    g = s.body(bdef(F(10), F(20)))
    s.shape(g, sdef_poly(box(F(12), F(0.5))))
    return g

def scene_box1(s):
    """One box falling on static ground."""
    _ground(s)
    b = s.body(bdef(F(10), F(15)))
    s.shape(b, sdef_poly(box(F(0.5), F(0.5))))
    s.mass(b)

def scene_circle1(s):
    """One circle falling on static ground."""
    _ground(s)
    b = s.body(bdef(F(10), F(15)))
    s.shape(b, sdef_circle(F(0.5)))
    s.mass(b)

def scene_stack2(s):
    """Two stacked boxes, slightly offset."""
    _ground(s)
    for i in range(2):
        b = s.body(bdef(F(10 + 0.1 * i), F(18.9 - 1.1 * i)))
        s.shape(b, sdef_poly(box(F(0.5), F(0.5))))
        s.mass(b)

def scene_pendulum1(s):
    """One revolute pendulum hanging from the ground body."""
    _ground(s)
    b = s.body(bdef(F(12), F(8)))
    s.shape(b, sdef_poly(box(F(0.25), F(0.25))))
    s.mass(b)
    s.joint(dict(type=1, b1=0, b2=b, collide=0, la1x=0, la1y=0, la2x=0, la2y=0,
                 refAngle=0, enableLimit=0, lower=0, upper=0, enableMotor=0, motorSpeed=0,
                 maxMotorTorque=0, _anchor=(F(10), F(8))))

def scene_mouse(s):
    """Mouse joints (b2MouseJoint) pulling a box and a circle to targets."""
    _ground(s)
    b = s.body(bdef(F(8), F(15), angle=F(0.3)))
    s.shape(b, sdef_poly(box(F(0.75), F(0.4))))
    s.mass(b)
    s.joint(dict(type=5, b1=0, b2=b, collide=0, tx=F(9), ty=F(12), maxForce=F(400),
                 frequencyHz=F(5), dampingRatio=F(0.7), timeStep=0x889))
    c = s.body(bdef(F(12), F(18)))
    s.shape(c, sdef_circle(F(0.5)))
    s.mass(c)
    s.joint(dict(type=5, b1=0, b2=c, collide=0, tx=F(14), ty=F(10), maxForce=F(60),
                 frequencyHz=F(2), dampingRatio=F(0.2), timeStep=0x889))

def scene_misc(s):
    """Body/shape options the stages do not use: damping, fixed rotation,
    bullets, a body created asleep, sensors, collision filtering, 3..8-gons,
    and bodies/shapes destroyed before the first step."""
    g = _ground(s)
    s.shape(g, sdef_poly(s.obox(F(0.25), F(4), F(-9), F(-4), 0)))       # walls
    s.shape(g, sdef_poly(s.obox(F(0.25), F(4), F(9), F(-4), 0)))
    s.shape(g, sdef_poly(s.obox(F(3), F(0.25), F(0), F(-6), F(0.2)), isSensor=1))
    import math
    for n in range(3, 9):
        r = 0.45
        verts = [(F(r * math.cos(2 * math.pi * k / n)), F(r * math.sin(2 * math.pi * k / n))) for k in range(n)]
        b = s.body(bdef(F(3 + 1.2 * (n - 3)), F(12 - 0.3 * n), angle=F(0.1 * n),
                        linearDamping=F(0.1 * (n - 3)), angularDamping=F(0.2 * (n % 3)),
                        fixedRotation=1 if n == 5 else 0))
        s.shape(b, sdef_poly(verts, density=F(0.5 + 0.25 * n), friction=F(0.1 * n), restitution=F(0.05 * n),
                             group=-1 if n in (4, 6) else 0))
        s.mass(b)
    # bullet fired sideways at a thin wall
    b = s.body(bdef(F(5), F(17.5), isBullet=1))
    s.shape(b, sdef_circle(F(0.15), density=F(4)))
    s.mass(b)
    s.ops.append(dict(op='setvel', body=b, vx=F(14), vy=F(-3), w=F(2)))
    # filtered pair: category 2 ignores category 1 (the ground) -> falls through? no: mask keeps ground
    b = s.body(bdef(F(14), F(10)))
    s.shape(b, sdef_poly(box(F(0.5), F(0.3)), cat=2, mask=0xfffd))
    s.mass(b)
    b = s.body(bdef(F(14.1), F(8)))
    s.shape(b, sdef_poly(box(F(0.4), F(0.4)), cat=2, mask=0xffff))
    s.mass(b)
    # sleeping body that gets woken by a falling one
    b = s.body(bdef(F(11), F(19), isSleeping=1))
    s.shape(b, sdef_poly(box(F(0.5), F(0.5))))
    s.mass(b)
    b = s.body(bdef(F(11.2), F(12)))
    s.shape(b, sdef_circle(F(0.4)))
    s.mass(b)
    # created then destroyed
    d1 = s.body(bdef(F(16), F(5)))
    s.shape(d1, sdef_circle(F(0.4)))
    s.mass(d1)
    b = s.body(bdef(F(7), F(6)))
    s.shape(b, sdef_poly(box(F(0.3), F(0.3))))
    sh = s.ns
    s.shape(b, sdef_circle(F(0.3), lx=F(0.5)))
    s.mass(b)
    s.ops.append(dict(op='destroybody', body=d1))
    s.ops.append(dict(op='destroyshape', body=b, shape=sh))
    s.mass(b)

def scene_limits(s):
    """Joint limits reached from both sides: revolute (lower/upper and
    equal limits), prismatic (lower/upper), pulley (max lengths)."""
    _ground(s)
    rev = dict(type=1, collide=0, la1x=0, la1y=0, la2x=0, la2y=0, refAngle=0,
               enableMotor=0, motorSpeed=0, maxMotorTorque=0)
    # swinging arm with +-0.6 rad limits
    b = s.body(bdef(F(4), F(8)))
    s.shape(b, sdef_poly(box(F(1), F(0.1))))
    s.mass(b)
    s.joint(dict(rev, b1=0, b2=b, enableLimit=1, lower=F(-0.6), upper=F(0.6), _anchor=(F(3), F(8))))
    s.ops.append(dict(op='setvel', body=b, vx=0, vy=F(-4), w=F(-4)))
    # equal limits (welded) with a load on the end
    b = s.body(bdef(F(8), F(8)))
    s.shape(b, sdef_poly(box(F(1), F(0.1))))
    s.mass(b)
    s.joint(dict(rev, b1=0, b2=b, enableLimit=1, lower=F(0.1), upper=F(0.1), _anchor=(F(7), F(8))))
    # motor driving into the upper limit
    b = s.body(bdef(F(12), F(8)))
    s.shape(b, sdef_poly(box(F(1), F(0.1))))
    s.mass(b)
    s.joint(dict(rev, b1=0, b2=b, enableLimit=1, lower=F(-0.3), upper=F(0.4), _anchor=(F(11), F(8)),
                 enableMotor=1, motorSpeed=F(3), maxMotorTorque=F(20)))
    # prismatic slider thrown up and down its rail
    b = s.body(bdef(F(16), F(10)))
    s.shape(b, sdef_poly(box(F(0.4), F(0.4))))
    s.mass(b)
    s.joint(dict(type=2, b1=0, b2=b, collide=0, la1x=F(16), la1y=F(10), la2x=0, la2y=0,
                 axx=0, axy=F(1), refAngle=0, enableLimit=1, lower=F(-2), upper=F(1),
                 enableMotor=0, maxMotorForce=0, motorSpeed=0))
    s.ops.append(dict(op='setvel', body=b, vx=0, vy=F(-12), w=0))
    # pulley whose heavy side runs into maxLength
    b1 = s.body(bdef(F(5), F(14)))
    s.shape(b1, sdef_poly(box(F(0.4), F(0.4)), density=F(1)))
    s.mass(b1)
    b2 = s.body(bdef(F(9), F(14)))
    s.shape(b2, sdef_poly(box(F(0.4), F(0.4)), density=F(3)))
    s.mass(b2)
    s.joint(dict(type=4, b1=b1, b2=b2, collide=0, ga1x=F(5), ga1y=F(11), ga2x=F(9), ga2y=F(11),
                 la1x=0, la1y=F(-0.4), la2x=0, la2y=F(-0.4), length1=F(2.6), maxLength1=F(3.5),
                 length2=F(2.6), maxLength2=F(3.2), ratio=F(1.5)))

def scene_boxstack(s):
    g = s.body(bdef(F(10), F(20)))
    s.shape(g, sdef_poly(box(F(12), F(0.5))))
    for i in range(6):
        b = s.body(bdef(F(10 + 0.07 * (i % 2)), F(19.0 - 1.05 * i - 0.6)))
        s.shape(b, sdef_poly(box(F(0.5), F(0.5)), friction=F(0.5)))
        s.mass(b)

def scene_slope(s):
    g = s.body(bdef(F(10), F(20)))
    s.shape(g, sdef_poly(s.obox(F(10), F(0.5), 0, 0, F(0.3))))
    s.shape(g, sdef_poly(box(F(14), F(0.5)), friction=F(0.3)))  # second ground shape overlaps
    for i, r in enumerate((F(0.5), F(0.75), F(0.3))):
        b = s.body(bdef(F(4 + 1.6 * i), F(14 - 0.5 * i)))
        s.shape(b, sdef_circle(r, friction=F(0.6), restitution=F(0.2 * i)))
        s.mass(b)
    b = s.body(bdef(F(8), F(12), angle=F(0.4)))
    s.shape(b, sdef_poly([(F(-0.6), F(-0.4)), (F(0.7), F(-0.3)), (F(0.2), F(0.6))]))
    s.shape(b, sdef_circle(F(0.25), lx=F(0.6), ly=F(0.3)))
    s.mass(b)

def scene_pendulum(s):
    g = s.body(bdef(F(10), F(20)))
    s.shape(g, sdef_poly(box(F(12), F(0.5))))
    prev = 0
    for i in range(4):
        b = s.body(bdef(F(10 + 1.0 * i + 0.5), F(8)))
        s.shape(b, sdef_poly(box(F(0.5), F(0.125)), density=F(2)))
        s.mass(b)
        anchor = (F(10 + 1.0 * i), F(8))
        s.joint(dict(type=1, b1=prev, b2=b, collide=0, la1x=0, la1y=0, la2x=0, la2y=0,
                     refAngle=0, enableLimit=0, lower=0, upper=0, enableMotor=0, motorSpeed=0,
                     maxMotorTorque=0, _anchor=anchor))
        prev = b
    # motorised + limited revolute wheel
    b = s.body(bdef(F(5), F(15)))
    s.shape(b, sdef_circle(F(1.0)))
    s.mass(b)
    s.joint(dict(type=1, b1=0, b2=b, collide=0, la1x=0, la1y=0, la2x=0, la2y=0, refAngle=0,
                 enableLimit=1, lower=F(-0.5), upper=F(0.5), enableMotor=1, motorSpeed=F(2),
                 maxMotorTorque=F(50), _anchor=(F(5), F(15))))

def scene_prismatic(s):
    g = s.body(bdef(F(10), F(20)))
    s.shape(g, sdef_poly(box(F(12), F(0.5))))
    b = s.body(bdef(F(8), F(14), angle=F(0.2)))
    s.shape(b, sdef_poly(box(F(1), F(0.25))))
    s.mass(b)
    s.joint(dict(type=2, b1=0, b2=b, collide=0, la1x=F(8), la1y=F(14), la2x=0, la2y=0,
                 axx=F(0.6), axy=F(0.8), refAngle=F(0.2), enableLimit=1, lower=F(-2), upper=F(3),
                 enableMotor=1, maxMotorForce=F(30), motorSpeed=F(-1)))
    b2 = s.body(bdef(F(12), F(10)))
    s.shape(b2, sdef_poly(box(F(0.5), F(0.5))))
    s.mass(b2)
    s.joint(dict(type=2, b1=b, b2=b2, collide=1, la1x=F(1), la1y=0, la2x=0, la2y=0,
                 axx=F(1), axy=0, refAngle=F(-0.2), enableLimit=0, lower=0, upper=0,
                 enableMotor=0, maxMotorForce=0, motorSpeed=0))
    # distance joint pair
    c1 = s.body(bdef(F(14), F(12)))
    s.shape(c1, sdef_circle(F(0.4)))
    s.mass(c1)
    s.joint(dict(type=3, b1=0, b2=c1, collide=0, la1x=F(14), la1y=F(9), la2x=0, la2y=0,
                 length=F(3), frequencyHz=0, dampingRatio=0))
    c2 = s.body(bdef(F(16), F(12)))
    s.shape(c2, sdef_circle(F(0.4)))
    s.mass(c2)
    s.joint(dict(type=3, b1=c1, b2=c2, collide=1, la1x=0, la1y=0, la2x=0, la2y=0,
                 length=F(2), frequencyHz=F(4), dampingRatio=F(0.5)))

def scene_pulley(s):
    g = s.body(bdef(F(10), F(20)))
    s.shape(g, sdef_poly(box(F(12), F(0.5))))
    b1 = s.body(bdef(F(7), F(12)))
    s.shape(b1, sdef_poly(box(F(0.5), F(0.5)), density=F(1)))
    s.mass(b1)
    b2 = s.body(bdef(F(13), F(12)))
    s.shape(b2, sdef_poly(box(F(0.5), F(0.5)), density=F(1.5)))
    s.mass(b2)
    # lengths as b2PulleyJointDef::Initialize would compute them are not
    # needed: the def is written raw. ratio 1, generous max lengths.
    s.joint(dict(type=4, b1=b1, b2=b2, collide=0, ga1x=F(7), ga1y=F(6), ga2x=F(13), ga2y=F(6),
                 la1x=0, la1y=F(-0.5), la2x=0, la2y=F(-0.5), length1=F(5.5), maxLength1=F(10),
                 length2=F(5.5), maxLength2=F(10), ratio=F(1)))
    # a ball that lands on one side
    c = s.body(bdef(F(13.2), F(4)))
    s.shape(c, sdef_circle(F(0.3), density=F(3)))
    s.mass(c)

def scene_sleep(s):
    """Few resting bodies: exercises sleeping + waking (body falls on them)."""
    g = s.body(bdef(F(10), F(20)))
    s.shape(g, sdef_poly(box(F(12), F(0.5))))
    for i in range(3):
        b = s.body(bdef(F(6 + 2 * i), F(19)))
        s.shape(b, sdef_poly(box(F(0.5), F(0.5))))
        s.mass(b)
    b = s.body(bdef(F(8.3), F(2), isBullet=1))
    s.shape(b, sdef_circle(F(0.5), restitution=F(0.5)))
    s.mass(b)

def scene_toi(s):
    """Continuous collision (b2World::SolveTOI, b2TimeOfImpact): fast
    non-bullet bodies against thin static walls/ledges (dynamic-vs-static
    contacts are never 'slow'), a spinning thin rod, a bullet against a thin
    dynamic plank and a non-bullet against another (that pair is 'slow', so
    it may tunnel), and two bodies reaching the same wall in one step."""
    g = _ground(s)                                   # ground body at (10, 20)
    s.shape(g, sdef_poly(s.obox(F(0.05), F(4.75), F(4), F(-5.25), 0)))     # wall x=14
    s.shape(g, sdef_poly(s.obox(F(0.05), F(4.75), F(7), F(-5.25), 0)))     # wall x=17
    s.shape(g, sdef_poly(s.obox(F(2), F(0.04), F(-8), F(-10), F(0.1))))    # ledge around (2, 10)
    b = s.body(bdef(F(8), F(17)))
    s.shape(b, sdef_poly(box(F(0.1), F(0.1))))
    s.mass(b)
    s.ops.append(dict(op='setvel', body=b, vx=F(15), vy=0, w=0))
    b = s.body(bdef(F(8), F(15)))
    s.shape(b, sdef_circle(F(0.1), restitution=F(0.4)))
    s.mass(b)
    s.ops.append(dict(op='setvel', body=b, vx=F(14.9), vy=F(-2), w=0))
    b = s.body(bdef(F(8), F(13)))                    # same wall, same step as the box
    s.shape(b, sdef_circle(F(0.12)))
    s.mass(b)
    s.ops.append(dict(op='setvel', body=b, vx=F(15), vy=0, w=0))
    b = s.body(bdef(F(20), F(16), angle=F(0.5)))     # thin rod, spinning, moving left
    s.shape(b, sdef_poly(box(F(1.5), F(0.03)), density=F(2)))
    s.mass(b)
    s.ops.append(dict(op='setvel', body=b, vx=F(-14), vy=F(-1), w=F(10)))
    b = s.body(bdef(F(2), F(-5)))                    # falls onto the thin ledge at full speed
    s.shape(b, sdef_poly(box(F(0.2), F(0.15)), restitution=F(0.3)))
    s.mass(b)
    s.ops.append(dict(op='setvel', body=b, vx=0, vy=F(15), w=F(1)))
    for px, bullet in ((F(4), 1), (F(0), 0)):        # thin dynamic planks
        pl = s.body(bdef(px, F(18)))
        s.shape(pl, sdef_poly(box(F(0.05), F(1.5)), density=F(1)))
        s.mass(pl)
        b = s.body(bdef(px - F(3), F(18.2), isBullet=bullet))
        s.shape(b, sdef_circle(F(0.1), density=F(5)))
        s.mass(b)
        s.ops.append(dict(op='setvel', body=b, vx=F(15), vy=F(-0.5), w=0))

def scene_bounds(s):
    """Bodies leaving the world AABB (-28,-28)-(56,56): they freeze
    (b2Body::SynchronizeShapes fails, proxies destroyed, velocity zeroed).
    Also a body created outside the AABB (no proxy), one straddling the
    edge, one freezing during the TOI solve, and a revolute pair whose bodies freeze at different steps (the
    frozen one is still pulled into islands through the joint)."""
    _ground(s)
    for px, py, vx, vy in ((F(40), F(50), 0, F(10)),       # falls out the bottom
                           (F(-25), F(0), F(-15), 0),        # out the left side
                           (F(30), F(-25), 0, F(-15))):      # thrown out the top
        b = s.body(bdef(px, py))
        s.shape(b, sdef_poly(box(F(0.5), F(0.5))))
        s.mass(b)
        s.ops.append(dict(op='setvel', body=b, vx=vx, vy=vy, w=F(1)))
    b = s.body(bdef(F(60), F(0)))                            # created outside
    s.shape(b, sdef_circle(F(0.5)))
    s.mass(b)
    b = s.body(bdef(F(55.8), F(30)))                         # straddles the right edge
    s.shape(b, sdef_poly(box(F(0.5), F(0.5))))
    s.mass(b)
    s.ops.append(dict(op='setvel', body=b, vx=F(0.5), vy=F(-10), w=0))
    a = s.body(bdef(F(50), F(40)))
    s.shape(a, sdef_poly(box(F(0.5), F(0.2))))
    s.mass(a)
    b = s.body(bdef(F(51), F(40)))
    s.shape(b, sdef_circle(F(0.3)))
    s.mass(b)
    s.joint(dict(type=1, b1=a, b2=b, collide=0, la1x=0, la1y=0, la2x=0, la2y=0, refAngle=0,
                 enableLimit=0, lower=0, upper=0, enableMotor=0, motorSpeed=0, maxMotorTorque=0,
                 _anchor=(F(50.5), F(40))))
    s.ops.append(dict(op='setvel', body=a, vx=F(8), vy=F(-12), w=0))
    s.ops.append(dict(op='setvel', body=b, vx=F(8), vy=F(-12), w=F(3)))
    p = s.body(bdef(F(54), F(30)))                           # static ledge across the edge
    s.shape(p, sdef_poly(box(F(3), F(0.2))))
    b = s.body(bdef(F(54.5), F(29.3)))                       # slides off it, freezing in contact
    s.shape(b, sdef_poly(box(F(0.5), F(0.5)), friction=F(0.05)))
    s.mass(b)
    s.ops.append(dict(op='setvel', body=b, vx=F(6), vy=0, w=0))
    # hits a ledge across the edge through TOI and ends that sub-step fully
    # outside the world: it freezes inside b2World::SolveTOI's island loop,
    # which frees its contact while the island still lists it
    p = s.body(bdef(F(56), F(36)))
    s.shape(p, sdef_poly(box(F(1), F(0.1))))
    b = s.body(bdef(F(55.99), F(35.57)))
    s.shape(b, sdef_circle(F(0.05)))
    s.mass(b)
    s.ops.append(dict(op='setvel', body=b, vx=F(15), vy=F(15), w=0))

def scene_toipile(s):
    """A TOI island larger than b2World::SolveTOI's 32-contact buffer: a
    pile of resting *bullet* boxes (bullet-bullet contacts are not 'slow',
    so the island grows through them) hit by fast bullets."""
    _ground(s)
    for r in range(5):
        for c in range(8):
            b = s.body(bdef(F(6 + 0.5 * c + 0.05 * (r % 2)), F(19.25 - 0.5 * r), isBullet=1))
            s.shape(b, sdef_poly(box(F(0.25), F(0.25)), friction=F(0.4)))
            s.mass(b)
    for px, py, vx, vy in ((F(1), F(18.5), F(15), 0), (F(8), F(5), 0, F(15)), (F(14), F(17.5), F(-15), F(1))):
        b = s.body(bdef(px, py, isBullet=1))
        s.shape(b, sdef_circle(F(0.2), density=F(4)))
        s.mass(b)
        s.ops.append(dict(op='setvel', body=b, vx=vx, vy=vy, w=0))

def scene_velclamp(s):
    """b2Island::Solve's velocity clamps (|v| > 15 -> 15 via the game's
    Normalize, |w| <= 10): far over the limit, exactly at it, diagonal,
    near the 16.16 range, with damping, and a motor spinning a wheel past
    the angular limit. Most bodies later leave the world and freeze."""
    _ground(s)
    cases = [(F(0), F(0), F(100), 0, 0), (F(5), F(-5), F(-40), F(-60), F(50)),
             (F(10), F(-10), 0, F(15), F(-1000)), (F(15), F(-10), F(10.6066), F(10.6066), F(10)),
             (F(20), F(-15), F(30000), F(30000), 0), (F(25), F(-20), F(-32000), F(5), F(-11)),
             (F(30), F(0), F(0.01), F(-20), 0)]
    for i, (px, py, vx, vy, w) in enumerate(cases):
        b = s.body(bdef(px, py, linearDamping=F(0.5) if i == 1 else 0))
        s.shape(b, sdef_poly(box(F(0.3), F(0.2))) if i % 2 else sdef_circle(F(0.25)))
        s.mass(b)
        s.ops.append(dict(op='setvel', body=b, vx=vx, vy=vy, w=w))
    b = s.body(bdef(F(5), F(10)))
    s.shape(b, sdef_poly(box(F(1), F(0.2))))
    s.mass(b)
    s.joint(dict(type=1, b1=0, b2=b, collide=0, la1x=0, la1y=0, la2x=0, la2y=0, refAngle=0,
                 enableLimit=0, lower=0, upper=0, enableMotor=1, motorSpeed=F(30), maxMotorTorque=F(1000),
                 _anchor=(F(5), F(10))))

def scene_mousemax(s):
    """Mouse joints whose accumulated force is clamped to maxForce
    (b2MouseJoint::SolveVelocityConstraints): too weak to lift the body,
    anchored far from the centre, at a corner, maxForce 0, a stiff spring.
    (The target stays where it was created: b2MouseJoint::SetTarget is not
    linked into the exe, so the game never moves one.)"""
    _ground(s)
    mj = lambda b, tx, ty, fmax, hz=F(5), zeta=F(0.7): s.joint(dict(
        type=5, b1=0, b2=b, collide=0, tx=tx, ty=ty, maxForce=fmax, frequencyHz=hz,
        dampingRatio=zeta, timeStep=0x889))
    b = s.body(bdef(F(4), F(18)))                     # mass 5 (weight 100) vs 30
    s.shape(b, sdef_poly(box(F(0.5), F(0.5)), density=F(5)))
    s.mass(b)
    mj(b, F(4), F(18), F(30))
    b = s.body(bdef(F(8), F(15)))                     # anchored 3 m above the centre,
    s.shape(b, sdef_circle(F(0.4)))                   # maxForce 2 < weight ~10
    s.mass(b)
    mj(b, F(8), F(12), F(2))
    b = s.body(bdef(F(12), F(14), angle=F(0.2)))      # anchored at a corner
    s.shape(b, sdef_poly(box(F(0.8), F(0.3)), density=F(2)))
    s.mass(b)
    mj(b, F(12.8), F(13.7), F(40), F(2), F(0.1))
    b = s.body(bdef(F(15), F(12)))                    # maxForce 0
    s.shape(b, sdef_poly(box(F(0.3), F(0.3))))
    s.mass(b)
    mj(b, F(15), F(12), 0)
    b = s.body(bdef(F(18), F(16)))                    # stiff, saturating
    s.shape(b, sdef_circle(F(0.3), density=F(3)))
    s.mass(b)
    mj(b, F(18), F(16), F(25), F(30), F(1))
    s.ops.append(dict(op='setvel', body=b, vx=F(-10), vy=F(-10), w=F(5)))

def scene_random(s, seed):
    """Seeded random scene (scene name 'randN'): convex polygons and
    circles, all joint types, random velocities up to and past the clamp,
    bullets, sensors, filtering, bodies near the world bounds."""
    import random, math
    R = random.Random(seed)
    g = _ground(s)
    s.shape(g, sdef_poly(s.obox(F(0.1), F(6), F(R.uniform(-11, -6)), F(-6), F(R.uniform(-0.3, 0.3)))))
    s.shape(g, sdef_poly(s.obox(F(0.05), F(6), F(R.uniform(6, 11)), F(-6), F(R.uniform(-0.3, 0.3)))))
    dyn = []
    norot = {0}   # bodies with invI == 0 (ground, fixed rotation)
    for i in range(R.randint(6, 18)):
        fixed = int(R.random() < 0.1)
        b = s.body(bdef(F(R.uniform(0, 20)), F(R.uniform(-10, 18)), angle=F(R.uniform(-3, 3)),
                        linearDamping=F(R.choice((0, 0, 0.3))), angularDamping=F(R.choice((0, 0, 0.5))),
                        fixedRotation=fixed, isBullet=int(R.random() < 0.25),
                        allowSleep=int(R.random() < 0.9)))
        if fixed:
            norot.add(b)
        for k in range(R.choice((1, 1, 1, 2))):
            kw = dict(density=F(R.uniform(0.2, 5)), friction=F(R.uniform(0, 1)),
                      restitution=F(R.choice((0, 0, R.uniform(0, 0.9)))),
                      isSensor=int(R.random() < 0.05), group=R.choice((0, 0, 0, -1, 1)),
                      cat=R.choice((1, 1, 2)), mask=R.choice((0xffff, 0xffff, 0xfffd)))
            if R.random() < 0.4:
                s.shape(b, sdef_circle(F(R.uniform(0.05, 1)), lx=F(R.uniform(-0.5, 0.5)) * k,
                                       ly=F(R.uniform(-0.5, 0.5)) * k, **kw))
            else:
                n = R.randint(3, 8)
                rx, ry = R.uniform(0.05, 1.2), R.uniform(0.05, 1.2)
                ang = [2 * math.pi * j / n + R.uniform(-0.2, 0.2) * (2 * math.pi / n) for j in range(n)]
                ox, oy = (R.uniform(-0.5, 0.5) * k, R.uniform(-0.5, 0.5) * k)
                s.shape(b, sdef_poly([(F(ox + rx * math.cos(a)), F(oy + ry * math.sin(a))) for a in ang], **kw))
        s.mass(b)
        if R.random() < 0.5:
            sp = R.choice((2, 8, 15, 25, 60))
            s.ops.append(dict(op='setvel', body=b, vx=F(R.uniform(-sp, sp)), vy=F(R.uniform(-sp, sp)),
                              w=F(R.uniform(-15, 15))))
        dyn.append(b)
    for i in range(R.randint(0, 5)):
        b1 = R.choice([0] + dyn)
        b2 = R.choice([d for d in dyn if d != b1])
        t = R.choice((1, 1, 2, 3, 5))
        cc = int(R.random() < 0.3)
        if t == 1 and b1 in norot and b2 in norot:
            # 2.0.1's revolute InitVelocityConstraints divides by
            # invI1 + invI2 unconditionally: the exe dies with a divide error
            continue
        if t == 1:
            s.joint(dict(type=1, b1=b1, b2=b2, collide=cc, la1x=0, la1y=0, la2x=0, la2y=0, refAngle=0,
                         enableLimit=int(R.random() < 0.5), lower=F(R.uniform(-1, 0)), upper=F(R.uniform(0, 1)),
                         enableMotor=int(R.random() < 0.5), motorSpeed=F(R.uniform(-20, 20)),
                         maxMotorTorque=F(R.uniform(0, 200)), _anchor=(F(R.uniform(0, 20)), F(R.uniform(0, 18)))))
        elif t == 2:
            a = R.uniform(0, 2 * math.pi)
            s.joint(dict(type=2, b1=b1, b2=b2, collide=cc, la1x=F(R.uniform(-1, 1)), la1y=F(R.uniform(-1, 1)),
                         la2x=0, la2y=0, axx=F(math.cos(a)), axy=F(math.sin(a)), refAngle=0,
                         enableLimit=int(R.random() < 0.5), lower=F(R.uniform(-3, 0)), upper=F(R.uniform(0, 3)),
                         enableMotor=int(R.random() < 0.5), maxMotorForce=F(R.uniform(0, 100)),
                         motorSpeed=F(R.uniform(-5, 5))))
        elif t == 3:
            s.joint(dict(type=3, b1=b1, b2=b2, collide=cc, la1x=0, la1y=0, la2x=0, la2y=0,
                         length=F(R.uniform(0.5, 5)), frequencyHz=F(R.choice((0, R.uniform(0.5, 8)))),
                         dampingRatio=F(R.uniform(0, 1))))
        else:
            s.joint(dict(type=5, b1=0, b2=b2, collide=0, tx=F(R.uniform(0, 20)), ty=F(R.uniform(0, 18)),
                         maxForce=F(R.uniform(0, 300)), frequencyHz=F(R.uniform(0.5, 10)),
                         dampingRatio=F(R.uniform(0, 1)), timeStep=0x889))

SCENES = dict(box1=scene_box1, circle1=scene_circle1, stack2=scene_stack2,
              pendulum1=scene_pendulum1, mouse=scene_mouse, misc=scene_misc, limits=scene_limits, boxstack=scene_boxstack, slope=scene_slope, pendulum=scene_pendulum,
              prismatic=scene_prismatic, pulley=scene_pulley, sleep=scene_sleep, toi=scene_toi,
              bounds=scene_bounds, toipile=scene_toipile, velclamp=scene_velclamp, mousemax=scene_mousemax)

# ---------------------------------------------------------------------------
# trace writer
# ---------------------------------------------------------------------------
JOINT_ORDER = {t: [n.lstrip('?') for _, n in f] for t, f in b2exe.JOINT_FIELDS.items()}

def fmt_op(op):
    k = op['op']
    if k == 'body':
        d = op['d']
        return 'body %d %d %d %d %d %d %d %d %d %d %d %d %d %d' % (
            op['idx'], d['mass'], d['cx'], d['cy'], d['I'], d['px'], d['py'], d['angle'],
            d['linearDamping'], d['angularDamping'], d['allowSleep'], d['isSleeping'],
            d['fixedRotation'], d['isBullet'])
    if k == 'shape':
        d = op['d']
        common = '%d %d %d %d %d %d %d %d %d' % (op['idx'], op['body'], d['friction'], d['restitution'],
                                               d['density'], d['isSensor'], d['cat'], d['mask'], d['group'])
        if d['kind'] == 'circle':
            return 'circle %s %d %d %d' % (common, d['lx'], d['ly'], d['radius'])
        return 'poly %s %d %s' % (common, len(d['verts']), ' '.join('%d %d' % v for v in d['verts']))
    if k == 'massfromshapes':
        return 'massfromshapes %d' % op['body']
    if k == 'setxform':
        return 'setxform %d %d %d %d' % (op['body'], op['px'], op['py'], op['angle'])
    if k == 'joint':
        d = op['d']
        t = d['type']
        if t == 6:
            return 'joint %d 6 %d %d %d %d %d %d' % (op['idx'], d['b1'], d['b2'], d['collide'],
                                                     d['j1'], d['j2'], d['ratio'])
        return 'joint %d %d %d %d %d %s' % (op['idx'], t, d['b1'], d['b2'], d['collide'],
                                            ' '.join('%d' % d[n] for n in JOINT_ORDER[t]))
    if k == 'destroybody':
        return 'destroybody %d' % op['body']
    if k == 'destroyshape':
        return 'destroyshape %d %d' % (op['body'], op['shape'])
    if k == 'setlimits':
        return 'setlimits %d %d %d' % (op['joint'], op['lower'], op['upper'])
    if k == 'setvel':
        return 'setvel %d %d %d %d' % (op['body'], op['vx'], op['vy'], op['w'])
    if k in ('motorspeed', 'maxmotortorque'):
        return '%s %d %d' % (k, op['joint'], op['v'])
    raise ValueError(k)

def body_index_map(rec_or_bodies):
    return {ptr: idx for idx, ptr in rec_or_bodies.items()}

def dump_step(x, ptr2idx):
    out = []
    for b in x.bodies():
        st = x.body_state(b)
        # sweep.c (world centre of mass), sweep.a, linear/angular velocity, flags
        out.append('b %d %d %d %d %d %d %d %d' % (ptr2idx[b], st['cx'], st['cy'], st['a'],
                                                 st['vx'], st['vy'], st['w'], st['flags']))
    # joint getters the game calls (out-of-line in the exe)
    live = set()
    j = x.e.rd32(x.world + b2exe.W_JOINT_LIST)
    while j:
        live.add(j)
        j = x.e.rd32(j + 0xc)
    for idx in sorted(getattr(x, 'replayed_joints', {})):
        j = x.replayed_joints[idx]
        if j not in live:
            continue  # destroyed with its body
        t = x.e.rd32(j + 4)
        if t == 1:
            out.append('j %d %d' % (idx, s32(x.e.call(b2exe.REV_GET_ANGLE, [], this=j))))
        elif t == 2:
            out.append('j %d %d' % (idx, s32(x.e.call(b2exe.PRISMATIC_GET_TRANSLATION, [], this=j))))
    return out

# --- world memory comparison (spawned vs replayed) -------------------------
BODY_PTR_FIELDS = {b2exe.B_WORLD, b2exe.B_PREV, b2exe.B_NEXT, b2exe.B_SHAPES, b2exe.B_JOINTS,
                   b2exe.B_CONTACTS, b2exe.B_USERDATA}
FIELD_NAMES = {0x00: 'flags/type', 0x04: 'pos.x', 0x08: 'pos.y', 0x0c: 'R11', 0x10: 'R21', 0x14: 'R12',
               0x18: 'R22', 0x1c: 'lc.x', 0x20: 'lc.y', 0x24: 'c0.x', 0x28: 'c0.y', 0x2c: 'c.x',
               0x30: 'c.y', 0x34: 'a0', 0x38: 'a', 0x3c: 't0', 0x40: 'v.x', 0x44: 'v.y', 0x48: 'w',
               0x4c: 'f.x', 0x50: 'f.y', 0x54: 'torque', 0x68: 'shapeCount', 0x74: 'mass',
               0x78: 'invMass', 0x7c: 'I', 0x80: 'invI', 0x84: 'linDamp', 0x88: 'angDamp',
               0x8c: 'sleepTime'}

def shape_words(x, s):
    """Comparable words of a b2Shape (pointers and proxy id excluded)."""
    t = x.rd(s + 4)
    size = 0x3c if t == 0 else 0x11c
    words = []
    for off in range(0x10, size, 4):
        if off in (0x20, 0x2c):  # proxyId+filter pad / userData
            continue
        words.append((off, x.e.rd32(s + off)))
    return t, words

# allocation sizes of the exe's joint classes (b2Joint::Create 0x453800 switch)
JOINT_SIZE = {1: 0x9c, 2: 0xd0, 3: 0x78, 4: 0xb8, 5: 0x80, 6: 0xa4}
GEAR_PTR_FIELDS = {0x44, 0x48, 0x4c, 0x50, 0x54, 0x58}  # ground1/2, revolute1, prismatic1, revolute2, prismatic2

def compare_worlds(x, bodies_x, y, bodies_y):
    """bodies_*: idx -> ptr. Returns list of difference strings."""
    diffs = []
    if sorted(bodies_x) != sorted(bodies_y):
        diffs.append('body index sets differ')
        return diffs
    for idx in sorted(bodies_x):
        bx, by = bodies_x[idx], bodies_y[idx]
        for off in range(0, 0x94, 4):
            if off in BODY_PTR_FIELDS:
                continue
            vx, vy = x.e.rd32(bx + off), y.e.rd32(by + off)
            if vx != vy:
                diffs.append('body %d %s: spawned %#x replayed %#x' % (idx, FIELD_NAMES.get(off, hex(off)), vx, vy))
        sx, sy = x.e.rd32(bx + b2exe.B_SHAPES), y.e.rd32(by + b2exe.B_SHAPES)
        while sx or sy:
            if not (sx and sy):
                diffs.append('body %d shape list length differs' % idx)
                break
            tx, wx = shape_words(x, sx)
            ty, wy = shape_words(y, sy)
            if tx != ty or wx != wy:
                bad = [hex(o) for (o, a), (_, b) in zip(wx, wy) if a != b]
                diffs.append('body %d shape differs at %s' % (idx, bad[:6]))
            sx, sy = x.e.rd32(sx + 8), y.e.rd32(sy + 8)
    if x.rd(x.world + b2exe.W_JOINT_COUNT) != y.rd(y.world + b2exe.W_JOINT_COUNT):
        diffs.append('joint count differs')
        return diffs
    # joints are compared past the base-class links (0x10..0x37 hold pointers)
    jx, jy = x.e.rd32(x.world + b2exe.W_JOINT_LIST), y.e.rd32(y.world + b2exe.W_JOINT_LIST)
    n = 0
    while jx and jy:
        t = x.e.rd32(jx + 4)
        size = JOINT_SIZE.get(t, 0x44)
        for off in [4] + list(range(0x38, size, 4)):
            if off in (0x38, 0x40):
                continue  # 0x38 m_inv_dt: never initialised by the b2Joint ctor (0x453a60); 0x40 userData
            if t == 6 and off in GEAR_PTR_FIELDS:
                continue
            vx, vy = x.e.rd32(jx + off), y.e.rd32(jy + off)
            if vx != vy:
                diffs.append('joint %d (type %d) +%#x: spawned %#x replayed %#x' % (n, t, off, vx, vy))
        jx, jy = x.e.rd32(jx + 0xc), y.e.rd32(jy + 0xc)
        n += 1
    return diffs

def build_stage(n, log):
    path = os.path.join(STAGE_DIR, 'stagedata%03d.dat' % n)
    objs = load_stage(path)
    x = Exe(listener='none')
    rec = Recorder(x)
    order, failed = spawn_stage(x, objs, log=log)
    rec.finalize()
    return x, rec, objs, failed

MASK32 = 0xffffffff
FLAG_CMP = 0x2 | 0x8   # frozen, sleeping (the island bit is transient)

def digest(lines):
    """64-bit FNV-1a over the 32-bit little-endian words of one step's
    'b' and 'j' lines (flags masked to FLAG_CMP), as test_golden computes it."""
    h = 0xcbf29ce484222325
    def word(v):
        nonlocal h
        for k in range(4):
            h ^= (v >> (8 * k)) & 0xff
            h = (h * 0x100000001b3) & 0xffffffffffffffff
    for l in lines:
        f = l.split()
        v = [int(t) for t in f[1:]]
        if f[0] == 'b':
            v[7] &= FLAG_CMP
        else:
            word(0x7fffffff)   # joint marker
        for t in v:
            word(t & MASK32)
    return h

def make(kind, name, steps, out, log=print, verify_steps=0, compact=False):
    header = []
    if kind == 'stage':
        n = int(name)
        x, rec, objs, failed = build_stage(n, log)
        ops = rec.ops
        header.append('# source: stagedata%03d.dat, %d objects, types %s' %
                      (n, len(objs), ' '.join(str(o['type']) for o in objs)))
        if failed:
            header.append('# WARNING: creation callbacks failed for types %s' % [f[0] for f in failed])
        tname = 'stage%03d' % n
    else:
        x = Exe(listener='none')
        sb = SceneBuilder(x)
        if name.startswith('rand') and name[4:].isdigit():
            scene_random(sb, int(name[4:]))
        else:
            SCENES[name](sb)
        ops = fix_revolute_anchors(x, sb.ops)
        tname = name
        header.append('# synthetic scene %s (tools/golden/make_trace.py)' % name)
        failed = []
        rec = None
    # replay into a fresh exe
    y = Exe(listener='none')
    by = replay(y, ops)
    if rec is not None:
        bx = {idx: ptr for ptr, idx in rec.body_idx.items()}
        diffs = compare_worlds(x, bx, y, by)
        if diffs:
            log('  %s: replayed world differs from spawned world:' % tname)
            for d in diffs[:20]:
                log('    ' + d)
            header.append('# WARNING: replay differs from game spawn (%d diffs), e.g. %s' % (len(diffs), diffs[0]))
        if verify_steps:
            ptr2x = {ptr: idx for idx, ptr in bx.items()}
            ptr2y = {ptr: idx for idx, ptr in by.items()}
            for i in range(verify_steps):
                x.step(); y.step()
                bl = lambda L: [l for l in L if l.startswith('b ')]
                if bl(dump_step(x, ptr2x)) != bl(dump_step(y, ptr2y)):
                    log('  %s: spawned and replayed worlds diverge at step %d' % (tname, i + 1))
                    header.append('# WARNING: spawned/replayed diverge at step %d' % (i + 1))
                    break
            y = Exe(listener='none')
            by = replay(y, ops)
    ptr2idx = {ptr: idx for idx, ptr in by.items()}
    lines = ['# coropata golden trace v3' + (' (digest)' if compact else '')] + header
    lines.append('name %s' % tname)
    lines.append('world %d %d %d %d %d %d %d' % (b2exe.AABB + b2exe.GRAVITY + (1,)))
    lines.append('step %d %d' % (b2exe.DT, b2exe.ITERS))
    lines.append('ops %d' % len(ops))
    lines += [fmt_op(op) for op in ops]
    lines.append('steps %d' % steps)
    def emit(i):
        lines.append('s %d %d' % (i, y.contact_count()))
        st = dump_step(y, ptr2idx)
        if compact:
            lines.append('h %016x' % digest(st))
        else:
            lines.extend(st)
    emit(0)
    for i in range(1, steps + 1):
        y.step()
        emit(i)
    lines.append('end')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    log('wrote %s (%d ops, %d bodies, %d steps, %d bytes)' % (out, len(ops), len(by), steps,
                                                            os.path.getsize(out)))
    return failed

REV_INIT = 0x457970  # b2RevoluteJointDef::Initialize(body1, body2, anchor)

def fix_revolute_anchors(x, ops):
    """Synthetic revolute joints carry a world '_anchor': compute the local
    anchors / reference angle with the exe's own Initialize so the def matches
    what game code would produce."""
    out = []
    tmp = Exe(listener='none')
    tb = {0: tmp.ground}
    for op in ops:
        if op['op'] == 'joint' and '_anchor' in op['d']:
            d = dict(op['d'])
            ax, ay = d.pop('_anchor')
            p = tmp.write_joint_def(d, lambda i: tb[i])
            a = tmp.alloc(8)
            tmp.wr(a, ax); tmp.wr(a + 4, ay)
            tmp.e.call(REV_INIT, [tb[d['b1']], tb[d['b2']], a], this=p)
            nd = b2exe.read_joint_def(tmp, p)
            nd['b1'], nd['b2'] = d['b1'], d['b2']
            nd.pop('b1ptr'); nd.pop('b2ptr')
            for k in ('enableLimit', 'lower', 'upper', 'enableMotor', 'motorSpeed', 'maxMotorTorque'):
                nd[k] = d[k]
            op = dict(op, d=nd)
        out.append(op)
        # keep the temp exe in sync so later Initialize calls see real bodies
        replay_partial(tmp, [op], tb)
    return out

def replay_partial(x, ops, bodies):
    e = x.e
    for op in ops:
        k = op['op']
        if k == 'body':
            p = x.write_body_def(op['d'])
            bodies[op['idx']] = e.call(b2exe.CREATE_BODY, [p], this=x.world)
        elif k == 'shape':
            p = x.write_shape_def(op['d'])
            e.call(b2exe.CREATE_SHAPE, [p], this=bodies[op['body']])
        elif k == 'massfromshapes':
            e.call(b2exe.SET_MASS_FROM_SHAPES, [], this=bodies[op['body']])
        elif k == 'joint':
            d = {kk: vv for kk, vv in op['d'].items() if kk != '_anchor'}
            p = x.write_joint_def(d, lambda i: bodies[i])
            e.call(b2exe.CREATE_JOINT, [p], this=x.world)

def _digest_stage(job):
    n, steps = job
    out = os.path.join(DATA, 'stages', 'stage%03d.trace' % n)
    failed = make('stage', str(n), steps, out, log=lambda *a: None, verify_steps=60, compact=True)
    return n, [f[0] for f in failed]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('kind', choices=['stage', 'scene', 'all', 'allstages', 'check'])
    ap.add_argument('name', nargs='?')
    ap.add_argument('last', nargs='?')
    ap.add_argument('--steps', type=int, default=DEFAULT_STEPS)
    ap.add_argument('--out')
    ap.add_argument('--verify', type=int, default=0, help='also step the game-spawned world N steps and compare')
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 1)
    ap.add_argument('--digest', action='store_true',
                    help="per step only the contact count and a hash of the body/joint state ('h' lines)")
    a = ap.parse_args()
    if a.kind in ('stage', 'scene'):
        out = a.out or os.path.join(DATA, ('stage%03d' % int(a.name) if a.kind == 'stage' else a.name) + '.trace')
        make(a.kind, a.name, a.steps, out, verify_steps=a.verify, compact=a.digest)
    elif a.kind == 'all':
        names = []
        for sc in list(SCENES) + ['rand%d' % n for n in DEFAULT_RANDOM]:
            out = os.path.join(DATA, sc + '.trace')
            make('scene', sc, a.steps, out)
            names.append(os.path.basename(out))
        for n in DEFAULT_STAGES:
            out = os.path.join(DATA, 'stage%03d.trace' % n)
            make('stage', str(n), a.steps, out, verify_steps=60)
            names.append(os.path.basename(out))
        with open(os.path.join(ROOT, 'tests', 'data', 'golden_index.txt'), 'w') as f:
            f.write('# golden traces checked by test_golden (paths relative to tests/data/golden)\n')
            f.write('\n'.join(names) + '\n')
    elif a.kind == 'allstages':
        # every stagedataNNN.dat as a digest trace in tests/data/golden/stages/
        import glob, multiprocessing as mp
        nums = sorted(int(os.path.basename(f)[9:12]) for f in glob.glob(os.path.join(STAGE_DIR, 'stagedata*.dat')))
        jobs = [(n, a.steps) for n in nums]
        with mp.Pool(a.jobs) as pool:
            res = pool.map(_digest_stage, jobs, chunksize=1)
        bad = [(n, f) for n, f in res if f]
        with open(os.path.join(ROOT, 'tests', 'data', 'golden_stages.txt'), 'w') as f:
            f.write('# digest traces of every stage (tools/golden/make_trace.py allstages),\n'
                    '# checked by test_golden --stages [--sim]; paths relative to tests/data/golden\n')
            f.write(''.join('stages/stage%03d.trace\n' % n for n, _ in res))
        print('%d stages written, %d with failed creation callbacks: %s' % (len(res), len(bad), bad))
    elif a.kind == 'check':
        lo, hi = int(a.name), int(a.last)
        for n in range(lo, hi + 1):
            try:
                x, rec, objs, failed = build_stage(n, log=lambda s: None)
                y = Exe(listener='none')
                by = replay(y, rec.ops)
                bx = {idx: ptr for ptr, idx in rec.body_idx.items()}
                diffs = compare_worlds(x, bx, y, by)
                print('stage %03d: %2d objs %3d ops failed=%s diffs=%d %s' % (
                    n, len(objs), len(rec.ops), [f[0] for f in failed], len(diffs), diffs[:2]))
            except Exception as ex:
                print('stage %03d: ERROR %s' % (n, ex))
            sys.stdout.flush()

if __name__ == '__main__':
    main()
