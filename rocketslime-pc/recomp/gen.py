#!/usr/bin/env python3
"""gen ROM OUTDIR : translate the game's main program (ARM9 code inside the user's own ROM) to C.

The output is derived from the ROM, so it is written to a build folder and never belongs in the repository.
Every basic block that can be reached from the entry point, a call, a function prologue or a pointer becomes C code; blocks are grouped into C functions
that are entered through the program counter (`switch`), so interrupts and the game's own thread switches work unchanged. An address that was not found is
simply run by the interpreter in cpu.c. An instruction with no direct translation calls the interpreter for that one instruction.
"""
import os
import struct
import sys

M = 0xFFFFFFFF
CC = ["Z", "!Z", "C", "!C", "N", "!N", "V", "!V", "(C && !Z)", "(!C || Z)", "N == V", "N != V", "(!Z && N == V)", "(Z || N != V)", "1"]
CUSE = ["Z", "Z", "C", "C", "N", "N", "V", "V", "CZ", "CZ", "NV", "NV", "NZV", "NZV", ""]
ALL = frozenset("NZCV")
FILES = 24


class Code:
    """a piece of code: `data` runs at address `base`"""
    def __init__(self, data, base):
        self.data, self.base, self.end = data, base, base + (len(data) & ~3)

    def has(self, a): return self.base <= a < self.end and not a & 3
    def w(self, a): return struct.unpack_from("<I", self.data, a - self.base)[0]


def sx(v, b): return v - (1 << b) if v >> (b - 1) & 1 else v


class Ins:
    __slots__ = ("a", "cc", "code", "kind", "tgt", "use", "sets", "flag", "ends")
    # kind: n normal, b branch, l call, j writes pc, s one-instruction fallback (may change anything), x undecodable

    def __init__(self, a, cc): self.a, self.cc, self.code, self.kind, self.tgt, self.use, self.sets, self.flag = a, cc, "", "n", None, set(), set(), None


