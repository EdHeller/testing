# Dev tool (py-desmume rebuilt with HAVE_LIBZ, see docs/emulator_notes.md): loads a .dst and saves what the emulator really renders.
import os,sys
os.environ["SDL_VIDEODRIVER"]="dummy"; os.environ["SDL_AUDIODRIVER"]="dummy"
from desmume.emulator import DeSmuME
from PIL import Image
D="/tmp/claude-0/-home-user/901060fe-4647-5812-b93d-f6640d3fbdc6/scratchpad/"
e=DeSmuME(); e.open(D+"rs/rocketslime-pc/rom/Dragon Quest Heroes - Rocket Slime (USA).nds")
for _ in range(10): e.cycle()
e.savestate.load_file(D+sys.argv[1]+".dst")
e.cycle()
b=e.display_buffer_as_rgbx(); im=Image.frombytes("RGB",(256,384),bytes(b),"raw","BGRX")   # the buffer is BGRX: reading it as RGBA swaps red and blue
im.save(D+"emu_state_"+sys.argv[1]+".png"); print("saved")
