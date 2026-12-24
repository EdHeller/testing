#!/usr/bin/env python3
"""room_map STATE OUT.png : draw the terrain the game has loaded, for planning routes (needs recomp/shim or py-desmume, like real_bot.py). The picture is made of numbers only, no game art.
Green = reachable from Rocket, grey = height, orange = sand mound (0x70), yellow = bomb heap (0x71), blue = exit, purple = other special cells; boxes = actors (class:slot)."""
import collections, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import real_bot as R
from PIL import Image, ImageDraw


def draw(r, out, scale=10):
    sc = R.RealScene(r); W, H = sc.W, sc.H; s0 = (int(r.pos()[0]) // 8, int(r.pos()[1]) // 8); seen = {s0}; q = collections.deque([s0])
    while q:
        x, y = q.popleft()
        for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (x + a, y + b)
            if n not in seen and 0 <= n[0] < W and 0 <= n[1] < H and not sc.solid(n[0] * 8 + 4, n[1] * 8 + 4): seen.add(n); q.append(n)
    im = Image.new("RGB", (W, H))
    for y in range(H):
        for x in range(W):
            p, c = sc.plane[y * W + x], sc.plane1[y * W + x]; v = (p & 15) * 14
            g = {0x70: (255, 140, 0), 0x71: (255, 255, 0)}.get(c, (0, 160, 200) if 0x10 <= c < 0x20 else (120, 60, 140)) if c else (v, v, v + 30)
            if (x, y) in seen: g = tuple((a + b) // 2 for a, b in zip(g, (0, 200, 0)))
            im.putpixel((x, y), g)
    im = im.resize((W * scale, H * scale), 0); d = ImageDraw.Draw(im); k8 = scale / 8
    for k, x, y, c, s in R._actors(r):
        if x < W * 8 and y < H * 8: d.rectangle([x * k8 - 8, y * k8 - 8, x * k8 + 8, y * k8 + 8], outline=(255, 0, 0) if k else (255, 255, 255)); d.text((x * k8 - 8, y * k8 - 6), f"{c}:{k}.{s}", fill=(255, 255, 255))
    for t in range(0, W * 8, 80): d.text((t * k8, 0), str(t), fill=(255, 255, 0))
    for t in range(0, H * 8, 80): d.text((0, t * k8), str(t), fill=(255, 255, 0))
    im.save(out)
    return sorted(collections.Counter(c for c in sc.plane1 if c).items())


if __name__ == "__main__":
    r = R.Real(os.environ["RSPC_ROM"], sys.argv[1]); r.frame()
    print("room", R._room_id(r), "size", R.mapsig(r), "Rocket", r.pos(), "special cells", [(hex(a), b) for a, b in draw(r, sys.argv[2])])
    for a in R._actors(r): print(a)
