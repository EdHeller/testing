# Dev tool (needs py-desmume; paths point at the author scratch dir - edit D/ROM first). See docs/arm9_notes.md.
import sys
which=sys.argv[1]; hold_n=int(sys.argv[2]); keys=sys.argv[3].split("+"); after=int(sys.argv[4])
sys.argv=[sys.argv[0]]
exec(open("emu_charge.py").read().split('if __name__')[0])
emu.savestate.load_file(D+"my_mid.dst")
for _ in range(5): emu.cycle()
frame=[0]; ev=[]
def u32(a): return struct.unpack("<I",rd(a,4))[0]
def on_set(addr,size=0):
    R=emu.memory.register_arm9; ev.append((frame[0],"SetAnim",R.r0,R.r1,R.lr,u32(R.r0) if R.r0>0x02000000 else 0))
def on_aff(addr,size=0):
    R=emu.memory.register_arm9; ev.append((frame[0],"Affine",R.r0,R.r1,R.r2,R.r3,R.lr))
emu.memory.register_exec(0x0201b1f0,on_set)
emu.memory.register_exec(0x0201a6dc,on_aff)
KM={"A":K.KEY_A,"L":K.KEY_LEFT,"R":K.KEY_RIGHT,"U":K.KEY_UP,"D":K.KEY_DOWN}
ms=[C.keymask(KM[k]) for k in keys]
sts=[]
for m in ms: emu.input.keypad_add_key(m)
for i in range(hold_n): frame[0]=i; emu.cycle()
emu.input.keypad_rm_key(ms[0])
for i in range(after):
    frame[0]=hold_n+i; emu.cycle(); s=snap(); sts.append((hold_n+i,s["st"],s["x"],s["y"],s["dir"]))
for m in ms[1:]: emu.input.keypad_rm_key(m)
acts=u32(0x0213b020)
print("ctx",hex(acts)," +0x2c",hex(u32(A+0x2c)),"+0x44",hex(u32(A+0x44)))

import pickle
banks={}
for e in ev:
    if e[1]=="SetAnim" and e[5] and e[5] not in banks:
        try: banks[e[5]]=rd(e[5]-4,24)
        except Exception: pass
pickle.dump(dict(ev=ev,sts=sts,hold_n=hold_n,banks=banks,A=A),open(D+"anim_%s.pkl"%which,"wb"))
print("saved",len(ev))
