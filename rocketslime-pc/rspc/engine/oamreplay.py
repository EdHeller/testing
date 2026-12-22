"""Replay of recorded OBJ output (tools/emu_record_oam.py): each frame lists the visible OAM entries with the ROM location of their tile bytes and the colours of their palette row, so
banners, countdown digits and the like can be drawn without the game's own sprite code."""
from PIL import Image

from rspc import cli
from rspc.engine.assets import pil_to_surface
from rspc.rom import bgdata


def _rgb(v):
    r, g, b = v & 31, (v >> 5) & 31, (v >> 10) & 31
    return ((r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2))


class OamReplay:
    MARGIN = 128

    def __init__(self, data, assets):
        self.d, self.assets = data, assets
        self.pals = [[_rgb(v) for v in row] for row in data["pals"]]
        self._tiles = {}
        self.end = min(data["end"], len(data["oam"]))          # a recording can be shorter than its declared end (forest_mother.json: 2526 frames of 5000)

    def _src(self, sid):
        t = self._tiles.get(sid)
        if t is None:
            pack, entry, off, n = self.d["srcs"][sid]
            t = self._tiles[sid] = self.assets.pack(pack)[entry][off:off + n]
        return t

    def _draw_entries(self, canvases, f, screen, key=None):
        ents, mats, _mult = self.d["oam"][min(f, self.end - 1)][screen]
        m = self.MARGIN
        order = sorted(range(len(ents)), key=lambda k: (-((ents[k][2] >> 10) & 3), -k))     # lower priority value on top, lower OAM index on top
        for k in order:
            a0, a1, a2, sid, pid = ents[k]
            if sid is None:
                continue
            c256 = (a0 >> 13) & 1
            pal = [(0, 0, 0)] * 256
            row = self.pals[pid]
            if c256:
                pal = row[:256] + pal[len(row):]
            else:
                pal = pal[:(a2 >> 12) * 16] + row[:16] + pal[(a2 >> 12) * 16 + 16:]
            aff = mats.get(str((a1 >> 9) & 31)) if (a0 >> 8) & 1 else None
            if (a0 >> 10) & 3 == 2:
                continue                                         # OBJ-window objects draw nothing themselves
            cli.draw_obj(canvases(((a2 >> 10) & 3) + (4 if (a0 >> 10) & 3 == 1 else 0)), self._src(sid), pal, a0, a1, a2 & 0xF000, m, m, 32, 0, aff, screen=True)

    def frame(self, f, screen):
        """-> pygame Surface 256x192 (per-pixel alpha) with the screen's objects at frame f (0 = main engine, 1 = sub engine)."""
        m = self.MARGIN
        canvas = Image.new("RGBA", (256 + 2 * m, 192 + 2 * m), (0, 0, 0, 0))
        self._draw_entries(lambda _p: canvas, f, screen)
        return pil_to_surface(canvas.crop((m, m, m + 256, m + 192)))

    def by_priority(self, f, screen):
        """-> {key: Surface} the screen's objects split by their OBJ priority (0-3), so they can be interleaved with the background layers; semi-transparent objects (attr0 mode 1) come
        under key 4 + priority and are alpha-blended with what is below them by the screen."""
        m = self.MARGIN
        cv = {}

        def get(p):
            if p not in cv:
                cv[p] = Image.new("RGBA", (256 + 2 * m, 192 + 2 * m), (0, 0, 0, 0))
            return cv[p]
        self._draw_entries(get, f, screen)
        return {p: pil_to_surface(c.crop((m, m, m + 256, m + 192))) for p, c in cv.items()}
