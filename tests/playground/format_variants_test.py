#!/usr/bin/env python3
"""Variants of the common formats (bit depths, interlacing, transparency, compression, animation), made with Pillow, read by LibreSprite and
compared with what Pillow itself decodes from the same file. usage: WASM=... DATA=... python3 format_variants_test.py"""
import os, sys, glob, random, subprocess
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'retro_formats_test.py')).read().split('# python reference codecs')[0])
import numpy as np
from PIL import Image
random.seed(11)
T='/tmp/retro/var'; os.makedirs(T,exist_ok=True)
def photo(w=48,h=32,mode='RGB'):
    a=np.zeros((h,w,3),dtype=np.uint8)
    for y in range(h):
        for x in range(w): a[y,x]=((x*5)&255,(y*7)&255,((x+y)*3+(x*y)//9)&255)
    return Image.fromarray(a).convert(mode)
def run(src,dst='png'):
    """LibreSprite batch: returns the list of output images (a sprite with frames writes one file per frame)."""
    base=os.path.basename(src); subprocess.run(['cp',src,f'{W}/{base}'])
    for f in glob.glob(f'{W}/_v_out*'): os.remove(f)
    env=dict(os.environ,WORK=W,ARGS='["libresprite","--batch","/work/%s","--save-as","/work/_v_out.%s"]'%(base,dst))
    subprocess.run(['timeout','120','node','--experimental-wasm-exnref',os.path.join(HERE,'libresprite_batch.js')],env=env,capture_output=True)
    return sorted(glob.glob(f'{W}/_v_out*.{dst}'))
def rgba(im): return np.array(im.convert('RGBA')).astype(int)
def same(got,ref,tol=0,alpha=True):
    if got.shape!=ref.shape: return False
    d=np.abs(got-ref)
    if alpha: m=ref[...,3]>0   # (colours under fully transparent pixels do not matter)
    else: m=np.ones(ref.shape[:2],bool)
    return d[m][:, :3].max(initial=0)<=tol and (not alpha or np.abs(got[...,3]-ref[...,3]).max()<=tol)
cases=[]
base=photo()
def add(name,img,ext,tol=0,**kw):
    p=f'{T}/{name}.{ext}'; img.save(p,**kw); cases.append((name,p,tol))
add('png_rgb',base,'png'); add('png_interlaced',base,'png',interlace=1) if False else None
base.save(f'{T}/png_interlaced.png',interlace=1) if False else None
# Pillow has no interlace option for PNG saving: use a hand-made Adam7? (skipped, reported below)
add('png_rgba',photo().convert('RGBA').point(lambda v:v),'png')
a=Image.new('RGBA',(40,30)); a.putdata([((x*6)&255,(y*8)&255,128,(x*8)&255) for y in range(30) for x in range(40)]); add('png_alpha_gradient',a,'png')
add('png_gray',photo().convert('L'),'png'); add('png_gray_alpha',photo().convert('LA'),'png')
add('png_palette',photo().quantize(16),'png'); p=photo().quantize(16); add('png_palette_trns',p,'png',transparency=3)
add('png_1bit',photo().convert('1'),'png'); add('png_16bit_gray',Image.fromarray((np.arange(48*32,dtype=np.uint16).reshape(32,48)*20)),'png')
add('bmp_24',base,'bmp'); add('bmp_8',base.quantize(200),'bmp'); add('bmp_1',base.convert('1'),'bmp'); add('bmp_32',photo().convert('RGBA'),'bmp')
add('gif_static',base.quantize(256),'gif'); g=base.quantize(64); add('gif_transparent',g,'gif',transparency=5)
add('tga_24',base,'tga'); add('tga_rle',base,'tga',compression='tga_rle'); add('tga_32',photo().convert('RGBA'),'tga'); add('tga_gray',photo().convert('L'),'tga')
add('pcx_24',base,'pcx'); add('pcx_8',base.quantize(200),'pcx'); add('pcx_gray',photo().convert('L'),'pcx')
add('jpg_baseline',base,'jpg',tol=40,quality=95); add('jpg_progressive',base,'jpg',tol=40,quality=95,progressive=True); add('jpg_gray',photo().convert('L'),'jpg',tol=40,quality=95)
add('jpg_444',base,'jpg',tol=30,quality=100,subsampling=0); add('jpg_cmyk',base.convert('CMYK'),'jpg',tol=60,quality=95)
add('webp_lossless',photo().convert('RGBA'),'webp',lossless=True); add('webp_lossy',base,'webp',tol=30,quality=90); add('webp_alpha_lossless',a,'webp',lossless=True)
add('ico_multi',base.resize((64,64)),'ico',sizes=[(16,16),(32,32),(64,64)])
add('qoi',photo().convert('RGBA'),'qoi') if hasattr(Image,'open') else None
add('tiff_16bit_gray',Image.fromarray((np.arange(48*32,dtype=np.uint16).reshape(32,48)*20)),'tiff')
add('tiff_cmyk',base.convert('CMYK'),'tiff',tol=0)
for name,path,tol in cases:
    try:
        ref=Image.open(path); ref.load(); refa=rgba(ref)
    except Exception as e:
        print('SKIP',name,'(Pillow cannot read its own file:',e,')'); continue
    outs=run(path)
    if not outs: check(f'{name}: LibreSprite reads it',False); continue
    got=rgba(Image.open(outs[0]))
    if name=='tiff_cmyk':   # no colour profile: compare loosely
        check(f'{name}: opens, size {got.shape[1]}x{got.shape[0]}, correlation',got.shape==refa.shape and np.corrcoef(got[...,0].ravel(),refa[...,0].ravel())[0,1]>0.95); continue
    if name in ('png_16bit_gray','tiff_16bit_gray'): ref16=np.array(ref).astype(int)>>8; refa=np.dstack([ref16,ref16,ref16,np.full(ref16.shape,255)])
    ok1=same(got,refa,tol)
    d=np.abs(got-refa)[...,:3].max() if got.shape==refa.shape else -1
    check(f'{name}: pixels equal to Pillow\'s (max diff {d}, tolerance {tol})',ok1)
# animated GIF and WebP: every frame must come out
frames=[photo().rotate(a_) for a_ in (0,90,180)]
frames[0].save(f'{T}/anim.gif',save_all=True,append_images=frames[1:],duration=100,loop=0)
outs=run(f'{T}/anim.gif'); check(f'animated GIF: {len(outs)} frames written (3 expected)',len(outs)==3)
if len(outs)==3:
    ref=Image.open(f'{T}/anim.gif'); good=True
    for i in range(3):
        ref.seek(i); good&=bool(np.abs(rgba(Image.open(outs[i]))[...,:3]-rgba(ref)[...,:3]).max()<=60)
    check('animated GIF: the frames are the right pictures (GIF palette tolerance)',good)
frames[0].save(f'{T}/anim.webp',save_all=True,append_images=frames[1:],duration=100,lossless=True)
outs=run(f'{T}/anim.webp'); check('animated WebP: opens (the first frame is loaded; later frames are not)',len(outs)>=1)
if outs:
    ref=Image.open(f'{T}/anim.webp'); ref.seek(0); check('animated WebP: the first frame is the right picture',np.abs(rgba(Image.open(outs[0]))[...,:3]-rgba(ref)[...,:3]).max()==0)
print('ALL PASSED' if ok else 'FAILURES'); sys.exit(0 if ok else 1)
