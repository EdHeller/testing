# For every part type: create it in the emulated exe and report which sprite
# set / animation its sprite player (obj+0x58) starts on, plus its draw fn.
# Sprite player layout (from 0x466970): +4 frame index, +0x18 frame list,
# +0x24 cell table.  Run with python3 -I; COROPATA_EXE / COROPATA_EXTRACTED.
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sprite_rec as SR

ANIMS, CELLS, NSETS = 0x4a0060, 0x4b09a0, 121

def tables(e):
    cells = {e.rd32(CELLS + 4 * s): s for s in range(NSETS)}
    anims = {}
    for s in range(NSETS):
        at = e.rd32(ANIMS + 4 * s); k = 0
        while at:
            fp = e.rd32(at + 16 * k + 4)
            if not fp: break
            anims.setdefault(fp, (s, k)); k += 1
    return cells, anims

out = {}
for t in range(80):
    try:
        r = SR.SpriteRec(); e = r.e
        obj = r.make(t, 0x80000, 0x60000, 0, 0, 0)
        cells, anims = tables(e)
        sp = e.rd32(obj + 0x58)
        rec = dict(draw=e.rd32(obj + 0x44))
        if sp:
            ct, fl = e.rd32(sp + 0x24), e.rd32(sp + 0x18)
            rec.update(set=cells.get(ct), anim=anims.get(fl), frame=e.rd32(sp + 4))
        out[t] = rec
    except Exception as ex:
        out[t] = dict(error=str(ex))
    print(t, out[t], flush=True)
json.dump(out, open(sys.argv[1] if len(sys.argv) > 1 else '/dev/stdout', 'w'), indent=1)
