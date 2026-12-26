import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rx, capstone, re, collections, json
md=capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
code=rx.rd(rx.TS, rx.TE-rx.TS)
ins=list(md.disasm(code, rx.TS))
starts=set()
for k,i in enumerate(ins):
    if i.mnemonic=='push' and i.op_str=='ebp' and k+1<len(ins) and ins[k+1].op_str=='ebp, esp':
        starts.add(i.address)
starts=sorted(starts)
# map each function -> list of instructions
import bisect
funcs=collections.OrderedDict()
for i in ins:
    j=bisect.bisect_right(starts,i.address)-1
    if j<0: continue
    funcs.setdefault(starts[j],[]).append(i)
def summary(f):
    L=funcs[f]; calls=[]; imms=[]; strs=[]
    for i in L:
        if i.mnemonic=='call': calls.append(i.op_str)
        for m in re.finditer(r'(?<![\[\w])(0x[0-9a-f]+)', i.op_str):
            v=int(m.group(1),16)
            if i.mnemonic in('push','mov','cmp','add','sub','and') and '[' not in i.op_str.split(',')[-1] and v not in (0,1,2,3,4,8,0xc,0x10,0x14,0x18):
                imms.append(hex(v))
    return dict(n=len(L),calls=calls,imms=imms)
if __name__=='__main__':
    lo,hi=int(sys.argv[1],16),int(sys.argv[2],16)
    for f in funcs:
        if lo<=f<hi:
            s=summary(f)
            print(hex(f), s['n'], 'calls:',' '.join(sorted(set(s['calls'])))[:200], '| imm:',' '.join(s['imms'])[:200])
