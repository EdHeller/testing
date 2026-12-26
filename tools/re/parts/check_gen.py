# check_gen.py - run the generated C creation code against stub_b2.c and diff
# every recorded def field with the exe recording (sweep.json). Fields that
# the real code gets from b2*JointDef_Initialize are skipped (engine-dependent).
#   python3 check_gen.py sweep.json path/to/stub_parts
import sys, json, subprocess
sys.path.insert(0, __import__('os').path.dirname(__file__))
import fit, gen_parts

d = json.load(open(sys.argv[1])); exe = sys.argv[2]
bad = 0; n = 0
SKIP_INIT = {'localAnchor1', 'localAnchor2', 'localAxis1', 'referenceAngle'}
for t in sorted(d, key=int):
    for r in d[t]:
        i = r['in']
        out = subprocess.run([exe, t, str(i['x']), str(i['y']), str(i['a']), str(i['f']), str(i['p'])],
                             capture_output=True, text=True).stdout
        got = [json.loads(l) for l in out.splitlines()]
        cnt = got.pop()
        want = r['log']; n += 1
        msgs = []
        if [g[0] for g in got] != [w[0] for w in want]:
            msgs.append('ops %s vs %s' % ([g[0] for g in got], [w[0] for w in want]))
        else:
            for k, (g, w) in enumerate(zip(got, want)):
                if g[0] == 'xform' or g[0] in ('mass', 'userdata', 'destroy'):
                    if g[1:] != w[1:]: msgs.append('%d %s %s vs %s' % (k, g[0], g[1:], w[1:]))
                    continue
                gd, wd = g[-1], w[-2]
                if g[0] == 'shape' and g[1] != w[1]: msgs.append('%d shape body' % k)
                for f, val in gd.items():
                    ov = (int(t), k) in gen_parts.OVERRIDE
                    if ov and (f in SKIP_INIT or f.startswith('ground')): continue
                    if wd.get(f) != val: msgs.append('%d %s.%s %s vs %s' % (k, g[0], f, val, wd.get(f)))
        nb = sum(1 for w in want if w[0] == 'body'); nj = sum(1 for w in want if w[0] == 'joint')
        if cnt[1:] != [nb, nj]: msgs.append('counts %s' % cnt)
        if msgs:
            bad += 1
            if bad < 10: print(t, i, msgs[:4])
print('checked', n, 'bad', bad)
