# Dev tool (needs py-desmume; paths point at the author scratch dir - edit D/ROM first). See docs/arm9_notes.md.
import os,sys,struct,pickle
os.environ.setdefault("SDL_VIDEODRIVER","dummy"); os.environ.setdefault("SDL_AUDIODRIVER","dummy")
from desmume.emulator import DeSmuME
import desmume.controls as C
D="/tmp/claude-0/-home-user/901060fe-4647-5812-b93d-f6640d3fbdc6/scratchpad/"
emu=DeSmuME(); emu.open(D+"rs/rocketslime-pc/rom/Dragon Quest Heroes - Rocket Slime (USA).nds"); K=C.Keys
A=0x02143b20
def rd(a,n): return bytes(emu.memory.unsigned[a:a+n])
def snap():
    b=rd(A,0x11c); x,y,vx,vy,vz,z=struct.unpack("<6i",b[:24]); return dict(x=x,y=y,vx=vx,vy=vy,z=z,st=b[0xb6],dir=b[0x1f],s20=struct.unpack('b',b[0x20:0x21])[0],raw=b)
def run(dirkey,hold_n,after=160,label=""):
    emu.savestate.load_file(D+"my_mid.dst")
    for _ in range(5): emu.cycle()
    ms=[C.keymask(K.KEY_A),C.keymask(dirkey)]
    rows=[]; prev=snap()["raw"]; ch={}
    for m in ms: emu.input.keypad_add_key(m)
    for i in range(hold_n):
        emu.cycle(); s=snap(); rows.append(("H",i,s))
        for j,(p,q) in enumerate(zip(prev,s["raw"])):
            if p!=q: ch.setdefault(j,[]).append((i,q))
        prev=s["raw"]
    emu.input.keypad_rm_key(ms[0])
    for i in range(after):
        emu.cycle(); s=snap(); rows.append(("R",i,s))
    emu.input.keypad_rm_key(ms[1])
    return rows,ch
if __name__=="__main__":
    out={}
    for name,key in (("up",K.KEY_UP),("left",K.KEY_LEFT),("right",K.KEY_RIGHT),("down",K.KEY_DOWN)):
        for n in (8,20,30,50,80,150):
            rows,ch=run(key,n)
            out[(name,n)]=rows
            if False:
                print("fields that change while holding (offset: first few (frame,val))")
                for j,v in sorted(ch.items()):
                    if j>=0x28: print(hex(j),v[:6],len(v))
    pickle.dump({k:[(a,b,{kk:vv for kk,vv in s.items() if kk!='raw'},s['raw']) for a,b,s in v] for k,v in out.items()},open(D+"emu_charge.pkl","wb"))
