#!/usr/bin/env python3
"""arm_lift_c [--all | ADDR ...] [--out DIR] : lift ARM9 routines to C (the same exact semantics as rspc/arm/lift.py: flags exact, one C function per routine, callees by address).

Output (DIR, default ./c_out, NOT part of the repository: it is code derived from the ROM): lifted.c (+ lifted_tab.c, the sorted address table) to be built with tools/c/rt.c, tools/c/rt.h.
Why C: the Python lifter is ~100-1000x slower than the DS; compiled, the game's own routines run at (or above) real speed.
Control flow: each instruction is emitted in address order behind a label; conditional instructions are `if (cond)`; branches are gotos; computed jumps (jump tables, mov pc,lr) go through a switch.
Flags live in the RT struct (N, Z, C, V) so calls need no synchronisation. Anything the lifter cannot model becomes UNSUP(...) at that point (the run is flagged; same policy as the Python lifter).
"""
import glob
import os
import struct
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from rspc.arm.dis import Image            # noqa: E402

BASE = 0x02000000
M32 = 0xFFFFFFFF
COND = ["Z", "!Z", "C", "!C", "N", "!N", "V", "!V", "(C && !Z)", "(!C || Z)", "(N == V)", "(N != V)", "(!Z && N == V)", "(Z || N != V)", "1", "0"]
DP = ["and", "eor", "sub", "rsb", "add", "adc", "sbc", "rsc", "tst", "teq", "cmp", "cmn", "orr", "mov", "bic", "mvn"]


class Unsupported(Exception):
    pass


