#!/usr/bin/env python3
"""Writes a small DNG (96x64, uncompressed RGGB sensor data) made from a known smooth picture, with a colour matrix that makes the camera
colour space sRGB: developed, it must give back the picture (camera_raw_test.py compares it with native LibRaw).  usage: make_test_dng.py out.dng"""
import math, struct, sys
W, H = 96, 64
def scene(x, y): return (0.15 + 0.7 * x / (W - 1), 0.15 + 0.7 * y / (H - 1), 0.15 + 0.7 * (0.5 + 0.5 * math.sin((x + y) / 20.0)))
raw = bytearray()
for y in range(H):
    for x in range(W):
        r, g, b = scene(x, y)
        raw += struct.pack('<H', int([[r, g], [g, b]][y & 1][x & 1] * 65535))
rat = lambda a, b: struct.pack('<II', a, b)
srat = lambda a, b: struct.pack('<ii', a, b)
mat = [3.2406, -1.5372, -0.4986, -0.9689, 1.8758, 0.0415, 0.0557, -0.2040, 1.0570]   # XYZ (D65) -> linear sRGB
data = bytearray(); base = 8
def blob(b):
    off = base + len(data); data.extend(b)
    if len(data) & 1: data.append(0)
    return off
strip = blob(bytes(raw)); name = b'Wasm Test Camera\0'; nameoff = blob(name)
cm = blob(b''.join(srat(int(round(v * 10000)), 10000) for v in mat)); neutral = blob(rat(1, 1) * 3); bl = blob(struct.pack('<4H', 0, 0, 0, 0))
E = sorted([(254, 4, 1, 0), (256, 4, 1, W), (257, 4, 1, H), (258, 3, 1, 16), (259, 3, 1, 1), (262, 3, 1, 32803), (273, 4, 1, strip), (277, 3, 1, 1),
            (278, 4, 1, H), (279, 4, 1, len(raw)), (284, 3, 1, 1), (33421, 3, 2, 2 | (2 << 16)), (33422, 1, 4, 0 | (1 << 8) | (1 << 16) | (2 << 24)),
            (50706, 1, 4, 1 | (4 << 8)), (50708, 2, len(name), nameoff), (50721, 10, 9, cm), (50728, 5, 3, neutral), (50714, 3, 4, bl),
            (50717, 4, 1, 65535), (50778, 3, 1, 21)])
ifd = base + len(data); body = struct.pack('<H', len(E))
for tag, typ, cnt, val in E:
    v = struct.pack('<HH', val, 0) if typ == 3 and cnt == 1 else struct.pack('<HH', val & 0xffff, val >> 16) if typ == 3 and cnt == 2 else struct.pack('<I', val)
    body += struct.pack('<HHI', tag, typ, cnt) + v
open(sys.argv[1], 'wb').write(b'II*\x00' + struct.pack('<I', ifd) + bytes(data) + body + struct.pack('<I', 0))
