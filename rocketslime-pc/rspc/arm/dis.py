"""ARM9 image loader + capstone helpers for reading the game's code.

The ARM9 binary is loaded at 0x02000000 (header field 0x28) and is not compressed in this ROM.
Code is mostly ARM state with some Thumb; functions are found by their prologues."""
import struct
from bisect import bisect_right

BASE = 0x02000000


class Image:
    def __init__(self, data: bytes, base: int = BASE):
        self.data, self.base = data, base
        self.end = base + len(data)
        import capstone as cs
        self.cs = cs
        self.arm = cs.Cs(cs.CS_ARCH_ARM, cs.CS_MODE_ARM)
        self.thumb = cs.Cs(cs.CS_ARCH_ARM, cs.CS_MODE_THUMB)
        for m in (self.arm, self.thumb):
            m.detail = False
        self._funcs = None

    # ---- memory
    def u32(self, a): return struct.unpack_from("<I", self.data, a - self.base)[0]
    def u16(self, a): return struct.unpack_from("<H", self.data, a - self.base)[0]
    def u8(self, a): return self.data[a - self.base]
    def mapped(self, a): return self.base <= a < self.end
    def cstr(self, a, n=64):
        o = a - self.base
        e = self.data.find(b"\0", o, o + n)
        return self.data[o:e if e >= 0 else o + n].decode("ascii", "replace")

    # ---- disassembly
    def dis(self, addr, count=40, thumb=False):
        md = self.thumb if thumb else self.arm
        o = addr - self.base
        out = []
        step = 2 if thumb else 4
        for ins in md.disasm(self.data[o:o + count * 4 + 8], addr, count):
            out.append(ins)
        return out

    def text(self, addr, count=40, thumb=False, annotate=True):
        lines = []
        for i in self.dis(addr, count, thumb):
            note = ""
            if annotate and not thumb and i.mnemonic == "ldr" and ", [pc, #" in i.op_str:
                off = int(i.op_str.split("#")[1].rstrip("]"), 0)
                a = i.address + 8 + off
                if self.mapped(a):
                    v = self.u32(a)
                    note = f"   ; =0x{v:08x}"
                    if self.mapped(v) and 32 <= self.u8(v) < 127:
                        note += f' "{self.cstr(v, 40)}"'
            lines.append(f"{i.address:08x}:  {i.bytes.hex():<8}  {i.mnemonic:<7} {i.op_str}{note}")
        return "\n".join(lines)

    # ---- functions (ARM prologue: stmdb sp!, {..., lr})
    def functions(self):
        if self._funcs is None:
            fs = []
            n = len(self.data) // 4
            for w, (v,) in enumerate(struct.iter_unpack("<I", self.data[:n * 4])):
                if v & 0xFFFF4000 == 0xE92D4000:          # push {...,lr}
                    fs.append(self.base + w * 4)
            self._funcs = fs
        return self._funcs

    def func_of(self, addr):
        fs = self.functions()
        k = bisect_right(fs, addr) - 1
        return fs[k] if k >= 0 else None

    def find_words(self, value):
        pat = struct.pack("<I", value)
        out, i = [], self.data.find(pat)
        while i >= 0:
            if i % 4 == 0:
                out.append(self.base + i)
            i = self.data.find(pat, i + 1)
        return out

    def xrefs(self, target):
        """Addresses of ARM `ldr rX, [pc, #n]` instructions that load a literal equal to target
        (the usual way code gets at global addresses), plus bl callers if target is code."""
        res = []
        for lit in self.find_words(target):
            lo = max(self.base, lit - 4096 - 8)
            for a in range(lo & ~3, lit, 4):
                w = self.u32(a)
                if w & 0x0F7F0000 == 0x051F0000:           # ldr rd,[pc,#±imm12]
                    off = (w & 0xFFF) * (1 if w & 0x00800000 else -1)
                    if a + 8 + off == lit:
                        res.append(a)
        return res

    def callers(self, target):
        res = []
        for w in range(0, len(self.data) // 4):
            v = struct.unpack_from("<I", self.data, w * 4)[0]
            if v & 0x0F000000 == 0x0B000000 and v >> 28 != 0xF:
                off = v & 0xFFFFFF
                if off & 0x800000:
                    off -= 0x1000000
                if self.base + w * 4 + 8 + off * 4 == target:
                    res.append(self.base + w * 4)
        return res
