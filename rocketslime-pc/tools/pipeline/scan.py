"""Part of the automation pipeline (docs/PIPELINE.md). Set RSPC_WORK to the working directory (states lf/*.dst, plans, outputs) and RSPC_ROM to the ROM; run with the py-desmume venv."""
import os
import os,glob,struct,sys,json,re
os.environ["SDL_VIDEODRIVER"]="dummy"; os.environ["SDL_AUDIODRIVER"]="dummy"
from desmume.emulator import DeSmuME
import desmume.controls as C
D=os.environ.get("RSPC_WORK",os.getcwd()).rstrip("/")+"/"
emu=DeSmuME(); emu.open(os.environ["RSPC_ROM"]); K=C.Keys
pts=json.load(open(D+"scan_pts.json"))
rd=lambda a,n: bytes(emu.memory.unsigned[a:a+n])
def room(): return struct.unpack("<h",rd(0x213b068,2))[0]
def clear():
    for k in dir(K):
        if k.startswith("KEY_"): emu.input.keypad_rm_key(C.keymask(getattr(K,k)))
def poke(x,y):
    emu.memory.write_long(0x2143b20,int(x*256)&0xffffffff); emu.memory.write_long(0x2143b24,int(y*256)&0xffffffff)
FR=[0]; reqs=[]; calls=[]
def rq(a,s=0):
    R=emu.memory.register_arm9; reqs.append((FR[0],R.r0&0xffff,R.r1&0xffffffff,R.lr))
emu.memory.register_exec(0x20ace94,rq); emu.memory.register_exec(0x20ace58,rq)
emu.memory.register_exec(0x20e0364,lambda a,s=0: calls.append(FR[0]))
# one state per room
states={}
for f in sorted(glob.glob(D+"lf/rm_*.dst")):
    m=re.match(r".*rm_(\d+)_[0-9a-f]+_(\d+)\.dst",f)
    states.setdefault(int(m.group(2)),f)
states[67]=D+"lf/e4_blast.dst"
only=[int(x) for x in sys.argv[1:]] or sorted(states)
out=open(D+"scan.log","a")
for rid in only:
    if rid not in states or str(rid) not in pts: continue
    st=states[rid]
    emu.savestate.load_file(st); clear()
    for (x,y) in pts[str(rid)]:
        n0=len(reqs); c0=len(calls)
        poke(x,y)
        for _ in range(10):
            FR[0]+=1; emu.cycle()
        if len(reqs)>n0 or len(calls)>c0 or room()!=rid:
            rec=dict(room=rid,x=x,y=y,now=room(),reqs=[(r[1],hex(r[2]),hex(r[3])) for r in reqs[n0:]],text=len(calls)-c0)
            out.write(json.dumps(rec)+"\n"); out.flush(); print("S",rec,flush=True)
            emu.savestate.load_file(st); clear()
print("S done")
