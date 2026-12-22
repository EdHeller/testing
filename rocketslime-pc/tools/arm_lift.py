#!/usr/bin/env python3
"""arm_lift ADDR [NAME] | script:TYPE : lift one small ARM9 routine to a readable Python *draft* (structured if / else, no registers: every value gets a name).

Why a draft: the port must be Python written for people, not a register machine; but ~half of the game's script-command / actor handlers are 20-60 straight-line instructions that read their
arguments and poke a few fields. This tool does the mechanical part (decode, constants, predication, forward branches -> if / else, argument-reader and flag helpers by name) so a person only
reviews and renames. Anything it cannot model is emitted as `# UNLIFTED: <asm>` and the result is marked incomplete (exit status 1).

Calling convention of the script handlers: r0 = the VM slot (fields f20, f24, ... are its +0x20.. words, `actor`/`target` its +0x1a/+0x1b bytes), r1 = the command (args follow 2 header bytes).
Known helpers are named (HELPERS below); unknown callees become `call_<addr>(...)`.
"""
import glob
import os
import struct
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from rspc import cli                      # noqa: E402
from rspc.arm.dis import Image            # noqa: E402

from capstone import arm_const as _ac
AL = _ac.ARM_CC_AL
COND = {"eq": "{a} == {b}", "ne": "{a} != {b}", "lt": "{a} < {b}", "ge": "{a} >= {b}", "gt": "{a} > {b}", "le": "{a} <= {b}", "hs": "u({a}) >= u({b})", "lo": "u({a}) < u({b})",
        "hi": "u({a}) > u({b})", "ls": "u({a}) <= u({b})", "mi": "{a} < 0", "pl": "{a} >= 0"}
INV = {"eq": "ne", "ne": "eq", "lt": "ge", "ge": "lt", "gt": "le", "le": "gt", "hs": "lo", "lo": "hs", "hi": "ls", "ls": "hi", "mi": "pl", "pl": "mi"}

# helper address -> (python template, what it does to the argument pointer)
HELPERS = {
    0x020AA294: ("slot.actor = {r0}[0]", "ptr+2"),                         # first argument: the actor id byte; skips 2
    0x020AA264: ("slot.target = resolve_actor({r0}[0])", "ptr+1"),         # actor id -> slot index (aliases 0 / 0x3f / 0x64 / 0x65 / 0xff)
    0x020AA1C4: ("{r1} = {r0}[0]", "ptr+1"),                              # u8
    0x020AA1D0: ("{r1} = {r0}[0]", "ptr+1"),
    0x020AA1DC: ("{r1} = ({r0}[0] << 8) | {r0}[1]", "ptr+2"),             # u16 big endian
    0x020AA1F4: ("{r1} = int.from_bytes({r0}[0:4], 'big')", "ptr+4"),      # u32 big endian
    0x02025470: ("flag_get({r0})", None), 0x020254C0: ("flag_set({r0})", None), 0x02025498: ("flag_clear({r0})", None),
    0x020AA15C: ("language_block({r0})", None),                            # pointer to the argument block of this language
    0x020DE52C: ("script_result()", None), 0x0206440 + 0x02000000 - 0x0206440: None,
    0x02006440: ("assert_fail()", None),
}
HELPERS = {k: v for k, v in HELPERS.items() if v}


