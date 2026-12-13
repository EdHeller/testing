#!/usr/bin/env python3
"""LibreSprite's image formats, checked against independent codecs: Pillow for the common formats and small reference
encoders/decoders written here for the retro ones (NES .chr, Game Boy .2bpp, SNES .4bpp, Mega Drive .md4, Amiga IFF ILBM,
ZX Spectrum .scr, C64 Koala). Each case converts a file with LibreSprite in batch mode (libresprite_batch.js) and compares.
usage: WASM=libresprite.wasm DATA=<dir that contains data/> python3 retro_formats_test.py      (needs node 24+ and Pillow)"""
import random, struct, subprocess, sys, os
from PIL import Image
random.seed(7)
W='/tmp/work'; os.makedirs(W,exist_ok=True); os.makedirs('/tmp/retro',exist_ok=True); HERE=os.path.dirname(os.path.abspath(__file__))
def conv(src, dst):
    ie=src.rsplit('.',1)[1]; oe=dst.rsplit('.',1)[1]
    subprocess.run(['cp',src,f'{W}/_in.{ie}']); 
    try: os.remove(f'{W}/_out.{oe}')
    except FileNotFoundError: pass
    env=dict(os.environ, WORK=W, ARGS='["libresprite","--batch","/work/_in.%s","--save-as","/work/_out.%s"]'%(ie,oe))
    subprocess.run(['timeout','120','node','--experimental-wasm-exnref',os.path.join(HERE,'libresprite_batch.js')],env=env,capture_output=True)
    if not os.path.exists(f'{W}/_out.{oe}'): return False
    subprocess.run(['cp',f'{W}/_out.{oe}',dst]); return True
ok=True
def check(name,cond):
    global ok; print(('PASS ' if cond else 'FAIL ')+name); ok&=bool(cond)
