"""Part of the automation pipeline (docs/PIPELINE.md). Set RSPC_WORK to the working directory (states lf/*.dst, plans, outputs) and RSPC_ROM to the ROM; run with the py-desmume venv."""
import os
import os,sys,glob
os.environ["SDL_VIDEODRIVER"]="dummy"; os.environ["SDL_AUDIODRIVER"]="dummy"
from desmume.emulator import DeSmuME
emu=DeSmuME(); emu.open(os.environ["RSPC_ROM"])
emu.savestate.load_file(sys.argv[1]); emu.cycle()
open(sys.argv[2],"wb").write(bytes(emu.memory.unsigned[0x02000000:0x02400000]))