class Lifter:
    def __init__(self, img, addr, name):
        self.img, self.addr, self.name = img, addr, name
        self.lines, self.regs, self.n, self.flags = [], {}, 0, None
        self.defs = {}
        self.stack, self.ok = [], True
        self.indent = 1

    def emit(self, s):
        self.lines.append("    " * self.indent + s)

    def tmp(self, expr):
        self.n += 1
        v = "v%d" % self.n
        self.defs[v] = expr
        self.emit("%s = %s" % (v, expr))
        return v

    ACTORS, ASIZE = 0x02143B20, 0x11C

    def actor_ref(self, a):
        """`<const> + (<index> * 284)` addresses the actor table: name it actors[index].field(offset)."""
        parts = [p.strip() for p in a.split(" + ")]
        const = idx = None
        for p in parts:
            d = self.defs.get(p, p)
            if d.startswith("0x") and self.ACTORS <= int(d, 16) < self.ACTORS + 0x40 * self.ASIZE and const is None:
                const = int(d, 16)
            elif d.startswith("(") and d.endswith("* 284)"):
                idx = d[1:-len("* 284)")].strip()
        if const is not None and idx is not None and len(parts) == 2:
            return "actors[%s]" % idx, const - self.ACTORS
        return None

    faithful = False
    machine = False                                                  # block-dispatch mode: real variables r0..r12, flags in fa / fb

    def assign(self, reg, expr):
        """Give register `reg` the value `expr`: a fresh name in structured mode, a plain variable in machine mode."""
        if self.machine:
            self.emit("%s = %s" % (reg, expr))
            self.regs[reg] = reg
            return reg
        v = expr if (expr.isidentifier() or expr.lstrip("-").isdigit()) else self.tmp(expr)
        self.regs[reg] = v
        return v

    carry = None                                                     # expression for the C flag after the last flag-setting instruction (None = unknown, taken as 0)

    def carry_expr(self):
        return self.carry or "0"

    def r(self, reg):
        return self.regs.get(reg, reg)

    def val(self, op):
        if op.type == 2:                                       # imm
            return str(op.imm)
        v = self.r(self.img.cs_reg(op.reg))
        t = op.shift.type
        if t:
            from capstone import arm_const as ac
            amount = str(op.shift.value) if t <= 5 else self.r(self.img.cs_reg(op.shift.value))      # 6.. = shifted by a register
            kind = {ac.ARM_SFT_LSL: "<<", ac.ARM_SFT_LSR: ">>", ac.ARM_SFT_ASR: ">>", ac.ARM_SFT_ROR: "ror", ac.ARM_SFT_RRX: "rrx"}.get(t if t <= 5 else t - 5)
            if kind in ("<<", ">>"):
                return "(%s %s %s)" % (v, kind, amount)
            if kind == "ror":
                return "ror32(%s, %s)" % (v, amount)
            return "rrx(%s)" % v
        return v

    def lift(self):
        img = self.img
        md = img.arm
        md.detail = True
        fs = img.functions()
        nxt = next((f for f in fs if f > self.addr), img.end)
        is_start = self.addr in fs
        span = (nxt - self.addr) if is_start else 1200
        code = img.data[self.addr - img.base:self.addr - img.base + span]
        ins = list(md.disasm(code, self.addr))
        if is_start:
            # the function's own extent: cut after the last return that no branch jumps beyond (what follows is its literal pool)
            tmax = max([j.operands[0].imm for j in ins if j.mnemonic.startswith("b") and not j.mnemonic.startswith(("bl", "bx", "bic")) and j.operands and j.operands[0].type == 2
                        and self.addr <= j.operands[0].imm < nxt] or [self.addr])
            rets = [j for j in ins if self._is_return(j)]
            keep = [j for j in rets if j.address >= tmax]
            cutoff = (keep[0].address if keep else (rets[-1].address if rets else ins[-1].address))
            body = self._drop_pools([j for j in ins if j.address <= cutoff])
        else:
            body = []
            for i in ins:
                body.append(i)
                if self._is_return(i):
                    break
        last = body[-1].address + 4
        self.loops = {}                                        # loop head address -> address after its last back edge
        for i in body:
            if i.mnemonic.startswith("b") and not i.mnemonic.startswith(("bl", "bx", "bic")) or i.mnemonic == "b":
                if i.operands and i.operands[0].type == 2 and self.addr <= i.operands[0].imm <= i.address:
                    t = i.operands[0].imm
                    self.loops[t] = max(self.loops.get(t, 0), i.address + 4)
        # literal pool words just after the code are not instructions: stop at the return
        self.regs = {"r0": "slot", "r1": "cmd"}
        ptr = None
        self.faithful = any(j.mnemonic.startswith("pop") and "pc" not in j.op_str for j in body)
        if self.faithful:
            self.emit("stack = []")
        self.emit("args = cmd[2:]")
        self.regs["r1"] = "args"
        for i in body:
            while self.stack and self.stack[-1][0] <= i.address:
                kind = self.stack.pop()
                if kind[1] == "loop":
                    self.emit("break")                          # falling out of the bottom of a loop body leaves it
                elif len(self.lines) == kind[2]:
                    self.emit("pass")                           # an empty branch body
                self.indent -= 1
            if i.address in self.loops:
                self.emit("while True:   # loop head %08x" % i.address)
                self.stack.append((self.loops[i.address], "loop", len(self.lines)))
                self.indent += 1
            self._step(i, last)
        while self.stack:
            kind = self.stack.pop()
            if kind[1] == "loop":
                self.emit("break")
            elif len(self.lines) == kind[2]:
                self.emit("pass")
            self.indent -= 1
        return self.ok

    def _drop_pools(self, body):
        """Literal-pool words sit between the instructions (`ldr rX, [pc, #n]` reads them): they are data, not code."""
        pool = set()
        for j in body:
            if j.mnemonic.startswith("ldr") and j.operands and len(j.operands) > 1 and j.operands[1].type == 3 and self.img.cs_reg(j.operands[1].mem.base) == "pc":
                pool.add(j.address + 8 + j.operands[1].mem.disp)
        return [j for j in body if j.address not in pool and j.address & 0xFFFFFFFC not in pool]

    def lift_machine(self):
        """Fallback for functions with irregular gotos: basic blocks dispatched by a `pc` variable; registers stay real variables (r0..r12), flags fa / fb. Correct for any control flow, but a
        draft only: it reads like the ARM, not like a program."""
        img = self.img
        md = img.arm
        md.detail = True
        fs = img.functions()
        nxt = next((f for f in fs if f > self.addr), img.end)
        ins = list(md.disasm(img.data[self.addr - img.base:nxt - img.base], self.addr))
        tmax = max([j.operands[0].imm for j in ins if j.mnemonic.startswith("b") and not j.mnemonic.startswith(("bl", "bx", "bic")) and j.operands and j.operands[0].type == 2
                    and self.addr <= j.operands[0].imm < nxt] or [self.addr])
        rets = [j for j in ins if self._is_return(j)]
        keep = [j for j in rets if j.address >= tmax]
        cutoff = keep[0].address if keep else (rets[-1].address if rets else ins[-1].address)
        body = self._drop_pools([j for j in ins if j.address <= cutoff])
        self.machine, self.mach_end = True, cutoff + 4
        leaders = {self.addr}
        for k, j in enumerate(body):
            if j.mnemonic.startswith("b") and not j.mnemonic.startswith(("bl", "bx", "bic")) and j.operands and j.operands[0].type == 2:
                leaders.add(j.operands[0].imm)
                if k + 1 < len(body):
                    leaders.add(body[k + 1].address)
        self.faithful = any(j.mnemonic.startswith("pop") and "pc" not in j.op_str for j in body)
        self.emit("stack = []")
        self.emit("r0, r1 = slot, cmd[2:]")
        self.emit("r2 = r3 = r4 = r5 = r6 = r7 = r8 = r9 = r10 = r11 = r12 = 0")
        self.emit("fa = fb = 0")
        self.emit("pc = 0x%x" % self.addr)
        self.emit("while True:")
        self.indent += 1
        last = None
        for k, j in enumerate(body):
            if j.address in leaders:
                if last is not None and not self._ends(last):
                    self.emit("    pc = 0x%x" % j.address)
                    self.emit("    continue")
                self.emit("if pc == 0x%x:" % j.address)
            self.indent += 1
            self._step(j, cutoff + 4)
            self.indent -= 1
            last = j
        self.indent -= 1
        return not any("UNLIFTED" in l for l in self.lines)

    @staticmethod
    def _ends(i):
        return (i.mnemonic == "b" and i.cc == AL) or ((i.mnemonic.startswith(("pop", "ldm")) and "pc" in i.op_str or i.mnemonic.startswith("bx")) and i.cc == AL)

    @staticmethod
    def _is_return(i):
        m, o = i.mnemonic, i.op_str
        return (m.startswith("bx") and "lr" in o and i.cc == AL) or (m.startswith(("pop", "ldm")) and "pc" in o and i.cc == AL)

    def _cond(self, i):
        cc = i.mnemonic[-2:] if len(i.mnemonic) > 2 and i.mnemonic[-2:] in COND else None
        return cc

    def _step(self, i, last):
        cs = self.img.cs
        m = i.mnemonic
        op = i.operands
        cc = {cs.arm_const.ARM_CC_EQ: "eq", cs.arm_const.ARM_CC_NE: "ne", cs.arm_const.ARM_CC_LT: "lt", cs.arm_const.ARM_CC_GE: "ge", cs.arm_const.ARM_CC_GT: "gt",
              cs.arm_const.ARM_CC_LE: "le", cs.arm_const.ARM_CC_HS: "hs", cs.arm_const.ARM_CC_LO: "lo", cs.arm_const.ARM_CC_HI: "hi", cs.arm_const.ARM_CC_LS: "ls",
              cs.arm_const.ARM_CC_MI: "mi", cs.arm_const.ARM_CC_PL: "pl"}.get(i.cc)
        base = m
        if cc and base.endswith(cc):
            base = base[:-2]
        if getattr(i, "update_flags", False) and base.endswith("s") and base[:-1] in ("mov", "mvn", "add", "sub", "rsb", "adc", "sbc", "rsc", "and", "orr", "eor", "bic", "lsl", "lsr", "asr", "ror", "rrx", "mul", "mla",
                                                                               "smull", "umull", "smlal", "umlal"):
            base = base[:-1]
        asm = "%08x: %s %s" % (i.address, i.mnemonic, i.op_str)
        pred = None
        if cc and base not in ("b", "bl", "cmp", "cmn", "tst"):
            if not self.flags:
                self.emit("pass  # UNLIFTED (no flags): " + asm); self.ok = False; return
            pred = COND[cc].format(a=self.flags[0], b=self.flags[1])
            self.emit("if %s:" % pred)
            self.indent += 1
            n_before = len(self.lines)
        try:
            self._do(i, base, op, cc, asm, last)
            if getattr(i, "update_flags", False) and op and op[0].type == 1 and base in ("mov", "mvn", "add", "sub", "rsb", "and", "orr", "eor", "bic", "lsl", "lsr", "asr", "mul"):
                if self.machine:
                    self.emit("fa, fb = %s, 0" % self.r(self.img.cs_reg(op[0].reg)))
                    self.flags = ("fa", "fb")
                else:
                    self.flags = (self.r(self.img.cs_reg(op[0].reg)), "0")            # an S-suffixed data instruction sets the flags from its result
        finally:
            if pred:
                if len(self.lines) == n_before:
                    self.emit("pass")
                self.indent -= 1

    def _do(self, i, base, op, cc, asm, last):
        R = self.img.cs_reg
        def setr(reg, expr):
            self.assign(R(reg), expr)
        if base in ("push", "stmdb", "stm", "stmfd") and any(R(o.reg) == "sp" for o in op[:1] if o.type == 1) or base == "push":
            if self.faithful:
                self.emit("stack.append((%s,))" % ", ".join(self.r(R(o.reg)) for o in op if o.type == 1 and R(o.reg) != "sp"))
            return
        if base == "pop" and not any(R(o.reg) == "pc" for o in op if o.type == 1) and self.faithful:
            regs = [R(o.reg) for o in op if o.type == 1]
            self.emit("%s = stack.pop()" % (", ".join(regs) + ("," if len(regs) == 1 else "")))
            for rg in regs:
                self.regs[rg] = rg
            return
        if base in ("mcr", "mrc", "mcr2", "mrc2"):
            self.emit("cp_%s(%s)" % (base, i.op_str.replace("#", "").replace("{", "").replace("}", "").replace("p", "cp", 1) if False else repr(i.op_str))); return
        if base in ("pop", "ldm", "ldmfd") and any(R(o.reg) == "pc" for o in op if o.type == 1):
            ret = self.regs.get("r0", "r0")
            self.emit("return %s" % ret if ret not in ("slot",) else "return args")
            return
        if base == "bx":
            self.emit("return %s" % self.regs.get("r0", "r0")); return
        if base == "mov" or base == "mvn":
            v = self.val(op[1])
            setr(op[0].reg, v if base == "mov" else "~(%s)" % v); return
        if base in ("adc", "sbc", "rsc"):
            a = self.val(op[1]); b = self.val(op[2])
            c = "int(%s)" % self.carry_expr()
            e = {"adc": "%s + %s + %s" % (a, b, c), "sbc": "%s - %s - (1 - %s)" % (a, b, c), "rsc": "%s - %s - (1 - %s)" % (b, a, c)}[base]
            setr(op[0].reg, "(%s)" % e)
            if getattr(i, "update_flags", False):
                self.flags = (self.r(R(op[0].reg)), "0")
            return
        if base in ("add", "sub", "mul", "and", "orr", "eor", "bic", "lsl", "lsr", "asr", "rsb"):
            a = self.val(op[1]); b = self.val(op[2]) if len(op) > 2 else "0"
            sym = {"add": "+", "sub": "-", "mul": "*", "and": "&", "orr": "|", "eor": "^", "lsl": "<<", "lsr": ">>", "asr": ">>"}
            if getattr(i, "update_flags", False):
                if base == "sub":
                    self.carry = "(u(%s) >= u(%s))" % (a, b)
                elif base == "rsb":
                    self.carry = "(u(%s) >= u(%s))" % (b, a)
                elif base == "add":
                    self.carry = "(u(%s) + u(%s) > 0xFFFFFFFF)" % (a, b)
            if base == "bic":
                e = "%s & ~%s" % (a, b)
            elif base == "rsb":
                e = "%s - %s" % (b, a)
            else:
                e = "%s %s %s" % (a, sym[base], b)
            if a.startswith("0x") and b.lstrip("-").isdigit():
                pass
            setr(op[0].reg, "(%s)" % e); return
        if base in ("umull", "smull", "umlal", "smlal"):                       # rdlo, rdhi, rm, rs
            lo, hi, rm, rs = R(op[0].reg), R(op[1].reg), self.val(op[2]), self.val(op[3])
            f = "u" if base[0] == "u" else "s32"
            acc = " + ((%s << 32) | u(%s))" % (self.r(hi), self.r(lo)) if base.endswith("lal") else ""
            self.emit("long_mul = %s(%s) * %s(%s)%s" % (f, rm, f, rs, acc))
            self.assign(lo, "(long_mul & 0xFFFFFFFF)")
            self.assign(hi, "((long_mul >> 32) & 0xFFFFFFFF)")
            return
        if base.startswith(("smul", "smla")) and base[4:] in ("bb", "bt", "tb", "tt", "wb", "wt"):       # ARMv5 DSP multiplies on 16-bit halves
            kind = base[4:]
            half = lambda v, top: "s16(%s >> 16)" % v if top else "s16(%s)" % v
            if base.startswith("smul"):
                d, rn, rm = op[0], op[1], op[2]
                acc = None
            else:
                d, rn, rm, acc = op[0], op[1], op[2], self.val(op[3])
            A, B = self.val(rn), self.val(rm)
            if kind[0] == "w":
                e = "((%s * %s) >> 16)" % (A, half(B, kind[1] == "t"))
            else:
                e = "(%s * %s)" % (half(A, kind[0] == "t"), half(B, kind[1] == "t"))
            setr(d.reg, "(%s + %s)" % (e, acc) if acc else e)
            return
        if base == "clz":
            setr(op[0].reg, "clz(%s)" % self.val(op[1])); return
        if base == "mrs":
            setr(op[0].reg, "spsr" if "spsr" in i.op_str else "cpsr"); return
        if base == "msr":
            self.emit("cpsr_write(%s)" % self.val(op[1]) if op[1].type != 2 else "cpsr_write(%d)" % op[1].imm); return
        if base == "blx" and op and op[0].type == 1:
            self.assign("r0", "call_indirect(%s, %s, %s, %s, %s)" % (self.r(R(op[0].reg)), self.r("r0"), self.r("r1"), self.r("r2"), self.r("r3"))); return
        if base == "swi" or base == "svc":
            self.emit("bios_call(%d)" % (op[0].imm if op else 0)); return
        if base in ("swp", "swpb"):
            self.assign(R(op[0].reg), "swap_mem(%s, %s)" % (self.val(op[1]), self.r(R(op[2].mem.base)))); return
        if base in ("ldm", "ldmia", "ldmdb", "ldmib", "ldmda", "stm", "stmia", "stmdb", "stmib", "stmda") and not any(R(o.reg) == "pc" for o in op if o.type == 1):
            regs = [R(o.reg) for o in op[1:] if o.type == 1]
            baser = self.r(R(op[0].reg))
            inc = base[3:] in ("", "ia", "ib") or base in ("ldm", "stm")
            down = base.endswith(("db", "da"))
            for k, rg in enumerate(regs):
                off = (4 * (len(regs) - k)) * -1 if down else 4 * k
                if base.startswith("ldm"):
                    self.assign(rg, "mem32(%s + %d)" % (baser, off))
                else:
                    self.emit("store32(%s + %d, %s)" % (baser, off, self.r(rg)))
            if getattr(i, "writeback", False):
                self.assign(R(op[0].reg), "(%s %s %d)" % (baser, "-" if down else "+", 4 * len(regs)))
            return
        if base in ("mla",):
            setr(op[0].reg, "(%s * %s + %s)" % (self.val(op[1]), self.val(op[2]), self.val(op[3]))); return
        if base in ("cmp", "cmn", "tst"):
            a, b = self.val(op[0]), self.val(op[1])
            fl = (a, b) if base == "cmp" else ("(%s & %s)" % (a, b), "0")
            if base == "cmp":
                self.carry = "(u(%s) >= u(%s))" % (a, b)
            elif base == "cmn":
                self.carry = "(u(%s) + u(%s) > 0xFFFFFFFF)" % (a, b)
            if self.machine:
                self.emit("fa, fb = %s, %s" % fl)
                fl = ("fa", "fb")
            self.flags = fl
            return
        if base in ("ldr", "ldrb", "ldrh", "ldrsh", "ldrsb", "str", "strb", "strh"):
            mem = op[1].mem
            if R(mem.base) == "pc":
                addr = (i.address + 8 + mem.disp)
                w = self.img.u32(addr)
                setr(op[0].reg, hex(w)); return
            if mem.index:
                idx = self.r(R(mem.index))
                sh = op[1].shift.value if op[1].shift.type else 0
                a = "%s + (%s << %d)" % (self.r(R(mem.base)), idx, sh) if sh else "%s + %s" % (self.r(R(mem.base)), idx)
            else:
                b = self.r(R(mem.base))
                a = "%s + %d" % (b, mem.disp) if mem.disp else b
            size = {"ldr": 4, "str": 4, "ldrb": 1, "strb": 1, "ldrh": 2, "strh": 2, "ldrsh": 2, "ldrsb": 1}[base]
            fn = "mem%d%s" % (size * 8, "s" if base in ("ldrsh", "ldrsb") else "")
            ar = self.actor_ref(a) if not (mem.index and op[1].shift.type) else None
            if ar:                                                       # a field of an actor-table row
                nm = "u%d" % (size * 8) if base not in ("ldrsh", "ldrsb") else "s%d" % (size * 8)
                if base.startswith("ldr"):
                    setr(op[0].reg, "%s.%s(0x%x)" % (ar[0], nm, ar[1]))
                else:
                    self.emit("%s.set_%s(0x%x, %s)" % (ar[0], nm, ar[1], self.val(op[0])))
                return
            if base.startswith("ldr"):
                setr(op[0].reg, "%s(%s)" % (fn, a))
            else:
                self.emit("%s(%s, %s)" % ("store%d" % (size * 8), a, self.val(op[0])))
            return
        if base in ("blx",) and op and op[0].type == 2:
            self._call(op[0].imm | 1, asm); return
        if base == "b" or base == "bl":
            tgt = op[0].imm
            if base == "bl":
                self._call(tgt, asm); return
            if self.machine:
                if tgt >= self.mach_end or tgt < self.addr:
                    self.emit("return r0"); return
                if cc is None:
                    self.emit("pc = 0x%x" % tgt); self.emit("continue"); return
                self.emit("if %s:" % COND[cc].format(a=self.flags[0], b=self.flags[1]))
                self.emit("    pc = 0x%x" % tgt); self.emit("    continue")
                return
            if tgt >= last or tgt < self.addr:
                self.emit("return %s" % self.regs.get("r0", "r0")); return
            if tgt <= i.address:
                if tgt not in self.loops:
                    self.emit("pass  # UNLIFTED backward branch: " + asm); self.ok = False; return
                if cc is None:
                    self.emit("continue")
                else:
                    if not self.flags:
                        self.emit("pass  # UNLIFTED (branch without flags): " + asm); self.ok = False; return
                    self.emit("if %s:" % COND[cc].format(a=self.flags[0], b=self.flags[1]))
                    self.emit("    continue")
                return
            if cc is None and self._epilogue(tgt):                # a jump to the function's exit sequence is just a return
                self.emit("return %s" % self.regs.get("r0", "r0"))
                return
            if cc is None and not (self.stack and self.stack[-1][1] == "if" and self.stack[-1][0] == i.address + 4):
                tail = self._tail(tgt)
                if tail:                                        # a short straight-line join block ending in a return: inline a copy (tail duplication)
                    self.emit("# jump to %08x, block inlined" % tgt)
                    for k in tail:
                        self._step(k, last)
                    return
            if cc is None:                                      # unconditional forward: turn the open if-block into if / else
                if self.stack and self.stack[-1][1] == "if" and self.stack[-1][0] == i.address + 4:
                    kind = self.stack.pop()
                    if len(self.lines) == kind[2]:
                        self.emit("pass")
                    self.indent -= 1
                    self.emit("else:"); self.stack.append((tgt, "else", len(self.lines))); self.indent += 1
                else:
                    self.emit("pass  # UNLIFTED jump: " + asm); self.ok = False
                return
            if not self.flags:
                self.emit("pass  # UNLIFTED (branch without flags): " + asm); self.ok = False; return
            skip = COND[cc].format(a=self.flags[0], b=self.flags[1])
            self.emit("if not (%s):" % skip)
            self.stack.append((tgt, "if", len(self.lines))); self.indent += 1
            return
        if base == "nop":
            return
        self.emit("pass  # UNLIFTED: " + asm); self.ok = False

    def _tail(self, addr, limit=40):
        """The instructions from addr up to and including the first return, when there is no branch in between (and at most `limit`); else None."""
        out = []
        for k in self.img.arm.disasm(self.img.data[addr - self.img.base:addr - self.img.base + limit * 4], addr):
            out.append(k)
            if self._is_return(k):
                return out
            if k.mnemonic.startswith("b") and not k.mnemonic.startswith(("bl", "bic")) or k.mnemonic.startswith("bx"):
                return None
        return None

    def _epilogue(self, addr):
        """True when the code at addr only restores the stack and returns (add sp / pop {.., pc} / ldm sp!, {.., pc} / bx lr)."""
        md = self.img.arm
        for k in md.disasm(self.img.data[addr - self.img.base:addr - self.img.base + 24], addr):
            m, o = k.mnemonic, k.op_str
            if self._is_return(k):
                return True
            if m.startswith("add") and o.startswith("sp, sp"):
                continue
            return False
        return False

    def _call(self, tgt, asm):
        r0, r1, r2, r3 = (self.r(x) for x in ("r0", "r1", "r2", "r3"))
        if tgt in HELPERS:
            tmpl = HELPERS[tgt][0]
            adv = HELPERS[tgt][1]
            if adv:                                             # argument readers: r0 = pointer, r1 = where to store; return pointer advanced
                line = tmpl.format(r0=r0, r1="DEST")
                dest = r1
                if "DEST" in line:
                    line = line.replace("DEST", "tmp_read")
                    self.emit(line)
                    self.emit("store_at(%s, tmp_read)" % dest)
                else:
                    self.emit(line.replace(r0, r0))
                n = int(adv.split("+")[1])
                if n:
                    self.assign("r0", "%s[%d:]" % (r0, n))
            else:
                self.assign("r0", tmpl.format(r0=r0, r1=r1))
            return
        self.assign("r0", "call_%08x(%s, %s, %s, %s)" % (tgt, r0, r1, r2, r3))


