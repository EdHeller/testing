# gen_parts.py - generate src/game/parts_gen.c (one creation function per
# part type, straight-line Box2D calls in the exe's order) and
# tests/data/parts_expected.txt from a sweep.py recording.
#   python3 sweep.py sweep.json && python3 gen_parts.py sweep.json
# Each recorded def field is fitted by fit.py to c + kx*x + ky*y + A(angle)
# + P(param) per mirror flag; the few fields that do not fit are produced by
# the Box2D Initialize helpers the exe itself calls (OVERRIDE below).
import sys, os, json, struct, csv, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fit

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..'))
EXE = os.environ.get('COROPATA_EXE', __import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', '..', 'gamedata/coropata.exe'))
CSV = os.environ.get('COROPATA_PARTS_CSV', __import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', '..', 'gamedata/extracted_us/data/stage/partsdata_u.csv'))

# Joint/body fields the exe gets from b2*JointDef::Initialize (which depend on
# the bodies' rotation matrices, so they are computed by our engine too).
# Keys: (type, op index) -> C statement; J1/J2 = body1/body2 of the joint.
ROPE = {47: 0xa800, 59: 0x4000}
OVERRIDE = {}
for t, dd in ROPE.items():
    OVERRIDE[(t, 7)] = ('{ b2Vec2 wc = b2Body_GetWorldCenter(J1);\n'
                        '      b2PulleyJointDef_Initialize(&d, J1, J2, wc, wc, wc,\n'
                        '        b2V(x + fx_mul(P_S16(a), 0x%x), y - fx_mul(P_C16(a), 0x%x)), 0x80000); }' % (dd, dd))
OVERRIDE[(56, 8)] = 'b2PrismaticJointDef_Initialize(&d, J1, J2, b2V(x, y), b2V(0, 0x10000));'
OVERRIDE[(57, 8)] = 'b2PrismaticJointDef_Initialize(&d, J1, J2, b2Body_GetPosition(J2), b2V(m ? -0x10000 : 0x10000, 0));'
# body def fields with an angle*param interaction (string end of 47/59)
CUSTOM_FIELD = {}
for t, dd in ROPE.items():
    CUSTOM_FIELD[(t, (4, 'position', 0))] = 'x + fx_mul(P_S16(a), P_UP(p) + 0x%x)' % dd
    CUSTOM_FIELD[(t, (4, 'position', 1))] = 'y - fx_mul(P_C16(a), P_UP(p) + 0x%x)' % dd

PARAM_KIND = {11: 'PARAM_LENGTH', 45: 'PARAM_LENGTH', 46: 'PARAM_LENGTH', 73: 'PARAM_LENGTH',
              67: 'PARAM_LENGTH', 68: 'PARAM_LENGTH', 44: 'PARAM_WH', 74: 'PARAM_WH',
              47: 'PARAM_STRING', 59: 'PARAM_STRING'}

BODY_F = {'mass': 'massData.mass', 'center': 'massData.center', 'I': 'massData.I', 'position': 'position',
          'angle': 'angle', 'linearDamping': 'linearDamping', 'angularDamping': 'angularDamping',
          'allowSleep': 'allowSleep', 'isSleeping': 'isSleeping', 'fixedRotation': 'fixedRotation',
          'isBullet': 'isBullet', 'userData': None}
SHAPE_F = {'friction': 'friction', 'restitution': 'restitution', 'density': 'density', 'isSensor': 'isSensor',
           'category': 'filter.categoryBits', 'mask': 'filter.maskBits', 'group': 'filter.groupIndex',
           'localPosition': 'localPosition', 'radius': 'radius', 'vertices': 'vertices', 'userData': None}

def cexpr(e):
    parts = []
    if e['c'] or not (e['kx'] or e['ky'] or e['a'] or e['p']):
        parts.append(str(e['c']) if -0x10000 < e['c'] < 0x10000 else ('-0x%x' % -e['c'] if e['c'] < 0 else '0x%x' % e['c']))
    for k, n in ((e['kx'], 'x'), (e['ky'], 'y')):
        if k: parts.append(('' if k > 0 else '-') + n)
    if e['a']:
        a = e['a']
        if a[0] == 'rad': parts.append(('' if a[1] > 0 else '-') + 'P_RAD(a)')
        elif a[0] == 'rad15': parts.append(('' if a[1] > 0 else '-') + 'P_RAD(a & 0x7fff)')
        else: parts.append('fx_mul(P_S16(a), %d) + fx_mul(P_C16(a), %d)' % (a[1], a[2]))
    if e['p']:
        n, k = e['p']
        parts.append(('' if k > 0 else '-') + {'gL': 'P_G(P_L(p))', 'gnL': 'P_G(-P_L(p))', 'gH': 'P_G(P_H(p))',
                                                 'gnH': 'P_G(-P_H(p))', 'uP': 'P_UP(p)'}[n])
    s = ' + '.join(parts).replace('+ -', '- ')
    return s

def same(e0, e1): return e0 == e1

def fexpr(t, ex, m_ex, key):
    """C expression for field key; m_ex is the mirrored program's exprs or None"""
    if (t, key) in CUSTOM_FIELD: return CUSTOM_FIELD[(t, key)]
    e0 = ex.get(key)
    if e0 is None: return None
    if m_ex is None or same(e0, m_ex[key]): return cexpr(e0)
    return '(m ? %s : %s)' % (cexpr(m_ex[key]), cexpr(e0))

def is_zero(t, ex, m_ex, key):
    if (t, key) in CUSTOM_FIELD: return False
    z = lambda e: e is not None and e == dict(c=0, kx=0, ky=0, a=None, p=None)
    return z(ex.get(key)) and (m_ex is None or z(m_ex.get(key)))

def bref(i): return 'w_ground' if i == -1 else 'B[%d]' % i

def emit_program(t, sig, ex, m_ex, ind):
    """ex: exprs of mirror 0 (or the only program); m_ex: mirror-1 exprs if same structure"""
    L = []; o = lambda s: L.append(ind + s)
    nb = 0; nj = 0
    for i, op in enumerate(sig):
        k = op[0]
        def fields(fmap, keep_zero=False):
            for f, cf in fmap.items():
                if cf is None: continue
                keys = [kk for kk in ex if kk[0] == i and kk[1] == f]
                if not keys: continue
                if f == 'vertices':
                    for j in range(max(kk[2] for kk in keys) + 1):
                        xs, ys = fexpr(t, ex, m_ex, (i, f, j, 0)), fexpr(t, ex, m_ex, (i, f, j, 1))
                        o('  d.vertices[%d] = b2V(%s, %s);' % (j, xs, ys))
                elif len(keys) == 2:
                    if not keep_zero and all(is_zero(t, ex, m_ex, kk) for kk in keys): continue
                    xs, ys = fexpr(t, ex, m_ex, (i, f, 0)), fexpr(t, ex, m_ex, (i, f, 1))
                    if xs is None or ys is None: continue
                    o('  d.%s = b2V(%s, %s);' % (cf, xs, ys))
                else:
                    if not keep_zero and is_zero(t, ex, m_ex, keys[0]): continue
                    v = fexpr(t, ex, m_ex, keys[0])
                    if v is not None: o('  d.%s = %s;' % (cf, v))
        if k == 'body':
            o('{ b2BodyDef d; memset(&d, 0, sizeof d);')
            fields(BODY_F)
            o('  B[%d] = b2World_CreateBody(w, &d); }' % nb); nb += 1
        elif k == 'shape':
            o('{ b2ShapeDef d; memset(&d, 0, sizeof d); d.type = %s;' % ('e_circleShape' if op[2] == 0 else 'e_polygonShape'))
            if op[2] == 1: o('  d.vertexCount = %d;' % op[3])
            fields(SHAPE_F)
            o('  b2Body_CreateShape(%s, &d); }' % bref(op[1]))
        elif k == 'mass':
            o('b2Body_SetMassFromShapes(%s);' % bref(op[1]))
        elif k == 'xform':
            o('b2Body_SetXForm(%s, b2V(%s, %s), %s);' % (bref(op[1]), fexpr(t, ex, m_ex, (i, 'position', 0)),
                                                          fexpr(t, ex, m_ex, (i, 'position', 1)),
                                                          fexpr(t, ex, m_ex, (i, 'angle'))))
        elif k == 'userdata':
            o('b2Body_SetUserData(%s, ud);' % bref(op[1]))
        elif k == 'joint':
            jt, b1, b2 = op[1], op[2], op[3]
            o('{ b2JointDef d; memset(&d, 0, sizeof d); d.type = (b2JointType)%d;' % jt)
            o('  d.body1 = %s; d.body2 = %s;' % (bref(b1), bref(b2)))
            if (t, i) in OVERRIDE:
                o('  ' + OVERRIDE[(t, i)].replace('J1', bref(b1)).replace('J2', bref(b2)))
            names = sorted({kk[1] for kk in ex if kk[0] == i} - {'userData'})
            fm = {n: n for n in names}
            fields(fm, keep_zero=(t, i) in OVERRIDE)
            o('  J[%d] = b2World_CreateJoint(w, &d); }' % nj); nj += 1
        elif k == 'destroy':
            o('b2World_DestroyBody(w, %s);' % bref(op[1]))
    return L, nb, nj

def gen(d):
    out = ['/* parts_gen.c - GENERATED by tools/re/parts/gen_parts.py from emulator',
           ' * recordings of coropata.exe part create callbacks. Do not edit by hand;',
           ' * see docs/PARTS.md. */',
           '#include <string.h>', '#include "parts_internal.h"', '']
    stats = {}
    for t in range(80):
        res = fit.fit_type(d[str(t)])
        (s0, e0, bad0, _), (s1, e1, bad1, _) = res[0], res[1]
        for m, bad in ((0, bad0), (1, bad1)):
            for key in bad:
                if (t, key) in CUSTOM_FIELD: continue
                if (t, key[0]) in OVERRIDE: continue
                raise SystemExit('type %d m%d: unfit field %r' % (t, m, key))
        for (ct, key) in CUSTOM_FIELD:
            if ct == t: e0[key] = e1[key] = dict(custom=key)
        out.append('/* %d %s */' % (t, IDS[t]))
        out.append('static void part_%02d(PartCtx *c)' % t)
        out.append('{')
        out.append('    PART_LOCALS(c);')
        if s0 == s1:
            L, nb, nj = emit_program(t, s0, e0, e1, '    ')
            out += L
        else:
            out.append('    if (m) {')
            L, nb, nj = emit_program(t, s1, e1, None, '        '); out += L
            out.append('    } else {')
            L2, nb2, nj2 = emit_program(t, s0, e0, None, '        '); out += L2
            out.append('    }')
            nb, nj = max(nb, nb2), max(nj, nj2)
            stats.setdefault('split', []).append(t)
        out.append('    c->nb = %d; c->nj = %d;' % (nb, nj) if s0 == s1 else '    c->nb = m ? %d : %d; c->nj = m ? %d : %d;' % (
            sum(1 for o in s1 if o[0] == 'body'), sum(1 for o in s0 if o[0] == 'body'),
            sum(1 for o in s1 if o[0] == 'joint'), sum(1 for o in s0 if o[0] == 'joint')))
        out.append('}')
        out.append('')
    out.append('const PartCreateFn g_partCreate[PART_COUNT] = {')
    out += ['    part_%02d,' % t for t in range(80)]
    out.append('};')
    out.append('')
    # static info
    exe = open(EXE, 'rb').read()
    def rd32(va):
        # PE: find section
        pe = struct.unpack_from('<I', exe, 0x3c)[0]
        ns = struct.unpack_from('<H', exe, pe + 6)[0]; oh = struct.unpack_from('<H', exe, pe + 20)[0]
        base = struct.unpack_from('<I', exe, pe + 24 + 28)[0]
        for s in range(ns):
            o = pe + 24 + oh + 40 * s
            vs, va0, rs, ro = struct.unpack_from('<IIII', exe, o + 8)
            if base + va0 <= va < base + va0 + max(vs, rs):
                return struct.unpack_from('<I', exe, ro + va - base - va0)[0]
        raise KeyError(hex(va))
    out.append('const PartInfo g_partInfo[PART_COUNT] = {')
    for t in range(80):
        desc = [rd32(0x49a4f8 + t * 0x2c + 4 * i) for i in range(11)]
        dp = fitdefault(t)
        # no game text in src/: name_en is the port's own label; the real
        # English names come from the user's partsdata_u.csv at run time.
        out.append('    { "%s", "%s", %s, 0x%x,' % (IDS[t], IDS[t], PARAM_KIND.get(t, 'PARAM_NONE'), dp))
        out.append('      { %s } },' % ', '.join('0x%x' % v for v in desc))
    out.append('};')
    return '\n'.join(out) + '\n', stats

def fitdefault(t):
    import sweep
    return sweep.DEFAULT.get(t, 0)

def expected(d):
    """final world state for a few cases per type"""
    L = ['# parts_expected.txt - GENERATED by tools/re/parts/gen_parts.py: final',
         '# Box2D state after each part create callback ran in coropata.exe.',
         '# case type flags x y angle param',
         '# body px py c0x c0y R11 R21 a lcx lcy mass invMass I invI',
         '# shape body type sweepRadius density friction restitution cat mask group sensor',
         '#   circle: lx ly radius | poly: n cx cy (vx vy)*n (nx ny)*n (cvx cvy)*n',
         '# joint type b1 b2 a1x a1y a2x a2y']
    for t in range(80):
        for r in d[str(t)]:
            i = r['in']
            if i['name'] not in ('base', 'v1', 'v2', 'a1234'): continue
            L.append('case %d %d %d %d %d %d' % (t, i['f'], i['x'], i['y'], i['a'], i['p']))
            st = r['state']
            for b in st['bodies']:
                L.append('body %d %d %d %d %d %d %d %d %d %d %d %d %d' % (
                    b['position'][0], b['position'][1], b['c'][0], b['c'][1], b['R'][0], b['R'][1], b['a'],
                    b['localCenter'][0], b['localCenter'][1], b['mass'], b['invMass'], b['I'], b['invI']))
            for s in st['shapes']:
                h = 'shape %d %d %d %d %d %d %d %d %d %d' % (s['body'], s['type'], s['sweepRadius'], s['density'],
                    s['friction'], s['restitution'], s['category'], s['mask'], s['group'], s['isSensor'])
                if s['type'] == 0:
                    h += ' %d %d %d' % (s['localPosition'][0], s['localPosition'][1], s['radius'])
                else:
                    h += ' %d %d %d' % (s['vertexCount'], s['centroid'][0], s['centroid'][1])
                    for f in ('vertices', 'normals', 'coreVertices'):
                        h += ''.join(' %d %d' % tuple(v) for v in s[f])
                L.append(h)
            for j in st['joints']:
                L.append('joint %d %d %d %d %d %d %d' % (j['type'], -1 if j['body1'] == -1 else j['body1'],
                         -1 if j['body2'] == -1 else j['body2'], *j['anchor1'], *j['anchor2']))
            L.append('end')
    return '\n'.join(L) + '\n'

t = open(CSV, 'rb').read().decode('utf-16')
NAMES = [r[0].split('\n')[0].strip('　 ') for r in csv.reader(io.StringIO(t)) if r]
IDS = ['himawari', 'banana', 'fan', 'magnet', 'cannonball', 'butterfly', 'box', 'cake', 'radish', 'candy',
       'riceball', 'asphalt', 'arrow', 'fuji2', 'woodboard', 'greenboard', 'log', 'baseball', 'basketball',
       'beachball', 'seesaw', 'geotail', 'balloon', 'dart', 'cart', 'flashlight', 'mirror', 'discoball', 'lens',
       'candle', 'bomb', 'ironboard', 'hotairballoon', 'rocket', 'paperplane', 'hammer', 'bridge', 'pole', 'cross',
       'catapult', 'spring', 'egg', 'bucket', 'basket', 'concretewall', 'linoleum', 'tatami', 'ironball', 'momo',
       'tsubasa', 'kirari', 'nozomi', 'haruka', 'hinotori', 'pin', 'scissors', 'jackbox', 'puncher',
       'unstablefloor', 'boardstring', 'bigballoon', 'bubble', 'bubblemachine', 'starmarker', 'lowtable',
       'spinboard', 'guardrail', 'telpole', 'column', 'watermelon', 'pen', 'invitation', 'bunny', 'sand', 'wall',
       'tsubasa2', 'swimtop_w', 'swimbot_w', 'swimtop_b', 'swimbot_b']
assert len(NAMES) == 80 and len(IDS) == 80

if __name__ == '__main__':
    d = json.load(open(sys.argv[1]))
    src, stats = gen(d)
    open(os.path.join(ROOT, 'src/game/parts_gen.c'), 'w').write(src)
    os.makedirs(os.path.join(ROOT, 'tests/data'), exist_ok=True)
    open(os.path.join(ROOT, 'tests/data/parts_expected.txt'), 'w').write(expected(d))
    print('ok', stats)