def decode(seg, a):
    w = seg.w(a); cc = w >> 28; i = Ins(a, cc)
    P8, P12 = f"{(a + 8) & M}u", f"{(a + 12) & M}u"
    r = lambda n: P8 if n == 15 else f"R[{n}]"
    rn, rd, rs, rm = w >> 16 & 15, w >> 12 & 15, w >> 8 & 15, w & 15

    def fallback():
        i.cc = 14; i.kind = "s"; i.use = set(ALL); i.sets = set(ALL); i.code = f"R[15] = {a}u; c->budget++; step(c);"
        return i
    if cc == 15:
        if (w >> 25 & 7) == 5 or (w & 0x0D70F000) == 0x0550F000:
            return fallback()
        i.kind = "x"; return i
    if cc != 14:
        i.use |= set(CUSE[cc])
    k = w >> 25 & 7

    def shift(byreg_ok=True):
        """-> (expr, carry statement parts): value expression, carry expression or None, prelude"""
        if w >> 25 & 1 and k == 1:
            ro = rs * 2; v = w & 255; v = (v >> ro | v << (32 - ro)) & M if ro else v
            return f"{v}u", (f"{v >> 31}u" if ro else None), ""
        t, byreg = w >> 5 & 3, w >> 4 & 1; fn = ("lsl_c", "lsr_c", "asr_c", "ror_c")[t]
        if byreg:
            i.use.add("C"); return "s_", "co_", f"uint32_t co_, s_ = {fn}({P12 if rm == 15 else f'R[{rm}]'}, R[{rs}] & 255u, C, &co_); (void)co_; "
        n = w >> 7 & 31; x = r(rm)
        if t == 0:
            return (x, None, "") if not n else (f"({x} << {n})", f"({x} >> {32 - n} & 1u)", "")
        if t == 1:
            return ("0u", f"({x} >> 31)", "") if not n else (f"({x} >> {n})", f"({x} >> {n - 1} & 1u)", "")
        if t == 2:
            return (f"((uint32_t)((int32_t){x} >> {n or 31}))", f"({x} >> {(n or 32) - 1} & 1u)", "")
        if n:
            return f"({x} >> {n} | {x} << {32 - n})", f"({x} >> {n - 1} & 1u)", ""
        i.use.add("C"); return f"(C << 31 | {x} >> 1)", f"({x} & 1u)", ""

    if k in (0, 1):
        if k == 0 and (w & 0x90) == 0x90:
            sh = w >> 5 & 3
            if sh == 0:
                if w >> 24 & 1:
                    return fallback()
                op, s = w >> 21 & 7, w >> 20 & 1
                if op < 2:
                    i.code = f"{{ uint32_t v_ = R[{rm}] * R[{rs}]{f' + R[{rd}]' if op else ''}; R[{rn}] = v_; @@ }}"
                    if s: i.sets, i.flag = {"N", "Z"}, {"N": "N = v_ >> 31;", "Z": "Z = !v_;"}
                    return i
                if op >= 4:
                    e = f"(uint64_t)((int64_t)(int32_t)R[{rm}] * (int32_t)R[{rs}])" if op & 2 else f"(uint64_t)R[{rm}] * R[{rs}]"
                    if op & 1: e += f" + ((uint64_t)R[{rn}] << 32 | R[{rd}])"
                    i.code = f"{{ uint64_t v_ = {e}; R[{rd}] = (uint32_t)v_; R[{rn}] = (uint32_t)(v_ >> 32); @@ }}"
                    if s: i.sets, i.flag = {"N", "Z"}, {"N": "N = (uint32_t)(v_ >> 63);", "Z": "Z = !v_;"}
                    return i
                i.kind = "x"; return i
            ld = w >> 20 & 1; off = f"{(w >> 4 & 0xF0) | rm}u" if w >> 22 & 1 else r(rm); sg = "+" if w >> 23 & 1 else "-"; pre = w >> 24 & 1; wb = not pre or w >> 21 & 1
            if rd == 15 or (wb and rn == 15): return fallback()
            c = f"{{ uint32_t b_ = {r(rn)}, n_ = b_ {sg} {off}, a_ = {'n_' if pre else 'b_'}; "
            wbs = f"R[{rn}] = n_; " if wb else "(void)n_; "
            if ld: c += f"uint32_t v_ = {('', 'r16_9(a_)', '(uint32_t)(int32_t)(int8_t)r8_9(a_)', '(uint32_t)(int32_t)(int16_t)r16_9(a_)')[sh]}; {wbs}R[{rd}] = v_; }}"
            elif sh == 1: c += f"w16_9(a_, R[{rd}]); {wbs}}}"
            elif rd & 1: i.kind = "x"; return i
            elif sh == 2: c += f"uint32_t v_ = r32_9(a_), y_ = r32_9(a_ + 4); {wbs}R[{rd}] = v_; R[{rd + 1}] = y_; }}"
            else: c += f"w32_9(a_, R[{rd}]); w32_9(a_ + 4, R[{rd + 1}]); {wbs}}}"
            i.code = c; return i
        if (w & 0x01900000) == 0x01000000:
            if k == 1:
                if (w & 0x0FB0F000) == 0x0320F000: return fallback()
                i.kind = "x"; return i
            if (w & 0x0FFFFFF0) == 0x012FFF10: i.kind, i.code = "j", f"bx_to(c, {r(rm)}); return;"; return i
            if (w & 0x0FFFFFF0) == 0x012FFF30: i.kind, i.code = "l", f"{{ uint32_t t_ = {r(rm)}; R[14] = {a + 4}u; bx_to(c, t_); return; }}"; return i
            if (w & 0x0FFF0FF0) == 0x016F0F10: i.code = f"R[{rd}] = clz32(R[{rm}]);"; return i
            if (w & 0x0F900090) == 0x01000080:
                op = w >> 21 & 3; h = lambda q, t: f"(int32_t)(int16_t)(R[{q}]{' >> 16' if t else ''})"; x, y = h(rm, w >> 5 & 1), h(rs, w >> 6 & 1)
                if op == 0: i.code = f"R[{rn}] = (uint32_t)({x} * {y}) + R[{rd}];"; return i
                if op == 3: i.code = f"R[{rn}] = (uint32_t)({x} * {y});"; return i
                return fallback()
            if (w & 0x0FBF0FFF) == 0x010F0000 or (w & 0x0FB0FFF0) == 0x0120F000 or (w & 0x0F9000F0) == 0x01000050: return fallback()
            i.kind = "x"; return i
        op, s = w >> 21 & 15, w >> 20 & 1
        if rd == 15 and s and not 8 <= op <= 11: return fallback()
        val, cy, pre = shift()
        A = (P12 if k == 0 and w >> 4 & 1 else P8) if rn == 15 else f"R[{rn}]"
        logic = op in (0, 1, 8, 9, 12, 13, 14, 15); test = 8 <= op <= 11
        if logic:
            e = {0: f"{A} & {val}", 8: f"{A} & {val}", 1: f"{A} ^ {val}", 9: f"{A} ^ {val}", 12: f"{A} | {val}", 13: val, 14: f"{A} & ~{val}", 15: f"~{val}"}[op]
            c = f"{pre}uint32_t r_ = {e}; "
            if s:
                i.sets = {"N", "Z"}; i.flag = {"N": "N = r_ >> 31;", "Z": "Z = !r_;"}
                if cy: i.sets.add("C"); i.flag["C"] = f"C = {cy};"
        else:
            x, y = (val, A) if op in (3, 7) else (A, val); inv = op in (2, 3, 6, 7, 10); usec = op in (5, 6, 7)
            if usec: i.use.add("C")
            ci = "C" if usec else "1u" if inv else "0u"
            c = f"{pre}uint32_t x_ = {x}, y_ = {'~' if inv else ''}{val if op not in (3, 7) else A}, k_ = {ci}, r_ = x_ + y_ + k_; (void)k_; "
            if s:
                i.sets = set(ALL)
                i.flag = {"N": "N = r_ >> 31;", "Z": "Z = !r_;", "C": "C = (uint32_t)(((uint64_t)x_ + y_ + k_) >> 32);", "V": "V = (~(x_ ^ y_) & (x_ ^ r_)) >> 31;"}
        # flags are written after everything that still needs the old operands
        if test: i.code = f"{{ {c}@@ (void)r_; }}"; return i
        if rd == 15: i.kind = "j"; i.code = f"{{ {c}R[15] = r_ & ~3u; goto top; }}"; return i
        i.code = f"{{ {c}@@ R[{rd}] = r_; }}"; return i
    if k in (2, 3):
        if k == 3 and w & 16: i.kind = "x"; return i
        ld, by, pre = w >> 20 & 1, w >> 22 & 1, w >> 24 & 1; wb = not pre or w >> 21 & 1; sg = "+" if w >> 23 & 1 else "-"; off = f"{w & 0xFFF}u" if k == 2 else shift()[0]
        if rn == 15 and wb: i.kind = "x"; return i
        lit = rn == 15 and k == 2
        c = f"{{ uint32_t b_ = {r(rn)}, n_ = b_ {sg} {off}, a_ = {'n_' if pre else 'b_'}; "; wbs = f"R[{rn}] = n_; " if wb else "(void)n_; "
        if ld:
            e = "r8_9(a_)" if by else "r32_9(a_)" if lit else "rot32(r32_9(a_), a_)"
            if rd == 15: i.kind = "j"; i.code = c + f"uint32_t v_ = {e}; {wbs}bx_to(c, v_); if (c->cpsr & 0x20) return; goto top; }}"; return i
            i.code = c + f"uint32_t v_ = {e}; {wbs}R[{rd}] = v_; }}"; return i
        i.code = c + f"{'w8_9' if by else 'w32_9'}(a_, {P12 if rd == 15 else f'R[{rd}]'}); {wbs}}}"; return i
    if k == 4:
        regs = [q for q in range(16) if w >> q & 1]; n = len(regs); ld, wb, up, pre = w >> 20 & 1, w >> 21 & 1, w >> 23 & 1, w >> 24 & 1
        if w >> 22 & 1 or not regs or rn == 15 or (rn in regs and (wb or ld)): return fallback() if regs and rn != 15 else setattr(i, "kind", "x") or i
        st = f"b_ + {4 if pre else 0}u" if up else f"b_ - {4 * n - (0 if pre else 4)}u"; nb = f"R[{rn}] = b_ {'+' if up else '-'} {4 * n}u; " if wb else ""
        c = f"{{ uint32_t b_ = R[{rn}], a_ = {st}; "
        if ld:
            for j, q in enumerate(regs): c += (f"R[{q}] = r32_9(a_ + {4 * j}u); " if q != 15 else f"uint32_t t_ = r32_9(a_ + {4 * j}u); ")
            c += nb
            if 15 in regs: i.kind = "j"; c += "bx_to(c, t_); return; "
        else:
            for j, q in enumerate(regs): c += f"w32_9(a_ + {4 * j}u, {P12 if q == 15 else f'R[{q}]'}); "
            c += nb
        i.code = c + "}"; return i
    if k == 5:
        t = (a + 8 + sx(w & 0xFFFFFF, 24) * 4) & M; i.tgt = t
        if w >> 24 & 1: i.kind = "l"; i.code = f"R[14] = {a + 4}u; R[15] = {t}u; return;"
        else: i.kind = "b"
        return i
    if k == 7 and (w >> 24 & 1 or (w & 0x10 and rs == 15)): return fallback()
    i.kind = "x"; return i


