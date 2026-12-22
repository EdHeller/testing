"""ROM-gated asset access for the engine. Nothing here ships game data: everything is decoded
from the user's own ROM at run time and cached under .cache/."""
import struct
from pathlib import Path
import pygame
from PIL import Image
from rspc import cli
from rspc.rom import bgdata, sprite, compress, pack, nitrogfx, stages, palettes

OBJ_UNIT_FALLBACK = 128


def pil_to_surface(im: Image.Image) -> pygame.Surface:
    im = im.convert("RGBA")
    return pygame.image.frombytes(im.tobytes(), im.size, "RGBA").convert_alpha()


# (pack, bank entry) -> tile entry, where cli.find_sprite_pairs picks the wrong blob:
# efc_data bank 157 (leaf particles, anims 3-6) uses the 512-byte blob 156 (four 16x16 leaf shapes), not 154.
TILE_FIX = {("efc_data.bin", 157): 156}

GLOW_BANK = 100            # pal_bank >= 100 = glow phase (pal_bank - 100) of Rocket's palette


def glow_palette(pal, phase):
    """Rocket's own palette (first 16 colours) replaced by phase `phase` (0..3) of the measured glow cycle."""
    import json
    from pathlib import Path
    global _GLOW
    try:
        _GLOW
    except NameError:
        try:
            _GLOW = json.loads((Path(__file__).resolve().parent.parent / "data" / "rocket_glow.json").read_text())["cycle"]
        except (OSError, ValueError, KeyError):
            _GLOW = []
    if not _GLOW or len(pal) < 16:
        return pal
    return [tuple(c) for c in _GLOW[phase % len(_GLOW)]] + list(pal[16:])


