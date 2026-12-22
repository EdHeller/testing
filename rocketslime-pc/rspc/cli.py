import sys
import struct
from pathlib import Path
from collections import Counter
from rspc.rom import nds, compress, narc, nitrogfx, pack, bgdata

ROM_DIR = Path("rom")
OBJ_SIZES = {
    0: [(8, 8), (16, 16), (32, 32), (64, 64)],      # square
    1: [(16, 8), (32, 8), (32, 16), (64, 32)],      # horizontal
    2: [(8, 16), (8, 32), (16, 32), (32, 64)],      # vertical
}


def parse_anim(blob: bytes):
    """Returns ([frame][ (attr0, attr1, attr2), ... ], animation_section_bytes).

    Layout (confirmed against the ARM9 draw/anim routines, see docs/arm9_notes.md):
      u16 seq_off, u16 nframes, u16 frame_off[nframes]   (offsets relative to blob+4)
      frame: u16 nobjs, nobjs * (attr0, attr1, attr2)
      at blob+seq_off: u16 nanims, u16 anim_off[nanims] (relative to &anim_off[0]),
      anim: u16, u16, u16 nsteps, nsteps * (u16 frame, u16 duration)
    """
    seq_off, nframes = struct.unpack_from("<HH", blob, 0)
    if nframes == 0 or nframes > 2000 or 4 + nframes * 2 > len(blob):
        raise ValueError("not an anim table")
    offs = struct.unpack_from(f"<{nframes}H", blob, 4)
    frames = []
    for o in offs:
        p = 4 + o
        n = struct.unpack_from("<H", blob, p)[0]
        if n > 128 or p + 2 + n * 6 > len(blob):
            raise ValueError("bad frame")
        frames.append([struct.unpack_from("<HHH", blob, p + 2 + i * 6) for i in range(n)])
    return frames, blob[seq_off:]

def parse_grid_anim(blob: bytes):
    """Second anim layout (alchemy_data, cons_data, friends_data...):
    [n u16][n absolute u16 offsets][frame: w u8, h u8, w*h u16 text-BG entries (row-major)].
    Returns [(w, h, [entries])]."""
    if len(blob) < 4:
        raise ValueError("too short")
    n = struct.unpack_from("<H", blob, 0)[0]
    if n == 0 or n > 2000 or 2 + n * 2 > len(blob):
        raise ValueError("not a grid anim table")
    offs = struct.unpack_from(f"<{n}H", blob, 2)
    if offs[0] != 2 + n * 2:
        raise ValueError("not a grid anim table")
    frames = []
    for o in offs:
        if o + 2 > len(blob):
            raise ValueError("bad frame offset")
        w, h = blob[o], blob[o + 1]
        if w == 0 or h == 0 or o + 2 + w * h * 2 > len(blob):
            raise ValueError("bad frame")
        frames.append((w, h, list(struct.unpack_from(f"<{w * h}H", blob, o + 2))))
    return frames


def parse_any_anim(blob: bytes):
    """-> ('oam', frames, anim_section) or ('grid', frames, b''); raises ValueError if neither.
    The grid layout is recognised by its signature (first offset == end of the offset table)."""
    try:
        return "grid", parse_grid_anim(blob), b""
    except (ValueError, struct.error):
        pass
    try:
        from rspc.rom import sprite
        bank = sprite.parse_bank(blob)          # strict: also validates the animation section
        return "oam", bank.frames, blob[struct.unpack_from("<H", blob, 0)[0]:]
    except (ValueError, struct.error):
        raise ValueError("not an anim table")


def obj_dims(a0, a1):
    shape, size = a0 >> 14, a1 >> 14
    if shape == 3:
        return 0, 0
    return OBJ_SIZES[shape][size]