def explore(segs):
    ins, lead, bad, starts = {}, set(), set(), set()
    seg_of = lambda a: next((s for s in segs if s.has(a)), None)
    todo = []

    def add(a, fn=False):
        if seg_of(a) and a not in lead: lead.add(a); todo.append(a)
        if fn and seg_of(a): starts.add(a)

    def run():
        while todo:
            a = todo.pop(); s = seg_of(a)
            while s.has(a) and a not in ins and a not in bad:
                i = decode(s, a)
                if i.kind == "x": bad.add(a); break
                ins[a] = i; nxt = a + 4
                if i.kind == "b": add(i.tgt); (add(nxt) if i.cc != 14 else None)
                elif i.kind == "l": (add(i.tgt, True) if i.tgt else None); add(nxt)
                elif i.kind == "s": add(nxt)
                elif i.kind == "j":
                    if i.cc != 14: add(nxt)
                    q = a + 8 if i.cc == 14 else a + 8
                    while s.has(q) and (s.w(q) >> 24) == 0xEA and "goto top" in i.code: add(q); q += 4
                if i.kind in "bj" and i.cc == 14 or i.kind == "l" and i.cc == 14 or i.kind == "s": break
                a = nxt
    add(segs[0].base + 0x800, True); run()
    for s in segs:
        for a in range(s.base, s.end, 4):
            if s.w(a) & 0xFFFF4000 == 0xE92D4000 and s.w(a) & 0x0FFF: add(a, True)
    run()
    for s in segs:                                                    # pointers to code: callbacks, jump tables, thread entries
        for a in range(s.base, s.end, 4):
            if a not in ins and not s.w(a) & 3 and seg_of(s.w(a)): add(s.w(a))
    run()
    return ins, {a for a in lead if a in ins}, starts


