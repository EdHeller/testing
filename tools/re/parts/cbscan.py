# Scan each part's create callback: function size, calls, float use, obj field reads.
import rx, capstone, collections, sys
md=capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
def cb_of(t):
    task=rx.u32(0x49a4f8+t*0x2c)
    for i in md.disasm(rx.rd(task,0x400),task):
        if i.mnemonic=='mov' and '+ 0x5c], 0x' in i.op_str: return int(i.op_str.split(', ')[-1],16)
        if i.mnemonic=='ret': break
def func_insns(a):
    # linear disasm until ret followed by cc/padding or next prologue
    out=[]
    for i in md.disasm(rx.rd(a,0x4000),a):
        out.append(i)
        if i.mnemonic=='ret' and rx.rd(i.address+i.size,1) in (b'\xcc',):
            break
        if i.mnemonic=='ret' and rx.rd(i.address+i.size,3)==b'\x55\x8b\xec': break
    return out
NAMES={0x44dd50:'CreateBody',0x44bbb0:'CreateShape',0x44dfc0:'CreateJoint',0x44bd00:'SetMassFromShapes',0x44bf90:'SetXForm',
 0x40fb90:'BodyDef',0x40fa90:'CircleDef',0x40efb0:'PolyDef',0x405870:'Vec2Set',0x405840:'Vec2Set2',0x4734b0:'_allmul',0x4735d0:'_allshr',
 0x40fd40:'SetUserData',0x466670:'spr',0x466570:'spr',0x466630:'spr',0x40f060:'~ShapeDef',0x4720dd:'cookie',0x405830:'Vec2()'}
if __name__=='__main__':
    seen={}
    for t in range(80):
        cb=cb_of(t)
        if cb in seen: print(t,'same cb as',seen[cb]); continue
        seen[cb]=t
        L=func_insns(cb)
        calls=collections.Counter(); fl=0; reads=set()
        for i in L:
            if i.mnemonic=='call':
                try: a=int(i.op_str,16); calls[NAMES.get(a,hex(a))]+=1
                except: calls[i.op_str]+=1
            if i.mnemonic.endswith('ss') or i.mnemonic.endswith('sd') or i.mnemonic.startswith('cvt'): fl+=1
        print(t, hex(cb), len(L), 'fl',fl, dict(calls))
