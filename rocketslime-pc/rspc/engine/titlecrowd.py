"""The title screen's crowd of monsters, ported from ARM9 0x020fd9d4 (the per-frame updater) and 0x0201e000 (the map-block blitter).

The monsters are not sprites: they are BG2 tile-map blocks. Eight slots (table at 0x02133a98, 5 bytes each: x, y, first frame, last frame, ticks per frame) each count down a timer; when it
runs out the slot's frame number advances (wrapping from the last to the first frame, timer reloaded) and that frame's block of 16-bit map entries is copied into BG2's map at (x, y).
Slots 0-3 use the frames of optitle_data.bin entry 0, slots 4-7 those of entry 1: a block is [count u16] [offset u16 per frame] ... and per frame [width u8, height u8] + width*height entries.
Map writes use the 64x32 layout of the game's BG2 (second 32-column half in the next screen block, 0x800 further)."""
import struct

TABLE = [(0, 11, 0, 15, 4), (26, 11, 16, 31, 4), (0, 16, 32, 40, 6), (9, 21, 41, 46, 6),
         (18, 16, 0, 7, 8), (24, 16, 8, 15, 5), (29, 16, 16, 23, 4), (4, 16, 24, 29, 7)]
MAP_BASE = 0x5000                  # the map the title writes the crowd into (BG layer with screen block at VRAM 0x5000 of the main engine)


class Crowd:
    def __init__(self, blobs, counters):
        """blobs = [optitle_data entry 0, entry 1] (bytes); counters = [(frame, timer)] * 8, the slots' state at some frame."""
        self.blobs = blobs
        self.cnt = [list(c) for c in counters]

    def _frame_block(self, blob, f):
        n = struct.unpack_from("<H", blob, 0)[0]
        if f >= n:
            return None
        off = struct.unpack_from("<H", blob, 2 + 2 * f)[0] - 2
        off = (2 + off) & ~1
        w, h = blob[off], blob[off + 1]
        ents = struct.unpack_from("<%dH" % (w * h), blob, off + 2)
        return w, h, ents

    def step(self, vram):
        """One frame of the updater; writes the changed blocks into `vram` (the main engine's BG VRAM bytearray). Returns True if anything was written."""
        wrote = False
        for sl in range(8):
            x, y, first, last, dur = TABLE[sl]
            c = self.cnt[sl]
            c[1] -= 1
            if c[1] > 0:
                continue
            c[0] += 1
            if c[0] > last:
                c[0] = first
            c[1] = dur
            blk = self._frame_block(self.blobs[sl // 4], c[0])
            if blk is None:
                continue
            w, h, ents = blk
            k = 0
            for yy in range(y, y + h):
                for xx in range(x, x + w):
                    ex, ey = (xx - 32, yy + 32) if xx >= 32 else (xx, yy)
                    o = MAP_BASE + ey * 64 + ex * 2
                    struct.pack_into("<H", vram, o, ents[k])
                    k += 1
            wrote = True
        return wrote
