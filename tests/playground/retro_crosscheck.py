#!/usr/bin/env python3
"""Cross-check of the NES, Game Boy / SNES 2bpp and SNES 4bpp tile layouts against the decoding logic of two independent
open-source tile editors (read from their sources): nestile (github.com/tedkotz/nestile, Tile.tobytes/frombytes in nestile.py) and
M1TE2 (github.com/nesdoug/M1TE2, the 4bpp and 2bpp loops in MenuClicks.cs). Their logic is re-typed here, not imported.
and the Mega Drive / Genesis VDP of Genesis Plus GX (github.com/ekeeke/Genesis-Plus-GX, core/vdp_render.c, update_bg_pattern_cache_m5, the
big-endian path: each 32-bit row word is read as nibbles, the lowest nibble being the rightmost pixel).
usage: retro_crosscheck.py <pattern.png (4 colours)> <pattern.chr> <pattern.2bpp> <pattern16.png> <pattern.4bpp> <pattern.md4>
(the files are made by LibreSprite's Convert to...; the YY-CHR check pack has a set)"""
import sys
from PIL import Image
png4, chr_f, bpp2_f, png16, bpp4_f, md4_f = sys.argv[1:7]
ok = True
def report(name, cond):
    global ok; ok &= bool(cond); print(('PASS ' if cond else 'FAIL ') + name)
def tile_px(img, t): return [[img.getpixel(((t % 16) * 8 + x, (t // 16) * 8 + y)) for x in range(8)] for y in range(8)]
# nestile
def nestile_tobytes(pixels):
    hi, lo = bytearray(), bytearray()
    for row in pixels:
        h = l = 0
        for col in row: h = (h << 1) + ((col >> 1) & 1); l = (l << 1) + (col & 1)
        hi.append(h); lo.append(l)
    return bytes(lo + hi)
def nestile_frombytes(d):
    return [[(((d[y + 8] << 1) >> i) & 2) + ((d[y] >> i) & 1) for i in range(7, -1, -1)] for y in range(8)]
img, data = Image.open(png4), open(chr_f, 'rb').read()
report('NES .chr: nestile decodes it to the picture', all(nestile_frombytes(data[t*16:t*16+16]) == tile_px(img, t) for t in range(len(data)//16)))
report('NES .chr: nestile encodes the picture to the same bytes', all(nestile_tobytes(tile_px(img, t)) == data[t*16:t*16+16] for t in range(len(data)//16)))
# M1TE2
def m1te2(d, index, planes):
    out = [[0] * 8 for _ in range(8)]
    for y in range(8):
        b = [d[index + y*2], d[index + y*2 + 1]] + ([d[index + y*2 + 16], d[index + y*2 + 17]] if planes == 4 else [])
        for x in range(7, -1, -1):
            v = 0
            for p in range(planes): v |= (b[p] & 1) << p; b[p] >>= 1
            out[y][x] = v
    return out
d2 = open(bpp2_f, 'rb').read()
report('2bpp (Game Boy / SNES layout): M1TE2 decodes it to the picture', all(m1te2(d2, t*16, 2) == tile_px(img, t) for t in range(len(d2)//16)))
img16, d4 = Image.open(png16), open(bpp4_f, 'rb').read()
report('SNES .4bpp: M1TE2 decodes it to the picture', all(m1te2(d4, t*32, 4) == tile_px(img16, t) for t in range(len(d4)//32)))
# Genesis Plus GX: one pattern = 32 bytes, row y at byte offset y*4, read as a big-endian 32-bit word; pixel c = bp & 15, stored at x ^ 7
def gpgx(d, index):
    out = [[0] * 8 for _ in range(8)]
    for y in range(8):
        bp = int.from_bytes(d[index + y*4:index + y*4 + 4], 'big')
        for x in range(8):
            out[y][x ^ 7] = bp & 15; bp >>= 4
    return out
dm = open(md4_f, 'rb').read()
report('Mega Drive .md4: the Genesis Plus GX VDP decodes it to the picture', all(gpgx(dm, t*32) == tile_px(img16, t) for t in range(len(dm)//32)))
sys.exit(0 if ok else 1)
