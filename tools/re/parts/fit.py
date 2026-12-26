# fit.py - fit every numeric field recorded by sweep.py to a closed-form
# expression of the placement inputs (x, y, angle, param) per mirror flag.
import math, json, sys

SIN = [round(math.sin(2 * math.pi * i / 4096) * 4096) for i in range(4096)]
COS = [round(math.cos(2 * math.pi * i / 4096) * 4096) for i in range(4096)]
def S16(a): return SIN[(a & 0xffff) >> 4] << 4
def C16(a): return COS[(a & 0xffff) >> 4] << 4
def mul(a, b): return (a * b + 0x8000) >> 16
def rad(a): return ((a & 0xffff) * 0x3243f) >> 15
def s16(v): v &= 0xffff; return v - 0x10000 if v & 0x8000 else v
def g(v): return (v >> 1) << 12
PTERMS = {
    'gL':  lambda p: g(p & 0xffff), 'gnL': lambda p: g(-(p & 0xffff)),
    'gH':  lambda p: g(s16(p >> 16)), 'gnH': lambda p: g(-s16(p >> 16)),
    'uP':  lambda p: p << 12,
}
X0, Y0 = 0x100000, 0xc0000

def leaves(log):
    """split an op log into (structure signature, {path: value})"""
    sig = []; vals = {}
    for i, op in enumerate(log):
        k = op[0]
        if k == 'body':
            sig.append(('body',)); d = op[1]
        elif k == 'shape':
            d = op[2]; sig.append(('shape', op[1], d['type'], d.get('vertexCount')))
        elif k == 'joint':
            d = op[1]; sig.append(('joint', d['type'], d['body1'], d['body2']))
        elif k == 'xform':
            sig.append(('xform', op[1])); d = dict(position=op[2], angle=op[3])
        else:
            sig.append((k, op[1])); d = {}
        for f, v in d.items():
            if f in ('body1', 'body2', 'type', 'vertexCount'): continue
            if isinstance(v, list):
                if v and isinstance(v[0], list):
                    for j, vv in enumerate(v):
                        vals[(i, f, j, 0)] = vv[0]; vals[(i, f, j, 1)] = vv[1]
                else:
                    vals[(i, f, 0)] = v[0]; vals[(i, f, 1)] = v[1]
            else:
                vals[(i, f)] = v
    return tuple(sig), vals

def fit_field(rs, key):
    """rs: name -> (inputs, vals). returns expr dict or None"""
    b = rs['base'][1][key]
    e = dict(c=b, kx=0, ky=0, a=None, p=None)
    for nm, d, kk in (('dx', 0x123456 - X0, 'kx'), ('dy', 0x9abcd - Y0, 'ky')):
        diff = rs[nm][1][key] - b
        if diff % d or diff // d not in (-1, 0, 1): return None
        e[kk] = diff // d
    e['c'] = b - e['kx'] * X0 - e['ky'] * Y0
    angs = [(r[0]['a'], r[1][key] - b) for n, r in rs.items() if n[0] == 'a']
    if any(f for _, f in angs):
        ok = None
        for k in (1, -1):
            if all(f == k * rad(a) for a, f in angs): ok = ('rad', k); break
            if all(f == k * rad(a & 0x7fff) for a, f in angs): ok = ('rad15', k); break
        if not ok:
            f4 = dict(angs)[0x4000]; f8 = dict(angs)[0x8000]
            if f8 % 2 == 0:
                d2 = -f8 // 2; d1 = f4 + d2
                if all(f == mul(S16(a), d1) + mul(C16(a), d2) - d2 for a, f in angs):
                    ok = ('rot', d1, d2); e['c'] -= d2
        if not ok: return None
        e['a'] = ok
    ps = [(r[0]['p'], r[1][key] - b) for n, r in rs.items() if n[0] == 'p']
    p0 = rs['base'][0]['p']
    if any(f for _, f in ps):
        ok = None
        for tn, T in PTERMS.items():
            for k in (1, -1):
                if all(f == k * (T(p) - T(p0)) for p, f in ps): ok = (tn, k); break
            if ok: break
        if not ok: return None
        e['p'] = ok; e['c'] -= ok[1] * PTERMS[ok[0]](p0)
    return e

def evaluate(e, x, y, a, p):
    v = e['c'] + e['kx'] * x + e['ky'] * y
    if e['a']:
        if e['a'][0] == 'rad': v += e['a'][1] * rad(a)
        elif e['a'][0] == 'rad15': v += e['a'][1] * rad(a & 0x7fff)
        else: v += mul(S16(a), e['a'][1]) + mul(C16(a), e['a'][2])
    if e['p']: v += e['p'][1] * PTERMS[e['p'][0]](p)
    return v

def fit_type(recs):
    """recs: list of sweep results for one type. returns {m: (sig, exprs, bad)}"""
    out = {}
    for m in (0, 1):
        rs = {}; sigs = set()
        for r in recs:
            if r['in']['m'] != m: continue
            sig, vals = leaves(r['log']); sigs.add(sig)
            rs[r['in']['name']] = (r['in'], vals)
        if len(sigs) != 1:
            out[m] = (None, None, ['structure varies'], rs); continue
        sig = sigs.pop(); exprs = {}; bad = []
        for key in rs['base'][1]:
            e = fit_field({n: v for n, v in rs.items() if n[0] != 'v'}, key)
            if e:
                for vn in ('v1', 'v2'):
                    i, vals = rs[vn]
                    if evaluate(e, i['x'], i['y'], i['a'], i['p']) != vals[key]: e = None; break
            if e: exprs[key] = e
            else: bad.append(key)
        out[m] = (sig, exprs, bad, rs)
    return out

if __name__ == '__main__':
    d = json.load(open(sys.argv[1]))
    for t in sorted(d, key=int):
        res = fit_type(d[t])
        for m, (sig, ex, bad, rs) in res.items():
            if bad: print(t, m, len(bad), bad[:6])