def sx(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def R(n, here):
    return f"{(here + 8) & M32}u" if n == 15 else f"R[{n}]"


class Gen:
    def __init__(self, img, start):
        self.img, self.start = img, start
        self.leaders = {start}
        self.insns = {}            # addr -> (cond, code, kind, targets)

    def w(self, a):
        return struct.unpack_from("<I", self.img.data, a - BASE)[0]

    # ------------------------------------------------------------ operand 2
    def op2(self, w, here):
        """-> (expr, pre-statements, carry expr or None)"""
        if w & (1 << 25):
            imm, rot = w & 0xFF, ((w >> 8) & 0xF) * 2
            v = ((imm >> rot) | (imm << (32 - rot))) & M32 if rot else imm
            return f"{v}u", "", (f"{v >> 31}u" if rot else None)
        rm, typ, byreg = w & 0xF, (w >> 5) & 3, (w >> 4) & 1
        base = f"{(here + 8 + (4 if byreg else 0)) & M32}u" if rm == 15 else f"R[{rm}]"
        fn = ["lsl_c", "lsr_c", "asr_c", "ror_c"][typ]
        if byreg:
            return "_v", f"_v = {fn}({base}, R[{(w >> 8) & 15}] & 255u, C, &_c);", "_c"
        n = (w >> 7) & 31
        if typ == 0 and n == 0:
            return base, "", None
        if typ in (1, 2) and n == 0:
            n = 32
        if typ == 3 and n == 0:
            return "_v", f"_v = rrx_c({base}, C, &_c);", "_c"
        return "_v", f"_v = {fn}({base}, {n}u, C, &_c);", "_c"

    # ------------------------------------------------------------ data processing
    def dp(self, w, here):
        op, s, rn, rd = (w >> 21) & 15, (w >> 20) & 1, (w >> 16) & 15, (w >> 12) & 15
        if op in (8, 9, 10, 11) and not s:
            return self.misc(w, here)
        val, pre, carry = self.op2(w, here)
        a = f"{(here + 8 + (4 if (not (w & (1 << 25)) and (w >> 4) & 1) else 0)) & M32}u" if rn == 15 else f"R[{rn}]"
        name = DP[op]
        c = pre + "\n"
        if name in ("and", "eor", "tst", "teq", "orr", "mov", "bic", "mvn"):
            expr = {"and": f"{a} & {val}", "eor": f"{a} ^ {val}", "tst": f"{a} & {val}", "teq": f"{a} ^ {val}", "orr": f"{a} | {val}", "mov": f"{val}",
                    "bic": f"{a} & ~{val}", "mvn": f"~{val}"}[name]
            c += f"_r = {expr};\n"
            if s:
                c += "N = _r >> 31; Z = (_r == 0);\n"
                if carry:
                    c += f"C = {carry};\n"
        else:
            if name in ("add", "cmn"):
                call = f"add_cv({a}, {val}, 0, &_c2, &_v2)"
            elif name == "adc":
                call = f"add_cv({a}, {val}, C, &_c2, &_v2)"
            elif name in ("sub", "cmp"):
                call = f"add_cv({a}, ~{val}, 1, &_c2, &_v2)"
            elif name == "sbc":
                call = f"add_cv({a}, ~{val}, C, &_c2, &_v2)"
            elif name == "rsb":
                call = f"add_cv({val}, ~{a}, 1, &_c2, &_v2)"
            else:
                call = f"add_cv({val}, ~{a}, C, &_c2, &_v2)"
            c += f"_r = {call};\n"
            if s:
                c += "N = _r >> 31; Z = (_r == 0); C = _c2; V = _v2;\n"
        if op in (8, 9, 10, 11):
            return c, "n", ()
        if rd == 15:
            if s:
                c += "N = (rt->spsr >> 31) & 1; Z = (rt->spsr >> 30) & 1; C = (rt->spsr >> 29) & 1; V = (rt->spsr >> 28) & 1; rt->cpsr_c = rt->spsr & 0xFF;\n"
            c += "JUMP(_r);\n"
            return c, "j", ()
        return c + f"R[{rd}] = _r;\n", "n", ()

    def misc(self, w, here):
        if (w & 0x0FFFFFF0) == 0x012FFF10:                       # bx
            rm = w & 15
            if rm == 14:
                return "if (R[14] & 1u) UNSUP(\"bx to thumb\", %du);\nreturn;\n" % here, "r", ()
            return f"_t = {R(rm, here)};\nif (_t & 1u) UNSUP(\"bx to thumb\", {here}u);\nJUMP(_t);\n", "j", ()
        if (w & 0x0FFFFFF0) == 0x012FFF30:                       # blx reg
            return f"_t = {R(w & 15, here)};\nR[14] = {here + 4}u;\nCALL(_t);\n", "n", ()
        if (w & 0x0FFF0FF0) == 0x016F0F10:                       # clz
            return f"R[{(w >> 12) & 15}] = clz32(R[{w & 15}]);\n", "n", ()
        raise Unsupported(f"misc {w:08x}")

    def mul(self, w):
        rd, rn, rs, rm = (w >> 16) & 15, (w >> 12) & 15, (w >> 8) & 15, w & 15
        s, op = (w >> 20) & 1, (w >> 21) & 15
        if op in (0, 1):
            e = f"R[{rm}] * R[{rs}]" + (f" + R[{rn}]" if op == 1 else "")
            return f"_r = {e};\nR[{rd}] = _r;\n" + ("N = _r >> 31; Z = (_r == 0);\n" if s else "")
        if op in (4, 5, 6, 7):
            hi, lo = rd, rn
            signed = op in (6, 7)
            a, b = (f"(int64_t)(int32_t)R[{rm}]", f"(int64_t)(int32_t)R[{rs}]") if signed else (f"(uint64_t)R[{rm}]", f"(uint64_t)R[{rs}]")
            acc = f" + (((uint64_t)R[{hi}] << 32) | R[{lo}])" if op in (5, 7) else ""
            return (f"_p = (uint64_t)({a} * {b}){acc};\nR[{lo}] = (uint32_t)_p; R[{hi}] = (uint32_t)(_p >> 32);\n" +
                    ("N = (uint32_t)(_p >> 63); Z = (_p == 0);\n" if s else ""))
        raise Unsupported(f"mul {w:08x}")

    def dsp_mul(self, w):
        op = (w >> 21) & 15
        rd, rn, rs, rm = (w >> 16) & 15, (w >> 12) & 15, (w >> 8) & 15, w & 15
        x, y = (w >> 5) & 1, (w >> 6) & 1
        half = lambda r, t: f"(int32_t)(int16_t)(R[{r}] >> {16 if t else 0})"
        if op == 8:
            return f"R[{rd}] = (uint32_t)({half(rm, x)} * {half(rs, y)} + (int32_t)R[{rn}]);\n"
        if op == 9:
            t = f"(((int64_t)(int32_t)R[{rm}] * {half(rs, y)}) >> 16)"
            return f"R[{rd}] = (uint32_t){t};\n" if x else f"R[{rd}] = (uint32_t)({t} + (int32_t)R[{rn}]);\n"
        if op == 11:
            return f"R[{rd}] = (uint32_t)({half(rm, x)} * {half(rs, y)});\n"
        raise Unsupported(f"dsp mul {w:08x}")

    # ------------------------------------------------------------ memory
    def ldst(self, w, here):
        p, u, b, wb, l = (w >> 24) & 1, (w >> 23) & 1, (w >> 22) & 1, (w >> 21) & 1, (w >> 20) & 1
        rn, rd = (w >> 16) & 15, (w >> 12) & 15
        if w & (1 << 25):
            rm, typ, n = w & 15, (w >> 5) & 3, (w >> 7) & 31
            base = f"{(here + 8) & M32}u" if rm == 15 else f"R[{rm}]"
            if typ == 0:
                off = f"({base} << {n})"
            elif typ == 1:
                off = f"({base} >> {n or 32})" if n else "0u"
                if n == 0:
                    off = "0u"
            elif typ == 2:
                off = f"((uint32_t)((int32_t){base} >> {n or 31}))"
            else:
                off = f"ror_c({base}, {n}u, 0, &_c)" if n else f"rrx_c({base}, C, &_c)"
        else:
            off = f"{w & 0xFFF}u"
        basev = f"{(here + 8) & M32}u" if rn == 15 else f"R[{rn}]"
        sign = "+" if u else "-"
        c = f"_b = {basev};\n_a = {'_b ' + sign + ' ' + off if p else '_b'};\n"
        if l:
            c += "_x = r8(rt, _a);\n" if b else "_x = r32(rt, _a);\n_s = (_a & 3u) * 8u;\nif (_s) _x = (_x >> _s) | (_x << (32u - _s));\n"
        else:
            val = f"{(here + 12) & M32}u" if rd == 15 else f"R[{rd}]"
            c += f"w8(rt, _a, {val});\n" if b else f"w32(rt, _a, {val});\n"
        if (not p) or wb:
            c += f"R[{rn}] = _a;\n" if p else f"R[{rn}] = _b {sign} {off};\n"
        if l:
            if rd == 15:
                return c + "if (_x & 1u) UNSUP(\"ldr pc thumb\", %du);\nJUMP(_x);\n" % here, "j", ()
            c += f"R[{rd}] = _x;\n"
        return c, "n", ()

    def ldst_h(self, w, here):
        p, u, imm, wb, l = (w >> 24) & 1, (w >> 23) & 1, (w >> 22) & 1, (w >> 21) & 1, (w >> 20) & 1
        rn, rd = (w >> 16) & 15, (w >> 12) & 15
        sh = (w >> 5) & 3
        off = f"{((w >> 4) & 0xF0) | (w & 0xF)}u" if imm else (f"{(here + 8) & M32}u" if (w & 15) == 15 else f"R[{w & 15}]")
        basev = f"{(here + 8) & M32}u" if rn == 15 else f"R[{rn}]"
        sign = "+" if u else "-"
        c = f"_b = {basev};\n_a = {'_b ' + sign + ' ' + off if p else '_b'};\n"
        if l == 0 and sh == 2:
            c += f"R[{rd}] = r32(rt, _a);\nR[{rd + 1}] = r32(rt, _a + 4);\n"
        elif l == 0 and sh == 3:
            c += f"w32(rt, _a, R[{rd}]);\nw32(rt, _a + 4, R[{rd + 1}]);\n"
        elif l:
            if sh == 1:
                c += f"_x = r16(rt, _a);\n"
            elif sh == 2:
                c += f"_x = (uint32_t)(int32_t)(int8_t)r8(rt, _a);\n"
            else:
                c += f"_x = (uint32_t)(int32_t)(int16_t)r16(rt, _a);\n"
            wbk = ""
        else:
            c += f"w16(rt, _a, R[{rd}]);\n"
        if (not p) or wb:
            c += f"R[{rn}] = _a;\n" if p else f"R[{rn}] = _b {sign} {off};\n"
        if l and sh in (1, 2, 3) and not (l == 0):
            c += f"R[{rd}] = _x;\n"
        return c, "n", ()

    def ldm(self, w, here):
        p, u, s, wb, l = (w >> 24) & 1, (w >> 23) & 1, (w >> 22) & 1, (w >> 21) & 1, (w >> 20) & 1
        rn, rl = (w >> 16) & 15, w & 0xFFFF
        regs = [i for i in range(16) if rl >> i & 1]
        n = len(regs)
        exc = bool(s and l and 15 in regs)
        start = {(0, 1): "_b", (1, 1): "_b + 4u", (0, 0): f"_b - {4 * n - 4}u", (1, 0): f"_b - {4 * n}u"}[(p, u)]
        c = f"_b = R[{rn}];\n_a = {start};\n"
        for k, r in enumerate(regs):
            if l:
                c += f"R[{r}] = r32(rt, _a + {4 * k}u);\n" if r != 15 else f"_x = r32(rt, _a + {4 * k}u);\n"
            else:
                c += f"w32(rt, _a + {4 * k}u, {(here + 12) & M32}u);\n" if r == 15 else f"w32(rt, _a + {4 * k}u, R[{r}]);\n"
        if wb and not (l and rn in regs):
            c += f"R[{rn}] = _b {'+' if u else '-'} {4 * n}u;\n"
        if exc:
            c += "N = (rt->spsr >> 31) & 1; Z = (rt->spsr >> 30) & 1; C = (rt->spsr >> 29) & 1; V = (rt->spsr >> 28) & 1; rt->cpsr_c = rt->spsr & 0xFF;\nreturn;\n"
            return c, "r", ()
        if l and 15 in regs:
            c += "if (_x & 1u) UNSUP(\"ldm pc thumb\", %du);\nreturn;\n" % here
            return c, "r", ()
        return c, "n", ()

    # ------------------------------------------------------------ one instruction -> (cond, code, kind, branch target)
    def insn(self, a):
        if not (BASE <= a < BASE + len(self.img.data)):
            raise Unsupported("branch outside the image")
        w = self.w(a)
        cond = w >> 28
        if cond == 15:
            if (w >> 25) & 7 == 5:                                   # blx imm: Thumb BIOS stub
                off = sx(w & 0xFFFFFF, 24) * 4 + (2 if (w >> 24) & 1 else 0)
                tgt = (a + 8 + off) & M32
                return 14, f"R[14] = {a + 4}u;\nCALL({tgt | 1}u);\n", "n", None
            if (w & 0xFD70F000) == 0xF550F000 or (w & 0xFF000000) == 0xFD000000 or (w & 0xFE000000) == 0xFC000000:
                return 14, "", "n", None                           # PLD / coprocessor v5 forms
            raise Unsupported(f"unconditional space {w:08x}")
        k = (w >> 25) & 7
        kind, tgt = "n", None
        if k in (0, 1):
            if k == 0 and (w & 0xF0) == 0x90:
                if (w & 0x0F000000) == 0x01000000:
                    rd, rn, rm = (w >> 12) & 15, (w >> 16) & 15, w & 15
                    if (w >> 22) & 1:
                        code = f"_a = R[{rn}];\n_x = r8(rt, _a);\nw8(rt, _a, R[{rm}] & 255u);\nR[{rd}] = _x;\n"
                    else:
                        code = (f"_a = R[{rn}];\n_x = r32(rt, _a & ~3u);\n_s = (_a & 3u) * 8u;\nif (_s) _x = (_x >> _s) | (_x << (32u - _s));\n"
                                f"w32(rt, _a & ~3u, R[{rm}]);\nR[{rd}] = _x;\n")
                else:
                    code = self.mul(w)
            elif k == 0 and (w & 0x90) == 0x90 and (w & 0x60):
                code, kind, _ = self.ldst_h(w, a)
            elif k == 0 and (w & 0x0F900090) == 0x01000080:
                code = self.dsp_mul(w)
            elif (w & 0x0FBF0FFF) == 0x010F0000:                          # mrs
                rd = (w >> 12) & 15
                code = f"R[{rd}] = rt->spsr;\n" if (w >> 22) & 1 else f"R[{rd}] = (N << 31) | (Z << 30) | (C << 29) | (V << 28) | rt->cpsr_c;\n"
            elif (w & 0x0FB0FFF0) == 0x0120F000 or (w & 0x0FB0F000) == 0x0320F000:    # msr
                mask = (w >> 16) & 15
                if w & 0x02000000:
                    rot, imm = ((w >> 8) & 15) * 2, w & 255
                    val = ((imm >> rot) | (imm << (32 - rot))) & M32 if rot else imm
                    src = f"{val}u"
                else:
                    src = f"R[{w & 15}]"
                code = f"_v = {src};\n"
                if (w >> 22) & 1:
                    return cond, code + "rt->spsr = _v;\n", "n", None
                if mask & 8:
                    code += "N = _v >> 31; Z = (_v >> 30) & 1; C = (_v >> 29) & 1; V = (_v >> 28) & 1;\n"
                if mask & 1:
                    code += "rt->cpsr_c = _v & 0xFF;\n"
            elif k == 0 and (w & 0x01900000) == 0x01000000 and not (w & 0x10) == 0x10 and (w & 0x80) == 0 and (w & 0x00100000) == 0:
                if (w & 0x0FFFFFF0) in (0x012FFF10, 0x012FFF30) or (w & 0x0FFF0FF0) == 0x016F0F10:
                    code, kind, _ = self.misc(w, a)
                else:
                    code, kind, _ = self.dp(w, a)
            elif k == 0 and (w & 0x01900000) == 0x01000000 and (w & 0x00100000) == 0 and (w & 0x90) == 0x10:
                code, kind, _ = self.misc(w, a)
            else:
                code, kind, _ = self.dp(w, a)
        elif k in (2, 3):
            if k == 3 and (w & 0x10):
                raise Unsupported("undefined")
            code, kind, _ = self.ldst(w, a)
        elif k == 4:
            code, kind, _ = self.ldm(w, a)
        elif k == 5:
            off = sx(w & 0xFFFFFF, 24) * 4
            tgt = (a + 8 + off) & M32
            if (w >> 24) & 1:
                code = f"R[14] = {a + 4}u;\nCALL({tgt}u);\n"
                tgt = None
            else:
                code, kind = "", "b"
        elif (w >> 24) & 1:                                            # swi
            code = f"R[14] = {a + 4}u;\nrt_swi(rt, {(w & 0xFFFFFF) >> 16}u);\nif (rt->unsup) return;\n"
        elif w & 0x10:                                                 # mcr / mrc
            cp, crn, crm, op2, rd, load = (w >> 8) & 15, (w >> 16) & 15, w & 15, (w >> 5) & 7, (w >> 12) & 15, (w >> 20) & 1
            op1 = (w >> 21) & 7
            if cp != 15:
                raise Unsupported(f"coprocessor p{cp}")
            code = (f"R[{rd}] = cp15_get(rt, {op1}, {crn}, {crm}, {op2});\n" if rd != 15 else "") if load else f"cp15_set(rt, {op1}, {crn}, {crm}, {op2}, R[{rd}]);\n"
        else:
            raise Unsupported("coprocessor data operation")
        return cond, code, kind, tgt

    # ------------------------------------------------------------ function
    def is_other_function(self, tgt):
        f = self.img.func_of(tgt)
        return tgt != self.start and f is not None and f != self.start and tgt == f

    def build(self):
        pending = [self.start]
        self.unsup = {}
        self.tail = {}
        while pending:
            a = pending.pop()
            while True:
                if a in self.insns:
                    break
                try:
                    cond, code, kind, tgt = self.insn(a)
                except Unsupported as e:
                    self.insns[a] = (14, f"UNSUP(\"{e}\", {a}u);\n", "r", None)
                    break
                self.insns[a] = (cond, code, kind, tgt)
                if kind == "b":
                    if self.is_other_function(tgt):
                        self.tail[a] = tgt
                    else:
                        self.leaders.add(tgt); pending.append(tgt)
                    if cond == 14:
                        break
                elif kind in ("r",) and cond == 14:
                    break
                elif kind == "j":
                    # computed jump: the `b` slots that follow are its table (the first slot may be skipped by pc being 8 ahead)
                    q = a + 4
                    if (self.w(q) >> 24) & 0xF != 0xA:
                        q += 4
                    while (self.w(q) >> 24) & 0xF == 0xA and (self.w(q) >> 28) == 14:
                        self.leaders.add(q); pending.append(q); q += 4
                    if cond == 14:
                        break
                a += 4
                if a - self.start > 0x8000:
                    raise Unsupported("function too long")
        return self.insns

    def source(self):
        ins = self.build()
        body = []
        for a in sorted(ins):
            cond, code, kind, tgt = ins[a]
            lab = f"L{a:08x}:;\n" if a in self.leaders else ""
            if kind == "b":
                if a in self.tail:
                    stmt = f"CALL({self.tail[a]}u);\nreturn;\n"
                else:
                    stmt = f"goto L{tgt:08x};\n"
            else:
                stmt = code
            if cond != 14:
                stmt = f"if ({COND[cond]}) {{\n{stmt}}}\n"
            else:
                stmt = f"{{\n{stmt}}}\n"
            body.append(lab + stmt)
            nxt = a + 4
            if nxt not in ins:
                terminal = cond == 14 and kind in ("b", "r", "j")
                if not terminal:
                    body.append(f"UNSUP(\"fell off the end\", {a}u);\n")
        sw = "".join(f"case {l}u: goto L{l:08x};\n" for l in sorted(self.leaders))
        head = (f"static void f_{self.start:08x}(RT *rt) {{\n  uint32_t *R = rt->R; (void)R; uint32_t _r, _c, _c2, _v, _v2, _t, _b, _a, _x, _s, _pc; uint64_t _p; (void)_r; (void)_c; (void)_c2; (void)_v; (void)_v2; (void)_t; (void)_b; (void)_a; (void)_x; (void)_s; (void)_p;\n"
                f"  const uint32_t lr0 = R[14]; (void)lr0;\n  goto L{self.start:08x};\n")
        jump = ("  dispatch:\n  switch (_pc) {\n" + sw + "  default: if (_pc == RET || _pc == lr0) return; UNSUP(\"bad jump\", _pc);\n  }\n")
        tail = "}\n"
        return head + "".join(body) + jump + tail


JUMP_MACRO = "#define JUMP(e) do { _pc = (e) & ~3u; if (_pc == RET || _pc == lr0) return; goto dispatch; } while (0)\n#define N rt->N\n#define Z rt->Z\n#define C rt->C\n#define V rt->V\n"


def main(argv):
    out = "c_out"
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
        argv = [x for i, x in enumerate(argv) if x != "--out" and (i == 0 or argv[i - 1] != "--out")]
    from rspc import cli
    rom = cli.open_rom(glob.glob(os.path.join(HERE, "rom", "*.nds"))[0])
    img = Image(bytes(rom.arm9()))
    if "--all" in argv:
        addrs = list(img.functions())
    else:
        addrs = [int(x, 16) for x in argv if not x.startswith("--")]
        seen, queue = set(), list(addrs)                       # callee closure
        addrs = []
        while queue:
            a = queue.pop()
            if a in seen or a & 1 or not (BASE <= a < BASE + len(img.data)):
                continue
            seen.add(a); addrs.append(a)
            g = Gen(img, a)
            try:
                ins = g.build()
            except Unsupported:
                continue
            for pc, (cond, code, kind, tgt) in ins.items():
                import re
                for m in re.finditer(r"CALL\((\d+)u\)", code):
                    queue.append(int(m.group(1)))
                if pc in g.tail:
                    queue.append(g.tail[pc])
    os.makedirs(out, exist_ok=True)
    good, bad = [], []
    chunks = []
    for a in sorted(set(addrs)):
        try:
            chunks.append(Gen(img, a).source()); good.append(a)
        except Unsupported as e:
            bad.append((a, str(e)))
    # tail calls / callees outside the set get an stub that reports the missing routine (rt_call does that)
    with open(os.path.join(out, "lifted.c"), "w") as f:
        f.write('#include "rt.h"\n' + JUMP_MACRO + "\n")
        for a in good:
            f.write(f"static void f_{a:08x}(RT *rt);\n")
        f.write("\n")
        for c in chunks:
            f.write(c + "\n")
        f.write("#undef N\n#undef Z\n#undef C\n#undef V\n")
        f.write("const lift_entry lift_table[] = {\n" + "".join(f"  {{0x{a:08x}u, f_{a:08x}}},\n" for a in good) + "};\n")
        f.write(f"const unsigned lift_count = {len(good)};\n")
    print(f"{len(good)} routines lifted to {out}/lifted.c, {len(bad)} could not be built: {bad[:5]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
