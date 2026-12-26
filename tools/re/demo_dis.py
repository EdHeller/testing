#!/usr/bin/env python3
"""demo_dis.py - lists a cutscene script (data/demo/scriptNNN.dat) of the
user's game: opcode byte, then u16 arguments (interpreter 0x40a033, jump
table 0x40a4f0). Text (op 0) is NUL-terminated Shift-JIS.
usage: coroextract GAMEDIR cat data/demo/script011.dat | demo_dis.py"""
import sys, struct
NARGS = {0: 's', 1: 1, 2: 1, 3: 1, 4: 3, 5: 0, 6: 2, 7: 1, 8: 1, 9: 3, 10: 0, 11: 1, 12: 2, 13: 2,
         14: 0, 15: 2, 16: 3, 17: 0, 18: 1, 19: 1, 20: 0, 21: 1, 22: 1, 23: 20, 24: 0}
NAME = {0: 'text', 1: 'actor', 2: 'textmode', 3: 'expr', 4: 'create', 5: 'delete', 6: 'flag', 7: 'anim',
        8: 'style+wait', 9: 'move', 10: 'waitmove', 11: 'face', 12: 'bgm', 13: 'bgm2', 14: 'wait14',
        15: 'var', 16: 'scroll', 17: 'waittouch', 18: 'wait', 19: 'bg', 20: 'wait20', 21: 'se',
        22: 'se2', 23: 'list', 24: 'end'}
def dis(b, start):
    p = start
    while p < len(b):
        op = b[p]; p += 1
        if op not in NARGS: print('%04x ?? %02x' % (p - 1, op)); break
        n = NARGS[op]
        if n == 's':
            e = b.index(0, p); t = b[p:e].decode('cp932', 'replace'); print('%04x text %r' % (p - 1, t)); p = e + 1
        else:
            a = struct.unpack_from('<%dh' % n, b, p); p += 2 * n
            print('%04x %-10s %s' % (p - 1 - 2 * n, NAME[op], ' '.join(map(str, a))))
        if op == 24: break
b = sys.stdin.buffer.read()
dis(b, int(sys.argv[1], 0) if len(sys.argv) > 1 else 0)
