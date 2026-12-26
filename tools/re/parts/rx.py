import pefile, capstone, struct, sys, re
EXE=__import__('os').environ.get('COROPATA_EXE',__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', '..', 'gamedata/coropata.exe'))
pe=pefile.PE(EXE)
IB=pe.OPTIONAL_HEADER.ImageBase
img=pe.get_memory_mapped_image()
text=[s for s in pe.sections if s.Name.startswith(b'.text')][0]
TS=IB+text.VirtualAddress; TE=TS+text.Misc_VirtualSize
md=capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32); md.detail=False
def rd(va,n): return img[va-IB:va-IB+n]
def u32(va): return struct.unpack('<I',rd(va,4))[0]
def f32(va): return struct.unpack('<f',rd(va,4))[0]
def f64(va): return struct.unpack('<d',rd(va,8))[0]
def find_str(s):
    b=s.encode() if isinstance(s,str) else s
    return [IB+m.start() for m in re.finditer(re.escape(b), img)]
def xrefs(va):
    b=struct.pack('<I',va)
    return [IB+m.start() for m in re.finditer(re.escape(b), img) if TS<=IB+m.start()<TE]
def func_start(va):
    # search back for typical prologue 55 8b ec or preceded by cc padding
    a=va
    while a>TS:
        if rd(a-1,1)==b'\xcc' and rd(a,1)!=b'\xcc': return a
        if rd(a,3)==b'\x55\x8b\xec' and rd(a-1,1) in (b'\xcc',b'\xc3',b'\x90'): return a
        a-=1
    return a
def dis(va,n=200,stop_ret=True):
    out=[]
    code=rd(va,n*8)
    for i in md.disasm(code,va):
        out.append('%08x: %-8s %s'%(i.address,i.mnemonic,i.op_str))
        if len(out)>=n: break
        if stop_ret and i.mnemonic=='ret' and rd(i.address+i.size,1)==b'\xcc': break
    return '\n'.join(out)
if __name__=='__main__':
    cmd=sys.argv[1]
    if cmd=='str':
        for a in find_str(sys.argv[2]):
            print(hex(a),[hex(x) for x in xrefs(a)],[hex(func_start(x)) for x in xrefs(a)])
    elif cmd=='dis':
        print(dis(int(sys.argv[2],16), int(sys.argv[3]) if len(sys.argv)>3 else 300))
    elif cmd=='xref':
        v=int(sys.argv[2],16); print([ (hex(x),hex(func_start(x))) for x in xrefs(v)])
    elif cmd=='calls':
        # find call rel32 to target
        t=int(sys.argv[2],16); res=[]
        for i in range(text.VirtualAddress, text.VirtualAddress+text.Misc_VirtualSize-5):
            if img[i]==0xe8 and (IB+i+5+struct.unpack('<i',img[i+1:i+5])[0])&0xffffffff==t: res.append(IB+i)
        print([(hex(x),hex(func_start(x))) for x in res])

def vtable_of(clsname):
    # find type descriptor: name string '.?AV<cls>@@' at TD+8
    res=[]
    for a in find_str(clsname):
        td=a-8
        # COL: sig(0) off cdOff TD* CHD*
        for m in re.finditer(re.escape(struct.pack('<I',td)), img):
            col=IB+m.start()-12
            if u32(col)!=0: continue
            for n in re.finditer(re.escape(struct.pack('<I',col)), img):
                vt=IB+n.start()+4
                res.append(vt)
    return res