class SpriteSet:
    """tiles + palette + bank (frames + animation scripts) = something that can animate."""

    def __init__(self, name, tiles, pal, bank, base=None):
        self.name, self.tiles, self.pal, self.bank = name, tiles, pal, bank
        self.base = base if base is not None else sprite.bank_base(bank, len(pal) // 16)
        self.unit = cli.guess_tile_unit(bank.frames, len(tiles)) if bank.frames else 128
        self._cache = {}

    def frame(self, fi, pal_bank=0, hflip=False, rot=(0, 256, 256)):
        """-> (Surface, (ox, oy)): the composed frame, and where its top-left sits relative to
        the sprite origin. OAM palette 2 is the sprite's own palette (ARM Draw substitutes the
        object's palette number for it); other banks are shifted down by 2."""
        key = (fi, pal_bank, hflip, rot)
        pal = self.pal
        if pal_bank >= GLOW_BANK:                       # virtual banks: the charge glow cycles Rocket's own palette
            pal = glow_palette(self.pal, pal_bank - GLOW_BANK)
            pal_bank = 0
        mat = sprite.affine_matrix(*rot)
        hit = self._cache.get(key)
        if hit:
            return hit
        frames = self.bank.frames
        if not frames or fi >= len(frames):
            s = pygame.Surface((1, 1), pygame.SRCALPHA)
            return s, (0, 0)
        nb = max(1, len(pal) // 16)
        canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        for a0, a1, a2 in reversed(frames[fi]):
            bank = sprite.map_bank(a2 >> 12, pal_bank, self.base, nb)
            if bank is None:
                continue                       # palette lives elsewhere (shared / other pack)
            a2n = (a2 & 0x0FFF) | (bank << 12)
            if rot != (0, 256, 256) and not (a0 & 0x100):
                # ARM Draw: an object with an affine index gets affine + double-size, and the doubled box is moved up/left by half the
                # sprite size so that the sprite keeps its place whatever the matrix does (checked on a real charging save: 32x64 sprite,
                # doubled 64x128 box at (64, 57) is centred on the sprite's own centre).
                shp, siz = a0 >> 14, a1 >> 14
                bw_, bh_ = cli.OBJ_SIZES[shp][siz]
                y0 = a0 & 0xFF
                y0 = y0 - 256 if y0 >= 128 else y0
                x0 = a1 & 0x1FF
                x0 = x0 - 512 if x0 >= 256 else x0
                a0 = (a0 & ~0xFF) | ((y0 - bh_ // 2) & 0xFF) | 0x300
                a1 = (a1 & ~0x1FF) | ((x0 - bw_ // 2) & 0x1FF)
            cli.draw_obj(canvas, self.tiles, pal, a0, a1, a2n, 256, 256, self.unit, 0, mat)
        box = canvas.getbbox()
        if box is None:
            out = (pygame.Surface((1, 1), pygame.SRCALPHA), (0, 0))
        else:
            im = canvas.crop(box)
            ox, oy = box[0] - 256, box[1] - 256
            if hflip:
                im = im.transpose(Image.FLIP_LEFT_RIGHT)
                ox = -(ox + im.width)
            out = (pil_to_surface(im), (ox, oy))
        self._cache[key] = out
        return out


class Collision:
    """Plane 0 of a bg group's terrain grid: bit 3 (value 8, also 0x0a, 0x09 ...) = solid, everything else walkable.
    Cells are 8 px wide; their height is whatever makes the grid cover the map (16 px for the
    118x128 rooms, 8 px for the 48x44 ones)."""
    SOLID = frozenset(v for v in range(256) if v & 8)

    def __init__(self, plane: bytes, width: int, map_rows: int, plane1: bytes = None):
        self.plane, self.w = plane, width
        self.plane1 = plane1                                  # the stage's second terrain plane: special codes (0x23 / 0x24 switch the actor's terrain layer, rails, exits)
        self.rows = len(plane) // width
        self.cell_h = max(1, map_rows * 8 // self.rows)
        self.px_w, self.px_h = width * 8, self.rows * self.cell_h

    def solid(self, x, y):
        if x < 0 or y < 0 or x >= self.px_w or y >= self.px_h:
            return True
        return self.plane[int(y) // self.cell_h * self.w + int(x) // 8] in self.SOLID

    def probe(self, x, y):
        """One terrain probe on the ground layer (what the game's actor move calls for each edge probe)."""
        return self.blocked(x, y, 0, False)

    def blocked(self, x, y, layer=0, airborne=False):
        """The actor mover's tile test (ARM9 0x02032704..0x02033b30, one probe per corner): bit 3 blocks; the low three bits are the tile's height level h and, for h < 3, a tile above the actor's
        terrain layer blocks (h > layer on the ground, h > layer + 1 while the actor is 8 px or more in the air); h >= 3 is never compared."""
        if self.solid(x, y):
            return True
        h = self.plane[int(y) // self.cell_h * self.w + int(x) // 8] & 7
        if h < 3:
            return h > layer + (1 if airborne else 0)
        return False

    def layer_code(self, x, y):
        """Plane-1 code under (x, y) (0 outside / without a second plane)."""
        if self.plane1 is None or x < 0 or y < 0 or x >= self.px_w or y >= self.px_h:
            return 0
        return self.plane1[int(y) // self.cell_h * self.w + int(x) // 8]

    def find_open(self, x, y):
        """Nearest walkable pixel to (x, y), scanning cells outward."""
        for r in range(0, max(self.w, self.rows)):
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    cx, cy = int(x) // 8 + dx, int(y) // self.cell_h + dy
                    px, py = cx * 8 + 4, cy * self.cell_h + self.cell_h // 2
                    if max(abs(dx), abs(dy)) == r and not any(
                            self.solid(px + ox * 8, py + oy * self.cell_h)
                            for ox in (-2, -1, 0, 1, 2) for oy in (-1, 0, 1)):
                        return px, py
        return x, y


class Assets:
    def __init__(self, rom):
        self.rom = rom
        self._packs = {}
        self._sets = {}
        self._bg = {}

    # ---- packs
    def pack(self, name):
        if name not in self._packs:
            files = sorted(self.rom.files)
            # exact file name first: 'select_data.bin' is also a substring of 'dataselect_data.bin'
            path = next((p for p in files if p == name or p.endswith('/' + name)), None) or next(p for p in files if name in p)
            d = compress.decompress(self.rom.read(path))
            self._packs[name] = [compress.decompress(e) for e in pack.unpack(d)] \
                if pack.is_pack(d) else []
        return self._packs[name]

    def pack_names(self):
        return sorted(p for p in self.rom.files if p.endswith(".bin"))

    # ---- sprites
    def sprite_sets(self, name):
        """All animatable sprite sets in a pack."""
        if name in self._sets:
            return self._sets[name]
        es = self.pack(name)
        pal_ix = [k for k, e in enumerate(es) if cli.is_palette(e)]
        sets = []
        for ti, ai in cli.find_sprite_pairs(es):
            try:
                bank = sprite.parse_bank(es[ai])
            except (ValueError, struct.error):
                continue
            if not bank.frames or not any(bank.frames):
                continue
            ti = TILE_FIX.get((name, ai), ti)                  # a few banks pair with a tile blob the generic finder misses
            near = [k for k in pal_ix if ti < k < ai] or [k for k in pal_ix if k < ti][-1:]
            cand = near or pal_ix
            stem = Path(name).stem
            if not cand and not palettes.overrides_for(stem, use_global=True) and not palettes.rom_defaults():
                continue
            # palettes of a pack are loaded back to back: concatenate them (variants beyond the
            # first only matter to sprites that use banks past the first palette's)
            if cand:
                use = (cand if near else pal_ix)
                if not sprite.concat_ok(bank):          # bank-2 sprites: extra palettes are colour variants
                    use = use[:1]
                pal = [c for k in use for c in nitrogfx_pal(es[k])]
            else:
                pal = []                                 # palette lives elsewhere: hand-supplied bank
            base = sprite.bank_base(bank, len(pal) // 16)
            pal, base, _ov = palettes.apply(stem, pal, base)
            pal, base = cli.prefer_absolute_palette(es, ti, pal_ix, bank.frames, pal, base)     # packs whose own palette is a run-time placeholder (optitle_data)
            ss = SpriteSet(f"{Path(name).stem}[{ti}]", es[ti], pal, bank, base)
            ss.anim_entry = ai
            sets.append(ss)
        self._sets[name] = sets
        return sets

    def set_for_anim(self, pack_name, anim_entry):
        """The SpriteSet whose animation table is entry `anim_entry` of the pack (None if it has none)."""
        for s in self.sprite_sets(pack_name):
            if getattr(s, "anim_entry", None) == anim_entry:
                return s
        return None

    # ---- backgrounds
    # ---- stages (exact sizes from the ARM9 stage table, see rspc/rom/stages.py)
    def stage_table(self, mode="story"):
        if not hasattr(self, "_stages"):
            self._stages = stages.all_stages(self.rom.arm9())
        return self._stages[mode]

    def playable_stages(self, mode="story"):
        """Stages that are real rooms (type 0/1), not scrolling backdrops (2/3)."""
        return [s for s in self.stage_table(mode) if s.type in (0, 1)]

    def load_stage(self, st):
        """-> (Surface of all layers composited, Collision or None, stages.Loaded)."""
        key = (st.mode, st.id)
        if key not in self._bg:
            ld = stages.Loaded(st, self.pack(st.pack))
            base = None
            for li, lay in enumerate(ld.layers):
                im = bgdata.render_map(lay, st.w, ld.layer_tiles(li), ld.pal)
                if base is None:
                    base = im
                else:
                    base.alpha_composite(im)
            col = Collision(ld.terrain[0], st.w, st.h, ld.terrain[1] if len(ld.terrain) > 1 else None) if ld.terrain else None
            self._bg[key] = (pil_to_surface(base), col, ld)
        return self._bg[key]

    def bg_groups(self, name="bg_data"):
        if name not in self._bg:
            es = self.pack(name)
            self._bg[name] = [g for g in bgdata.find_groups(es) if g.pal and g.maps]
        return self._bg[name]

    def collision(self, group):
        """Collision for a bg group, or None if it has no terrain grid."""
        if not group.attrs:
            return None
        a = self.pack("bg_data")[group.attrs[0]]
        maps = [m for m in group.maps if len(m[1]) > 4096] or group.maps
        w = maps[0][2]
        plane = a[:len(a) // 3]
        if len(plane) % w:
            return None
        return Collision(plane, w, len(maps[0][1]) // w)

    def bg_surface(self, group, layers=None):
        """Composite a group's tilemap layers (those larger than the 64x64 ASC maps) into one
        surface, bottom layer first."""
        maps = [m for m in group.maps if len(m[1]) > 4096] or group.maps
        if layers is not None:
            maps = [maps[i] for i in layers if i < len(maps)]
        base = None
        for _k, ents, w in maps:
            im = bgdata.render_map(ents, w, group.tiles, group.pal)
            if base is None:
                base = im
            else:
                base.alpha_composite(im)
        return pil_to_surface(base)


def nitrogfx_pal(raw):
    return [nitrogfx.bgr555_to_rgb(c) for (c,) in struct.iter_unpack("<H", raw)]