def cs_reg_factory(img):
    names = {}
    from capstone import arm_const as ac
    for k in dir(ac):
        if k.startswith("ARM_REG_"):
            names[getattr(ac, k)] = k[8:].lower()
    def f(reg):
        n = names.get(reg, "r?")
        return {"sb": "r9", "sl": "r10", "fp": "r11", "ip": "r12", "r15": "pc", "r14": "lr", "r13": "sp"}.get(n, n)
    return f


def lift(img, addr, name, machine=False):
    img.cs_reg = cs_reg_factory(img)
    L = Lifter(img, addr, name)
    ok = L.lift_machine() if machine else L.lift()
    if not ok and not machine and any("UNLIFTED jump" in l or "UNLIFTED backward" in l for l in L.lines):
        L = Lifter(img, addr, name)                    # irregular gotos: the block-dispatch fallback
        ok = L.lift_machine()
    src = "def %s(slot, cmd):\n    \"\"\"lifted draft of %08x%s\"\"\"\n%s\n" % (name, addr, "" if ok else " (INCOMPLETE)", "\n".join(L.lines))
    return ok, src


def lift_all(img, a9, out):
    """Every script-command start / per-frame handler in use -> docs/lifted/script_handlers.py (+ a one-line status each)."""
    chunks, rows = ["# Generated by tools/arm_lift.py --all: DRAFTS of the game's script command handlers (not importable as is). Do not edit; port from them, then register the port in rspc/engine/registry.py.\n"], []
    for t in range(64):
        for kind, base in (("start", 0x0212DD9C), ("frame", 0x0212DF18)):
            addr = struct.unpack_from("<I", a9, base - 0x02000000 + 4 * t)[0]
            if not addr:
                continue
            try:
                ok, src = lift(img, addr, "cmd_%d_%s" % (t, kind))
            except Exception as e:                      # a handler the lifter cannot decode at all
                ok, src = False, "# cmd_%d_%s @ %08x: lifter failed: %r\n" % (t, kind, addr, e)
            rows.append((t, kind, addr, ok))
            chunks.append(src)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w").write("\n".join(chunks))
    good = sum(1 for r in rows if r[3])
    print("lifted %d of %d handlers completely; incomplete: %s" % (good, len(rows), ", ".join("%d/%s" % (r[0], r[1][0]) for r in rows if not r[3])))


