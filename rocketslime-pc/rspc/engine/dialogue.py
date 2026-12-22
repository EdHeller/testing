"""The dialogue box of the story scenes: BG2 of the lower screen (win_data[94] frame tiles, palette win_data[95]) with the text tiles filled by the game's own text compositor.
rspc/data/scenes/dialogue_box.json holds the tile map recorded from the game (box rows 0-6, text cells 0x100.. line by line, the name tag cells 0x1c6..) and where the tiles come from in the ROM."""
import json
from pathlib import Path

import pygame

from rspc import cli
from rspc.engine import ds2d, text

DATA = Path(__file__).resolve().parent.parent / "data" / "scenes" / "dialogue_box.json"


def _tab(tile):
    return bytes(((b & 15) or 1) | (((b >> 4) or 1) << 4) for b in tile)


class DialogueBox:
    TAG_MODE = 2                    # the name tag has a clear background in every scene of the game (the tab shows what is behind the box; mode 1 = a white tab was the early default)
    CHARS_PER_FRAME = 0.5

    def __init__(self, assets, rom, y0=None):
        self.L = json.loads(DATA.read_text())
        if y0 is not None:
            self.L["y0"] = y0
        vram = bytearray(0x20000)
        for off, pack, entry, eoff, length in self.L["tiles"]:
            vram[off:off + length] = assets.pack(pack)[entry][eoff:eoff + length]
        for ty, row in enumerate(self.L["map"]):                      # screen block at 0x3000
            for tx, e in enumerate(row):
                vram[0x3000 + (ty * 32 + tx) * 2:0x3000 + (ty * 32 + tx) * 2 + 2] = e.to_bytes(2, "little")
        pal = ds2d.palette([self.L["pal"]], assets, 96) + [(0, 0, 0)] * 208
        fonts = cli._entries(rom, "font_data.bin")[1]
        self.font = text.Font(fonts[1], rom.arm9())                   # the words of the box
        self.tag_font = text.Font(fonts[0], rom.arm9())               # the speaker's name tag is set in the other font (font_data.bin entry 0: white letters with a dark rim, checked against the tag tiles of the real game)
        self.scr = ds2d.Screen(vram, pal, dict(dispcnt=0x0400, bgcnt2=self.L["bgcnt"], hofs2=0, vofs2=512 - self.L["y0"]))
        self.vram = vram
        # the game's text routine gives a name tag as many cells as the name is wide; the recorded layout only has 4 (names up to "Hooly"): longer names ("Big Daddy", "Platypunk", "Carlo the Claw")
        # take the next free tiles in the text area of the tile set
        t0 = self.L["tag"]["col"]
        ids = 0x1D4
        for j in range(self.L["tag"]["cols"], 10):
            for ty in (0, 1):
                e = self.L["map"][ty][t0 + j]
                self.L["map"][ty][t0 + j] = (e & 0xFC00) | (ids + ty)
                vram[0x3000 + (ty * 32 + t0 + j) * 2:0x3000 + (ty * 32 + t0 + j) * 2 + 2] = self.L["map"][ty][t0 + j].to_bytes(2, "little")
            ids += 2
        self.L["tag"]["cols"] = 10
        self._cells = {}
        for ty, row in enumerate(self.L["map"]):
            for tx, e in enumerate(row):
                if (e & 0x3FF) >= 0x100:
                    self._cells[(ty, tx)] = e & 0x3FF
        self._last = None
        self.base_map = [list(r) for r in self.L["map"]]
        self.n = 0                      # frames the box has been drawn: the border and the page-turn arrow animate on this clock
        self.arrow = False              # the page-turn arrow shows while the game waits for A with more of the message to come
        self._anim = None

    def _border_tile(self):
        """The box's top-edge tile under the name tab in the current picture of the edge animation (tile 7, or 18 on the second picture)."""
        t = 7 + self.ALT * ((self.n // self.PERIOD) & 1)
        return bytes(self.vram[0x18000 + t * 32:0x18000 + t * 32 + 32])

    def _over_edge(self, tile):
        """The name tab is drawn with a clear background (mode 2): where the glyph tile has no ink the box's edge shows through, so the line under the name animates with the rest of the edge."""
        if self.TAG_MODE != 2:
            return tile
        edge = self._border_tile()
        out = bytearray(tile)
        for i, v in enumerate(tile):
            lo, hi = v & 15, v >> 4
            if lo == 0:
                lo = edge[i] & 15
            if hi == 0:
                hi = edge[i] >> 4
            out[i] = lo | (hi << 4)
        return bytes(out)

    def _put(self, ty, tx, tile, touched):
        tid = self._cells.get((ty, tx))
        if tid is not None:
            base = 0x18000 + tid * 32
            self.vram[base:base + 32] = tile
            touched.add(tid)

    def _clear(self, touched):
        t0 = self.L["tag"]["col"]
        tag_ids = {tid for (ty, tx), tid in self._cells.items() if ty < 2 and tx >= t0}
        border = bytes(self.vram[0x18000 + 7 * 32:0x18000 + 8 * 32])
        for tid in set(self._cells.values()):
            base = 0x18000 + tid * 32
            self.vram[base:base + 32] = bytes(32) if (self.TAG_MODE == 2 and tid in tag_ids) else b"\x11" * 32
            touched.add(tid)
        if self.TAG_MODE == 2:
            for j in range(self.L["tag"]["cols"]):                 # a tab as wide as the name: the other cells show the border of the box
                tid = self._cells.get((1, t0 + j))
                if tid is not None:
                    self.vram[0x18000 + tid * 32:0x18000 + tid * 32 + 32] = border

    def total_chars(self, lines):
        return sum(len(l) for l in lines)

    def compose(self, vram, speaker, lines, nchars, tag_cells=None):
        """Write the text tiles (the game's text routine: glyph columns of the lines, the speaker tag) into `vram` (a BG VRAM with char base 0x18000, like the game's own) and return the tile numbers touched."""
        touched = set()
        tag_ids = {tid for (ty, tx), tid in self._cells.items() if ty < 2 and tx >= self.L["tag"]["col"]}
        for tid in set(self._cells.values()):
            vram[0x18000 + tid * 32:0x18000 + tid * 32 + 32] = (bytes(32) if (self.TAG_MODE == 2 and tid in tag_ids) else b"\x11" * 32)
            touched.add(tid)
        left = nchars
        for k, line in enumerate(lines[:2]):
            part = line[:max(0, left)]
            left -= len(line)
            cols = text.compose_line(self.font, part) if part else []
            row = self.L["line_rows"][k]
            for j, (top, bot) in enumerate(cols[:self.L["cols"]]):
                for ty, tile in ((row, top), (row + 1, bot)):
                    tid = self._cells.get((ty, 2 + j))
                    if tid is not None:
                        vram[0x18000 + tid * 32:0x18000 + tid * 32 + 32] = tile
        if speaker:
            cols = text.compose_line(self.tag_font, [(c, 0) for c in text.encode(speaker)], mode=self.TAG_MODE)
            cells = tag_cells or self._cells
            col0 = self.L["tag"]["col"]
            for j, (top, bot) in enumerate(cols[:self.L["tag"]["cols"]]):
                for ty, tile in ((0, top), (1, bot)):
                    tid = cells.get((ty, col0 + j))
                    if tid is not None:
                        vram[0x18000 + tid * 32:0x18000 + tid * 32 + 32] = tile
                        touched.add(tid)
        return touched

    ARROW_CELLS = ((6, 15, 0x009), (6, 16, 0x409))     # the arrow is two map entries in the box's lower edge (tile 9, mirrored)
    ALT = 11                                          # the second picture of every edge tile / the arrow is the tile 11 numbers on (measured in the game's BG2 map: 1 <-> 12, 7 <-> 18, 9 <-> 20 ...)
    PERIOD = 16                                       # frames each picture is shown

    def _animate(self):
        """The game swaps the edge cells of the box between two tile pictures every 16 frames and shows a two-picture arrow in the lower edge while it waits for A (measured in BG2's map at 0x6003000)."""
        alt = (self.n // self.PERIOD) & 1
        key = (alt, self.arrow)
        if key == self._anim:
            return
        self._anim = key
        self._last = None                               # the tab's edge line is part of its tiles: compose them again for the new picture
        for ty, row in enumerate(self.base_map):
            for tx, e in enumerate(row):
                t = e & 0x3FF
                if 1 <= t <= 10:
                    e = (e & ~0x3FF) | (t + self.ALT * alt)
                self.vram[0x3000 + (ty * 32 + tx) * 2:0x3000 + (ty * 32 + tx) * 2 + 2] = e.to_bytes(2, "little")
        if self.arrow:
            for ty, tx, e in self.ARROW_CELLS:
                e = (e & ~0x3FF) | ((e & 0x3FF) + self.ALT * alt)
                self.vram[0x3000 + (ty * 32 + tx) * 2:0x3000 + (ty * 32 + tx) * 2 + 2] = e.to_bytes(2, "little")
        self.scr.invalidate(vram_changed=False)

    def draw(self, dst, speaker, lines, nchars):
        """lines = [[(code, style)]]; nchars glyphs of them are shown. dst = the lower screen surface."""
        self._animate()
        self.n += 1
        key = (speaker, tuple(map(tuple, lines)), nchars)
        if key != self._last:
            touched = set()
            self._clear(touched)
            left = nchars
            for k, line in enumerate(lines[:2]):
                part = line[:max(0, left)]
                left -= len(line)
                cols = text.compose_line(self.font, part) if part else []
                row = self.L["line_rows"][k]
                for j, (top, bot) in enumerate(cols[:self.L["cols"]]):
                    self._put(row, 2 + j, top, touched)
                    self._put(row + 1, 2 + j, bot, touched)
            if speaker:
                cols = text.compose_line(self.tag_font, [(c, 0) for c in text.encode(speaker)], mode=self.TAG_MODE)
                for j, (top, bot) in enumerate(cols[:self.L["tag"]["cols"]]):
                    self._put(0, self.L["tag"]["col"] + j, top, touched)
                    self._put(1, self.L["tag"]["col"] + j, self._over_edge(bot), touched)
            self.scr.touch_tiles(touched)
            self._last = key
        self.scr.draw(dst, clear=False)
