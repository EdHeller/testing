#!/usr/bin/env python3
"""dis_range START END : ARM disassembly of an ARM9 address range (literal-pool words shown as data with their value)."""
import sys, struct
sys.path.insert(0, __file__.rsplit("/tools/", 1)[0])
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from rspc import cli


def main(a, b):
    a9 = bytes(cli.open_rom().arm9())
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    for addr in range(a, b, 4):
        w = a9[addr - 0x02000000:addr - 0x02000000 + 4]
        ins = next(md.disasm(w, addr), None)
        txt = "%s %s" % (ins.mnemonic, ins.op_str) if ins else ".word"
        extra = ""
        if ins and ins.mnemonic.startswith("ldr") and "pc" in ins.op_str and "#" in ins.op_str:
            try:
                d = int(ins.op_str.split("#")[1].strip("]!"), 0)
                extra = "   ; =0x%08x" % struct.unpack_from("<I", a9, addr + 8 + d - 0x02000000)[0]
            except Exception:
                pass
        print("%08x:  %s%s" % (addr, txt, extra))


if __name__ == "__main__":
    main(int(sys.argv[1], 0), int(sys.argv[2], 0))
