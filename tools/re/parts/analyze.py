# analyze.py - record each part under input variations and report which
# recorded def fields depend on x / y / angle / mirror flag / param.
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rec2 import Rec2
import rx

PARAMETRIC = {11: [8, 16, 40, 100, 255], 45: [8, 16, 64, 200], 46: [8, 16, 64, 200], 73: [8, 16, 64, 200],
              44: [0x200020, 0x400020, 0x100060, 0x80030], 74: [0x200020, 0x680020, 0x300020, 0x480028],
              47: [16, 48, 64, 128], 59: [32, 64, 104, 128], 67: [16, 48, 88, 200], 68: [16, 48, 144, 200]}

def default_param(t):
    return rx.u32(0x49a4f8 + t * 0x2c + 0x20)

def flatten(o, pre=''):
    out = {}
    if isinstance(o, dict):
        for k, v in o.items(): out.update(flatten(v, pre + '.' + k))
    elif isinstance(o, list):
        for i, v in enumerate(o): out.update(flatten(v, pre + '[%d]' % i))
    else:
        out[pre] = o
    return out

def rec(t, x, y, a, f, p):
    try:
        return Rec2().make(t, x, y, a, f, p)
    except Exception as ex:
        return dict(error=str(ex))

def variations(t):
    p0 = default_param(t)
    base = (t, 0x100000, 0xc0000, 0, 2, p0)
    V = {'base': base,
         'x': (t, 0x123456, 0xc0000, 0, 2, p0), 'y': (t, 0x100000, 0x9abcd, 0, 2, p0),
         'a1': (t, 0x100000, 0xc0000, 0x1234, 2, p0), 'a4': (t, 0x100000, 0xc0000, 0x4000, 2, p0),
         'm': (t, 0x100000, 0xc0000, 0, 3, p0), 'f8': (t, 0x100000, 0xc0000, 0, 10, p0),
         'f16': (t, 0x100000, 0xc0000, 0, 0x12, p0), 'f32': (t, 0x100000, 0xc0000, 0, 0x22, p0)}
    for i, p in enumerate(PARAMETRIC.get(t, [])):
        V['p%d' % i] = (t, 0x100000, 0xc0000, 0, 2, p)
    return V

if __name__ == '__main__':
    types = [int(a) for a in sys.argv[1:]] or range(80)
    allres = {}
    for t in types:
        V = variations(t)
        R = {k: rec(*v) for k, v in V.items()}
        allres[t] = dict(inputs=V, results=R)
        b = R['base']
        if 'error' in b:
            print(t, 'ERROR', b['error']); continue
        fb = flatten(b['log'])
        ops = [l[0] for l in b['log']]
        print('== %d ops=%s' % (t, ' '.join(ops)))
        for k in V:
            if k == 'base': continue
            r = R[k]
            if 'error' in r: print('  %s: ERROR %s' % (k, r['error'])); continue
            if [l[0] for l in r['log']] != ops:
                print('  %s: op sequence differs: %s' % (k, ' '.join(l[0] for l in r['log']))); continue
            fr = flatten(r['log'])
            diff = [kk for kk in fb if fr.get(kk) != fb[kk]]
            if diff:
                print('  %s: %s' % (k, ', '.join('%s:%s->%s' % (d, fb[d], fr.get(d)) for d in diff[:14])) + (' ...+%d' % (len(diff) - 14) if len(diff) > 14 else ''))
    out = os.environ.get('ANALYZE_OUT')
    if out:
        json.dump(allres, open(out, 'w'))
