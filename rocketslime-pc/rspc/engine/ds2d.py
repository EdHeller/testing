"""A small Nintendo DS 2D screen model for the menu / title / cutscene scenes: text backgrounds (4bpp and 8bpp) built from a VRAM image, scrolling with wrap,
BG/OBJ priority interleaving, master brightness (the fades). VRAM is rebuilt from the player's own ROM with a *plan* (tools/vram_plan.py): runs of
[vram_offset, pack, entry, entry_offset, length]. Nothing of the game is stored in the project, only references into the ROM.

Typical use:
    scr = Screen(vram_from_plan(plan["bg"]["main"], assets, 0x80000), palette(plan["pal"]["main"], assets), plan["regs"]["main"])
    scr.draw(surface, objs=[(prio, x, y, image), ...], brightness=0)
"""
import struct
import pygame

W, H = 256, 192


def vram_from_plan(runs, assets, size, lits=()):
    """lits = [[offset, hex]]: tile-map chunks the game writes at run time (layout numbers, not graphics); applied after the ROM runs."""
    mem = bytearray(size)
    for off, pack_name, entry, eoff, length in runs:
        blob = assets.pack(pack_name)[entry]
        mem[off:off + length] = blob[eoff:eoff + length]
    for off, hx in lits:
        b = bytes.fromhex(hx)
        mem[off:off + len(b)] = b
    return mem


def palette(runs, assets, size=512):
    raw = vram_from_plan(runs, assets, size)
    return [(((v & 31) << 3) | ((v & 31) >> 2), (((v >> 5) & 31) << 3) | (((v >> 5) & 31) >> 2), (((v >> 10) & 31) << 3) | (((v >> 10) & 31) >> 2))
            for (v,) in struct.iter_unpack("<H", raw)]


