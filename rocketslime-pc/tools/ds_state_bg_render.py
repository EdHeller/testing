import sys,struct; sys.path.insert(0,".")
from dsstate import DS
from PIL import Image
def render_bg(s,sub,bg,mem=None,pal=None):
    """text BG, 4bpp or 8bpp, scroll 0 -> RGBA image of the full map (256/512 x 256/512)"""
    d=s.r32(sub,0); c=s.r16(sub,8+2*bg)
    mem=mem or s.bgmem(sub); pal=pal or s.palette(sub)
    cb=((c>>2)&15)*0x4000+((d>>24)&7)*0x10000; sb=((c>>8)&31)*0x800+((d>>27)&7)*0x10000
    bpp8=(c>>7)&1; size=(c>>14)&3; W=512 if size&1 else 256; H=512 if size&2 else 256
    img=Image.new("RGBA",(W,H),(0,0,0,0)); px=img.load()
    for ty in range(H//8):
        for tx in range(W//8):
            blk=(tx//32)+(ty//32)*(2 if W==512 else 1) if size!=3 else (tx//32)+(ty//32)*2
            if size==2: blk=ty//32
            if size==1: blk=tx//32
            if size==3: blk=(tx//32)+2*(ty//32)
            e=struct.unpack("<H",mem[sb+blk*0x800+((ty%32)*32+(tx%32))*2:sb+blk*0x800+((ty%32)*32+(tx%32))*2+2])[0]
            t=e&0x3ff; hf=(e>>10)&1; vf=(e>>11)&1; pb=(e>>12)&15
            base=cb+t*(64 if bpp8 else 32)
            for y in range(8):
                for x in range(8):
                    yy=7-y if vf else y; xx=7-x if hf else x
                    if bpp8: ci=mem[base+yy*8+xx]; col=pal[ci] if ci else None
                    else:
                        b=mem[base+yy*4+xx//2]; ci=(b>>4)&15 if xx&1 else b&15; col=pal[pb*16+ci] if ci else None
                    if col: px[tx*8+x,ty*8+y]=col+(255,)
    return img
def composite(s,sub,layers,w=256,h=192):
    d=s.r32(sub,0); out=Image.new("RGBA",(w,h),(0,0,0,255))
    order=sorted(layers,key=lambda b:(-(s.r16(sub,8+2*b)&3),-b))   # back to front: high prio value first
    for b in order:
        im=render_bg(s,sub,b); out.alpha_composite(im.crop((0,0,w,h)))
    return out
if __name__=="__main__":
    name=sys.argv[1]; s=DS(name+".dst")
    rows=[]
    for sub in (0,1):
        d=s.r32(sub,0)
        en=[b for b in range(4) if (d>>(8+b))&1]
        ims=[("all",composite(s,sub,en))]
        for b in en:
            ims.append(("no BG%d"%b,composite(s,sub,[x for x in en if x!=b])))
        for b in en:
            ims.append(("only BG%d"%b,composite(s,sub,[b])))
        rows.append((sub,ims))
    for sub,ims in rows:
        cols=5; W=Image.new("RGBA",(cols*264,((len(ims)+cols-1)//cols)*200),(40,40,40,255))
        for i,(lab,im) in enumerate(ims): W.paste(im,((i%cols)*264+4,(i//cols)*200+4))
        W.save("layers_%s_%s.png"%(name,"sub" if sub else "main")); print(name,"sub" if sub else "main",[l for l,_ in ims])