def lift_ops(img, a9, out):
    """The 138 actor operations behind script command 18 (table 0x0212d94c: [start, per-frame] pairs, ARM9 0x020a60f8 dispatches) -> docs/lifted/actor_ops.py. Each op is `op_<n>_start(slot, cmd)`: slot f24 / f28 / f2c = its
    parameters (the command's words after the async word and the op number)."""
    chunks, rows = ["# Generated by tools/arm_lift.py --ops: DRAFTS of the actor operations (script command 18). Do not edit; port from them.\n"], []
    for n in range(138):
        for kind, k in (("start", 0), ("frame", 1)):
            addr = struct.unpack_from("<I", a9, 0x0212D94C - 0x02000000 + 8 * n + 4 * k)[0]
            if not addr:
                continue
            try:
                ok, src = lift(img, addr, "op_%d_%s" % (n, kind))
            except Exception as e:
                ok, src = False, "# op_%d_%s @ %08x: lifter failed: %r\n" % (n, kind, addr, e)
            rows.append((n, kind, addr, ok, src.count("\n")))
            chunks.append(src)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w").write("\n".join(chunks))
    print("lifted %d of %d op handlers completely; incomplete: %s" % (sum(1 for r in rows if r[3]), len(rows), ", ".join("%d/%s" % (r[0], r[1][0]) for r in rows if not r[3])))
    return rows


