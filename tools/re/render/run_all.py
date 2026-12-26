import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sprite_rec as s
inst = s.stage_instances()
out = {}
for t in range(80):
    x, y, a, fl, p, p2, f = inst.get(t, [(0x80000, 0x60000, 0, 0, 0, 0, '-')])[0]
    try:
        out[t] = s.analyse(t, 0x80000, 0x60000, 0, 0, p, p2)
        out[t]['param'] = p; out[t]['param2'] = p2
    except Exception as ex:
        out[t] = dict(error=str(ex))
    print(t, 'ok' if 'error' not in out[t] else out[t]['error'], file=sys.stderr)
json.dump(out, open(sys.argv[1], 'w'), indent=1, default=str)
