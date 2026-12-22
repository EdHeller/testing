"""Part of the automation pipeline (docs/PIPELINE.md). Set RSPC_WORK to the working directory (states lf/*.dst, plans, outputs) and RSPC_ROM to the ROM; run with the py-desmume venv."""
import os
import sys,glob,os,struct
os.environ["SDL_VIDEODRIVER"]="dummy"
sys.path.insert(0,"rs/rocketslime-pc")
from rspc import cli
from rspc.engine.assets import Assets
import pygame; pygame.init(); pygame.display.set_mode((10,10))
rom=cli.open_rom(os.environ["RSPC_ROM"]); a=Assets(rom)
ram=open(sys.argv[1],"rb").read()
for st in a.stage_table("versus"):
    if not 60<=st.id<=95: continue
    try: img,col,ld=a.load_stage(st)
    except Exception: continue
    l=[int(v) for v in ld.layers[0]]
    best=None
    for start in range(0,len(l)-24,7):
        seg=l[start:start+24]
        if len(set(seg))>8:
            best=seg;break
    if best and ram.find(struct.pack("<24H",*best))>=0: print("FOUND stage",st.id,st.w,st.h)