def block_c(ins, lead, a, group):
    """the C text of one block"""
    seq = []; q = a
    while True:
        i = ins[q]; seq.append(i); q += 4
        if i.kind != "n" or q not in ins or q in lead: break
    live = set(ALL); keep = []
    for i in reversed(seq):                                           # drop flag writes that are overwritten before use
        keep.append(set(i.sets) & live)
        if i.cc == 14: live -= i.sets
        live |= i.use
    keep.reverse(); out = [f"L{a:08x}: c->budget -= {len(seq)};"]

    def go(t):
        if t in group: return (f"if (c->budget <= 0) {{ R[15] = {t}u; return; }} " if t <= seq[-1].a else "") + f"goto L{t:08x};"
        return f"R[15] = {t}u; return;"
    for i, kp in zip(seq, keep):
        if i.kind == "b": body = go(i.tgt)
        else:
            order = [f for f in "NZVC" if f in kp]
            body = i.code.replace("@@", " ".join(i.flag[f] for f in order) if i.flag else "")
        if i.kind == "s": body += " return;"
        out.append(f"  if ({CC[i.cc]}) {{ {body} }}" if i.cc != 14 else f"  {body}")
    l = seq[-1]
    if not (l.kind == "s" or l.kind != "n" and l.cc == 14): out.append("  " + (go(q) if q in ins else f"R[15] = {q}u; return;"))
    return "\n".join(out), len(seq)