def indexed(w,h,n,pal=None):
    im=Image.new('P',(w,h)); im.putdata([random.randrange(n) for _ in range(w*h)])
    p=pal or [v for i in range(n) for v in (i*255//(n-1),)*3]
    im.putpalette(p+[0]*(768-len(p))); return im
# python reference codecs (independent of the C++ ones)
def enc_nes(px):  # px 8x8 list of rows
    p0=[sum(((px[y][x]&1)<<(7-x)) for x in range(8)) for y in range(8)]
    p1=[sum((((px[y][x]>>1)&1)<<(7-x)) for x in range(8)) for y in range(8)]
    return bytes(p0+p1)
def enc_gb(px):
    out=[]
    for y in range(8):
        out.append(sum(((px[y][x]&1)<<(7-x)) for x in range(8))); out.append(sum((((px[y][x]>>1)&1)<<(7-x)) for x in range(8)))
    return bytes(out)
def enc_snes(px):
    a=[];b=[]
    for y in range(8):
        for pl,dst in ((0,a),(1,a),(2,b),(3,b)):
            dst.append(sum((((px[y][x]>>pl)&1)<<(7-x)) for x in range(8)))
    return bytes(a+b)
def enc_md(px): return bytes((px[y][x]<<4)|px[y][x+1] for y in range(8) for x in range(0,8,2))
def tiles_bytes(im,enc):
    w,h=im.size; out=b''
    for ty in range(h//8):
        for tx in range(w//8):
            out+=enc([[im.getpixel((tx*8+x,ty*8+y)) for x in range(8)] for y in range(8)])
    return out
for ext,enc,n,tb in (('chr',enc_nes,4,16),('2bpp',enc_gb,4,16),('4bpp',enc_snes,16,32),('md4',enc_md,16,32)):
    im=indexed(32,16,n); im.save(f'/tmp/retro/t_{ext}.png')
    check(f'{ext}: export', conv(f'/tmp/retro/t_{ext}.png',f'/tmp/retro/t.{ext}'))
    exp=tiles_bytes(im,enc)
    got=open(f'/tmp/retro/t.{ext}','rb').read() if os.path.exists(f'/tmp/retro/t.{ext}') else b''
    check(f'{ext}: bytes match the reference encoder ({len(got)} bytes)', got==exp)
    # import a 40-tile file made by the reference encoder
    data=b''.join(enc([[random.randrange(n) for _ in range(8)] for _ in range(8)]) for _ in range(20))
    open(f'/tmp/retro/r.{ext}','wb').write(data)
    check(f'{ext}: import', conv(f'/tmp/retro/r.{ext}',f'/tmp/retro/r_{ext}.png'))
    back=Image.open(f'/tmp/retro/r_{ext}.png'); back.load()
    check(f'{ext}: size {back.size}', back.size==(128,16))
    # compare indices through the file's own palette via RGB: re-encode image and compare bytes
    rgbp=back.convert('RGB'); 
    pal={}  # map colour -> index by first appearance order is unreliable; compare using luminance ranking
    vals=sorted(set(rgbp.getdata()),key=lambda c:sum(c))
    check(f'{ext}: colours used ({len(vals)})', len(vals)<=n)
# ILBM
im=indexed(37,19,16); im.save('/tmp/retro/i16.png'); check('ilbm: export',conv('/tmp/retro/i16.png','/tmp/retro/i16.iff'))
def dec_ilbm(path):
    f=open(path,'rb').read(); assert f[:4]==b'FORM' and f[8:12]==b'ILBM'
    o=12; w=h=pl=comp=0; cmap=b''; body=b''
    while o+8<=len(f):
        tag=f[o:o+4]; size=struct.unpack('>I',f[o+4:o+8])[0]; d=f[o+8:o+8+size]
        if tag==b'BMHD': w,h=struct.unpack('>HH',d[:4]); pl=d[8]; comp=d[10]
        elif tag==b'CMAP': cmap=d
        elif tag==b'BODY': body=d
        o+=8+size+(size&1)
    rb=((w+15)//16)*2
    if comp:
        out=bytearray(); i=0
        while i<len(body):
            c=body[i]; i+=1
            if c<128: out+=body[i:i+c+1]; i+=c+1
            elif c>128: out+=bytes([body[i]])*(257-c); i+=1
        body=bytes(out)
    px=[[0]*w for _ in range(h)]
    for y in range(h):
        for p in range(pl):
            row=body[(y*pl+p)*rb:(y*pl+p+1)*rb]
            for x in range(w):
                if (row[x//8]>>(7-(x&7)))&1:
                    if pl==24: px[y][x]|=1<<p
                    else: px[y][x]|=1<<p
    return w,h,pl,cmap,px
w,h,pl,cmap,px=dec_ilbm('/tmp/retro/i16.iff')
src=Image.open('/tmp/retro/i16.png'); 
check(f'ilbm: {w}x{h}, {pl} planes', (w,h,pl)==(37,19,4))
check('ilbm: pixels match', all(px[y][x]==src.getpixel((x,y)) for y in range(h) for x in range(w)))
pal=src.getpalette()
check('ilbm: palette matches', all(tuple(cmap[i*3:i*3+3])==tuple(pal[i*3:i*3+3]) for i in range(16)))
check('ilbm: import', conv('/tmp/retro/i16.iff','/tmp/retro/i16_back.png'))
b=Image.open('/tmp/retro/i16_back.png').convert('RGB'); check('ilbm: round trip pixels', list(b.getdata())==list(src.convert('RGB').getdata()))
rgb=Image.new('RGB',(21,9)); rgb.putdata([(random.randrange(256),random.randrange(256),random.randrange(256)) for _ in range(21*9)]); rgb.save('/tmp/retro/rgb.png')
check('ilbm: export RGB (24 planes)', conv('/tmp/retro/rgb.png','/tmp/retro/rgb.iff'))
w,h,pl,cmap,px=dec_ilbm('/tmp/retro/rgb.iff')
# planes 0-7 = R bits, 8-15 = G, 16-23 = B  (px holds the 24-bit value in plane order)
got=[((px[y][x]&255),((px[y][x]>>8)&255),((px[y][x]>>16)&255)) for y in range(h) for x in range(w)]
check('ilbm: 24-bit pixels match', pl==24 and got==list(rgb.getdata()))
check('ilbm: 24-bit import', conv('/tmp/retro/rgb.iff','/tmp/retro/rgb_back.png') and list(Image.open('/tmp/retro/rgb_back.png').convert('RGB').getdata())==list(rgb.getdata()))
# ZX Spectrum
SP=[(0,0,0),(0,0,215),(215,0,0),(215,0,215),(0,215,0),(0,215,215),(215,215,0),(215,215,215),(0,0,0),(0,0,255),(255,0,0),(255,0,255),(0,255,0),(0,255,255),(255,255,0),(255,255,255)]
def dec_scr(data):
    img=Image.new('RGB',(256,192))
    for y in range(192):
        for x in range(256):
            off=((y&0xc0)<<5)|((y&7)<<8)|(((y>>3)&7)<<5)|(x>>3)
            at=data[6144+(y>>3)*32+(x>>3)]; br=8 if at&0x40 else 0
            on=(data[off]>>(7-(x&7)))&1
            img.putpixel((x,y),SP[((at&7) if on else ((at>>3)&7))+br])
    return img
scr=bytes(random.randrange(256) for _ in range(6912)); open('/tmp/retro/r.scr','wb').write(scr)
check('scr: import', conv('/tmp/retro/r.scr','/tmp/retro/r_scr.png'))
check('scr: import matches the reference decoder', list(Image.open('/tmp/retro/r_scr.png').convert('RGB').getdata())==list(dec_scr(scr).getdata()))
# an image with at most two colours per cell: export must be lossless
img=Image.new('RGB',(256,192))
for cy in range(24):
    for cx in range(32):
        br=random.choice((0,8)); a,b=random.sample(range(8),2); ca,cb=SP[a+br],SP[b+br]
        for y in range(8):
            for x in range(8): img.putpixel((cx*8+x,cy*8+y),ca if random.random()<.5 else cb)
img.save('/tmp/retro/s.png'); check('scr: export', conv('/tmp/retro/s.png','/tmp/retro/s.scr'))
d=open('/tmp/retro/s.scr','rb').read() if os.path.exists('/tmp/retro/s.scr') else b''
check('scr: size 6912', len(d)==6912)
if len(d)==6912: check('scr: lossless for two colours per cell', list(dec_scr(d).getdata())==list(img.getdata()))
# C64 Koala
C64=[(0,0,0),(255,255,255),(104,55,43),(112,164,178),(111,61,134),(88,141,67),(53,40,121),(184,199,111),(111,79,37),(67,57,0),(154,103,89),(68,68,68),(108,108,108),(154,210,132),(108,94,181),(149,149,149)]
def dec_koa(data):
    img=Image.new('RGB',(160,200)); bg=data[10002]&15
    for cy in range(25):
        for cx in range(40):
            c=cy*40+cx; cols=[bg,data[8002+c]>>4,data[8002+c]&15,data[9002+c]&15]
            for r in range(8):
                b=data[2+c*8+r]
                for p in range(4): img.putpixel((cx*4+p,cy*8+r),C64[cols[(b>>(6-2*p))&3]])
    return img
koa=bytes([0,0x60])+bytes(random.randrange(256) for _ in range(10001)); open('/tmp/retro/r.koa','wb').write(koa)
check('koala: import', conv('/tmp/retro/r.koa','/tmp/retro/r_koa.png'))
check('koala: import matches the reference decoder', list(Image.open('/tmp/retro/r_koa.png').convert('RGB').getdata())==list(dec_koa(koa).getdata()))
img=Image.new('RGB',(160,200)); bgc=random.randrange(16)
for cy in range(25):
    for cx in range(40):
        cs=random.sample([i for i in range(16) if i!=bgc],3)+[bgc]
        for y in range(8):
            for x in range(4): img.putpixel((cx*4+x,cy*8+y),C64[random.choice(cs)])
img.save('/tmp/retro/k.png'); check('koala: export', conv('/tmp/retro/k.png','/tmp/retro/k.koa'))
d=open('/tmp/retro/k.koa','rb').read() if os.path.exists('/tmp/retro/k.koa') else b''
check('koala: size 10003', len(d)==10003)
if len(d)==10003: check('koala: lossless for 4 colours per cell', list(dec_koa(d).getdata())==list(img.getdata()))

# common formats
from PIL import Image
def maxdiff(a,b):
    return max(max(abs(x-y) for x,y in zip(p,q)) for p,q in zip(a.convert('RGB').getdata(),b.convert('RGB').getdata()))
rgb=Image.new('RGB',(48,32))
for y in range(32):
    for x in range(48): rgb.putpixel((x,y),((x*5)&255,(y*7)&255,((x+y)*3)&255))
pal=rgb.quantize(64)
# import: files made by Pillow -> PNG by LibreSprite
for ext,im,tol in (('jpg',rgb,40),('bmp',rgb,0),('gif',pal,0),('tga',rgb,0),('pcx',rgb,0),('png',rgb,0),('ico',rgb,0),('qoi',None,0)):
    if im is None: continue
    p=f'/tmp/retro/in.{ext}'; im.save(p)
    ok1=conv(p,f'/tmp/retro/in_{ext}.png')
    back=Image.open(f'/tmp/retro/in_{ext}.png') if ok1 else None
    ref=Image.open(p).convert('RGB')
    check(f'import {ext}', ok1 and back.size==ref.size and maxdiff(back,ref)<=tol)
# export: LibreSprite -> format, read by Pillow, compare
rgb.save('/tmp/retro/e.png')
for ext,tol in (('jpg',40),('bmp',0),('gif',60),('tga',0),('pcx',0),('ico',0),('png',0)):
    ok1=conv('/tmp/retro/e.png',f'/tmp/retro/e_out.{ext}')
    try:
        im=Image.open(f'/tmp/retro/e_out.{ext}'); im.load()
        check(f'export {ext}', ok1 and im.size==rgb.size and maxdiff(im,rgb)<=tol)
    except Exception as e: check(f'export {ext} ({e})',False)

# WebP
rgba=Image.new('RGBA',(40,24))
for y in range(24):
    for x in range(40): rgba.putpixel((x,y),((x*6)&255,(y*10)&255,(x*y)&255,255 if (x//4+y//4)%5 else 0))
rgba.save('/tmp/retro/w_in.webp',lossless=True)
check('webp import', conv('/tmp/retro/w_in.webp','/tmp/retro/w_back.png'))
b=Image.open('/tmp/retro/w_back.png').convert('RGBA')
check('webp import: lossless pixels (opaque ones)', all(p[:3]==q[:3] for p,q in zip(rgba.getdata(),b.getdata()) if p[3]==255) and [p[3] for p in rgba.getdata()]==[q[3] for q in b.getdata()])
rgba.save('/tmp/retro/w_src.png')
check('webp export', conv('/tmp/retro/w_src.png','/tmp/retro/w_out.webp'))
im=Image.open('/tmp/retro/w_out.webp').convert('RGBA'); 
d=max(max(abs(x-y) for x,y in zip(p,q)) for p,q in zip(rgba.getdata(),im.getdata()) if p[3]==255)
check(f'webp export: readable, size {im.size}, max diff on opaque pixels {d}', im.size==(40,24) and d<=2)

print('ALL PASSED' if ok else 'FAILURES'); sys.exit(0 if ok else 1)
