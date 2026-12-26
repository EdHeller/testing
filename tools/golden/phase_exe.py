#!/usr/bin/env python3
"""Dump the exe's island-solve phases for one step of a golden scene/stage,
in the same format as `test_golden --phase STEP trace` prints for the C engine:
    p PHASE ITER b IDX cx cy a vx vy w
Phases (hooked at the island solver's calls, b2Island::Solve 0x44cc..):
  0 before b2ContactSolver ctor (velocities integrated)   0x44fe60
  1 before SolveVelocityConstraints, per iteration         0x4507b0
  2 before FinalizeVelocityConstraints                     0x450ca0
  3 before SolvePositionConstraints, per iteration         0x450d50
  4 before Report                                          0x44d4b0
  11, 13, 14: the same points inside b2Island::SolveTOI (0x44d300)
usage: phase_exe.py scene NAME STEP | stage N STEP
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import b2exe, make_trace as mt
from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EBP, UC_X86_REG_EAX

PHASES = {0x44fe60: 0, 0x4507b0: 1, 0x450ca0: 2, 0x450d50: 3, 0x44d4b0: 4}
ISLAND_LO, ISLAND_HI = 0x44cc00, 0x44d300   # b2Island::Solve body
TOI_LO, TOI_HI = 0x44d300, 0x44d4b0         # b2Island::SolveTOI body

def build(kind, name):
    if kind == 'stage':
        x, rec, objs, failed = mt.build_stage(int(name), log=lambda *a: None)
        ops = rec.ops
    else:
        t = b2exe.Exe(listener='none')
        sb = mt.SceneBuilder(t)
        mt.SCENES[name](sb)
        ops = mt.fix_revolute_anchors(t, sb.ops)
    y = b2exe.Exe(listener='none')
    by = b2exe.replay(y, ops)
    return y, {p: i for i, p in by.items()}

def main():
    kind, name, step = sys.argv[1], sys.argv[2], int(sys.argv[3])
    y, p2i = build(kind, name)
    e = y.e
    iters = {}
    on = [False]
    def hook(uc, addr, size, ud):
        try:
            _hook(uc, addr)
        except Exception as ex:
            print('hook error', ex, file=sys.stderr)
    def _hook(uc, addr):
        ph = PHASES.get(addr)
        if ph is None or not on[0]:
            return
        ret = e.rd32(uc.reg_read(UC_X86_REG_ESP))
        ebp = uc.reg_read(UC_X86_REG_EBP)
        if ISLAND_LO <= ret < ISLAND_HI:
            isl = e.rd32(ebp - 0x38)
        elif TOI_LO <= ret < TOI_HI:      # b2Island::SolveTOI: phases 10+
            if ph == 0:
                return
            ph += 10
            isl = e.rd32(ebp - 0x3c)
        else:
            return
        bodies, n = e.rd32(isl + 8), e.rd32(isl + 0x14)
        it = iters.get(ph, 0)
        iters[ph] = it + 1
        if ph in (0, 11) and it == 0 or ph == 0:
            pass
        if ph == 0:
            iters.clear()
            it = 0
        for i in range(n):
            b = e.rd32(bodies + 4 * i)
            st = y.body_state(b)
            print('p %d %d b %d %d %d %d %d %d %d' % (ph, it, p2i.get(b, -1), st['cx'], st['cy'], st['a'],
                                                     st['vx'], st['vy'], st['w']))
    # hooks must exist before the code is first translated (Unicorn caches
    # translated blocks; a hook added later may not fire)
    for a in PHASES:
        e.uc.hook_add(UC_HOOK_CODE, hook, begin=a, end=a)
    # b2TimeOfImpact(shape1, sweep1, shape2, sweep2) at 0x4486f0, called from
    # b2World::SolveTOI; print inputs and the result (hooked at the return)
    pend = []
    def sw(p):
        r = [e.rd32(p + o) for o in (0x8, 0xc, 0x10, 0x14, 0x18, 0x1c, 0x20)]
        return [v - (1 << 32) if v & 0x80000000 else v for v in r]
    def toi_in(uc, addr, size, ud):
        if not on[0]:
            return
        esp = uc.reg_read(UC_X86_REG_ESP)
        ret = e.rd32(esp)
        s1, w1, s2, w2 = (e.rd32(esp + 4 * i) for i in range(1, 5))
        b1, b2 = e.rd32(s1 + 0xc), e.rd32(s2 + 0xc)
        pend.append((ret, '%d %s | %d %s' % (p2i.get(b1, -1), ' '.join(map(str, sw(w1))),
                                            p2i.get(b2, -1), ' '.join(map(str, sw(w2))))))
    def toi_out(uc, addr, size, ud):
        if pend and addr == pend[-1][0]:
            ret, txt = pend.pop()
            v = uc.reg_read(UC_X86_REG_EAX)
            print('t %s -> %d' % (txt, v - (1 << 32) if v & 0x80000000 else v))
    e.uc.hook_add(UC_HOOK_CODE, toi_in, begin=0x4486f0, end=0x4486f0)
    e.uc.hook_add(UC_HOOK_CODE, toi_out, begin=0x44ea2b, end=0x44ea2b)
    for _ in range(step - 1):
        y.step()
    on[0] = True
    y.step()

if __name__ == '__main__':
    main()
