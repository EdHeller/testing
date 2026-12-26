"""Python side of the native game library (recomp/build/rocketslime.*): run frames, read memory, pictures, sound, save files and snapshots."""
import ctypes as C
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, "build", "rocketslime" + (".dll" if os.name == "nt" else ".dylib" if sys.platform == "darwin" else ".so"))
A, B, SELECT, START, RIGHT, LEFT, UP, DOWN, R, L, X, Y = (1 << i for i in range(12))


class Game:
    """one game per process (the library keeps its machine in static memory)"""
    def __init__(self, rom_path, save_path=None):
        if not os.path.exists(LIB):
            sys.exit("The native library is not built yet. Run:  python recomp/build.py")
        l = self.l = C.CDLL(LIB); l.nds_ptr.restype = C.c_void_p; l.nds_stat.restype = C.c_uint64
        l.nds_read.argtypes = [C.c_uint32, C.c_uint32, C.c_char_p]; l.nds_write.argtypes = [C.c_uint32, C.c_uint32, C.c_int]
        self.save_path = save_path; sv = open(save_path, "rb").read() if save_path and os.path.exists(save_path) else None
        rom = open(rom_path, "rb").read(); self.crc = zlib.crc32(rom)
        if l.nds_init(rom, len(rom), sv, len(sv) if sv else 0): raise MemoryError
        self.frames = 0; self.dark = False; self.keys = 0

    def frame(self, keys=0, touch=None):
        self.keys = keys
        self.l.nds_frame(keys, 1 if touch else 0, *(touch or (0, 0))); self.frames += 1
        if self.save_path and self.frames % 60 == 0: self.flush()

    def flush(self):
        if self.save_path and self.l.nds_get(3):
            self.l.nds_set(2, 0); open(self.save_path, "wb").write(C.string_at(self.l.nds_ptr(4), 0x2000))

    def blind(self, on=True):
        """Do not draw while nobody looks (the machine runs on exactly the same, only faster); picture() then plays one frame ahead, looks, and goes back."""
        self.dark = on; self.l.nds_set(6, 1 if on else 0)

    def picture(self):                                                                 # BGRX, top screen first
        if self.dark:
            n = self.l.nds_get(4); here = C.string_at(self.l.nds_ptr(3), n)
            self.l.nds_set(6, 0); self.l.nds_frame(self.keys, 0, 0, 0); self.l.nds_set(6, 1)
            C.memmove(self.l.nds_ptr(3), here, n); self.l.nds_set(5, 0)
        return C.string_at(self.l.nds_ptr(0), 256 * 384 * 4)

    def sound(self): return C.string_at(self.l.nds_ptr(1), self.l.nds_get(0) * 4)      # s16 stereo, 32,728 Hz
    def read(self, a, n): b = C.create_string_buffer(n); self.l.nds_read(a, n, b); return b.raw

    def snapshot(self): n = self.l.nds_get(4); return b"RSN1" + struct.pack("<II", n, self.crc) + zlib.compress(C.string_at(self.l.nds_ptr(3), n), 1)

    def restore(self, b):
        if b[:14] == b"DeSmuME SState":                                       # an emulator state
            k = self.l.nds_import(b, len(b))
            if k: raise ValueError(f"emulator state not loaded completely ({k})")
            return
        n, crc = struct.unpack_from("<II", b, 4)
        if b[:4] != b"RSN1" or n != self.l.nds_get(4) or crc != self.crc: raise ValueError("not a snapshot of this build of the native game")
        C.memmove(self.l.nds_ptr(3), zlib.decompress(b[12:]), n); self.l.nds_set(5, 0)
