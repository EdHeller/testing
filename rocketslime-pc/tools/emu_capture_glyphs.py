import os,sys,struct,pickle
os.environ["SDL_VIDEODRIVER"]="dummy"; os.environ["SDL_AUDIODRIVER"]="dummy"
from desmume.emulator import DeSmuME
import desmume.controls as C
D="/tmp/claude-0/-home-user/901060fe-4647-5812-b93d-f6640d3fbdc6/scratchpad/"
emu=DeSmuME(); emu.open(D+"rs/rocketslime-pc/rom/Dragon Quest Heroes - Rocket Slime (USA).nds")
emu.savestate.load_file(D+sys.argv[1]); K=C.Keys
rd=lambda a,n: bytes(emu.memory.unsigned[a:a+n])
cap=[]; cur=[None]
def ent(a,s=0):
    R=emu.memory.register_arm9
    cur[0]=dict(ctx=rd(R.r0,0x30),glyph=R.r1,code=R.r2,mode=R.r3,pre=rd(0x22130a0,0x100),glyphdata=rd(R.r1,0x20)+rd(R.r1+0x20,0x20)+rd(R.r1+0x400,0x20)+rd(R.r1+0x420,0x20),lr=R.lr,ctxp=R.r0)
def ext(a,s=0):
    if cur[0] is None: return
    c=cur[0]; c["post"]=rd(0x22130a0,0x100); c["ctx_post"]=rd(c["ctxp"],0x30); cap.append(c); cur[0]=None
emu.memory.register_exec(0x020e0364,ent); emu.memory.register_exec(0x020e07b8,ext)
a=C.keymask(K.KEY_A)
for i in range(int(sys.argv[2])):
    if i==10: emu.input.keypad_add_key(a)
    if i==16: emu.input.keypad_rm_key(a)
    emu.cycle()
pickle.dump(cap,open(D+sys.argv[3],"wb")); print(len(cap),"calls captured")
u32=lambda a: struct.unpack("<I",rd(a,4))[0]
print("style offsets",rd(0x212b800,4).hex(), "width tbl first 64:",rd(0x21312f8,64).hex())
c=cap[0]; print("ctx pre",c["ctx"][0x20:0x2c].hex(),"post",c["ctx_post"][0x20:0x2c].hex(),"glyph",hex(c["glyph"]),"code",c["code"],"mode",c["mode"])
