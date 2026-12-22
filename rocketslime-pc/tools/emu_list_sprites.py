"""draw_sprites2 STATE.dst OUT.json [frames] : every sprite drawn in the first frames after a state: pack entry of its bank, anim id, step, frame, screen position, flags."""
import os,sys,struct,pickle,json
os.environ["SDL_VIDEODRIVER"]="dummy"; os.environ["SDL_AUDIODRIVER"]="dummy"
from desmume.emulator import DeSmuME
D="/tmp/claude-0/-home-user/901060fe-4647-5812-b93d-f6640d3fbdc6/scratchpad/"
ents=pickle.load(open(D+"rs/survey/allentries.pkl","rb"))
emu=DeSmuME(); emu.open(os.environ["RSPC_ROM"])
emu.savestate.load_file(sys.argv[1]); N=int(sys.argv[3]) if len(sys.argv)>3 else 1
rd=lambda a,n: bytes(emu.memory.unsigned[a:a+n])
u32=lambda a: struct.unpack("<I",rd(a,4))[0]; u16=lambda a: struct.unpack("<H",rd(a,2))[0]
cache={}
def locate(addr,n=48):
    blob=rd(addr,n)
    if blob not in cache:
        cache[blob]=None
        for p,es in ents.items():
            for i,e in enumerate(es):
                o=e.find(blob)
                if o>=0: cache[blob]=(p,i,o); break
            if cache[blob]: break
    return cache[blob]
calls=[]; F=[0]
def cb(a,s=0):
    R=emu.memory.register_arm9; calls.append((F[0],R.r0,R.r1,R.r2,R.r3))
emu.memory.register_exec(0x0201ac50,cb)
for i in range(N): F[0]=i; emu.cycle()
out=[]
for f,sp,fr,x,y in calls:
    bank=u32(sp); step=u32(sp+4); idx=rd(sp+0xf,1)[0]; left=rd(sp+0x10,1)[0]; fl=u32(sp+0x14); aff=struct.unpack("b",rd(sp+0x11,1))[0]
    blob=bank-4; hdr=u16(blob); tbl=blob+(hdr&~1)+2
    start=step-4*idx; anim=None
    for a in range(64):
        off=u16(tbl+2*a); p=tbl+(off&~1)
        if p+6==start: anim=a; break
    loc=locate(bank-4+4,48)
    out.append(dict(frame_no=f,pack=loc[0] if loc else None,entry=loc[1] if loc else None,anim=anim,step=idx,left=left,frame=fr,x=x-65536 if x>32767 else x,y=y-65536 if y>32767 else y,
                    prio=fl&3,pal=(fl>>2)&31,palvar=(fl>>8)&15,affine=aff,sprite_id=u16(sp+0x12)))
json.dump(out,open(sys.argv[2],"w"),indent=0)
for o in out: print(o)