def guess_tile_unit(frames, tiles_len):
    """OBJ tile numbers are 128-byte units: the ARM9 draw routine (0x0201ac50) copies each
    object's tiles from `tile_data + (a2 & 0x3FF) << 7` into OBJ VRAM. So 128 unless that would
    read past the end of the tile data, in which case fall back to whichever of 64/32/256 fits
    (and, among those, packs objects back to back best)."""
    def extent(u):
        m = 0
        for oams in frames:
            for a0, a1, a2 in oams:
                w, h = obj_dims(a0, a1)
                if w:
                    m = max(m, (a2 & 0x3FF) * u + w * h // 64 * (64 if (a0 >> 13) & 1 else 32))
        return m
    if extent(128) <= tiles_len:
        return 128
    fits = [u for u in (64, 32, 256) if extent(u) <= tiles_len]
    return fits[0] if fits else 128


def pal_bank_base(frames, pal):
    """OAM palette numbers are absolute OBJ-palette banks, but a pack usually holds just the
    slice of the palette RAM this sprite owns. If objects ask for banks beyond the palette we
    have, shift so the lowest requested bank maps to bank 0 of the slice (objects using other
    banks belong to palettes stored elsewhere and are skipped)."""
    nb = max(1, len(pal) // 16)
    banks = {a2 >> 12 for oams in frames for a0, a1, a2 in oams if not (a0 >> 13) & 1}
    if banks and max(banks) >= nb:
        return min(banks)         # banks beyond the slice (shared palettes) just draw nothing
    return 0


def cmd_oam(rom, args):
    """oam PACK TILES_IDX FRAME [FRAME...] — decode the OAM list of frames in one tiles/anim pair."""
    if len(args) < 3:
        sys.exit("usage: main.py oam PACK TILES_IDX FRAME [FRAME...]")
    path, entries = _entries(rom, args[0])
    ti = int(args[1])
    tiles = entries[ti]
    ai = next((k for k in range(ti + 1, min(ti + 4, len(entries)))
               if not is_palette(entries[k]) and _try_anim(entries[k])), None)
    if ai is None:
        sys.exit(f"no anim table found after entry {ti}")
    kind, frames, seq = parse_any_anim(entries[ai])
    if kind == "grid":
        print(f"{path} [{ti}] {len(tiles) // 32} tiles(4bpp)  [{ai}] {len(frames)} tile-grid frames")
        for fi in args[2:]:
            w, h, ents = frames[int(fi)]
            print(f"\nframe {fi}: {w}x{h} tiles")
            for r in range(h):
                print("   " + " ".join(f"{v:04x}" for v in ents[r * w:(r + 1) * w]))
        return
    unit = guess_tile_unit(frames, len(tiles))
    print(f"{path} [{ti}] {len(tiles) // 32} tiles(4bpp)  [{ai}] {len(frames)} frames, "
          f"sequence section {len(seq)} B, tile unit {unit} B")
    for fi in args[2:]:
        f = int(fi)
        print(f"\nframe {f}: {len(frames[f])} objects")
        for a0, a1, a2 in frames[f]:
            y = a0 & 0xFF;  y = y - 256 if y >= 128 else y
            x = a1 & 0x1FF; x = x - 512 if x >= 256 else x
            shape, size = a0 >> 14, a1 >> 14
            w, h = obj_dims(a0, a1)
            fl = []
            rot = (a0 >> 8) & 1
            if rot: fl.append(f"affine#{(a1 >> 9) & 0x1F}")
            if (a0 >> 9) & 1: fl.append("dbl" if rot else "DISABLED")
            if (a0 >> 10) & 3: fl.append(f"mode{(a0 >> 10) & 3}")
            if (a0 >> 12) & 1: fl.append("mosaic")
            if (a0 >> 13) & 1: fl.append("256col")
            if not rot and (a1 >> 12) & 1: fl.append("hflip")
            if not rot and (a1 >> 13) & 1: fl.append("vflip")
            print(f"   {a0:04x} {a1:04x} {a2:04x}  x={x:4} y={y:4}  {w:2}x{h:<2}  "
                  f"tile={a2 & 0x3FF:4} (byte {(a2 & 0x3FF) * unit:#07x}) pal={a2 >> 12} "
                  f"pri={(a2 >> 10) & 3}  {' '.join(fl)}")
    print("\nsequence section head:", seq[:48].hex(" "))


def _try_anim(blob):
    try:
        parse_any_anim(blob)
        return True
    except (ValueError, struct.error):
        return False


def draw_obj(canvas, tiles, pal, a0, a1, a2, ox, oy, tile_mult=32, bank_base=0, affine=None, screen=False):
    from PIL import Image
    rot = (a0 >> 8) & 1
    if not rot and (a0 >> 9) & 1:
        return                                   # object disabled
    y = a0 & 0xFF
    x = a1 & 0x1FF; x = x - 512 if x >= 256 else x
    shape, size = a0 >> 14, a1 >> 14
    if shape == 3:
        return
    # sprite-bank frames hold signed offsets (y >= 128 is negative); a real OAM entry is a screen position that wraps only when the object runs off the bottom of the 256-line space
    if screen:
        bh_ = OBJ_SIZES[shape][size][1] * (2 if rot and (a0 >> 9) & 1 else 1)
        y = y - 256 if y + bh_ > 256 else y
    else:
        y = y - 256 if y >= 128 else y
    color256 = (a0 >> 13) & 1
    hflip = (a1 >> 12) & 1 if not rot else 0
    vflip = (a1 >> 13) & 1 if not rot else 0
    tile, bank = a2 & 0x3FF, max(0, (a2 >> 12) - bank_base)
    w, h = OBJ_SIZES[shape][size]
    tw, th = w // 8, h // 8
    tsz = 64 if color256 else 32
    base = tile * tile_mult
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    put = img.putpixel
    for ty in range(th):
        for tx in range(tw):
            off = base + (ty * tw + tx) * tsz
            raw = tiles[off:off + tsz]
            if len(raw) < tsz:
                continue
            if color256:
                px, pbase = list(raw), 0
            else:
                px, pbase = [v for b in raw for v in (b & 0xF, b >> 4)], bank * 16
            for k, c in enumerate(px):
                if c and pbase + c < len(pal) and pal[pbase + c] != bgdata.KEY:
                    put((tx * 8 + k % 8, ty * 8 + k // 8), pal[pbase + c] + (255,))
    if rot:
        # Affine object. The hardware samples the sprite through (pa pb / pc pd) around the
        # centre of its bounding box, which is 2w x 2h when the double-size bit is set; (x, y)
        # is the top-left of that box. `affine` = (pa, pb, pc, pd) in 8.8 fixed point.
        pa, pb, pc, pd = affine or (256, 0, 0, 256)
        bw, bh = (2 * w, 2 * h) if (a0 >> 9) & 1 else (w, h)
        cx, cy = bw / 2, bh / 2
        img = img.transform(
            (bw, bh), Image.AFFINE,
            (pa / 256, pb / 256, w / 2 - (pa * cx + pb * cy) / 256,
             pc / 256, pd / 256, h / 2 - (pc * cx + pd * cy) / 256),
            resample=Image.NEAREST)
    else:
        if hflip:
            img = img.transpose(Image.FLIP_LEFT_RIGHT)
        if vflip:
            img = img.transpose(Image.FLIP_TOP_BOTTOM)
    canvas.paste(img, (ox + x, oy + y), img)


def guess_tile_base(frames, tiles):
    """Grid-frame tile numbers are VRAM-absolute; the blob was loaded at some base tile.
    Try bases at/below the lowest used tile and keep the one where vertically adjacent tiles
    join up best (pixel-row seam error)."""
    nt = len(tiles) // 32
    used = [v & 0x3FF for _, _, ents in frames for v in ents if 0 < v & 0x3FF < 0x3FF]
    if not used or max(used) < nt:
        return 0
    mn = min(used)
    pairs = set()
    for w, h, ents in frames:
        for y in range(h - 1):
            for x in range(w):
                a, b = ents[y * w + x], ents[(y + 1) * w + x]
                if a & 0x3FF and b & 0x3FF and not (a | b) & 0x0C00:
                    pairs.add((a & 0x3FF, b & 0x3FF))
    def rows(t):
        raw = tiles[t * 32:t * 32 + 32]
        px = [q for byte in raw for q in (byte & 15, byte >> 4)]
        return px[:8], px[56:]
    best = (1e9, mn)
    for base in range(max(0, mn - 96), mn + 1):
        err = cnt = 0
        for a, b in pairs:
            ta, tb = a - base, b - base
            if 0 <= ta < nt and 0 <= tb < nt:
                err += sum(abs(x - y) for x, y in zip(rows(ta)[1], rows(tb)[0]))
                cnt += 1
            else:
                err += 40
                cnt += 1
        if cnt and err / cnt < best[0]:
            best = (err / cnt, base)
    return best[1]


def _best_seam(frames, tiles, bases):
    nt = len(tiles) // 32
    pairs = set()
    for w, h, ents in frames:
        for y in range(h - 1):
            for x in range(w):
                a, b = ents[y * w + x] & 0x3FF, ents[(y + 1) * w + x] & 0x3FF
                if a and b and a < 0x3FF and b < 0x3FF:
                    pairs.add((a, b))
    def rows(t):
        px = [q for byte in tiles[t * 32:t * 32 + 32] for q in (byte & 15, byte >> 4)]
        return px[:8], px[56:]
    best = None
    for base in bases:
        err = cnt = 0
        for a, b in pairs:
            ta, tb = a - base, b - base
            if 0 <= ta < nt and 0 <= tb < nt:
                err += sum(abs(x - y) for x, y in zip(rows(ta)[1], rows(tb)[0])); cnt += 1
        if cnt and (best is None or err / cnt < best[0]):
            best = (err / cnt, base)
    return best[1] if best else None


def grid_setup(frames, tiles, pal):
    """Tile-grid sprites (menus, minimaps): tile numbers are VRAM-absolute and palette banks are the BG palette slots the pack was loaded into.
    -> (frames rebased onto the blob, palette bank base). Both are guessed from the data (see guess_tile_base)."""
    tbase = guess_tile_base(frames, tiles)
    nt = len(tiles) // 32
    used = {v & 0x3FF for _, _, ents in frames for v in ents if 0 < v & 0x3FF < 0x3FF}
    if used and max(used) >= nt:
        # the blob sits at some VRAM tile base; pick the base that covers the most used tiles (the rest are the pack's shared sheet), seam error breaks ties
        hi = max(used)
        cands = range(max(0, hi - nt + 1), hi + 1)
        cover = {b: sum(1 for u in used if b <= u < b + nt) for b in cands}
        top = max(cover.values())
        tied = [b for b in cands if cover[b] == top]
        tbase = tied[0] if len(tied) == 1 else _best_seam(frames, tiles, tied) or tied[0]
    if tbase:
        frames = [(w, h, [v | 0x3FF if not v & 0x3FF else ((v & ~0x3FF) | ((v & 0x3FF) - tbase)) if (v & 0x3FF) >= tbase and (v & 0x3FF) - tbase < nt else v & ~0x3FF | 0x3FF
                          for v in ents]) for w, h, ents in frames]
    nb = max(1, len(pal) // 16)
    used = sorted({v >> 12 for _, _, ents in frames for v in ents if v & 0x3FF and (v & 0x3FF) != 0x3FF})
    bbase = 0
    if used and used[-1] >= nb:
        bbase = used[0] if used[-1] - used[0] < nb else used[-1] - nb + 1
    return frames, bbase


def concat_palettes(entries, ti, ai, pal_ix, concat=True):
    """Pack palettes are loaded back to back, so concatenate them (those sitting between the tile
    blob and its anim table if any, else all of them)."""
    near = [k for k in pal_ix if ti < k < ai]
    use = near or pal_ix
    if not use:
        return [(c * 17,) * 3 for c in range(16)] * 16
    if not concat:
        use = use[:1]
    return [rgb for k in use for rgb in
            (nitrogfx.bgr555_to_rgb(c) for (c,) in struct.iter_unpack("<H", entries[k]))]


def _is_placeholder(cols):
    return all(c[:3] in ((0, 0, 0), bgdata.KEY) for c in cols[1:16])


def prefer_absolute_palette(entries, ti, pal_ix, frames, pal, base):
    """Packs such as optitle_data ship a 1-bank placeholder next to the tiles but a full 16-bank OBJ palette (512 B) earlier in the pack, and the objects
    ask for absolute banks (10, 7, ...). If every bank the sprite uses is a placeholder in `pal`, take the nearest earlier full palette whose
    banks are real (-> pal, base 0)."""
    from rspc.rom import sprite
    used = {a2 >> 12 for oams in frames for a0, a1, a2 in oams if not (a0 >> 13) & 1}
    nb = max(1, len(pal) // 16)
    def real(p, b):
        return 0 <= b < len(p) // 16 and not _is_placeholder(p[b * 16:b * 16 + 16])
    if not used or any(real(pal, sprite.map_bank(b, 0, base, nb) if sprite.map_bank(b, 0, base, nb) is not None else -1) for b in used):
        return pal, base
    for k in reversed([q for q in pal_ix if q < ti]):
        if len(entries[k]) == 512:
            full = [nitrogfx.bgr555_to_rgb(c) for (c,) in struct.iter_unpack("<H", entries[k])]
            if any(real(full, b) for b in used):
                return full, 0
    return pal, base


def fill_blank_banks(pal):
    """A palette bank that is all black in the ROM is a placeholder the game fills in at run time (hangar/tank-builder sprites): show it as a grey ramp
    (index 1..15 = dark..light) so the sprite's shading is visible instead of a black silhouette."""
    pal = list(pal)
    for b in range(len(pal) // 16):
        if all(c[:3] in ((0, 0, 0), bgdata.KEY) for c in pal[b * 16 + 1:b * 16 + 16]):
            pal[b * 16:b * 16 + 16] = [(i * 17,) * 3 for i in range(16)]
    return pal


def draw_frame(canvas, tiles, pal, oams, ox, oy, unit, base, pal_bank=0):
    """Draw one OAM list with the ARM9 palette rule (see sprite.map_bank)."""
    from rspc.rom import sprite
    nb = max(1, len(pal) // 16)
    for a0, a1, a2 in reversed(oams):
        bank = sprite.map_bank(a2 >> 12, pal_bank, base, nb)
        if bank is None:
            continue
        draw_obj(canvas, tiles, pal, a0, a1, (a2 & 0x0FFF) | (bank << 12), ox, oy, unit, 0)


def find_forward_pairs(entries, paired):
    """Anim tables that sit BEFORE their tile blobs (boss HP bars, title screen): [(tiles_idx, anim_idx, pal_idx)] for every tile blob that follows
    an unpaired anim table up to the next anim table, with the first palette after that blob (or before it, if none follows)."""
    out = []
    anims = [i for i, e in enumerate(entries) if not is_palette(e) and _try_anim(e)]
    for n, a in enumerate(anims):
        if a in paired:
            continue
        end = anims[n + 1] if n + 1 < len(anims) else len(entries)
        for k in range(a + 1, end):
            e = entries[k]
            if is_palette(e) or len(e) % 32 or len(e) < 128 or _try_anim(e):
                continue
            pal = next((q for q in range(k + 1, end) if is_palette(entries[q])), None)
            if pal is None:
                pal = next((q for q in range(k - 1, a, -1) if is_palette(entries[q])), None)
            out.append((k, a, pal))
    return out


def _try_bank(blob):
    from rspc.rom import sprite
    try:
        sprite.parse_bank(blob)
        return True
    except (ValueError, struct.error):
        return False


def find_sprite_pairs(entries):
    """[(tiles_index, anim_index)]: every anim table together with the closest earlier tile blob."""
    pairs = []
    for a, blob in enumerate(entries):
        if is_palette(blob) or len(blob) % 32 == 0 and len(blob) >= 16384 or not _try_anim(blob):
            continue
        t = next((k for k in range(a - 1, -1, -1)
                  if not is_palette(entries[k]) and len(entries[k]) % 32 == 0
                  and len(entries[k]) >= 128 and not _try_anim(entries[k])), None)
        if t is not None:
            pairs.append((t, a))
    return pairs


def cmd_frames(rom, args):
    """frames PACK [palette_variant] [tile_unit|auto] — render every sprite frame to .cache/frames.

    Handles both anim layouts. The tile unit (OBJ tile-number granularity: 32/64/128/256 B) is
    detected per animation unless given; OBJ palette banks are re-based onto the palette slice
    stored in the pack."""
    from PIL import Image
    path, entries = _entries(rom, args[0])
    variant = int(args[1]) if len(args) > 1 else 0
    forced = int(args[2]) if len(args) > 2 and args[2] != "auto" else None
    pal_ix = [k for k, e in enumerate(entries) if is_palette(e)]
    out = Path(".cache/frames"); out.mkdir(parents=True, exist_ok=True)

    def mkpal(k):
        return [nitrogfx.bgr555_to_rgb(c) for (c,) in struct.iter_unpack("<H", entries[k])]

    pairs = find_sprite_pairs(entries)
    for i, ai in pairs:
        tiles = entries[i]
        kind, frames, seq = parse_any_anim(entries[ai])
        # nearest palette: one sitting between tiles and anim, else the one before the tiles,
        # else the first in the pack (variants selectable with palette_variant)
        from rspc.rom import sprite as _sp0
        pal = concat_palettes(entries, i, ai, pal_ix, _sp0.concat_ok(_sp0.parse_bank(entries[ai])) if _try_bank(entries[ai]) else True)
        if variant:                                   # pick a different single palette variant
            ks = [k for k in pal_ix if i < k < ai] or pal_ix
            k = ks[min(variant, len(ks) - 1)]
            pal = [nitrogfx.bgr555_to_rgb(c) for (c,) in struct.iter_unpack("<H", entries[k])]
        CELL = 96
        if kind == "oam":
            unit = forced or guess_tile_unit(frames, len(tiles))
            from rspc.rom import sprite as _sp
            base = _sp.bank_base(_sp.parse_bank(entries[ai]), len(pal) // 16)
            from rspc.rom import palettes as _pl
            pal, base, _ov = _pl.apply(Path(path).stem, pal if pal_ix else [], base)
            ext = 0
            for oams in frames:
                for a0, a1, a2 in oams:
                    w, h = obj_dims(a0, a1)
                    y = a0 & 0xFF; y = y - 256 if y >= 128 else y
                    x = a1 & 0x1FF; x = x - 512 if x >= 256 else x
                    ext = max(ext, abs(x), abs(x + w), abs(y), abs(y + h))
            CELL = min(512, max(64, (ext * 2 + 8 + 7) // 8 * 8))
            note = f"tile unit {unit}, pal bank base {base}"
        else:
            unit = base = 0
            CELL = min(512, max(64, max(max(w, h) for w, h, _ in frames) * 8 + 8))
            note = "tile-grid frames"
            # Tile numbers are VRAM-absolute: if they point past the tile blob, the blob was
            # loaded at some base tile (0 = empty cell, kept transparent), so rebase onto its lowest used tile.
            frames, bbase = grid_setup(frames, tiles, pal)
            note += f", palette bank base {bbase}"
        COLS = max(1, min(8, 2048 // CELL))
        rows = (len(frames) + COLS - 1) // COLS
        sheet = Image.new("RGBA", (COLS * CELL, rows * CELL), (40, 40, 40, 255))
        for f, fr in enumerate(frames):
            if kind == "oam":
                cx = (f % COLS) * CELL + CELL // 2
                cy = (f // COLS) * CELL + CELL // 2
                draw_frame(sheet, tiles, pal, fr, cx, cy, unit, base)
            else:
                w, h, ents = fr
                im = bgdata.render_map(ents, w, tiles, pal, bbase)
                sheet.paste(im, ((f % COLS) * CELL + 4, (f // COLS) * CELL + 4), im)
        fn = out / f"{Path(path).stem}_{i:02d}.png"
        sheet.save(fn)
        print(f"wrote {fn}  ({len(frames)} frames, {note}, sequence section {len(seq)} B)")

def _entries(rom, name_fragment):
    files = sorted(rom.files)
    path = next((p for p in files if p == name_fragment or p.endswith('/' + name_fragment)), None) or next((p for p in files if name_fragment in p), None)
    if path is None:
        sys.exit(f"no file matching {name_fragment!r}")
    d = compress.decompress(rom.read(path))
    if not pack.is_pack(d):
        sys.exit(f"{path} is not a pack")
    return path, [compress.decompress(e) for e in pack.unpack(d)]


def cmd_hex(rom, args):
    """hex PACK IDX [OFFSET] [LINES] — hexdump of one pack entry."""
    path, entries = _entries(rom, args[0])
    e = entries[int(args[1])]
    off = int(args[2], 0) if len(args) > 2 else 0
    lines = int(args[3]) if len(args) > 3 else 24
    print(f"{path}[{args[1]}]  {len(e)} B")
    for row in range(off, min(len(e), off + lines * 16), 16):
        chunk = e[row:row + 16]
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        print(f"  {row:06x}  {chunk.hex(' '):<48}  {asc}")


def _export_bg_pack(rom, name, out, entries=None):
    """Render every tiles+palette(+map) group of one pack into `out`. Returns the image count."""
    if entries is None:
        entries = _entries(rom, name)[1]
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(name).stem
    n = 0
    for g in bgdata.find_groups(entries):
        if not g.pal:
            continue
        tag = f"{stem}_{g.tile_idx:03d}"
        bgdata.render_tiles(g.tiles, g.pal, 0).save(out / f"{tag}_tiles.png")
        n += 1
        for k, ents, w in g.maps:
            try:
                bgdata.render_map(ents, w, g.tiles, g.pal).save(out / f"{tag}_map{k:03d}_w{w}.png")
                n += 1
            except Exception:
                pass
    return n


def cmd_bg(rom, args):
    """bg PACK                       — render every background group (tiles+palette+maps) to .cache/bg
    bg PACK PAL_IDX TILES_IDX [MAP_IDX] [WIDTH] — render one group by hand

    Understands the IS-ACG03 / IS-ASC03 containers (payload + chunk trailer), detects raw
    tilemap widths, and un-scrambles the 64x64 IS-ASC03 maps from screen-block order."""
    from PIL import Image
    if not args:
        sys.exit("usage: main.py bg PACK|all|'glob*' [OUT_DIR] | bg PACK PAL_IDX TILES_IDX [MAP_IDX] [WIDTH]")
    if args[0] == "all" or any(ch in args[0] for ch in "*?"):
        import fnmatch
        pat = "*" if args[0] == "all" else args[0]
        outd = args[1] if len(args) > 1 else ".cache/bg"
        total = 0
        for name in sorted(rom.files):
            if not name.endswith(".bin") or not fnmatch.fnmatch(name, pat if pat.endswith(".bin") or pat == "*" else pat + ".bin"):
                continue
            if not pack.is_pack(compress.decompress(rom.read(name))):
                continue
            n = _export_bg_pack(rom, name, Path(outd) / Path(name).stem)
            total += n
        print(f"wrote {total} background images to {outd}")
        return
    path, entries = _entries(rom, args[0])
    out = Path(".cache/bg"); out.mkdir(parents=True, exist_ok=True)
    stem = Path(path).stem

    if len(args) == 1 or (len(args) == 2 and not args[1].isdigit()):
        if len(args) == 2:
            out = Path(args[1]); out.mkdir(parents=True, exist_ok=True)
        n = _export_bg_pack(rom, path, out, entries)
        print(f"wrote {n} images to {out}")
        return

    if len(args) < 3:
        sys.exit("usage: main.py bg PACK PAL_IDX TILES_IDX [MAP_IDX] [WIDTH]")
    pi, ti = int(args[1]), int(args[2])
    mi = int(args[3]) if len(args) > 3 else None
    width = int(args[4]) if len(args) > 4 else None
    pal = bgdata.parse_palette(entries[pi])
    sp = bgdata.split_is(entries[ti])
    tiles = sp[0] if sp else entries[ti]
    bgdata.render_tiles(tiles, pal, 0).save(out / f"{stem}_{ti:03d}_tiles.png")
    print("wrote", out / f"{stem}_{ti:03d}_tiles.png")
    if mi is None:
        return
    sm = bgdata.split_is(entries[mi])
    raw = sm[0] if sm else entries[mi]
    ents = [e for (e,) in struct.iter_unpack("<H", raw[:len(raw) // 2 * 2])]
    if sm and sm[2] == "ASC":
        ents, width = bgdata.unscramble_asc(ents, 64, 64), 64
    elif width is None:
        width = bgdata.guess_width(ents, tiles, pal)
    f = out / f"{stem}_{ti:03d}_map{mi:03d}_w{width}.png"
    bgdata.render_map(ents, width, tiles, pal).save(f)
    print("wrote", f, f"({width}x{len(ents) // width} tiles)")



def cmd_anim(rom, args):
    """anim PACK ANIM_BLOB_IDX [ANIM_ID...] — print animation scripts (frame, duration) of a sprite bank."""
    from rspc.rom import sprite
    path, entries = _entries(rom, args[0])
    bank = sprite.parse_bank(entries[int(args[1])])
    ids = [int(a) for a in args[2:]] or range(len(bank.anims))
    print(f"{path}[{args[1]}]: {len(bank.frames)} frames, {len(bank.anims)} animations")
    for i in ids:
        a = bank.anims[i]
        tail = "  (holds last frame)" if a.steps and a.steps[-1][1] == 0 else "  (loops)"
        print(f"  anim {i:3}: " + " ".join(f"{f}x{d}" for f, d in a.steps) + tail)


def cmd_arm(rom, args):
    """arm dis ADDR [N] | arm xrefs ADDR | arm callers ADDR | arm func ADDR | arm strings [PATTERN]

    Looks at the ARM9 image (loaded at 0x02000000) with capstone."""
    import re
    from rspc.arm import dis
    if not args:
        sys.exit(cmd_arm.__doc__)
    im = dis.Image(rom.arm9())
    sub, rest = args[0], args[1:]
    a = int(rest[0], 0) if rest else 0
    if sub == "dis":
        print(im.text(a, int(rest[1]) if len(rest) > 1 else 40))
    elif sub == "func":
        fs = im.functions()
        f = im.func_of(a)
        k = fs.index(f)
        n = (fs[k + 1] - f) // 4 if k + 1 < len(fs) else 64
        print(im.text(f, n))
    elif sub == "xrefs":
        for x in im.xrefs(a):
            f = im.func_of(x)
            print(f"{x:#010x}  in func {f:#010x}" if f else f"{x:#010x}")
    elif sub == "callers":
        for x in im.callers(a):
            f = im.func_of(x)
            print(f"{x:#010x}  in func {f:#010x}" if f else f"{x:#010x}")
    elif sub == "strings":
        pat = re.compile(rest[0], re.I) if rest else None
        for m in re.finditer(rb"[ -~]{6,}", im.data):
            t = m.group().decode()
            if not pat or pat.search(t):
                print(f"{im.base + m.start():#010x}  {t}")
    else:
        sys.exit(cmd_arm.__doc__)



def _gif_frame(im):
    """RGBA -> palettised frame whose transparent pixels use a dedicated palette slot (255), so no
    real colour is ever swallowed by the transparency index."""
    from PIL import Image
    rgb = im.convert("RGB")
    p = rgb.quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    mask = im.getchannel("A").point(lambda a: 255 if a < 128 else 0)
    p.paste(255, mask)
    return p


def cmd_export(rom, args):
    """export PACK|all [OUT_DIR] [pal_bank] — save every sprite frame as PNG and every animation as GIF.

    Output: OUT_DIR/<pack>/<set>/frame_NNN.png, anim_NNN.gif (default OUT_DIR = .cache/export).
    Frames are cropped to their content; GIFs use one shared canvas per sprite set so the
    sprite doesn't jump around. Tile-grid banks (menus/items) export as PNG frames only."""
    from PIL import Image
    from rspc.rom import sprite
    nogif = "--no-gif" in args
    args = [a for a in args if a != "--no-gif"]
    if not args:
        sys.exit("usage: main.py export PACK|all|'glob*' [OUT_DIR] [pal_bank] [--no-gif]")
    if args[0] == "all" or any(ch in args[0] for ch in "*?"):
        import fnmatch
        pat = "*" if args[0] == "all" else args[0]
        for name in sorted(rom.files):
            if fnmatch.fnmatch(name, pat if pat.endswith(".bin") or pat == "*" else pat + ".bin") and name.endswith(".bin") \
                    and pack.is_pack(compress.decompress(rom.read(name))):
                try:
                    cmd_export(rom, [name] + args[1:] + (["--no-gif"] if nogif else []))
                except (SystemExit, ValueError, struct.error):
                    pass
        return
    path, entries = _entries(rom, args[0])
    out = Path(args[1] if len(args) > 1 else ".cache/export") / Path(path).stem
    pal_bank = int(args[2]) if len(args) > 2 else 0
    pal_ix = [k for k, e in enumerate(entries) if is_palette(e)]
    n_png = n_gif = 0
    notes = {}
    pairs = [(ti, ai, None) for ti, ai in find_sprite_pairs(entries)]
    pairs += find_forward_pairs(entries, {ai for _, ai, _ in pairs})
    for ti, ai, pal_k in pairs:
        tiles = entries[ti]
        kind, frames, _seq = parse_any_anim(entries[ai])
        if pal_k is not None:
            pal = [nitrogfx.bgr555_to_rgb(c) for (c,) in struct.iter_unpack("<H", entries[pal_k])]
        else:
            pal = concat_palettes(entries, ti, ai, pal_ix,
                                  sprite.concat_ok(sprite.parse_bank(entries[ai])) if kind == "oam" else True)
        d = out / (f"set_{ti:03d}" if pal_k is None else f"set_{ti:03d}_a{ai:03d}")
        d.mkdir(parents=True, exist_ok=True)
        RAMP = [(i % 16 * 17,) * 3 for i in range(256)]
        note = "palette from the pack"

        def blank(r):
            return all(im.size == (1, 1) or im.getchannel('A').getbbox() is None for im, _ in r)

        def render(pal, base, bbase):
            r = []
            if kind == "grid":
                for w, h, ents in gframes:
                    r.append((bgdata.render_map(ents, w, tiles, pal, bbase), (0, 0)))
            else:
                for oams in frames:
                    canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
                    draw_frame(canvas, tiles, pal, oams, 256, 256, unit, base, pal_bank)
                    box = canvas.getbbox()
                    r.append((canvas.crop(box), (box[0] - 256, box[1] - 256)) if box
                             else (Image.new("RGBA", (1, 1), (0, 0, 0, 0)), (0, 0)))
            return r

        if kind == "grid":
            pal = fill_blank_banks(pal) if pal else RAMP
            gframes, bbase = grid_setup(frames, tiles, pal)
            base, unit = 0, 0
        else:
            unit = guess_tile_unit(frames, len(tiles))
            base = sprite.bank_base(sprite.parse_bank(entries[ai]), len(pal) // 16)
            from rspc.rom import palettes as _pl
            pal, base, _ov = _pl.apply(Path(path).stem, pal if pal_ix else [], base, pal_bank)
            pal, base = prefer_absolute_palette(entries, ti, pal_ix, frames, pal, base)
            pal = fill_blank_banks(pal)
            bbase = 0
        rendered = render(pal, base, bbase)
        if blank(rendered) and any(len(e) for e in [tiles]) and any(tiles):
            rendered = render(RAMP, 0, 0)                  # the colours of this set are set at run time: grey ramp so the shapes are visible
            note = "no palette in the ROM for this set (runtime colours): grey ramp"
        notes[d.relative_to(out.parent).as_posix()] = dict(kind=kind, frames=len(frames), tiles_entry=ti, anim_entry=ai, note=note)
        for i, (im, _o) in enumerate(rendered):
            im.save(d / f"frame_{i:03d}.png")
            n_png += 1
        if kind == "oam" and not nogif:
            bank_ = sprite.parse_bank(entries[ai])
            xs0 = min(o[0] for _, o in rendered); ys0 = min(o[1] for _, o in rendered)
            xs1 = max(o[0] + im.width for im, o in rendered)
            ys1 = max(o[1] + im.height for im, o in rendered)
            W, H = max(1, xs1 - xs0), max(1, ys1 - ys0)
            for k, a in enumerate(bank_.anims):
                an = sprite.Animator(bank_)
                an.set_anim(k)
                seq = []
                for _ in range(600):                      # at most 10 s of 60 Hz ticks
                    seq.append(an.frame)
                    an.tick()
                    if an.count == 0 or an.looped:
                        break
                imgs, durs = [], []
                for fi in seq:
                    if fi >= len(rendered):
                        continue
                    im, (ox, oy) = rendered[fi]
                    cv = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                    cv.paste(im, (ox - xs0, oy - ys0), im)
                    imgs.append(cv); durs.append(1000 / 60)
                if imgs:
                    # merge runs of identical frames into one GIF frame with the summed delay
                    merged, md = [imgs[0]], [durs[0]]
                    for im2, du in zip(imgs[1:], durs[1:]):
                        if list(im2.getdata()) == list(merged[-1].getdata()):
                            md[-1] += du
                        else:
                            merged.append(im2); md.append(du)
                    frames_p = [_gif_frame(m) for m in merged]
                    frames_p[0].save(d / f"anim_{k:03d}.gif", save_all=True, append_images=frames_p[1:],
                                     duration=[max(20, round(x)) for x in md], loop=0, disposal=2,
                                     transparency=255)
                    n_gif += 1
    import json
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").write_text(json.dumps(notes, indent=1))
    print(f"wrote {n_png} PNG frames and {n_gif} GIF animations to {out}")



def cmd_stages(rom, args):
    """stages [story|versus] — list the stage table (size, layers, bg entries).
    stages render ID [story|versus] [OUT.png] [--plain] — render a stage (solid cells tinted red unless --plain).
    stages terrain ID [story|versus] [OUT_DIR] — plain render + every terrain plane as colour-coded value maps and overlays.
    stages export [story|versus|all] [OUT_DIR] — save every stage as a transparent PNG (all layers composited).
    stages layers ID [story|versus] [OUT_DIR] — one PNG per background layer + combined.png + combined_without_layerN.png."""
    from rspc.rom import stages as st_
    tables = st_.all_stages(rom.arm9())
    if args and args[0] == "terrain":
        # stages terrain ID [story|versus] [OUT_DIR] -> plain.png, terrain0/1/2.png (colour-coded values), overlay.png
        sid = int(args[1])
        mode = args[2] if len(args) > 2 else "story"
        outd = Path(args[3] if len(args) > 3 else f".cache/stages/{mode}_{sid:03d}_terrain")
        outd.mkdir(parents=True, exist_ok=True)
        st = tables[mode][sid]
        _p, entries = _entries(rom, st.pack)
        ld = st_.Loaded(st, entries)
        from PIL import Image, ImageDraw
        im = None
        for li, lay in enumerate(ld.layers):
            r = bgdata.render_map(lay, st.w, ld.layer_tiles(li), ld.pal)
            im = r if im is None else (im.alpha_composite(r) or im)
        im.save(outd / "plain.png")
        base = im.convert("RGB")
        for pi, plane in enumerate(ld.terrain):
            vals = sorted(set(plane))
            col = {v: (((v * 53) % 200) + 40, ((v * 97) % 200) + 40, ((v * 151) % 200) + 40) for v in vals}
            ti = Image.new("RGB", (st.w * 8, st.h * 8))
            dr = ImageDraw.Draw(ti)
            ov = base.copy()
            do = ImageDraw.Draw(ov, "RGBA")
            for y in range(st.h):
                for x in range(st.w):
                    v = plane[y * st.w + x]
                    dr.rectangle([x * 8, y * 8, x * 8 + 7, y * 8 + 7], fill=col[v])
                    if v:
                        do.rectangle([x * 8, y * 8, x * 8 + 7, y * 8 + 7], fill=col[v] + (110,))
            ti.save(outd / f"terrain{pi}_values.png")
            ov.save(outd / f"terrain{pi}_overlay.png")
            print(f"  plane {pi}: values {', '.join(f'{v:#04x}' for v in vals)}")
        print(f"wrote plain.png + terrain planes to {outd}")
        return
    if args and args[0] == "render":
        plain = "--plain" in args
        args = [a for a in args if a != "--plain"]
        sid = int(args[1])
        mode = args[2] if len(args) > 2 else "story"
        out = Path(args[3] if len(args) > 3 else f".cache/stages/{mode}_{sid:03d}.png")
        out.parent.mkdir(parents=True, exist_ok=True)
        st = tables[mode][sid]
        _p, entries = _entries(rom, st.pack)
        ld = st_.Loaded(st, entries)
        from PIL import ImageDraw
        im = None
        for li, lay in enumerate(ld.layers):
            r = bgdata.render_map(lay, st.w, ld.layer_tiles(li), ld.pal)
            if im is None:
                im = r
            else:
                im.alpha_composite(r)
        im = im.convert("RGB")
        d = ImageDraw.Draw(im, "RGBA")
        if ld.terrain and not plain:
            for y in range(st.h):
                for x in range(st.w):
                    if ld.terrain[0][y * st.w + x] == 8:
                        d.rectangle([x * 8, y * 8, x * 8 + 7, y * 8 + 7], fill=(255, 0, 0, 90))
        im.save(out)
        print(f"wrote {out}  ({im.width}x{im.height}px, layers {st.layers})")
        return
    if args and args[0] == "layers":
        sid = int(args[1])
        mode = args[2] if len(args) > 2 else "story"
        outd = Path(args[3] if len(args) > 3 else f".cache/stages/{mode}_{sid:03d}_layers")
        outd.mkdir(parents=True, exist_ok=True)
        st = tables[mode][sid]
        _p, entries = _entries(rom, st.pack)
        ld = st_.Loaded(st, entries)
        rendered = [bgdata.render_map(lay, st.w, ld.layer_tiles(li), ld.pal) for li, lay in enumerate(ld.layers)]

        def combine(skip=None):
            im = None
            for li, r in enumerate(rendered):
                if li == skip:
                    continue
                im = r.copy() if im is None else (im.alpha_composite(r) or im)
            return im
        for li, r in enumerate(rendered):
            bg = st.layers[li] if li < len(st.layers) else li
            r.save(outd / f"layer{li}_bg{bg}.png")
            if len(rendered) > 1:
                combine(li).save(outd / f"combined_without_layer{li}.png")
        combine().save(outd / "combined.png")
        print(f"wrote {len(rendered)} layers (bg {list(st.layers)}) + combined to {outd}")
        return
    if args and args[0] == "export":
        mode = args[1] if len(args) > 1 else "all"
        outd = Path(args[2] if len(args) > 2 else ".cache/stages")
        outd.mkdir(parents=True, exist_ok=True)
        n = 0
        for m in (list(tables) if mode == "all" else [mode]):
            packs = {}
            for st in tables[m]:
                try:
                    if st.pack not in packs:
                        packs[st.pack] = _entries(rom, st.pack)[1]
                    ld = st_.Loaded(st, packs[st.pack])
                    if not ld.layers:
                        continue
                    im = None
                    for li, lay in enumerate(ld.layers):
                        r = bgdata.render_map(lay, st.w, ld.layer_tiles(li), ld.pal)
                        im = r if im is None else (im.alpha_composite(r) or im)
                    im.save(outd / f"{m}_{st.id:03d}_{st.w}x{st.h}.png")
                    n += 1
                except Exception as ex:                       # keep going: a few records are odd
                    print(f"  skipped {m} {st.id}: {ex}")
        print(f"wrote {n} stage PNGs to {outd}")
        return
    modes = [args[0]] if args else list(tables)
    for m in modes:
        print(f"== {m} mode ({tables[m][0].pack}) @ {st_.TABLES[m]:#010x}: {len(tables[m])} stages")
        print("   id    w   h  layers type  tiles  pal  terrain  map")
        for s in tables[m]:
            print(f"  {s.id:3} {s.w:4}{s.h:4}  {''.join(str(i) for i in s.layers):<6} {s.type:>3}  "
                  f"{s.tiles:5} {s.pal:4} {s.terrain:7} {s.map:5}")



def cmd_actors(rom, args):
    """actors [PACK-fragment] — list the game's actor types (id, pack, hp, gravity, box, handlers)."""
    from rspc.rom import actors
    types = actors.read_types(rom.arm9())
    pat = args[0] if args else ""
    print(f"{len(types)} actor types (table {actors.TYPE_TABLE:#010x})")
    print("   id kind  pack                    hp  grav   box        init       update     collide")
    for t in types:
        if pat in t.pack:
            h = t.handlers
            print(f"  {t.id:3} {t.kind:4}  {t.pack:<22} {t.hp:3} {t.gravity:5}  {str(t.box):<10} "
                  f"{h[0]:#010x} {h[1]:#010x} {h[2]:#010x}")



def _descale_reference(ref, bgs, forced=None):
    """Reference sheets are often shown zoomed (each game pixel = k x k block). Detect k from the run
    lengths of the sprite pixels, find the grid offset from where colours change, and sample block centres.
    Returns (image, k)."""
    import collections
    W, H = ref.size
    px = ref.load()
    rgb = lambda x, y: px[x, y][:3]
    if forced:
        k = forced
    else:
        runs = collections.Counter()
        for y in range(H):
            n = 1
            for x in range(1, W + 1):
                if x < W and rgb(x, y) == rgb(x - 1, y):
                    n += 1
                else:
                    if rgb(x - 1, y) not in bgs:
                        runs[n] += 1
                    n = 1
        total = sum(runs.values()) or 1
        k = 1
        for cand in range(16, 1, -1):
            if sum(v for r, v in runs.items() if r % cand == 0) / total >= 0.9:
                k = cand
                break
    if k <= 1:
        return ref, 1
    offx, offy = collections.Counter(), collections.Counter()
    for y in range(H):
        for x in range(1, W):
            if rgb(x, y) != rgb(x - 1, y) and (rgb(x, y) not in bgs or rgb(x - 1, y) not in bgs):
                offx[x % k] += 1
    for x in range(W):
        for y in range(1, H):
            if rgb(x, y) != rgb(x, y - 1) and (rgb(x, y) not in bgs or rgb(x, y - 1) not in bgs):
                offy[y % k] += 1
    ox = offx.most_common(1)[0][0] if offx else 0
    oy = offy.most_common(1)[0][0] if offy else 0
    from PIL import Image
    nw, nh = (W - ox) // k, (H - oy) // k
    out = Image.new("RGBA", (nw, nh))
    for j in range(nh):
        for i in range(nw):
            out.putpixel((i, j), px[ox + i * k + k // 2, oy + j * k + k // 2])
    return out, k


def cmd_fitpal(rom, args):
    """fitpal PACK REFERENCE.png [--bank N] [--bg R,G,B[;R,G,B...]] [--scale N] [--save] — recover a palette from a reference render.

    REFERENCE.png shows the pack's sprite frames (in frame order, left-to-right / top-to-bottom, empty frames
    skipped) on a flat background. Each sprite is aligned with the ROM's tile data (palette indices) and every
    index votes for the reference colour at its pixels. Prints the recovered 16-colour bank; --save writes it
    into rspc/data/palette_overrides.json for that pack (bank N, default = the bank its objects use)."""
    from PIL import Image
    import collections, json
    from rspc.rom import sprite, palettes
    if len(args) < 2:
        sys.exit(cmd_fitpal.__doc__)
    pack_name, ref_path = args[0], args[1]
    bank = int(args[args.index("--bank") + 1]) if "--bank" in args else None
    path, entries = _entries(rom, pack_name)
    ref = Image.open(ref_path).convert("RGBA")
    W, H = ref.size
    px = ref.load()
    if "--bg" in args:      # one or more background colours: --bg 203,74,202;74,113,115
        bgs = {tuple(int(v) for v in part.split(",")) for part in args[args.index("--bg") + 1].split(";")}
    else:                   # corner colours (frames/borders) plus the most common colour (the flat background)
        allc = collections.Counter(px[x, y][:3] for y in range(H) for x in range(W) if px[x, y][3] > 128)
        bgs = {px[0, 0][:3], px[W - 1, 0][:3], px[0, H - 1][:3], px[W - 1, H - 1][:3], allc.most_common(1)[0][0]}
    bg = sorted(bgs)
    forced = int(args[args.index("--scale") + 1]) if "--scale" in args else None
    ref, scale = _descale_reference(ref, bgs, forced)
    if scale > 1:
        print(f"reference is zoomed x{scale}: sampled down to {ref.size}")
    W, H = ref.size
    px = ref.load()
    isfg = [[px[x, y][3] > 128 and px[x, y][:3] not in bgs for x in range(W)] for y in range(H)]
    # connected components (8-neighbour), small ones merged into their nearest big neighbour by bbox gap
    seen = [[False] * W for _ in range(H)]
    comps = []
    for y in range(H):
        for x in range(W):
            if isfg[y][x] and not seen[y][x]:
                stack, pts = [(x, y)], []
                seen[y][x] = True
                while stack:
                    cx, cy = stack.pop()
                    pts.append((cx, cy))
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            nx, ny = cx + dx, cy + dy
                            if 0 <= nx < W and 0 <= ny < H and isfg[ny][nx] and not seen[ny][nx]:
                                seen[ny][nx] = True
                                stack.append((nx, ny))
                xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                comps.append([min(xs), min(ys), max(xs) + 1, max(ys) + 1, pts])
    # merge components whose boxes (grown by 2px) overlap: one sprite may be several pieces
    merged = True
    while merged:
        merged = False
        for i in range(len(comps)):
            for j in range(i + 1, len(comps)):
                a, b = comps[i], comps[j]
                if a[0] - 1 < b[2] and b[0] - 1 < a[2] and a[1] - 1 < b[3] and b[1] - 1 < a[3]:
                    comps[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), a[4] + b[4]]
                    del comps[j]
                    merged = True
                    break
            if merged:
                break
    comps.sort(key=lambda c: (c[1] // 24, c[0]))
    print(f"{len(comps)} sprites found in the reference (background {bg})")
    pairs = find_sprite_pairs(entries)
    votes = collections.defaultdict(collections.Counter)
    used_bank = None
    for ti, ai in pairs:
        try:
            bk = sprite.parse_bank(entries[ai])
        except Exception:
            continue
        tiles = entries[ti]
        unit = guess_tile_unit(bk.frames, len(tiles))
        ub = sorted(sprite.used_banks(bk))
        frames = []
        for fr in bk.frames:
            cv = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
            idpal = [(i * 16 + 8, 0, 0) for i in range(16)] * 16
            for a0, a1, a2 in reversed(fr):
                draw_obj(cv, tiles, idpal, a0, a1, (a2 & 0x0FFF), 128, 128, unit, 0)
            bb = cv.getbbox()
            if bb:
                frames.append((cv.crop(bb), bb))
        matched = 0
        for (img, bb), comp in zip(frames, comps):
            if img.size != (comp[2] - comp[0], comp[3] - comp[1]):
                continue
            matched += 1
            for yy in range(img.height):
                for xx in range(img.width):
                    p = img.getpixel((xx, yy))
                    if p[3] > 200:
                        votes[(p[0] - 8) // 16][ref.getpixel((comp[0] + xx, comp[1] + yy))[:3]] += 1
        if matched:
            used_bank = ub[0] if ub else None
            print(f"set at entry {ti}: {matched}/{len(frames)} frames matched, OAM banks used {ub}")
            break
    if not votes:
        sys.exit("no frame of this pack matched the reference sprites by size; check frame order / crop")
    pal = [[0, 0, 0] for _ in range(16)]
    for idx, c in sorted(votes.items()):
        (col, n), tot = c.most_common(1)[0], sum(c.values())
        pal[idx] = list(col)
        flag = "" if n == tot else f"  (only {n}/{tot} pixels agree)"
        print(f"  index {idx:2}: {col}{flag}")
    bank = bank if bank is not None else used_bank
    snippet = {Path(path).stem: {str(bank): {"default": pal}}}
    print("override:", json.dumps(snippet))
    if "--save" in args:
        f = Path(palettes._FILE)
        data = json.loads(f.read_text())
        stem = Path(path).stem
        data.setdefault(stem, {}).setdefault(str(bank), {})["default"] = pal
        f.write_text(json.dumps(data, indent=1))
        print("saved to", f)



def cmd_sheetpal(rom, args):
    """sheetpal SHEET.png [--bg R,G,B] [--transparent R,G,B] [--save] — harvest shared OBJ palettes from a sprite sheet.

    SHEET.png is a sheet of sprites (like a ripped item sheet) on a flat background, each sprite possibly in a
    flat "transparent" box. Every sprite is matched by silhouette to a frame of the ROM's palette-less sprite
    packs; each (OAM bank, palette index) then votes for the colour at its pixels. Colours are converted to the
    DS's 5-bit values (so a sheet using 255 for full intensity and one using 248 agree) and stored as v<<3.
    Prints per-bank agreement; --save writes banks into rspc/data/palette_overrides.json ("_global")."""
    import collections, json
    import numpy as np
    from PIL import Image
    from rspc.rom import sprite, palettes
    if not args:
        sys.exit(cmd_sheetpal.__doc__)
    sheet = Image.open(args[0]).convert("RGB")
    A = np.asarray(sheet).astype(int)
    H, W, _ = A.shape
    top = collections.Counter(map(tuple, A.reshape(-1, 3))).most_common(3)
    get = lambda flag, dflt: tuple(int(v) for v in args[args.index(flag) + 1].split(",")) if flag in args else dflt
    bg = get("--bg", top[0][0])
    tr = get("--transparent", top[1][0])
    print(f"sheet {W}x{H}: background {bg}, transparency {tr}")
    fg = ~((A == bg).all(2) | (A == tr).all(2))
    lab = np.zeros((H, W), int)
    comps = []
    n = 0
    for y in range(H):
        for x in range(W):
            if fg[y, x] and not lab[y, x]:
                n += 1
                st, pts = [(x, y)], []
                lab[y, x] = n
                while st:
                    cx, cy = st.pop()
                    pts.append((cx, cy))
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            nx, ny = cx + dx, cy + dy
                            if 0 <= nx < W and 0 <= ny < H and fg[ny, nx] and not lab[ny, nx]:
                                lab[ny, nx] = n
                                st.append((nx, ny))
                xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                comps.append([min(xs), min(ys), max(xs) + 1, max(ys) + 1, pts])
    changed = True
    while changed:                       # merge pieces that (nearly) touch: one sprite can be several blobs
        changed = False
        for i in range(len(comps)):
            for j in range(i + 1, len(comps)):
                a, b = comps[i], comps[j]
                if a[0] - 1 < b[2] and b[0] - 1 < a[2] and a[1] - 1 < b[3] and b[1] - 1 < a[3]:
                    comps[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), a[4] + b[4]]
                    del comps[j]
                    changed = True
                    break
            if changed:
                break
    sprites_ = []
    for x0, y0, x1, y1, pts in comps:
        if len(pts) < 12 or y1 - y0 < 4:
            continue
        m = np.zeros((y1 - y0, x1 - x0), bool)
        for px_, py_ in pts:
            m[py_ - y0, px_ - x0] = True
        sprites_.append((m, A[y0:y1, x0:x1]))
    print(f"{len(sprites_)} sprites on the sheet; indexing ROM frames of palette-less packs...")
    idpal = [(i, 0, 0) for i in range(256)]
    index = collections.defaultdict(list)
    for name in sorted(rom.files):
        if not name.endswith(".bin"):
            continue
        d = compress.decompress(rom.read(name))
        if not pack.is_pack(d):
            continue
        es = [compress.decompress(x) for x in pack.unpack(d)]
        if any(is_palette(x) for x in es):
            continue
        for ti, ai in find_sprite_pairs(es):
            try:
                bk = sprite.parse_bank(es[ai])
            except Exception:
                continue
            unit = guess_tile_unit(bk.frames, len(es[ti]))
            for fi, fr in enumerate(bk.frames):
                cv = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
                for a0, a1, a2 in reversed(fr):
                    draw_obj(cv, es[ti], idpal, a0, a1, a2, 128, 128, unit, 0)
                bb = cv.getbbox()
                if bb:
                    c = np.asarray(cv.crop(bb))
                    index[(bb[2] - bb[0], bb[3] - bb[1])].append((name, c[..., 3] > 200, c[..., 0]))
    q5 = lambda col: tuple(int(round(int(v) * 31 / 255)) for v in col)
    votes = collections.defaultdict(collections.Counter)       # palette slot (bank*16+idx) -> 5-bit colour
    pack_votes = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    matched, packs_seen = 0, collections.Counter()
    for m, rgb in sprites_:
        h, w = m.shape
        best = None
        for name, fm, ids in index.get((w, h), []):
            uni = (fm | m).sum()
            if uni and (fm & m).sum() / uni >= 0.9:
                dd = collections.defaultdict(collections.Counter)
                for y, x in zip(*np.nonzero(fm & m)):
                    dd[int(ids[y, x])][q5(rgb[y, x])] += 1
                ok = sum(max(cn.values()) for cn in dd.values()) / max(1, (fm & m).sum())
                if best is None or ok > best[0]:
                    best = (ok, name, dd)
        if best and best[0] > 0.9:
            matched += 1
            packs_seen[best[1]] += 1
            for slot, cn in best[2].items():
                votes[slot][cn.most_common(1)[0][0]] += 1
                pack_votes[best[1]][slot][cn.most_common(1)[0][0]] += 1
    print(f"matched {matched} of {len(sprites_)} sprites in {len(packs_seen)} packs: "
          + ", ".join(f"{k[:-4]}({v})" for k, v in packs_seen.most_common(12)))
    # per-pack palettes: the colour each (bank, index) takes in each identified pack
    per_pack = {}
    for pk, slots in pack_votes.items():
        banks = {}
        for slot, cn in slots.items():
            b, i = divmod(slot, 16)
            banks.setdefault(b, [None] * 16)[i] = [v << 3 for v in cn.most_common(1)[0][0]]
        per_pack[Path(pk).stem] = banks
    # the most common palette per bank across packs becomes the fallback for objects not on the sheet
    common = {}
    for b in sorted({b for banks in per_pack.values() for b in banks}):
        tally = collections.Counter(json.dumps(banks[b]) for banks in per_pack.values() if b in banks)
        common[b] = json.loads(tally.most_common(1)[0][0])
        print(f"  bank {b}: {len(tally)} different palettes across packs; the most common is used by "
              f"{tally.most_common(1)[0][1]} packs")
    for pk, banks in sorted(per_pack.items()):
        print(f"  {pk}: banks {sorted(banks)}")
    if "--save" in args:
        f = Path(palettes._FILE)
        data = json.loads(f.read_text())
        g = data.setdefault("_global", {})
        for b, cols in common.items():
            g[str(b)] = {"default": cols}
        for pk, banks in per_pack.items():
            for b, cols in banks.items():
                data.setdefault(pk, {})[str(b)] = {"default": cols}
        f.write_text(json.dumps(data, indent=1))
        print(f"saved {len(per_pack)} per-pack palettes and fallback banks {sorted(common)} to {f}")

# ---------------------------------------------------------------- ROM access

def find_rom(explicit: str | None = None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.exists():
            sys.exit(f"ROM not found: {p}")
        return p
    ROM_DIR.mkdir(exist_ok=True)
    roms = sorted(ROM_DIR.glob("*.nds"))
    if not roms:
        sys.exit(f"No .nds file found in {ROM_DIR.resolve()}\n"
                 f"Put your Rocket Slime (USA) ROM there and run again.")
    if len(roms) > 1:
        print("Multiple ROMs found, using the first:")
        for r in roms:
            print("  ", r.name)
    return roms[0]


def open_rom(explicit: str | None = None) -> nds.Rom:
    path = find_rom(explicit)
    try:
        rom = nds.Rom(path)
        rom.verify(trust=True)
    except nds.RomError as e:
        sys.exit(f"ROM check failed: {e}")
    h = rom.header
    print(f"ROM OK: {path.name}  title={h.title} code={h.gamecode} "
          f"sha1={rom.sha1[:12]}...  files={len(rom.files)}")
    return rom


def _u32(d, o):
    return struct.unpack_from("<I", d, o)[0]


def iter_all(rom):
    """(virtual_path, bytes) for every file; packs/NARCs unpacked, LZ decompressed."""
    for path, _ in sorted(rom.files.items()):
        d = compress.decompress(rom.read(path))
        if pack.is_pack(d):
            for i, sub in enumerate(pack.unpack(d)):
                yield f"{path}/{i:03d}", compress.decompress(sub)
        elif d[:4] == b"NARC":
            try:
                for i, sub in enumerate(narc.unpack(d)):
                    yield f"{path}/{i:04d}", compress.decompress(sub)
            except Exception as e:
                print(f"  ! bad NARC {path}: {e}")
        else:
            yield path, d


# ---------------------------------------------------------------- heuristics

def is_palette(d: bytes) -> bool:
    return (32 <= len(d) <= 0x400 and len(d) % 32 == 0
            and all(v < 0x8000 for (v,) in struct.iter_unpack("<H", d)))


def classify(d: bytes) -> str:
    if not d:
        return "empty"
    if pack.is_pack(d):
        return f"pack x{_u32(d, 0)}"
    if d[:4] in (b"SDAT", b"NARC"):
        return d[:4].decode()
    if d[:4] in (b"NINT", b"SURA"):
        return "embedded .nds"
    if d[:4] == b"#def":
        return "text"
    if d[0] in (0x10, 0x11) and len(d) >= 8:
        size = _u32(d, 0) >> 8
        if len(d) - 8 <= size <= 64 * len(d):
            return f"LZ{d[0]:02X} -> {size}B"
    if is_palette(d):
        tag = " magenta0" if d[:2] == b"\x1f\x7c" else ""
        return f"palette {len(d) // 32}x16{tag}"
    if len(d) >= 128 and len(d) % 32 == 0:
        return f"tiles? {len(d) // 32}t"
    return "?"


def render_tiles(d: bytes, pal, bpp: int = 4, cols: int = 32):
    from PIL import Image
    tsz = 32 if bpp == 4 else 64
    n = len(d) // tsz
    rows = max(1, (n + cols - 1) // cols)
    img = Image.new("RGBA", (cols * 8, rows * 8), (0, 0, 0, 0))
    put = img.putpixel
    if pal is None:
        pal = [(i * 17,) * 3 for i in range(16)] if bpp == 4 else [(i,) * 3 for i in range(256)]
    for t in range(n):
        raw = d[t * tsz:(t + 1) * tsz]
        px = [v for b in raw for v in ((b & 0xF, b >> 4) if bpp == 4 else (b,))]
        ox, oy = (t % cols) * 8, (t // cols) * 8
        for k, c in enumerate(px):
            if c and c < len(pal):
                put((ox + k % 8, oy + k // 8), pal[c] + (255,))
    return img


# ---------------------------------------------------------------- commands

def cmd_verify(rom, args):
    pass  # open_rom already printed the summary


def cmd_ls(rom, args):
    for p, (s, e) in sorted(rom.files.items()):
        print(f"{e - s:>9}  {p}")


def cmd_scan(rom, args):
    c = Counter()
    for vp, d in iter_all(rom):
        m = d[:4]
        c[m.decode("ascii") if m.isalpha() else m.hex()] += 1
    for tag, n in c.most_common():
        print(f"{n:>6}  {tag}")


def cmd_probe(rom, args):
    """probe [name-fragment] — list entries of every matching pack."""
    pat = args[0] if args else ""
    limit = 400 if pat else 16
    for path, _ in sorted(rom.files.items()):
        if pat not in path:
            continue
        d = rom.read(path)
        print(f"\n{path}  ({len(d)} B)  {classify(d)}")
        if not pack.is_pack(d):
            print("   head:", d[:32].hex(" "))
            continue
        entries = pack.unpack(d)
        for i, e in enumerate(entries[:limit]):
            dec = compress.decompress(e)
            extra = f" => {classify(dec)}" if dec is not e else ""
            print(f"   [{i:3}] {len(e):>7} B  {classify(e):<22}{extra:<24} {e[:12].hex(' ')}")
        if len(entries) > limit:
            print(f"   ... {len(entries) - limit} more (pass the filename to see all)")


def cmd_sprites(rom, args):
    """sprites [name-fragment] [bpp] — render every tile blob in matching packs."""
    pat = args[0] if args else ""
    bpp = int(args[1]) if len(args) > 1 else 4
    out = Path(".cache/sprites")
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for path, _ in sorted(rom.files.items()):
        if pat not in path:
            continue
        d = rom.read(path)
        if not pack.is_pack(d):
            continue
        entries = [compress.decompress(e) for e in pack.unpack(d)]
        pal_raw = next((e for e in entries if is_palette(e)), None)
        pal = ([nitrogfx.bgr555_to_rgb(c) for (c,) in struct.iter_unpack("<H", pal_raw)]
               if pal_raw else None)
        for i, e in enumerate(entries):
            if is_palette(e) or len(e) < 128 or len(e) % 32:
                continue
            render_tiles(e, pal, bpp).save(out / f"{Path(path).stem}__{i:03d}.png")
            n += 1
    print(f"wrote {n} sheets to {out.resolve()}")


def cmd_dump(rom, args):
    out = Path(args[0] if args else ".cache/dump")
    n = 0
    for vp, d in iter_all(rom):
        f = out / vp
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(d)
        n += 1
    print(f"dumped {n} files to {out}")


def collect_gfx(rom):
    pals, tiles, maps = {}, {}, {}
    for vp, d in iter_all(rom):
        key = vp.rsplit(".", 1)[0]
        try:
            if d[:4] == b"RLCN":
                pals[key] = nitrogfx.parse_nclr(d)
            elif d[:4] == b"RGCN":
                tiles[key] = nitrogfx.Tileset(d)
            elif d[:4] == b"RCSN":
                maps[key] = d
        except Exception as e:
            print(f"  ! {vp}: {e}")
    return pals, tiles, maps


def write_gfx(rom, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    pals, tiles, maps = collect_gfx(rom)
    print(f"found {len(pals)} palettes, {len(tiles)} tilesets, {len(maps)} tilemaps")

    def nearest_pal(key):
        if key in pals:
            return pals[key]
        d = Path(key).parent
        return next((p for k, p in pals.items() if Path(k).parent == d), None)

    n = 0
    for key, ts in tiles.items():
        pal = nearest_pal(key)
        if pal is None:
            continue
        name = key.replace("/", "__")
        ts.to_image(pal).save(out / f"{name}.png")
        n += 1
        if key in maps:
            nitrogfx.render_nscr(maps[key], ts, pal).save(out / f"{name}.map.png")
            n += 1
    print(f"wrote {n} images to {out}")
    return n


def cmd_gfx(rom, args):
    write_gfx(rom, Path(args[0] if args else ".cache/gfxdump"))


def cmd_rawview(rom, args):
    if len(args) < 2:
        sys.exit("usage: main.py rawview FILE OUT.png [bpp] [palette.bin]")
    d = compress.decompress(Path(args[0]).read_bytes())
    bpp = int(args[2]) if len(args) > 2 else 4
    pal = None
    if len(args) > 3:
        raw = Path(args[3]).read_bytes()
        pal = [nitrogfx.bgr555_to_rgb(c) for (c,) in struct.iter_unpack("<H", raw)]
    render_tiles(d, pal, bpp).save(args[1])
    print("wrote", args[1])


COMMANDS = {
    "sheetpal": cmd_sheetpal,
    "fitpal": cmd_fitpal,
    "actors": cmd_actors,
    "stages": cmd_stages,
    "export": cmd_export,
    "oam": cmd_oam,
    "anim": cmd_anim,
    "arm": cmd_arm,
    "hex": cmd_hex,
    "bg": cmd_bg,
    "verify": cmd_verify,
    "ls": cmd_ls,
    "scan": cmd_scan,
    "probe": cmd_probe,
    "sprites": cmd_sprites,
    "dump": cmd_dump,
    "gfx": cmd_gfx,
    "rawview": cmd_rawview,
    "frames": cmd_frames,
}