def lift_actors(img, a9, out):
    """Every actor type's handlers (type table, rspc/rom/actors.py: 5 handlers each) -> docs/lifted/actor_handlers.py (name actor_<type>_h<n>). Shared helpers they call are lifted once at the end (the most-called ones)."""
    import collections
    from rspc.rom import actors
    chunks, rows, callee = ["# Generated by tools/arm_lift.py --actors: DRAFTS of the actor type handlers. Do not edit; port from them.\n"], [], collections.Counter()
    seen = set()
    for t in actors.read_types(a9):
        for n, h in enumerate(t.handlers):
            if not h or h in seen:
                continue
            seen.add(h)
            try:
                ok, src = lift(img, h, "actor_%d_h%d" % (t.id, n))
            except Exception as e:
                ok, src = False, "# actor_%d_h%d @ %08x: lifter failed: %r\n" % (t.id, n, h, e)
            import re
            callee.update(re.findall(r"call_([0-9a-f]{7,8})", src))
            rows.append((t.id, n, h, ok))
            chunks.append(src)
    shared = [int(a, 16) for a, c in callee.most_common(60) if int(a, 16) not in seen and c >= 3]
    chunks.append("# ---- shared helpers called from three or more handlers ----\n")
    for a in shared:
        try:
            ok, src = lift(img, a, "helper_%x" % a)
        except Exception as e:
            ok, src = False, "# helper_%x: lifter failed: %r\n" % (a, e)
        rows.append((-1, 0, a, ok))
        chunks.append(src)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w").write("\n".join(chunks))
    print("lifted %d of %d actor handlers / helpers completely (%d unique handlers, %d helpers)" % (sum(1 for r in rows if r[3]), len(rows), len(seen), len(shared)))


