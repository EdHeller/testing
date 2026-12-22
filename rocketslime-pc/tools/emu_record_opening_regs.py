# Dev tool (py-desmume, rebuilt 0.9.13 core): records the opening - per-frame brightness/blend/display registers and BG scroll writes (hook on the scroll setter 0x02021c28) -> cine3/rec3.pkl
import os,sys,struct,pickle,hashlib
os.environ["SDL_VIDEODRIVER"]="dummy"; os.environ["SDL_AUDIODRIVER"]="dummy"
from desmume.emulator import DeSmuME
from PIL import Image
D="/tmp/claude-0/-home-user/901060fe-4647-5812-b93d-f6640d3fbdc6/scratchpad/"
emu=DeSmuME(); emu.open(D+"rs/rocketslime-pc/rom/Dragon Quest Heroes - Rocket Slime (USA).nds")
rd=lambda a,n: bytes(emu.memory.unsigned[a:a+n]); u16=lambda a: struct.unpack("<H",rd(a,2))[0]; u32=lambda a: struct.unpack("<I",rd(a,4))[0]
N=int(sys.argv[1]); F=[0]; scroll=[]
def wcb(addr,size):
    R=emu.memory.register_arm9
    if R.pc>=0x2021c00 and R.pc<0x2021e00: scroll.append((F[0],1 if addr&0x1000 else 0,((addr&0xf)-0)//4,R.r1&0xffffffff))
emu.memory.register_write(0x04000010,wcb,size=0x10); emu.memory.register_write(0x04001010,wcb,size=0x10)
tl=[]; os.makedirs(D+"cine3",exist_ok=True); pal=[]
for i in range(N):
    F[0]=i; emu.cycle()
    row=[]
    for base in (0x04000000,0x04001000):
        row.append((u32(base),u16(base+0x50),u16(base+0x52),u16(base+0x54),u16(base+0x6c)))
    tl.append(row)
    if i%60==0: pal.append((i,hashlib.md5(rd(0x05000000,0x800)).hexdigest()[:8],hashlib.md5(rd(0x06000000,0x40000)).hexdigest()[:8]))
    if i%150==0:
        b=emu.display_buffer_as_rgbx(); Image.frombytes("RGB",(256,384),bytes(b),"raw","BGRX").save(D+f"cine3/f{i:05d}.png")
pickle.dump((tl,scroll,pal),open(D+"cine3/rec3.pkl","wb")); print("done",len(tl),len(scroll))
