"""Part of the automation pipeline (docs/PIPELINE.md). Set RSPC_WORK to the working directory (states lf/*.dst, plans, outputs) and RSPC_ROM to the ROM; run with the py-desmume venv."""
import os
import os,sys,json,struct
os.environ["SDL_VIDEODRIVER"]="dummy"; os.environ["SDL_AUDIODRIVER"]="dummy"
from desmume.emulator import DeSmuME
import desmume.controls as C
D=os.environ.get("RSPC_WORK",os.getcwd()).rstrip("/")+"/"
emu=DeSmuME(); emu.open(os.environ["RSPC_ROM"])
emu.savestate.load_file(D+sys.argv[1]); plan=json.load(open(D+sys.argv[2])); N=int(sys.argv[3])
for _k in ('KEY_A','KEY_B','KEY_UP','KEY_DOWN','KEY_LEFT','KEY_RIGHT'): emu.input.keypad_rm_key(C.keymask(getattr(C.Keys,_k)))
u16=lambda a: struct.unpack("<H",bytes(emu.memory.unsigned[a:a+2]))[0]
bl={"main":[],"sub":[]}; prev={}
for j in range(N):
    for st,ln,ks in plan:
        for k in ks:
            if j==st: emu.input.keypad_add_key(C.keymask(getattr(C.Keys,k)))
            if j==st+ln: emu.input.keypad_rm_key(C.keymask(getattr(C.Keys,k)))
    emu.cycle()
    for nm,b in (("main",0x04000000),("sub",0x04001000)):
        v=u16(b+0x54)&31
        if prev.get(nm)!=v: bl[nm].append([j,v]); prev[nm]=v
json.dump(bl,open(D+sys.argv[4],"w")); print(bl)
