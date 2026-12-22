# Dev tool: renders BG layers + sprites (OBJ, with priorities) from a DeSmuME 0.9.13 .dst state. Usage: python3 tools/ds_state_render_full.py <state-name-without-.dst>. Needs Pillow; run from a folder holding the .dst and the project (adjust sys.path).
import sys; sys.path.insert(0,"."); sys.path.insert(0,"rs/rocketslime-pc")
import os; os.environ["SDL_VIDEODRIVER"]="dummy"
from PIL import Image
from dsstate import DS, objmem, oam_entries
from bgrender import render_bg
from rspc import cli
def render_full(s,sub,layers=None,show_obj=True,w=256,h=192):
    d=s.r32(sub,0); en=[b for b in range(4) if (d>>(8+b))&1] if layers is None else layers
    out=Image.new("RGBA",(w,h),(0,0,0,255))
    bgs={b:render_bg(s,sub,b) for b in en}
    mem=objmem(s,sub); pal=s.palette(sub,obj=True); ents,mats=oam_entries(s,sub)
    mult=32<<((d>>20)&3)
    for p in (3,2,1,0):
        for b in sorted([b for b in en if (s.r16(sub,8+2*b)&3)==p],reverse=True):
            out.alpha_composite(bgs[b].crop((0,0,w,h)))
        if show_obj and (d>>12)&1:
            layer=Image.new("RGBA",(w,h),(0,0,0,0))
            for i in range(127,-1,-1):
                a0,a1,a2=ents[i]
                if ((a2>>10)&3)!=p: continue
                aff=mats[(a1>>9)&31] if (a0>>8)&1 else None
                cli.draw_obj(layer,mem,pal,a0,a1,a2,0,0,tile_mult=mult,affine=aff)
            out.alpha_composite(layer)
    return out
if __name__=="__main__":
    n=sys.argv[1]; s=DS(n+".dst")
    for sub in (0,1):
        render_full(s,sub).convert("RGB").save(f"full_{n}_{'sub' if sub else 'main'}.png")
        render_full(s,sub,show_obj=False).convert("RGB").save(f"full_{n}_{'sub' if sub else 'main'}_noobj.png")
    print("ok")