def main(rom_path, out):
    d = open(rom_path, "rb").read(); off, entry, ram, size = struct.unpack_from("<4I", d, 0x20); arm9 = d[off:off + size]
    magic = arm9.find(bytes.fromhex("2106c0dedec00621")); u = lambda a: struct.unpack_from("<I", arm9, a - ram)[0]
    lst, lend, src = struct.unpack_from("<3I", arm9, magic - 0x1C); segs = [Code(arm9[:src - ram], ram)]
    while lst < lend:                                                 # autoload sections; the first is the fast instruction memory
        dst, n = u(lst), u(lst + 4); lst += 12
        if dst < 0x02000000: segs.append(Code(arm9[src - ram:src - ram + n], dst))
        src += n
    ins, lead, starts = explore(segs); order = sorted(lead)
    groups, cur, n = [], [], 0
    for a in order:
        if cur and (a in starts or n > 1500 or a - cur[-1] > 0x4000): groups.append(cur); cur, n = [], 0
        cur.append(a); n += 1
    groups.append(cur); os.makedirs(out, exist_ok=True); texts = []
    for g in groups:
        gs = set(g); body = [block_c(ins, lead, a, gs)[0] for a in g]
        texts.append(f"void f_{g[0]:08x}(CPU *c) {{ uint32_t *R = c->R; goto top; top: switch (R[15]) {{\n" + "".join(f"case {a}u: goto L{a:08x};\n" for a in g) + "default: return; }\n" + "\n".join(body) + "\n}\n")
    head = '#include "nds.h"\n#define N c->N\n#define Z c->Z\n#define C c->C\n#define V c->V\nstatic inline uint32_t rot32(uint32_t v, uint32_t a) { a = (a & 3) * 8; return a ? v >> a | v << (32 - a) : v; }\n'
    tot = sum(map(len, texts)); k = acc = 0; f = open(os.path.join(out, "g00.c"), "w"); f.write(head)
    for t in texts:
        if acc > tot / FILES * (k + 1) and k < FILES - 1: k += 1; f.close(); f = open(os.path.join(out, f"g{k:02d}.c"), "w"); f.write(head)
        f.write(t); acc += len(t)
    f.close()
    with open(os.path.join(out, "gtab.c"), "w") as f:
        f.write('#include "nds.h"\n' + "".join(f"void f_{g[0]:08x}(CPU *);\n" for g in groups) + "static const struct { rfn f; uint32_t a, n; } G[] = {\n")
        f.write("".join(f"{{f_{g[0]:08x}, {sum(len(x) for x in groups[:0]) + s}u, {len(g)}u}},\n" for g, s in zip(groups, _starts(groups))) + "};\n")
        f.write("static const uint32_t E[] = {\n" + ",\n".join(f"{a}u" for g in groups for a in g) + "};\n")
        f.write("void gen_init(rfn *m, rfn *t) { for (unsigned i = 0; i < sizeof G / sizeof *G; i++) for (uint32_t k = 0; k < G[i].n; k++) { uint32_t a = E[G[i].a + k]; if (a >= 0x02000000u) m[(a - 0x02000000u) >> 2] = G[i].f; else t[(a - 0x01FF8000u) >> 2] = G[i].f; } }\n")
    fb = sum(i.kind == "s" for i in ins.values())
    print(f"{len(ins)} instructions, {len(lead)} blocks, {len(groups)} C functions, {fb} instructions left to the interpreter, {tot / 1e6:.1f} MB of C; sections {[hex(s.base) for s in segs]}")


def _starts(groups):
    n = 0
    for g in groups:
        yield n
        n += len(g)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
