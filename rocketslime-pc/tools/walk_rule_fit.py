import sys,os,random,collections
sys.path.insert(0,"tools"); sys.path.insert(0,".")
import pygame
from walk_oracle import *
from rspc import cli
from rspc.engine.assets import Assets
from rspc.engine import game
pygame.init(); pygame.display.set_mode((10,10))
rom=cli.open_rom(os.environ["RSPC_ROM"]); g=game.Game(Assets(rom),rom,start="garden_free")
sc=g._make("garden_free")
o=WalkOracle("/tmp/claude-0/s/292389359931/scratchpad/garden_state")
rnd=random.Random(3)
K=1.5
def axis(x,y,d):
    dx,dy=DIRS[d]; k=K*(0.8 if dx and dy else 1.0)
    nx,ny=x,y
    if dx and sc._free(nx+dx*k,ny): nx+=dx*k
    if dy and sc._free(nx,ny+dy*k): ny+=dy*k
    return nx,ny
def whole(x,y,d):
    dx,dy=DIRS[d]; k=K*(0.8 if dx and dy else 1.0)
    if sc._free(x+dx*k,y+dy*k): return x+dx*k,y+dy*k
    if dx and dy: return x,y
    if sc._free(x+dx*k,y+dy*k): return x+dx*k,y+dy*k
    return x,y
res=collections.Counter(); ex=collections.defaultdict(list)
n=0
while n<1500:
    x=rnd.uniform(300,560); y=rnd.uniform(230,420)
    x=round(x*256)/256; y=round(y*256)/256
    if not sc._free(x,y): continue
    d=rnd.randrange(8)
    ox,oy=o.step(x,y,d); n+=1
    typ="diag" if d%2 else "card"
    for name,f in (("axis",axis),("whole",whole)):
        px,py=f(x,y,d)
        ok=abs(px-ox)<0.02 and abs(py-oy)<0.02
        res[(typ,name,ok)]+=1
        if not ok and len(ex[(typ,name)])<4: ex[(typ,name)].append((d,(round(x,2),round(y,2)),(round(ox-x,3),round(oy-y,3)),(round(px-x,3),round(py-y,3))))
for k in sorted(res): print(k,res[k])
for k,v in ex.items():
    print(k)
    for e in v: print("   dir",e[0],"at",e[1],"oracle",e[2],"port",e[3])
