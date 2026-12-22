"""Part of the automation pipeline (docs/PIPELINE.md). Set RSPC_WORK to the working directory (states lf/*.dst, plans, outputs) and RSPC_ROM to the ROM; run with the py-desmume venv."""
import os
import os,sys,glob
os.environ["SDL_VIDEODRIVER"]="dummy"; os.environ["SDL_AUDIODRIVER"]="dummy"
from desmume.emulator import DeSmuME
from PIL import Image
emu=DeSmuME(); emu.open(os.environ["RSPC_ROM"])
emu.savestate.load_file(sys.argv[1]); emu.cycle()
Image.frombytes("RGB",(256,384),bytes(emu.display_buffer_as_rgbx()),"raw","BGRX").save(sys.argv[2])
