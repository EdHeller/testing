#!/usr/bin/env python3
"""walk_fuzz N: poke Rocket at random free spots of the garden in the REAL game (needs the py-desmume venv and a save state gstuck.dst of the garden), press a direction for 3 frames and record the steps to walk_samples.json (positions only). Used to fit the walking collision rule (TASKS.md)."""
import os,sys,random,json
sys.path.insert(0,"rs/pc/rocketslime-pc/tools"); sys.path.insert(0,"rs/pc/rocketslime-pc")
import real_bot as R, pygame, bot as B
K=pygame
run=R.Run("/tmp/claude-0/s/292389359931/gd_out","gstuck.dst")
r=run.real
st="/tmp/claude-0/s/292389359931/scratchpad/gstuck.dst"
view=run.view("garden_free"); sc=view.sc
rnd=random.Random(5)
DIRS=[(0,-1),(1,-1),(1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1)]
KEYS={(0,-1):{K.K_UP},(1,-1):{K.K_UP,K.K_RIGHT},(1,0):{K.K_RIGHT},(1,1):{K.K_DOWN,K.K_RIGHT},(0,1):{K.K_DOWN},(-1,1):{K.K_DOWN,K.K_LEFT},(-1,0):{K.K_LEFT},(-1,-1):{K.K_UP,K.K_LEFT}}
out=[]
N=int(sys.argv[1]) if len(sys.argv)>1 else 300
tries=0
while len(out)<N and tries<20000:
    tries+=1
    x=rnd.uniform(300,560); y=rnd.uniform(230,420)
    # sample near walls more: snap to a position 0..6 px from a solid probe edge half the time
    if not sc._free(x,y): continue
    # must be close to something solid to be interesting
    near=any(not sc._free(x+dx*6,y+dy*6) for dx,dy in DIRS)
    if not near and rnd.random()>0.1: continue
    d=rnd.choice(DIRS)
    r.load(st)
    for _ in range(6): r.frame(set())
    r.emu.memory.write_long(R.ROCKET_X,int(x*256)); r.emu.memory.write_long(R.ROCKET_Y,int(y*256))
    r.frame(set())
    p0=r.pos()
    r.frame(KEYS[d]); p1=r.pos()      # first frame with the key (accel / hop may matter)
    r.frame(KEYS[d]); p2=r.pos()
    r.frame(KEYS[d]); p3=r.pos()
    out.append(dict(x=p0[0],y=p0[1],d=d,p1=p1,p2=p2,p3=p3))
json.dump(out,open("walk_samples.json","w"))
print("samples",len(out),"tries",tries)