def coverage(img):
    """Readable-draft coverage over every routine the catalogue finds: how many lift completely (structured, else block machine), which instructions are still unmodelled, how many drafts compile."""
    import collections
    import re
    ok = comp = total = 0
    gaps = collections.Counter()
    for a in img.functions():
        total += 1
        try:
            good, src = lift(img, a, "r_%08x" % a)
        except Exception as e:
            gaps["lifter crashed: " + type(e).__name__] += 1
            continue
        ok += bool(good)
        try:
            compile(src, "r", "exec"); comp += 1
        except SyntaxError:
            gaps["draft does not compile"] += 1
        for m in re.findall(r"UNLIFTED[^:]*: (?:[0-9a-f]{8}: )?(\w+)", src):
            gaps[m] += 1
    print("%d routines: %d lift completely (%.1f%%), %d compile (%.1f%%)" % (total, ok, 100.0 * ok / total, comp, 100.0 * comp / total))
    for k, v in gaps.most_common(15):
        print("  %5d  %s" % (v, k))


def main(args):
    rom = cli.open_rom(glob.glob(os.path.join(HERE, "rom", "*.nds"))[0])
    a9 = rom.arm9()
    img = Image(bytes(a9))
    img.cs_reg = cs_reg_factory(img)
    if args and args[0] == "--coverage":
        coverage(img)
        return 0
    if args and args[0] == "--all":
        lift_all(img, a9, os.path.join(HERE, "docs", "lifted", "script_handlers.py"))
        return 0
    if args and args[0] == "--actors":
        lift_actors(img, a9, os.path.join(HERE, "docs", "lifted", "actor_handlers.py"))
        return 0
    if args and args[0] == "--ops":
        lift_ops(img, a9, os.path.join(HERE, "docs", "lifted", "actor_ops.py"))
        return 0
    all_ok = True
    for a in args:
        if a.startswith("script:"):
            t = int(a[7:])
            addr = struct.unpack_from("<I", a9, 0x0212DD9C - 0x02000000 + 4 * t)[0]
            name = "cmd_%d_start" % t
        else:
            addr, name = int(a, 0), "routine_%x" % int(a, 0)
        ok, src = lift(img, addr, name)
        all_ok &= ok
        print(src)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