class Screen:
    """regs = {dispcnt, bgcnt0..3, hofs0..3, vofs0..3}. vram = BG VRAM bytes of this screen, pal = 256 RGB tuples (BG palette)."""

    def __init__(self, vram, pal, regs):
        self.vram, self.pal, self.regs = vram, pal, dict(regs)
        self._tiles = {}
        self._layers = {}

    # ---- text backgrounds
    def _tile(self, cb, bpp8, t, pb, flip):
        k = (cb, bpp8, t, pb, flip)
        s = self._tiles.get(k)
        if s is None:
            s = pygame.Surface((8, 8), pygame.SRCALPHA)
            base = cb + t * (64 if bpp8 else 32)
            mem, pal = self.vram, self.pal
            for y in range(8):
                for x in range(8):
                    if bpp8:
                        ci = mem[base + y * 8 + x] if base + y * 8 + x < len(mem) else 0
                        col = pal[ci] if ci else None
                    else:
                        o = base + y * 4 + x // 2
                        b = mem[o] if o < len(mem) else 0
                        ci = (b >> 4) & 15 if x & 1 else b & 15
                        col = pal[pb * 16 + ci] if ci else None
                    if col:
                        s.set_at((x, y), col + (255,))
            if flip & 1:
                s = pygame.transform.flip(s, True, False)
            if flip & 2:
                s = pygame.transform.flip(s, False, True)
            self._tiles[k] = s
        return s

    def layer(self, b):
        """-> pygame Surface of the whole background b (256/512 x 256/512), cached until invalidate()."""
        if b in self._layers:
            return self._layers[b]
        d, c = self.regs["dispcnt"], self.regs[f"bgcnt{b}"]
        cb = ((c >> 2) & 15) * 0x4000 + ((d >> 24) & 7) * 0x10000
        sb = ((c >> 8) & 31) * 0x800 + ((d >> 27) & 7) * 0x10000
        bpp8, size = (c >> 7) & 1, (c >> 14) & 3
        w = 512 if size & 1 else 256
        h = 512 if size & 2 else 256
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        for ty in range(h // 8):
            for tx in range(w // 8):
                blk = (tx // 32) + ((ty // 32) * (2 if size == 3 else 1) if size >= 2 else 0)
                o = sb + blk * 0x800 + ((ty % 32) * 32 + (tx % 32)) * 2
                if o + 2 > len(self.vram):
                    continue
                e = self.vram[o] | self.vram[o + 1] << 8
                t, flip, pb = e & 0x3FF, (e >> 10) & 3, (e >> 12) & 15
                surf.blit(self._tile(cb, bpp8, t, pb, flip), (tx * 8, ty * 8))
        self._layers[b] = surf
        return surf

    def invalidate(self, vram_changed=True):
        self._layers.clear()
        if vram_changed:
            self._tiles.clear()

    def enabled(self):
        d = self.regs["dispcnt"]
        return [b for b in range(4) if (d >> (8 + b)) & 1]

    def priority(self, b):
        return self.regs[f"bgcnt{b}"] & 3

    def _blit_wrapped(self, dst, surf, hofs, vofs):
        w, h = surf.get_size()
        hofs %= w; vofs %= h
        for ox in (-hofs, w - hofs):
            if ox >= W:
                continue
            for oy in (-vofs, h - vofs):
                if oy >= H:
                    continue
                dst.blit(surf, (ox, oy))

    def invalidate_range(self, off, length):
        """The game rewrote VRAM bytes [off, off+length): forget the cached tile images that read them, and every built layer (maps may have changed too)."""
        end = off + length
        keep = {}
        for k, v in self._tiles.items():
            cb, bpp8, t = k[0], k[1], k[2]
            sz = 64 if bpp8 else 32
            a = cb + t * sz
            if a + sz <= off or a >= end:
                keep[k] = v
        self._tiles = keep
        self._layers.clear()

    def touch_tiles(self, ids):
        """Forget the cached images of these tile numbers and the built layers (the game rewrote those tiles)."""
        self._tiles = {k: v for k, v in self._tiles.items() if k[2] not in ids}
        self._layers.clear()

    @staticmethod
    def _blend_obj(dst, img, eva, evb):
        mask = pygame.Surface(img.get_size(), pygame.SRCALPHA)
        mask.fill((255, 255, 255, 0))
        mask.blit(img, (0, 0), special_flags=pygame.BLEND_RGBA_ADD)
        under = pygame.Surface(img.get_size(), pygame.SRCALPHA)
        under.blit(dst, (0, 0))
        under.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        under.fill((evb * 255 // 16,) * 3 + (255,), special_flags=pygame.BLEND_RGBA_MULT)
        top = img.copy()
        top.fill((eva * 255 // 16,) * 3 + (255,), special_flags=pygame.BLEND_RGBA_MULT)
        under.blit(top, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        dst.blit(under, (0, 0))

    @staticmethod
    def _bright(surf, effect, y):
        """BLDCNT effect 2 / 3 on a layer: lighten towards white / darken towards black by y/16 (per pixel, transparent pixels stay transparent)."""
        k = min(16, y) / 16.0
        out = surf.copy()
        out.fill((int(255 * (1 - k)),) * 3 + (255,), special_flags=pygame.BLEND_RGBA_MULT)
        if effect == 2:
            out.fill((int(255 * k),) * 3 + (0,), special_flags=pygame.BLEND_RGBA_ADD)
        return out

    def draw(self, dst, objs=(), brightness=0, hide=(), bldcnt=0, bldalpha=0, clear=True, bldy=0):
        """dst: 256x192 Surface. objs: [(priority, x, y, Surface)] already in back-to-front order inside a priority.
        brightness: -16..16 (master brightness: negative = fade to black, positive = fade to white).
        bldcnt / bldalpha: the blend registers; effect 1 (alpha) blends every first-target layer over what is below it with weight EVA/16."""
        effect, first = (bldcnt >> 6) & 3, bldcnt & 0x3F
        if clear:
            back = self.pal[0]
            if effect in (2, 3) and (first >> 5) & 1 and bldy:
                px = pygame.Surface((1, 1)); px.fill(back); back = self._bright(px, effect, bldy).get_at((0, 0))[:3]
            dst.fill(back)
        en = [b for b in self.enabled() if b not in hide]
        eva = min(16, bldalpha & 0x1F)
        for p in (3, 2, 1, 0):
            for b in sorted((b for b in en if self.priority(b) == p), reverse=True):
                layer = self.layer(b)
                if effect == 1 and (first >> b) & 1 and eva < 16:
                    tmp = pygame.Surface((W, H), pygame.SRCALPHA)
                    self._blit_wrapped(tmp, layer, self.regs.get(f"hofs{b}", 0) & 0x1FF, self.regs.get(f"vofs{b}", 0) & 0x1FF)
                    tmp.set_alpha(int(255 * eva / 16))
                    dst.blit(tmp, (0, 0))
                elif effect in (2, 3) and (first >> b) & 1 and bldy:
                    tmp = pygame.Surface((W, H), pygame.SRCALPHA)
                    self._blit_wrapped(tmp, layer, self.regs.get(f"hofs{b}", 0) & 0x1FF, self.regs.get(f"vofs{b}", 0) & 0x1FF)
                    dst.blit(self._bright(tmp, effect, bldy), (0, 0))
                else:
                    self._blit_wrapped(dst, layer, self.regs.get(f"hofs{b}", 0) & 0x1FF, self.regs.get(f"vofs{b}", 0) & 0x1FF)
            for pr, x, y, img in objs:
                if pr == p + 4:                                     # semi-transparent objects: EVA * object + EVB * what is below (drawn first: the opaque ones of this priority overlap them)
                    eva, evb = min(16, bldalpha & 31), min(16, (bldalpha >> 8) & 31)
                    if eva == 16 and evb == 0:
                        dst.blit(img, (x, y))
                    else:
                        self._blend_obj(dst, img, eva, evb)
            for pr, x, y, img in objs:
                if pr == p:
                    if effect in (2, 3) and (first >> 4) & 1 and bldy:
                        img = self._bright(img, effect, bldy)
                    dst.blit(img, (x, y))
        if brightness:
            f = abs(brightness) / 16.0
            ov = pygame.Surface((W, H))
            ov.fill((0, 0, 0) if brightness < 0 else (255, 255, 255))
            ov.set_alpha(int(255 * min(1.0, f)))
            dst.blit(ov, (0, 0))
        return dst
