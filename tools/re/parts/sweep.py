# sweep.py - record every part's create callback over a grid of inputs
# (position, angle, mirror flag, param) with rec2.Rec2 and save the logs
# + resulting world state as JSON for gen_parts.py.
#   python3 sweep.py OUT.json [types...]
import sys, os, json, multiprocessing as mp
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

X0, Y0 = 0x100000, 0xc0000
ANGLES = [0x1234, 0x4000, 0x8000, 0xc000, 0xfedc, 0x0001, 0x2aaa]
# Strips (11/45/46/73) also take a slope in the high half (signed px, as
# stages use it, e.g. 0xffe80110), so some values vary H too, odd and negative.
SLOPED = [0x100010, 0xffe80110, 0x40058, 0xfff90020]
PARAMS = {11: [8, 16, 40, 100, 255, 7] + SLOPED, 45: [8, 16, 64, 200, 9] + SLOPED,
          46: [8, 16, 64, 200, 9] + SLOPED, 73: [8, 16, 64, 200, 9] + SLOPED,
          44: [0x200020, 0x400020, 0x100060, 0x80030, 0x110023], 74: [0x200020, 0x680020, 0x300020, 0x480028, 0x130031],
          47: [16, 48, 64, 128, 17], 59: [32, 64, 104, 128, 33], 67: [16, 48, 88, 200, 17, 0x100030], 68: [16, 48, 144, 200, 17, 0x100030]}
DEFAULT = {11: 16, 45: 16, 46: 16, 73: 16, 44: 0x200020, 74: 0x200020, 47: 64, 59: 64, 67: 48, 68: 48}

def cases(t):
    p0 = DEFAULT.get(t, 0)
    out = []
    for m in (0, 1):
        f = 2 | m
        out.append(('base', m, X0, Y0, 0, f, p0))
        out.append(('dx', m, 0x123456, Y0, 0, f, p0))
        out.append(('dy', m, X0, 0x9abcd, 0, f, p0))
        for a in ANGLES:
            out.append(('a%04x' % a, m, X0, Y0, a, f, p0))
        for p in PARAMS.get(t, [p0 + 0x10]):
            out.append(('p%x' % p, m, X0, Y0, 0, f, p))
        pv = PARAMS.get(t, [p0])[-1]
        out.append(('v1', m, 0x234567, -0x12345, 0x2345, f, pv))
        out.append(('v2', m, -0x51234, 0x77777, 0xb00b, f, pv))
    return out

def one(job):
    t, c = job
    import rec2
    name, m, x, y, a, f, p = c
    try:
        r = rec2.Rec2().make(t, x & 0xffffffff, y & 0xffffffff, a, f, p)
    except Exception as ex:
        r = dict(error=str(ex))
    r['in'] = dict(name=name, m=m, x=x, y=y, a=a, f=f, p=p)
    return t, r

if __name__ == '__main__':
    out = sys.argv[1]
    types = [int(a) for a in sys.argv[2:]] or list(range(80))
    jobs = [(t, c) for t in types for c in cases(t)]
    res = {}
    with mp.Pool(4) as pool:
        for t, r in pool.imap_unordered(one, jobs, chunksize=4):
            res.setdefault(str(t), []).append(r)
    for v in res.values():
        v.sort(key=lambda r: (r['in']['m'], r['in']['name']))
    json.dump(res, open(out, 'w'))
    print('done', len(jobs))
