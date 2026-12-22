# Dev tool: records every sprite draw (Draw 0x0201ac50: sprite bank entry, frame, x, y, flags, OAM staging area) after frame 700 -> cine3/calls.pkl; build_opening.py turns both recordings into rspc/data/scenes/opening.json
import os,sys,struct,pickle,collections
os.environ["SDL_VIDEODRIVER"]="dummy"; os.environ["SDL_AUDIODRIVER"]="dummy"
from desmume.emulator import DeSmuME
D="/tmp/claude-0/-home-user/901060fe-4647-5812-b93d-f6640d3fbdc6/scratchpad/"
ents=pickle.load(open(D+"rs/survey/allentries.pkl","rb"))
emu=DeSmuME(); emu.open(D+"rs/rocketslime-pc/rom/Dragon Quest Heroes - Rocket Slime (USA).nds")
rd=lambda a,n: bytes(emu.memory.unsigned[a:a+n]); u32=lambda a: struct.unpack("<I",rd(a,4))[0]; u16=lambda a: struct.unpack("<H",rd(a,2))[0]
N=int(sys.argv[1]); F=[0]; calls=[]; pushes=[]
cache={}
def locate(addr,n=48):
    b=rd(addr,n)
    if b not in cache:
        cache[b]=None
        for p,es in ents.items():
            for i,e in enumerate(es):
                if e.find(b)>=0: cache[b]=(p,i); break
            if cache[b]: break
    return cache[b]
cur=[None]
def dcb(a,s=0):
    if F[0]<700: return
    R=emu.memory.register_arm9; sp=R.r0
    sg=lambda v: v-65536 if v>32767 else v
    cur[0]=dict(f=F[0],sp=sp,loc=locate(u32(sp)-0+0,48),frame=R.r1&0xff,x=sg(R.r2&0xffffffff if R.r2<65536 else R.r2&0xffff),y=sg(R.r3&0xffff),fl=u32(sp+0x14),aff=struct.unpack("b",rd(sp+0x11,1))[0],push=[])
    calls.append(cur[0])
def pcb(a,s=0):
    if cur[0] is not None: cur[0]["push"].append(emu.memory.register_arm9.r0)
emu.memory.register_exec(0x0201ac50,dcb); emu.memory.register_exec(0x0201a67c,pcb)
for i in range(N): F[0]=i; emu.cycle()
pickle.dump(calls,open(D+"cine3/calls.pkl","wb")); print(len(calls),"draws")
c=collections.Counter(tuple(x["push"][:1]) for x in calls); print(c.most_common(6))
