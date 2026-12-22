"""Part of the automation pipeline (docs/PIPELINE.md). Set RSPC_WORK to the working directory (states lf/*.dst, plans, outputs) and RSPC_ROM to the ROM; run with the py-desmume venv."""
import os
import os,glob,struct,sys
os.environ["SDL_VIDEODRIVER"]="dummy"; os.environ["SDL_AUDIODRIVER"]="dummy"
from desmume.emulator import DeSmuME
import desmume.controls as C
from PIL import Image
D=os.environ.get("RSPC_WORK",os.getcwd()).rstrip("/")+"/"
emu=DeSmuME(); emu.open(os.environ["RSPC_ROM"]); K=C.Keys
emu.savestate.load_file(D+sys.argv[1])
for k in dir(K):
    if k.startswith("KEY_"): emu.input.keypad_rm_key(C.keymask(getattr(K,k)))
def poke(x,y):
    emu.memory.write_long(0x2143b20,int(x*256)&0xffffffff); emu.memory.write_long(0x2143b24,int(y*256)&0xffffffff)
def run(n,keys=()):
    for k in keys: emu.input.keypad_add_key(C.keymask(getattr(K,"KEY_"+k)))
    for _ in range(n): emu.cycle()
    for k in keys: emu.input.keypad_rm_key(C.keymask(getattr(K,"KEY_"+k)))
def shot(name): Image.frombytes("RGB",(256,384),bytes(emu.display_buffer_as_rgbx()),"raw","BGRX").crop((0,192,256,384)).save(name)
exec(open(D+sys.argv[2]).read())
