# Dev tool (py-desmume): logs BG0/BG1 tile rewrites while Rocket blasts through the leaf pile. Paths point at the author scratch dir.
import sys,pickle
sys.argv=[sys.argv[0]]
exec(open("emu_charge.py").read().split('if __name__')[0])
emu.savestate.load_file(D+"my_leaf.dst")
for _ in range(240): emu.cycle()
disp=struct.unpack("<I",rd(0x04000000,4))[0]
def r16(a): return struct.unpack("<H",rd(a,2))[0]
def bgmap(b):
    c=r16(0x04000008+2*b); sb=((c>>8)&31)*0x800+((disp>>27)&7)*0x10000
    return list(struct.unpack("<1024H",rd(0x06000000+sb,0x800)))
def oam():
    o=rd(0x07000000,0x400); return [struct.unpack("<3H",o[k:k+6]) for k in range(0,0x400,8)]
ms=[C.keymask(K.KEY_A),C.keymask(K.KEY_RIGHT),C.keymask(K.KEY_DOWN)]
for m in ms: emu.input.keypad_add_key(m)
for _ in range(80): emu.cycle()
emu.input.keypad_rm_key(ms[0])
prevm=[bgmap(0),bgmap(1)]; prevo=oam(); log=[]
for i in range(70):
    emu.cycle(); s=snap(); cur=[bgmap(0),bgmap(1)]; o=oam()
    ch=[]
    for b in (0,1):
        for k,(p,q) in enumerate(zip(prevm[b],cur[b])):
            if p!=q: ch.append((b,k%32,k//32,p,q))
    vis=[(k,e) for k,e in enumerate(o) if (e[0]&0x300)!=0x200 and e[0]!=0 or e[1]!=0]
    log.append((i,s["st"],s["x"]/256,s["y"]/256,ch,[(k,)+e for k,e in vis])); prevm=cur
pickle.dump(log,open(D+"leaf_log.pkl","wb"))
for i,st,x,y,ch,vis in log[:34]:
    print(i,st,"(%.0f,%.0f)"%(x,y),"tile changes:",[(b,tx,ty,hex(p),hex(q)) for b,tx,ty,p,q in ch][:8],"nOBJ",len(vis))
