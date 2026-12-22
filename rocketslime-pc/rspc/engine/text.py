"""The game's text compositor (ARM9 0x020e0364 + the 8-pixel blitter 0x020e007c), ported.

A glyph is 16 px tall: tile T (top-left) and T+32 (bottom-left) of a 32-tile-wide 4bpp sheet (font_data entries 0-2), and, for glyphs wider than 8 px, T+1 / T+33. Glyph code c sits at
tile (c // 16) * 64 + (c % 16) * 2. Its advance is WIDTH[c] (table at ARM9 0x021312f8, 0x1e0 bytes). Codes: 0 space, 1-10 digits, 11-36 A-Z, 37-62 a-z, then punctuation.
Source nibbles: 1 = background, others = ink levels. The blitter adds the style's palette offset to every nibble except 1 (style table at 0x0212b800: 0, 3, 6, -2) and
turns background into 15 for style 3. Pixels are placed at x + column, replacing what was there, into 8-px wide tile columns (top + bottom tile each) that the caller uploads to VRAM.
`Composer.put(code)` follows 0x020e0364 exactly (buffers, carry tile, flags) and is replay-tested against the real game."""
from rspc.rom import nds

STYLE_OFFSETS = [0, 3, 6, -2]
WIDTH_TABLE = 0x021312F8
STYLE_TABLE = 0x0212B800
GLYPH_COLS = 16


