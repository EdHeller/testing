"""Part of the automation pipeline (docs/PIPELINE.md). Set RSPC_WORK to the working directory (states lf/*.dst, plans, outputs) and RSPC_ROM to the ROM; run with the py-desmume venv."""
import os
"""mkspec PASS1.pkl SEQ_JSON(first,msgs) STAGE_W STAGE_H OUT_PREFIX : spec + camera list from the adaptive pass."""
import sys,json,pickle
import numpy as np
d=pickle.load(open(sys.argv[1],"rb")); cfg=json.load(open(sys.argv[2])); W,H=int(sys.argv[3]),int(sys.argv[4]); out=sys.argv[5]
c=d["calls"]; g=[];cur=[c[0]]
for a in c[1:]:
    if a-cur[-1]>12: g.append((cur[0],cur[-1])); cur=[a]
    else: cur.append(a)
g.append((cur[0],cur[-1]))
seq=[tuple(x) for x in cfg["seq"]]
assert len(seq)==len(g),(len(seq),len(g),g)
sh=d["shots"]
def boxy(f):
    k=(f//16)*16; im=np.frombuffer(sh[k],dtype=np.uint8).reshape(192,256,4)[:,:,:3]; wh=(im.min(axis=2)>235)
    return 2 if wh[6:44,20:236].mean()>wh[133:171,20:236].mean() else 129
pages=[]
for (m,p),(a,b),pr in zip(seq,g,d["presses"]):
    pages.append([m,p,a-1,b,pr,boxy(b-5)])
cam=[];prev=None;last=(0,0)
for f,v in enumerate(d["cam"]):
    if v is None: v=last
    last=v
    x=min(max(int(v[0])-128,0),W-256); y=min(max(int(v[1])-96,0),H-192)
    if (x,y)!=prev: cam.append([f,x,y]); prev=(x,y)
first=cfg["first"]; lastf=d["end"]
json.dump(dict(stage=cfg["stage"],first=first,last=lastf,pages=pages),open(out+"_spec.json","w"))
json.dump(cam,open(out+"_cam.json","w")); print(pages, len(cam))
