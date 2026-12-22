# Dev tool (needs py-desmume; paths point at the author scratch dir - edit D/ROM first). See docs/arm9_notes.md.
import sys
sys.argv=[sys.argv[0]]
exec(open("emu_charge.py").read().split('if __name__')[0])
def u32(a): return struct.unpack("<I",rd(a,4))[0]
emu.savestate.load_file(D+"my_mid.dst")
for _ in range(5): emu.cycle()
log=[]
def cb(addr,size):
    R=emu.memory.register_arm9; log.append((cur[0],addr-A,R.pc,R.lr,R.r0,R.r1,R.r2,R.r3))
cur=[0]
emu.memory.register_write(A+0xc2,cb,size=1)
emu.memory.register_write(A+0x40,cb,size=1)
ms=[C.keymask(K.KEY_A),C.keymask(K.KEY_UP),C.keymask(K.KEY_LEFT)]
for m in ms: emu.input.keypad_add_key(m)
for i in range(80): cur[0]=i; emu.cycle()
emu.input.keypad_rm_key(ms[0])
for i in range(30): cur[0]=80+i; emu.cycle(); 
seen=set()
for l in log:
    if l[0]>=80 and (l[1],l[2]) not in seen:
        seen.add((l[1],l[2])); print("f%d off %x pc %x lr %x r0-3 %x %x %x %x"%l)
print("actors:")
for s in range(64):
    a=0x02143b20+s*0x11c; t=u32(a+0x98)
    if 0x02122658<=t<0x02122658+252*0x44:
        x,y=struct.unpack("<2i",rd(a,8)); rec=(t-0x02122658)//0x44
        print(" slot",s,"type",rec,"pos %.1f %.1f"%(x/256,y/256),"box",list(rd(t+0x28,6)))

