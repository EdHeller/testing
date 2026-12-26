"""Drop-in for the parts of py-desmume that the tools use, backed by the native port: put recomp/shim first on PYTHONPATH and every tool drives the port instead of the emulator."""
import os
import struct
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import nds  # noqa: E402


class _Acc:
    def __init__(self, e, s): self.e, self.f = e, "bhi" if s else "BHI"
    def _r(self, a, k): return struct.unpack("<" + self.f[k], self.e.g.read(a, 1 << k))[0]
    def read_byte(self, a): return self._r(a, 0)
    def read_short(self, a): return self._r(a, 1)
    def read_long(self, a): return self._r(a, 2)
    def __getitem__(self, s): return self.e.g.read(s.start, s.stop - s.start) if isinstance(s, slice) else self._r(s, 0)


class _Mem:
    def __init__(self, e): self.e, self.unsigned, self.signed = e, _Acc(e, False), _Acc(e, True)
    def write_byte(self, a, v): self.e.g.l.nds_write(a, v & 0xFF, 1)
    def write_short(self, a, v): self.e.g.l.nds_write(a, v & 0xFFFF, 2)
    def write_long(self, a, v): self.e.g.l.nds_write(a, v & 0xFFFFFFFF, 4)
    def write(self, a, _e, _s, data):
        for i, b in enumerate(data): self.write_byte(a + i, b)


class _Input:
    def __init__(self, e): self.e = e
    def keypad_add_key(self, m): self.e.keys |= m
    def keypad_rm_key(self, m): self.e.keys &= ~m
    def keypad_update(self, m): self.e.keys = m
    def keypad_get(self): return self.e.keys
    def touch_set_pos(self, x, y): self.e.touch = (x, y)
    def touch_release(self): self.e.touch = None


class _Save:
    def __init__(self, e): self.e = e
    def save_file(self, fn): open(fn, "wb").write(self.e.g.snapshot())
    def load_file(self, fn): self.e.g.restore(open(fn, "rb").read())


class DeSmuME:
    def __init__(self, *_): self.keys, self.touch, self.g = 0, None, None; self.memory, self.input, self.savestate = _Mem(self), _Input(self), _Save(self)
    def open(self, rom, auto_resume=True): self.g = nds.Game(rom); self.g.blind(os.environ.get("RSPC_BLIND") == "1")      # RSPC_BLIND=1: draw only when a picture is asked for
    def cycle(self, with_joystick=False): self.g.frame(self.keys, self.touch)
    def display_buffer_as_rgbx(self): return self.g.picture()
    def resume(self): pass
    def pause(self): pass
    def close(self): pass
