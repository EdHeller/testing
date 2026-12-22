"""ARM9 (ARMv5TE, ARM state) -> Python lifter.

`lift(img, addr)` turns the routine at `addr` into Python source (one function `f_<addr>(rt)`), instruction for instruction, with the flags kept exact.
`Runtime` runs lifted routines against a memory image (`Mem`) and a shared register file, lifting callees on demand.
What is not translated (Thumb, coprocessor, swi, mrs/msr, swp, saturating arithmetic, exception returns) becomes `raise Unsupported(...)` at that point,
so a routine can still be used when that path is not taken. tools/arm_difftest.py checks lifted routines against DeSmuME; tools/arm_lift_all.py
reports how much of the 2,900 routines lifts.
"""
import struct

BASE = 0x02000000
M32 = 0xFFFFFFFF
COND = ["Z", "not Z", "C", "not C", "N", "not N", "V", "not V", "C and not Z", "not C or Z", "N == V", "N != V", "not Z and N == V", "Z or N != V", "True", "False"]
DP = ["and", "eor", "sub", "rsb", "add", "adc", "sbc", "rsc", "tst", "teq", "cmp", "cmn", "orr", "mov", "bic", "mvn"]


class Unsupported(Exception):
    pass


def sx(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


# ---------------------------------------------------------------- runtime helpers (called by generated code)
def lsl_c(v, n, c):
    if n == 0:
        return v, c
    if n < 32:
        return (v << n) & M32, (v >> (32 - n)) & 1
    return 0, (v & 1) if n == 32 else 0


def lsr_c(v, n, c):
    if n == 0:
        return v, c
    if n < 32:
        return v >> n, (v >> (n - 1)) & 1
    return 0, (v >> 31) & 1 if n == 32 else 0


def asr_c(v, n, c):
    if n == 0:
        return v, c
    if n < 32:
        return (sx(v, 32) >> n) & M32, (v >> (n - 1)) & 1
    return (M32 if v >> 31 else 0), v >> 31


def ror_c(v, n, c):
    if n == 0:
        return v, c
    n &= 31
    if n == 0:
        return v, v >> 31
    return ((v >> n) | (v << (32 - n))) & M32, (v >> (n - 1)) & 1


def rrx_c(v, c):
    return ((c << 31) | (v >> 1)) & M32, v & 1


def add_cv(a, b, cin):
    t = a + b + cin
    r = t & M32
    return r, 1 if t > M32 else 0, 1 if (~(a ^ b) & (a ^ r)) >> 31 & 1 else 0


def sub_cv(a, b, cin):          # a - b - (1 - cin)
    return add_cv(a, ~b & M32, cin)


# ---------------------------------------------------------------- memory
class Mem:
    """The ARM9's memory as the game sees it: main RAM (4 MB at 0x02000000, mirrored over 0x02000000..0x02ffffff), DTCM (16 KB at 0x027e0000: the game's stack and hot variables - NOT part of main
    RAM), ITCM (32 KB at 0x01000000, mirrored every 32 KB up to 0x01ffffff) and sparse pages elsewhere. Reads of never-written pages give 0; writes outside these are kept (and counted) in
    `other` / `io_writes`."""
    DTCM, DTCM_SIZE = 0x027E0000, 0x4000
    ITCM, ITCM_SIZE = 0x01000000, 0x8000

    def __init__(self, ram=None, dtcm=None, itcm=None):
        self.ram = bytearray(ram) if ram is not None else bytearray(0x400000)
        self.dtcm = bytearray(dtcm) if dtcm is not None else bytearray(self.DTCM_SIZE)
        self.itcm = bytearray(itcm) if itcm is not None else bytearray(self.ITCM_SIZE)
        self.other = {}
        self.io_writes = []
        self.io_reads = []                       # reads of hardware space (registers, VRAM ...): a lifted routine that does this cannot be checked against a saved RAM image

    def _where(self, a):
        """-> (bytearray, offset) for RAM / DTCM / ITCM addresses, None elsewhere."""
        if self.DTCM <= a < self.DTCM + self.DTCM_SIZE:
            return self.dtcm, a - self.DTCM
        if 0x02000000 <= a < 0x03000000:
            return self.ram, (a - BASE) & 0x3FFFFF
        if 0x01000000 <= a < 0x02000000:
            return self.itcm, (a - self.ITCM) & (self.ITCM_SIZE - 1)
        return None

    def r8(self, a):
        a &= M32
        w = self._where(a)
        if w:
            return w[0][w[1]]
        if a not in self.other:
            self.io_reads.append(a)
        return self.other.get(a, 0)

    def r16(self, a):
        a &= ~1
        return self.r8(a) | self.r8(a + 1) << 8

    def r32(self, a):
        a &= ~3
        w = self._where(a)
        if w:
            return struct.unpack_from("<I", w[0], w[1])[0]
        return self.r8(a) | self.r8(a + 1) << 8 | self.r8(a + 2) << 16 | self.r8(a + 3) << 24

    def w8(self, a, v):
        a &= M32
        w = self._where(a)
        if w:
            w[0][w[1]] = v & 0xFF
        else:
            self.other[a] = v & 0xFF
            self.io_writes.append((a, 1, v & 0xFF))

    def w16(self, a, v):
        a &= ~1
        self.w8(a, v); self.w8(a + 1, v >> 8)

    def w32(self, a, v):
        a &= ~3
        w = self._where(a)
        if w:
            struct.pack_into("<I", w[0], w[1], v & M32)
        else:
            for k in range(4):
                self.w8(a + k, v >> (8 * k))


class Runtime:
    """Shared register file R[0..15], flags F=(N,Z,C,V), memory, and the table of lifted routines (lifted lazily from `img`)."""

    def __init__(self, img, mem=None, hooks=None, trace=None):
        self.img = img
        self.mem = mem or Mem(img.data + bytes(0x400000 - len(img.data)))
        self.R = [0] * 16
        self.F = (0, 0, 0, 0)
        self.cp15 = {}
        self.spsr = 0
        self.cpsr_c = 0x1F                  # mode / I / F / T bits (system mode, interrupts on)
        self.fns = {}
        self.hooks = hooks or {}         # addr -> python callable(rt): replaces a routine (hardware, sound, ...)
        self.calls = 0
        self.unsupported = []

    def fn(self, addr):
        f = self.fns.get(addr)
        if f is None:
            src = lift(self.img, addr)
            ns = dict(globals())
            exec(compile(src, f"<lift {addr:08x}>", "exec"), ns)
            f = self.fns[addr] = ns[f"f_{addr:08x}"]
        return f

    # BIOS calls (the DS BIOS is not in the ROM): high-level versions of the ones this game uses
    def swi(self, n):
        R, m = self.R, self.mem
        if n in (3, 4, 5, 6, 7, 0x0F):                      # WaitByLoop / IntrWait / VBlankIntrWait / Halt / Sleep: no effect without hardware
            return
        if n in (9, 0x0A):                                  # Div / DivArm (0x0A swaps the operands): r0 = quotient, r1 = remainder, r3 = |quotient|
            a, b = (R[0], R[1]) if n == 9 else (R[1], R[0])
            a, b = sx(a, 32), sx(b, 32)
            if b == 0:
                raise Unsupported("BIOS division by zero")
            q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
            r = a - q * b
            R[0], R[1], R[3] = q & M32, r & M32, abs(q) & M32
            return
        if n == 0x0D:                                       # Sqrt
            import math
            R[0] = math.isqrt(R[0]) & M32
            return
        if n == 0x0B or n == 0x0C:                          # CpuSet / CpuFastSet: r0 source, r1 destination, r2 = count | fill (bit 24) | 32-bit units (bit 26, CpuSet)
            src, dst, ctl = R[0], R[1], R[2]
            cnt = ctl & 0x1FFFFF
            word = n == 0x0C or bool(ctl & (1 << 26))
            fill = bool(ctl & (1 << 24))
            step = 4 if word else 2
            for i in range(cnt):
                v = (m.r32(src) if word else m.r16(src))
                (m.w32 if word else m.w16)(dst + i * step, v)
                if not fill:
                    src += step
            return
        raise Unsupported(f"BIOS call {n:#x}")

    def call(self, addr):
        self.calls += 1
        h = self.hooks.get(addr)
        if h:
            return h(self)
        if addr & 1:                                        # Thumb: only the BIOS stubs (`swi n; bx lr`) at the start of the image occur
            a = addr & ~1
            w = struct.unpack_from("<H", self.img.data, a - BASE)[0]
            if (w & 0xFF00) == 0xDF00 and struct.unpack_from("<H", self.img.data, a + 2 - BASE)[0] == 0x4770:
                return self.swi(w & 0xFF)
            raise Unsupported(f"thumb target {addr:08x}")
        return self.fn(addr)(self)

    def run(self, addr, regs=(), sp=0x02300000, lr=0xFFFF0000):
        self.R = list(regs) + [0] * (16 - len(regs))
        self.R[13], self.R[14] = sp, lr
        self.call(addr)
        return self.R[0]


# ---------------------------------------------------------------- lifter
class _Gen:
    def __init__(self, img, start):
        self.img, self.start = img, start
        self.out = []
        self.leaders = {start}
        self.seen = set()
        self.unsup = []

    # register access
    @staticmethod
    def reg(n, here):
        return f"{here + 8}" if n == 15 else f"R[{n}]"

    def op2(self, w, here, s_flag):
        """-> (python expr for the value, python statements before it, carry expr or None)"""
        if w & (1 << 25):
            imm, rot = w & 0xFF, ((w >> 8) & 0xF) * 2
            v = ((imm >> rot) | (imm << (32 - rot))) & M32 if rot else imm
            return str(v), "", (str(v >> 31) if rot else None)
        rm, typ, byreg = w & 0xF, (w >> 5) & 3, (w >> 4) & 1
        pcrm = here + 8 + (4 if byreg else 0)
        base = str(pcrm) if rm == 15 else f"R[{rm}]"
        fn = ["lsl_c", "lsr_c", "asr_c", "ror_c"][typ]
        if byreg:
            rs = (w >> 8) & 0xF
            amt = f"(R[{rs}] & 255)"
            return f"_v", f"_v, _c = {fn}({base}, {amt}, C)\n", "_c"
        n = (w >> 7) & 31
        if typ == 0 and n == 0:
            return base, "", None
        if typ in (1, 2) and n == 0:
            n = 32
        if typ == 3 and n == 0:
            return "_v", f"_v, _c = rrx_c({base}, C)\n", "_c"
        return "_v", f"_v, _c = {fn}({base}, {n}, C)\n", "_c"

    def dp(self, w, here):
        op, s, rn, rd = (w >> 21) & 15, (w >> 20) & 1, (w >> 16) & 15, (w >> 12) & 15
        if op in (8, 9, 10, 11) and not s:
            return self.misc(w, here)
        val, pre, carry = self.op2(w, here, s)
        a = str(here + 8 + (4 if (not (w & (1 << 25)) and (w >> 4) & 1) else 0)) if rn == 15 else f"R[{rn}]"
        code = pre
        name = DP[op]
        logic = op in (0, 1, 8, 9, 12, 13, 14, 15)
        if logic:
            expr = {"and": f"{a} & {val}", "eor": f"{a} ^ {val}", "tst": f"{a} & {val}", "teq": f"{a} ^ {val}", "orr": f"{a} | {val}",
                    "mov": f"{val}", "bic": f"{a} & ~{val} & {M32}", "mvn": f"~{val} & {M32}"}[name]
            code += f"_r = {expr}\n"
            if s:
                code += "N = _r >> 31; Z = 1 if _r == 0 else 0\n"
                if carry:
                    code += f"C = {carry}\n"
        else:
            if name in ("add", "cmn"):
                call = f"add_cv({a}, {val}, 0)"
            elif name == "adc":
                call = f"add_cv({a}, {val}, C)"
            elif name in ("sub", "cmp"):
                call = f"sub_cv({a}, {val}, 1)"
            elif name == "sbc":
                call = f"sub_cv({a}, {val}, C)"
            elif name == "rsb":
                call = f"sub_cv({val}, {a}, 1)"
            else:
                call = f"sub_cv({val}, {a}, C)"
            code += f"_r, _c2, _v2 = {call}\n"
            if s:
                code += "N = _r >> 31; Z = 1 if _r == 0 else 0; C = _c2; V = _v2\n"
        if op in (8, 9, 10, 11):
            return code
        if rd == 15:
            if s:                                                  # movs pc, lr / subs pc, lr, #n: return from an exception, CPSR = SPSR
                code += "N = (rt.spsr >> 31) & 1; Z = (rt.spsr >> 30) & 1; C = (rt.spsr >> 29) & 1; V = (rt.spsr >> 28) & 1; rt.cpsr_c = rt.spsr & 0xFF\n"
            return code + self.jump("_r", here, w)
        return code + f"R[{rd}] = _r\n"

    def jump(self, expr, here, w=None):
        # computed branch (jump tables: add pc,pc,..; mov pc,lr)
        return f"_t = {expr}\nif _t & 1: raise Unsupported('thumb jump')\npc = _t & ~3\nif pc == RET: return\ncontinue\n"

    def misc(self, w, here):
        # 00010xx0 space with S=0: mrs/msr/bx/blx/clz/dsp
        if (w & 0x0FFFFFF0) == 0x012FFF10:                       # bx
            rm = w & 15
            return f"_t = {self.reg(rm, here)}\nif _t & 1: raise Unsupported('bx to thumb')\nreturn\n" if rm == 14 else \
                   f"_t = {self.reg(rm, here)}\nif _t & 1: raise Unsupported('bx to thumb')\npc = _t\nif pc == RET: return\ncontinue\n"
        if (w & 0x0FFFFFF0) == 0x012FFF30:                       # blx reg: an indirect call (function pointer tables)
            rm = w & 15
            return f"_t = {self.reg(rm, here)}\nR[14] = {here + 4}\nrt.F = (N, Z, C, V)\nrt.call(_t)\nN, Z, C, V = rt.F\n"
        if (w & 0x0FFF0FF0) == 0x016F0F10:                       # clz
            rd, rm = (w >> 12) & 15, w & 15
            return f"R[{rd}] = 32 - R[{rm}].bit_length()\n"
        raise Unsupported(f"misc {w:08x}")

    def mul(self, w, here):
        rd, rn, rs, rm = (w >> 16) & 15, (w >> 12) & 15, (w >> 8) & 15, w & 15
        s = (w >> 20) & 1
        op = (w >> 21) & 15
        R = lambda n: f"R[{n}]"
        if op in (0, 1):                                          # mul / mla
            e = f"R[{rm}] * R[{rs}]" + (f" + R[{rn}]" if op == 1 else "")
            c = f"_r = ({e}) & {M32}\nR[{rd}] = _r\n"
            return c + ("N = _r >> 31; Z = 1 if _r == 0 else 0\n" if s else "")
        if op in (4, 5, 6, 7):                                    # umull umlal smull smlal : rdhi = bits16-19, rdlo = bits12-15
            hi, lo = rd, rn
            signed = op in (6, 7)
            a, b = (f"sx(R[{rm}], 32)", f"sx(R[{rs}], 32)") if signed else (f"R[{rm}]", f"R[{rs}]")
            acc = f" + (R[{hi}] << 32 | R[{lo}])" if op in (5, 7) else ""
            c = f"_p = ({a} * {b}{acc}) & 0xFFFFFFFFFFFFFFFF\nR[{lo}] = _p & {M32}; R[{hi}] = _p >> 32\n"
            return c + ("N = _p >> 63; Z = 1 if _p == 0 else 0\n" if s else "")
        raise Unsupported(f"mul {w:08x}")

    def dsp_mul(self, w, here):
        # smlaxy / smlawy / smlalxy / smulxy / smulwy : 00010 op 0 ... 1 y x 0
        op = (w >> 21) & 15
        rd, rn, rs, rm = (w >> 16) & 15, (w >> 12) & 15, (w >> 8) & 15, w & 15
        x, y = (w >> 5) & 1, (w >> 6) & 1
        half = lambda r, t: f"sx((R[{r}] >> {16 if t else 0}) & 0xFFFF, 16)"
        if op == 8:     # smlaxy
            return f"R[{rd}] = (sx(R[{rn}], 32) * 0 + {half(rm, x)} * {half(rs, y)} + sx(R[{rn}], 32)) & {M32}\n"
        if op == 9:     # smlawy / smulwy
            t = f"((sx(R[{rm}], 32) * {half(rs, y)}) >> 16)"
            if x:
                return f"R[{rd}] = {t} & {M32}\n"
            return f"R[{rd}] = ({t} + sx(R[{rn}], 32)) & {M32}\n"
        if op == 11:    # smulxy
            return f"R[{rd}] = ({half(rm, x)} * {half(rs, y)}) & {M32}\n"
        raise Unsupported(f"dsp mul {w:08x}")

    def ldst(self, w, here):
        p, u, b, wb, l = (w >> 24) & 1, (w >> 23) & 1, (w >> 22) & 1, (w >> 21) & 1, (w >> 20) & 1
        rn, rd = (w >> 16) & 15, (w >> 12) & 15
        if w & (1 << 25):
            rm, typ, n = w & 15, (w >> 5) & 3, (w >> 7) & 31
            base = str(here + 8) if rm == 15 else f"R[{rm}]"
            if typ == 0:
                off = f"(({base} << {n}) & {M32})"
            elif typ == 1:
                off = f"({base} >> {n or 32})" if n else "0"
            elif typ == 2:
                off = f"((sx({base}, 32) >> {n or 31}) & {M32})"
            else:
                off = f"ror_c({base}, {n}, 0)[0]" if n else f"rrx_c({base}, C)[0]"
        else:
            off = str(w & 0xFFF)
        basev = str(here + 8) if rn == 15 else f"R[{rn}]"
        sign = "+" if u else "-"
        code = f"_b = {basev}\n"
        addr = f"((_b {sign} {off}) & {M32})" if p else "_b"
        code += f"_a = {addr}\n"
        if l:
            code += (f"_x = m.r8(_a)\n" if b else f"_x = m.r32(_a)\n_s = (_a & 3) * 8\nif _s: _x = ((_x >> _s) | (_x << (32 - _s))) & {M32}\n")
        else:
            val = str(here + 12) if rd == 15 else f"R[{rd}]"
            code += f"m.w8(_a, {val})\n" if b else f"m.w32(_a, {val})\n"
        if (not p) or wb:                                         # writeback (post-index always writes)
            code += f"R[{rn}] = ((_b {sign} {off}) & {M32}) if {'False' if p else 'True'} else _a\n" if False else \
                    (f"R[{rn}] = _a\n" if p else f"R[{rn}] = (_b {sign} {off}) & {M32}\n")
        if l:
            if rd == 15:
                code += "if _x & 1: raise Unsupported('ldr pc thumb')\npc = _x & ~3\nif pc == RET: return\ncontinue\n"
            else:
                code += f"R[{rd}] = _x\n"
        return code

    def ldst_h(self, w, here):
        p, u, imm, wb, l = (w >> 24) & 1, (w >> 23) & 1, (w >> 22) & 1, (w >> 21) & 1, (w >> 20) & 1
        rn, rd = (w >> 16) & 15, (w >> 12) & 15
        sh = (w >> 5) & 3
        off = str(((w >> 4) & 0xF0) | (w & 0xF)) if imm else (str(here + 8) if (w & 15) == 15 else f"R[{w & 15}]")
        basev = str(here + 8) if rn == 15 else f"R[{rn}]"
        sign = "+" if u else "-"
        code = f"_b = {basev}\n_a = ((_b {sign} {off}) & {M32}) if {bool(p)} else _b\n"
        if l == 0 and sh == 2:                                    # ldrd
            code += f"R[{rd}] = m.r32(_a)\nR[{rd + 1}] = m.r32(_a + 4)\n"
        elif l == 0 and sh == 3:                                  # strd
            code += f"m.w32(_a, R[{rd}])\nm.w32(_a + 4, R[{rd + 1}])\n"
        elif l:
            if sh == 1:
                code += f"R[{rd}] = m.r16(_a)\n"
            elif sh == 2:
                code += f"R[{rd}] = sx(m.r8(_a), 8) & {M32}\n"
            else:
                code += f"R[{rd}] = sx(m.r16(_a), 16) & {M32}\n"
        else:
            code += f"m.w16(_a, R[{rd}])\n"
        if (not p) or wb:
            code += f"R[{rn}] = _a\n" if p else f"R[{rn}] = (_b {sign} {off}) & {M32}\n"
        return code

    def ldm(self, w, here):
        p, u, s, wb, l = (w >> 24) & 1, (w >> 23) & 1, (w >> 22) & 1, (w >> 21) & 1, (w >> 20) & 1
        rn, rl = (w >> 16) & 15, w & 0xFFFF
        regs = [i for i in range(16) if rl >> i & 1]
        exc_return = bool(s and l and 15 in regs)               # ldm ..., {..., pc}^: return from an exception - CPSR = SPSR (modes are not modelled: the user bank is the same register file)
        n = len(regs)
        start = {(0, 1): "_b", (1, 1): "_b + 4", (0, 0): f"_b - {4 * n} + 4", (1, 0): f"_b - {4 * n}"}[(p, u)]
        code = f"_b = R[{rn}]\n_a = ({start}) & {M32}\n"
        for k, r in enumerate(regs):
            if l:
                code += (f"R[{r}] = m.r32(_a + {4 * k})\n" if r != 15 else f"_x = m.r32(_a + {4 * k})\n")
            else:
                code += f"m.w32(_a + {4 * k}, {here + 12 if r == 15 else f'R[{r}]'})\n"
        if wb and not (l and rn in regs):
            code += f"R[{rn}] = (_b {'+' if u else '-'} {4 * n}) & {M32}\n"
        if exc_return:
            code += "N = (rt.spsr >> 31) & 1; Z = (rt.spsr >> 30) & 1; C = (rt.spsr >> 29) & 1; V = (rt.spsr >> 28) & 1; rt.cpsr_c = rt.spsr & 0xFF\nreturn\n"
        elif l and 15 in regs:
            code += "if _x & 1: raise Unsupported('ldm pc thumb')\nreturn\n"
        return code

    # ---------------------------------------------------------------- one instruction -> code, plus control-flow info
    def insn(self, a):
        if not (BASE <= a < BASE + len(self.img.data)):
            raise Unsupported("branch outside the image")
        w = struct.unpack_from("<I", self.img.data, a - BASE)[0]
        cond = w >> 28
        if cond == 15:
            if (w >> 25) & 7 == 5:                                   # blx imm: call a Thumb routine (the BIOS stubs at the start of the image)
                off = sx(w & 0xFFFFFF, 24) * 4 + (2 if (w >> 24) & 1 else 0)
                tgt = (a + 8 + off) & M32
                return w, 14, f"R[14] = {a + 4}\nrt.F = (N, Z, C, V)\nrt.call({tgt | 1})\nN, Z, C, V = rt.F\n", None
            if (w & 0xFD70F000) == 0xF550F000 or (w & 0xFF000000) == 0xFD000000 or (w & 0xFE000000) == 0xFC000000:
                return w, 14, "pass\n", None                        # PLD (cache preload hint) / coprocessor v5 forms: no effect here
            raise Unsupported(f"unconditional space {w:08x}")
        k = (w >> 25) & 7
        flow = None
        if k in (0, 1):
            if k == 0 and (w & 0xF0) == 0x90:
                if (w & 0x0F000000) == 0x01000000:
                    rd, rn, rm = (w >> 12) & 15, (w >> 16) & 15, w & 15
                    if (w >> 22) & 1:                                          # swpb
                        code = f"_a = R[{rn}]\n_x = m.r8(_a)\nm.w8(_a, R[{rm}] & 255)\nR[{rd}] = _x\n"
                    else:
                        code = f"_a = R[{rn}]\n_x = m.r32(_a & ~3)\n_s = (_a & 3) * 8\nif _s: _x = ((_x >> _s) | (_x << (32 - _s))) & 4294967295\nm.w32(_a & ~3, R[{rm}])\nR[{rd}] = _x\n"
                else:
                    code = self.mul(w, a)
            elif k == 0 and (w & 0x90) == 0x90 and (w & 0x60):
                code = self.ldst_h(w, a)
            elif k == 0 and (w & 0x0F900090) == 0x01000080:
                code = self.dsp_mul(w, a)
            elif (w & 0x0FBF0FFF) == 0x010F0000:                          # mrs rd, cpsr / spsr
                rd = (w >> 12) & 15
                if (w >> 22) & 1:
                    code = f"R[{rd}] = rt.spsr\n"
                else:
                    code = f"R[{rd}] = (N << 31) | (Z << 30) | (C << 29) | (V << 28) | rt.cpsr_c\n"
            elif (w & 0x0FB0FFF0) == 0x0120F000 or (w & 0x0FB0F000) == 0x0320F000:    # msr cpsr_fields, rm / #imm
                mask = (w >> 16) & 15
                if (w & 0x02000000):
                    rot, imm = ((w >> 8) & 15) * 2, w & 255
                    val = ((imm >> rot) | (imm << (32 - rot))) & M32 if rot else imm
                    src = str(val)
                else:
                    src = f"R[{w & 15}]"
                code = f"_v = {src}\n"
                if (w >> 22) & 1:                                          # spsr: only kept (no exception modes are modelled)
                    code += "rt.spsr = _v\n"
                    return w, cond, code, None
                if mask & 8:
                    code += "N = _v >> 31; Z = (_v >> 30) & 1; C = (_v >> 29) & 1; V = (_v >> 28) & 1\n"
                if mask & 1:
                    code += "rt.cpsr_c = _v & 0xFF\n"
            elif k == 0 and (w & 0x01900000) == 0x01000000 and not (w & 0x10) == 0x10 and (w & 0x80) == 0 and (w & 0x00100000) == 0:
                code = self.misc(w, a) if (w & 0x0FFFFFF0) in (0x012FFF10, 0x012FFF30) or (w & 0x0FFF0FF0) == 0x016F0F10 else self.dp(w, a)
            elif k == 0 and (w & 0x01900000) == 0x01000000 and (w & 0x00100000) == 0 and (w & 0x90) == 0x10:
                code = self.misc(w, a)
            else:
                code = self.dp(w, a)
        elif k in (2, 3):
            if k == 3 and (w & 0x10):
                raise Unsupported("undefined")
            code = self.ldst(w, a)
        elif k == 4:
            code = self.ldm(w, a)
        elif k == 5:
            off = sx(w & 0xFFFFFF, 24) * 4
            tgt = (a + 8 + off) & M32
            if (w >> 24) & 1:                                     # bl
                code = f"R[14] = {a + 4}\nrt.F = (N, Z, C, V)\nrt.call({tgt})\nN, Z, C, V = rt.F\n"
            else:
                flow = ("b", tgt)
                code = None
        elif (w >> 24) & 1:                                           # swi: BIOS call, number in the top byte pair of the comment field
            code = f"R[14] = {a + 4}\nrt.F = (N, Z, C, V)\nrt.swi({(w & 0xFFFFFF) >> 16})\nN, Z, C, V = rt.F\n"
        elif w & 0x10:                                                # mcr / mrc
            cp, crn, crm, op2, rd, load = (w >> 8) & 15, (w >> 16) & 15, w & 15, (w >> 5) & 7, (w >> 12) & 15, (w >> 20) & 1
            op1 = (w >> 21) & 7
            if cp != 15:
                raise Unsupported(f"coprocessor p{cp}")
            if load:                                                  # mrc p15: read the system-control register (cache / TCM / control)
                code = f"R[{rd}] = rt.cp15.get(({op1}, {crn}, {crm}, {op2}), 0)\n" if rd != 15 else "pass\n"
            else:
                code = f"rt.cp15[({op1}, {crn}, {crm}, {op2})] = R[{rd}]\n"
        else:
            raise Unsupported("coprocessor data operation")
        return w, cond, code, flow

    # ---------------------------------------------------------------- function
    def build(self):
        pending = [self.start]
        blocks = {}
        while pending:
            a = pending.pop()
            if a in blocks:
                continue
            body, pc = [], a
            while True:
                if pc != a and pc in self.leaders:
                    body.append(("fall", pc)); pending.append(pc); break
                try:
                    w, cond, code, flow = self.insn(pc)
                except Unsupported as e:
                    self.unsup.append((pc, str(e)))
                    body.append(("raise", pc, str(e))); break
                ends = False
                if flow:
                    tgt = flow[1]
                    if self.is_other_function(tgt):
                        body.append(("tail", pc, cond, tgt)); ends = cond == 14
                    else:
                        self.leaders.add(tgt); pending.append(tgt)
                        body.append(("br", pc, cond, tgt)); ends = cond == 14
                else:
                    body.append(("code", pc, cond, code))
                    last = [x for x in code.split("\n") if x][-1] if code else ""
                    if cond == 14 and last in ("continue", "return"):
                        ends = True                                  # an unconditional jump / return ends the block: what follows is a literal pool or the next routine
                    if "continue" in code or "return" in code:
                        # jump tables: the `b` slots after an add pc,pc,... are leaders
                        if "pc = _t" in code and (w >> 28) != 14 or "pc = _t" in code:
                            q = pc + 4
                            while True:
                                w2 = struct.unpack_from("<I", self.img.data, q - BASE)[0]
                                if (w2 >> 24) & 0xF == 0xA and (w2 >> 28) == 14:
                                    self.leaders.add(q); pending.append(q); q += 4
                                else:
                                    break
                        ends = ends or False
                if ends:
                    break
                pc += 4
                if pc - self.start > 0x8000:
                    raise Unsupported("function too long")
            blocks[a] = body
            for it in body:
                if it[0] == "fall":
                    pending.append(it[1])
        return blocks

    def is_other_function(self, tgt):
        fs = self.img.functions()
        if tgt == self.start:
            return False
        f = self.img.func_of(tgt)
        if f is None or f == self.start:
            return False
        # a branch that lands exactly on another routine's first instruction is a tail call
        return tgt == f and f != self.start

    def source(self):
        blocks = self.build()
        L = [f"def f_{self.start:08x}(rt):", "    R = rt.R; m = rt.mem; RET = 0xFFFF0000", "    N, Z, C, V = rt.F", f"    pc = {self.start}", "    while True:"]
        first = True
        for a in sorted(blocks):
            L.append(f"        {'if' if first else 'elif'} pc == {a}:")
            first = False
            out = []
            for it in blocks[a]:
                if it[0] == "fall":
                    out.append(f"pc = {it[1]}")
                    break
                if it[0] == "raise":
                    out.append(f"raise Unsupported({it[2]!r} + ' at {it[1]:08x}')")
                    break
                kind, pc, cond = it[0], it[1], it[2]
                if kind == "code":
                    code = it[3]
                elif kind == "br":
                    code = f"pc = {it[3]}\ncontinue\n"
                else:
                    code = f"rt.F = (N, Z, C, V)\nrt.call({it[3]})\nreturn\n"
                lines = [x for x in code.split("\n") if x]
                if cond != 14:
                    out.append(f"if {COND[cond]}:")
                    out += ["    " + x for x in lines]
                else:
                    out += lines
            else:
                pass
            if blocks[a] and blocks[a][-1][0] not in ("fall", "raise") and not (blocks[a][-1][0] in ("br", "tail", "code") and blocks[a][-1][2] == 14 and self._terminal(blocks[a][-1])):
                out.append(f"raise Unsupported('fell off the end at {blocks[a][-1][1]:08x}')")
            L += ["            " + x for x in out]
        L += ["        else:", f"            raise Unsupported('bad jump %x in f_{self.start:08x}' % pc)"]
        return "\n".join(L) + "\n"

    @staticmethod
    def _terminal(it):
        if it[0] in ("br", "tail"):
            return True
        c = it[3]
        last = [x for x in c.split("\n") if x][-1]
        return last in ("continue", "return") or last.startswith("if pc == RET: return") and False


def lift(img, addr):
    return _Gen(img, addr).source()
