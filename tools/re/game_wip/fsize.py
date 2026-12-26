import d, rx, sys
def size(a):
    n=0; calls=set()
    for i in rx.md.disasm(rx.rd(a,40000),a):
        n+=1
        if i.mnemonic=='call': calls.add(i.op_str)
        if i.mnemonic=='int3': break
        if i.mnemonic=='ret' and rx.rd(i.address+i.size,1)==b'\xcc': break
    return n,calls
if __name__=='__main__':
    for a in sys.argv[1:]:
        n,c=size(int(a,16)); print(a,n,' '.join(d.N.get(int(x,16),x) if x.startswith('0x') else x for x in sorted(c)))