def glyph_tile(code):
    return (code // 16) * 64 + (code % 16) * 2


class Font:
    """font = one font_data sheet (bytes, 32 bytes per tile); widths from the ARM9 image."""

    def __init__(self, sheet, arm9):
        self.sheet = sheet
        base = WIDTH_TABLE - 0x02000000
        self.widths = list(arm9[base:base + 0x1E0])
        sb = STYLE_TABLE - 0x02000000
        self.style = [b - 256 if b > 127 else b for b in arm9[sb:sb + 4]]

    def tile(self, n):
        return self.sheet[n * 32:n * 32 + 32]

    def glyph(self, code):
        t = glyph_tile(code)
        return [self.tile(t), self.tile(t + 1), self.tile(t + 32), self.tile(t + 33)]      # TL, TR, BL, BR


def _nib(tile, row, col):
    b = tile[row * 4 + col // 2]
    return (b >> 4) & 15 if col & 1 else b & 15


class Composer:
    """State of one text line: x = pixel offset inside the current tile column (ctx+0x26), carry = the partial column's top/bottom tiles (0x022130a0 / 0x022130c0)."""

    def __init__(self, font, style=0):
        self.font, self.style = font, style
        self.x = 0
        self.flag = 0                                     # ctx+0x27: completed columns in this call's buffer
        self.carry = [bytearray(b"\x11" * 32), bytearray(b"\x11" * 32)]
        self.tiles = [bytearray(32) for _ in range(6)]     # 0x022130e0..: top0 bottom0 top1 bottom1 top2 bottom2

    def _init_tiles(self, mode):
        for i, t in enumerate(self.tiles):
            for j in range(32):
                t[j] = 0x11 if mode != 2 else (0 if i % 2 == 0 else (0 if j < 8 else 0x11))
        if self.x:
            self.tiles[0][:] = self.carry[0]
            self.tiles[1][:] = self.carry[1]

    def _blit(self, src_tiles, col0, w, dst_top, dst_bot, xoff):
        """glyph columns col0..col0+w-1 (0-15) -> dst tiles at pixel xoff. Replaces the pixels, exactly like the clear + add of 0x020e007c."""
        off = self.font.style[self.style]
        for k in range(w):
            c = col0 + k
            for half, dst in ((0, dst_top), (1, dst_bot)):
                tile = src_tiles[half * 2 + (1 if c >= 8 else 0)]
                for row in range(8):
                    n = _nib(tile, row, c % 8)
                    v = (15 if self.style == 3 else 1) if n == 1 else (n + off) & 0xFF
                    px = xoff + k
                    bi = row * 4 + px // 2
                    if px & 1:
                        dst[bi] = (dst[bi] & 0x0F) | ((v & 15) << 4)
                    else:
                        dst[bi] = (dst[bi] & 0xF0) | (v & 15)

    def put(self, code, mode=1):
        f = self.font
        self._init_tiles(mode)
        self.flag = 0
        w = f.widths[code] if code < len(f.widths) else 8
        g = f.glyph(code)
        x = self.x
        rem = 8 - x
        t = self.tiles
        if w <= 8 and w <= rem:
            self._blit(g, 0, w, t[0], t[1], x)
            self.x = (x + w) & 7
            self.flag = (1 if w == rem else 0) if mode in (0, 2) else 0
        elif w <= 8:
            self._blit(g, 0, rem, t[0], t[1], x)
            self._blit(g, rem, w - rem, t[2], t[3], 0)
            self.x = (w - rem) & 7
            self.flag = 1
        else:                                              # 9..16 px wide: spans up to three columns
            first = min(w, rem)
            self._blit(g, 0, first, t[0], t[1], x)
            done = first
            col = 1
            while done < w:
                n = min(8, w - done)
                self._blit(g, done, n, t[2 * col], t[2 * col + 1], 0)
                done += n
                col += 1
            self.x = (x + w) & 7
            self.flag = (x + w) // 8
            if mode in (0, 2) and self.x == 0 and False:
                pass
        k = self.flag
        self.carry[0][:] = self.tiles[2 * k]
        self.carry[1][:] = self.tiles[2 * k + 1]
        return self.flag


# ---- strings -> pixels --------------------------------------------------------------------------------------------------------------------------
PUNCT = {63: "?", 64: "!", 65: "'", 66: '"', 67: ",", 68: "."}


def encode(s):
    """ASCII -> game codes (0 space, 1-10 digits, 11-36 A-Z, 37-62 a-z, then ? ! ' \" , . ...)."""
    out = []
    for ch in s:
        if ch == " ":
            out.append(0)
        elif ch.isdigit():
            out.append(1 + ord(ch) - 48)
        elif "A" <= ch <= "Z":
            out.append(11 + ord(ch) - 65)
        elif "a" <= ch <= "z":
            out.append(37 + ord(ch) - 97)
        else:
            inv = {v: k for k, v in PUNCT.items()}
            out.append(inv.get(ch, 63))
    return out


def decode(codes):
    out = []
    for c in codes:
        if c == 0:
            out.append(" ")
        elif 1 <= c <= 10:
            out.append(str(c - 1))
        elif 11 <= c <= 36:
            out.append(chr(65 + c - 11))
        elif 37 <= c <= 62:
            out.append(chr(97 + c - 37))
        else:
            out.append(PUNCT.get(c, "<%02x>" % c))
    return "".join(out)


def render_codes(font, codes, style=0):
    """-> list of finished 8-px columns [(top tile, bottom tile)] after the game's compositor has placed every glyph (mode 1: the column under construction is overwritten
    by each call, a call that crosses a column edge also fills the next one)."""
    comp = Composer(font, style)
    cols = {}
    col, started = 0, False
    for code in codes:
        if comp.x == 0 and started:
            col += 1
        flag = comp.put(code, mode)
        for k in range(flag + 1):
            cols[col + k] = (bytes(comp.tiles[2 * k]), bytes(comp.tiles[2 * k + 1]))
        col += flag
        started = True
    return [cols[k] for k in sorted(cols)]


def to_surface(cols, colors):
    """colors: {nibble: (r, g, b) or None}. 8 px per column, 16 px tall."""
    import pygame
    s = pygame.Surface((8 * max(1, len(cols)), 16), pygame.SRCALPHA)
    for k, (top, bot) in enumerate(cols):
        for half, tile in ((0, top), (1, bot)):
            for row in range(8):
                for col in range(8):
                    n = _nib(tile, row, col)
                    c = colors.get(n)
                    if c:
                        s.set_at((k * 8 + col, half * 8 + row), tuple(c) + (255,))
    return s


# ---- messages (msgdata.bin) ---------------------------------------------------------------------------------------------------------------------
class Page(list):
    """The lines typed between two waits for A. `prefix` = the lines of the earlier pages of the same run that are still in the box: after a 0xf6 0xf5 pair the game does not clear the box, it scrolls
    (a new line pushes the older ones up), so the text before stays visible above the new lines."""
    prefix = ()


def window(page, glyphs):
    """The (at most two) lines the 2-line box shows while `glyphs` glyphs of `page` are typed: the last two of prefix + typed lines (just the last prefix line before the first glyph)."""
    typed, left = [], glyphs
    for line in page:
        if left <= 0:
            break
        typed.append(line[:left])
        left -= len(line)
    pre = list(getattr(page, "prefix", ()))
    if not typed:
        return pre[-1:]
    return (pre + typed)[-2:]


def parse_message(data, name=(), start=0):
    """Script bytes -> pages. 0xf9 begin, 0xf7 new line, 0xf5 wait for A (page break), 0xf8 end of the message, 0xf4 N text style N (0 normal, 1 orange = names,
    2 blue = places), 0xf0 a b player name (a = slot), 0xf1 / 0xfa speaker marks and 0xf6 are skipped. Everything below 0xf0 is a glyph code.
    -> [page = [line = [(code, style), ...]]]. `name` = the player's name as codes."""
    pages, lines, line, style = [], [], [], 0
    run = []                                      # lines of the pages since the box was last cleared
    i = start
    while i < len(data):
        b = data[i]
        i += 1
        if b == 0xF8:
            break
        if b == 0xF5:
            if line:
                lines.append(line)
            pg = Page(lines)
            pg.prefix = tuple(run)
            pages.append(pg)
            run = run + lines if data[i - 2] == 0xF6 else []       # 0xf6 0xf5: wait for A, then scroll on; plain 0xf5: wait for A, then clear
            lines, line = [], []
        elif b == 0xF7:
            if lines or line:                     # a new line right after a page break is just the end of the break
                lines.append(line)
                line = []
        elif b == 0xF4:
            style = data[i] if i < len(data) else 0
            i += 1
        elif b == 0xF0:
            line += [(c, style) for c in name]
            i += 2
        elif b == 0xF1:
            i += 1                                # expression / portrait index
        elif b in (0xF9, 0xF6, 0xFA):
            pass
        elif b >= 0xF0:
            pass
        else:
            line.append((b, style))
    if line or lines:
        if line:
            lines.append(line)
        pg = Page(lines)
        pg.prefix = tuple(run)
        pages.append(pg)
    return pages


def compose_line(font, items, mode=1):
    """items = [(code, style)] -> finished 8-px columns [(top tile, bottom tile)] (nibbles already carry each glyph's style offset), mode 1 like the dialogue boxes."""
    comp = Composer(font, 0)
    cols = {}
    col, started = 0, False
    for code, st in items:
        comp.style = st
        if comp.x == 0 and started:
            col += 1
        flag = comp.put(code, mode)
        for k in range(flag + 1):
            cols[col + k] = (bytes(comp.tiles[2 * k]), bytes(comp.tiles[2 * k + 1]))
        col += flag
        started = True
    return [cols[k] for k in sorted(cols)]


def render_line(font, items, colors_by_style):
    """items = [(code, style)]: a line as a pygame Surface 16 px tall; colors_by_style[style] = {nibble: rgb} (nibbles already include the style offset)."""
    import pygame
    cols = compose_line(font, items)
    cm = {}
    for m in colors_by_style.values():
        cm.update(m)
    surf = pygame.Surface((8 * max(1, len(cols)), 16), pygame.SRCALPHA)
    for k, (top, bot) in enumerate(cols):
        for half, tile in ((0, top), (1, bot)):
            for row in range(8):
                for c in range(8):
                    colr = cm.get(_nib(tile, row, c))
                    if colr:
                        surf.set_at((k * 8 + c, half * 8 + row), tuple(colr) + (255,))
    return surf


def parse_script(data, name=()):
    """A msgdata entry -> messages [{'speaker': str, 'pages': [page = [line = [(code, style)]]]}]. Each message ends with 0xf8 and may start with 0xfa NAME 0xfa."""
    msgs = []
    for chunk in data.split(b"\xf8"):
        i = 0
        speaker = ""
        while i < len(chunk) and chunk[i] == 0xFA:
            j = chunk.find(b"\xfa", i + 1)
            if j < 0:
                break
            speaker = decode(chunk[i + 1:j])
            i = j + 1
        body = chunk[i:] + b"\xf8"
        pages = parse_message(body, name)
        if any(pages):
            msgs.append(dict(speaker=speaker, pages=pages))
    return msgs


class Typewriter:
    """How the game types a message out, ported from the per-frame message step (ARM9 0x020e23ec; the countdown at 0x020e2508, the A-press test at 0x020e2478).
    Each token of the message - a character, or the line break - takes one 'slot'. A countdown (message +0x28) is reloaded from the message's delay (+0x26, 1 by default) after every slot, and a
    slot is played when it is below zero: delay + 2 frames per slot (3 frames per character). A *fresh press* of A while the message is typing sets the delay to 0 for the rest of the page
    (2 frames per slot) and does not skip anything. Measured with a hook on the game's glyph routine (0x020e29c8): 3-frame gaps, 2-frame gaps after A, 4 / 6 where a line break takes its slot."""
    DELAY = 1

    def __init__(self, line_lengths):
        self.slots = []
        for i, n in enumerate(line_lengths):
            self.slots += [1] * n
            if i < len(line_lengths) - 1:
                self.slots.append(0)                  # the line break
        self.pos = 0
        self.glyphs = 0                               # glyphs on screen
        self.delay = self.DELAY
        self.count = -1                               # the first slot is played on the first step

    @property
    def done(self):
        return self.pos >= len(self.slots)

    def step(self, a_pressed=False):
        """One frame; a_pressed = A went down this frame."""
        if self.done:
            return
        if a_pressed:
            self.delay = 0
            self.count = 0
        if self.count < 0:
            self.glyphs += self.slots[self.pos]
            self.pos += 1
            self.count = self.delay
        else:
            self.count -= 1
