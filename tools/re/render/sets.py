# Static decoder for coropata.exe sprite sets (cell + animation tables).
#   set i: anim table  = *(u32*)(0x4a0060 + 4*i)   (16-byte entries)
#          cell table  = *(u32*)(0x4b09a0 + 4*i)   (16-byte cells)
#   cell  = { u32 tex; s16 u, v, w, h, ox, oy }      (texture pixels, pivot)
#   anim  = { u32 ?; u32 frames*; s16 nframes; s16 total; s16 loop; s16 ? }
#           (nframes/total/loop are filled at runtime by 0x461aa0)
#   frame = { s16 cell; s16 duration }  terminated by cell < 0
#           (-1 = loop, other negative = hold last frame)
# Run with python3 -I; COROPATA_EXE selects the executable.
import os, sys, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rx

ANIMS, CELLS, TEXNAMES, NTEX, NSETS = 0x4a0060, 0x4b09a0, 0x4aef20, 105, 121

def s16(v): return v - 0x10000 if v & 0x8000 else v
def cstr(a):
    b = rx.rd(a, 128); return b[:b.index(0)].decode('latin1')
def texnames():
    return [cstr(rx.u32(TEXNAMES + 4 * i)) for i in range(NTEX)]

def anims(s):
    at = rx.u32(ANIMS + 4 * s); out = []; k = 0
    while True:
        fp = rx.u32(at + 16 * k + 4)
        if not fp: break
        fr = []; j = 0
        while True:
            c, d = struct.unpack('<hh', rx.rd(fp + 4 * j, 4))
            if c < 0: term = c; break
            fr.append((c, d)); j += 1
        out.append(dict(frames=fr, loop=(term == -1), term=term)); k += 1
    return out

def cells(s, n):
    ct = rx.u32(CELLS + 4 * s)
    out = []
    for i in range(n):
        tex = rx.u32(ct + 16 * i)
        u, v, w, h, ox, oy = struct.unpack('<6h', rx.rd(ct + 16 * i + 4, 12))
        out.append((tex, u, v, w, h, ox, oy))
    return out

def set_info(s):
    an = anims(s)
    n = 1 + max([c for a in an for c, _ in a['frames']] or [0])
    return an, cells(s, n)

if __name__ == '__main__':
    tn = texnames()
    for s in [int(a) for a in sys.argv[1:]]:
        an, ce = set_info(s)
        print('set', s, 'ncells', len(ce))
        for i, c in enumerate(ce): print('  cell', i, tn[c[0]] if c[0] < NTEX else c[0], c[1:])
        for i, a in enumerate(an): print('  anim', i, a)
