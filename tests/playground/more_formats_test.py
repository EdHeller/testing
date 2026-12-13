#!/usr/bin/env python3
"""TIFF, Netpbm (PBM/PGM/PPM/PNM/PAM), farbfeld, XBM, XPM, PSD and raw pixel files in LibreSprite, in both directions, checked with
Pillow (which has its own independent codecs for all of them but farbfeld and raw: there the reference is written here).
usage: WASM=libresprite.wasm DATA=<dir that contains data/> python3 more_formats_test.py      (needs node 24+ and Pillow)"""
import sys, struct, zlib, random, os, io
import os
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'retro_formats_test.py')).read().split('# python reference codecs')[0])
from PIL import Image
random.seed(3)
def rnd(w,h,mode='RGB',alpha=False):
    im=Image.new('RGBA' if alpha else mode,(w,h))
    im.putdata([tuple(random.randrange(256) for _ in range(4 if alpha else (3 if mode=='RGB' else 1))) if mode!='L' or alpha else random.randrange(256) for _ in range(w*h)]); return im
def conv_named(src,dst):   # like conv, but the input keeps its own file name (raw files carry their size in it)
    base=os.path.basename(src); subprocess.run(['cp',src,f'{W}/{base}']); oe=dst.rsplit('.',1)[1]
    try: os.remove(f'{W}/_out.{oe}')
    except FileNotFoundError: pass
    env=dict(os.environ, WORK=W, ARGS='["libresprite","--batch","/work/%s","--save-as","/work/_out.%s"]'%(base,oe))
    subprocess.run(['timeout','120','node','--experimental-wasm-exnref',os.path.join(HERE,'libresprite_batch.js')],env=env,capture_output=True)
    if not os.path.exists(f'{W}/_out.{oe}'): return False
    subprocess.run(['cp',f'{W}/_out.{oe}',dst]); return True
def eq(a,b,mode): return list(a.convert(mode).getdata())==list(b.convert(mode).getdata())
rgb=rnd(37,23); rgba=rnd(29,17,alpha=True); gray=rnd(31,13,'L')
rgb.save('/tmp/retro/m_rgb.png'); rgba.save('/tmp/retro/m_rgba.png'); gray.save('/tmp/retro/m_gray.png')
# ---- TIFF export (LibreSprite writes, Pillow reads)
for name,im,mode in (('rgb',rgb,'RGB'),('rgba',rgba,'RGBA'),('gray',gray,'L')):
    ok1=conv(f'/tmp/retro/m_{name}.png',f'/tmp/retro/m_{name}.tif')
    try:
        t=Image.open(f'/tmp/retro/m_{name}.tif'); t.load()
        check(f'tiff export {name}: Pillow reads it, pixels identical (mode {t.mode}, {t.info.get("compression")})', ok1 and eq(t,im,mode))
    except Exception as e: check(f'tiff export {name} ({e})',False)
pal=rgb.quantize(40); pal.save('/tmp/retro/m_pal.png'); conv('/tmp/retro/m_pal.png','/tmp/retro/m_pal.tif')
t=Image.open('/tmp/retro/m_pal.tif'); check('tiff export palette: Pillow reads it, pixels identical', t.mode=='P' and eq(t,pal,'RGB'))
# ---- TIFF import: files written by Pillow in many flavours
cases=[('raw','tiff_adobe_deflate'),]
def tif(name, im, **kw): p=f'/tmp/retro/i_{name}.tif'; im.save(p, **kw); return p
variants=[('none',rgb,'RGB',dict(compression='raw')),('packbits',rgb,'RGB',dict(compression='packbits')),('lzw',rgb,'RGB',dict(compression='tiff_lzw')),
  ('deflate',rgb,'RGB',dict(compression='tiff_adobe_deflate')),('rgba_lzw',rgba,'RGBA',dict(compression='tiff_lzw')),('gray_lzw',gray,'L',dict(compression='tiff_lzw')),
  ('gray_packbits',gray,'L',dict(compression='packbits')),('pal',pal,'RGB',dict(compression='raw')),('pal_lzw',pal,'RGB',dict(compression='tiff_lzw')),
  ('bilevel',gray.convert('1'),'L',dict(compression='raw')),('16bit',Image.merge('RGB',[Image.new('I;16',(37,23)).point(lambda v:v) ]*3) if False else None,'RGB',None)]
for name,im,mode,kw in variants:
    if im is None: continue
    p=tif(name,im,**kw)
    ok1=conv(p,f'/tmp/retro/i_{name}.png')
    try: back=Image.open(f'/tmp/retro/i_{name}.png'); back.load(); good=ok1 and eq(back,im,mode if mode!='L' else 'L')
    except Exception as e: good=False
    check(f'tiff import {name}', good)
# big-endian and strips of 1 row: write with libtiff via Pillow is little-endian only; build a big-endian one by hand
def be_tiff(im):
    w,h=im.size; data=bytes(v for px in im.getdata() for v in px)
    ent=[(256,4,1,w),(257,4,1,h),(258,3,3,None),(259,3,1,1),(262,3,1,2),(273,4,1,None),(277,3,1,3),(278,4,1,h),(279,4,1,len(data)),(284,3,1,1)]
    ifd=8+len(data)+6; out=b'MM\x00*'+struct.pack('>I',ifd)+data; bps=len(out); out+=struct.pack('>HHH',8,8,8)
    ifd=len(out); out+=struct.pack('>H',len(ent))
    for tag,typ,cnt,val in ent:
        if tag==258: out+=struct.pack('>HHII',tag,typ,cnt,bps)
        elif tag==273: out+=struct.pack('>HHII',tag,typ,cnt,8)
        elif typ==3: out+=struct.pack('>HHIHH',tag,typ,cnt,val,0)
        else: out+=struct.pack('>HHII',tag,typ,cnt,val)
    out+=struct.pack('>I',0)
    return out[:4]+struct.pack('>I',ifd)+out[8:]
open('/tmp/retro/i_be.tif','wb').write(be_tiff(rgb))
ok1=conv('/tmp/retro/i_be.tif','/tmp/retro/i_be.png'); check('tiff import big-endian', ok1 and eq(Image.open('/tmp/retro/i_be.png'),rgb,'RGB'))
# ---- PNM
for ext,im,mode in (('ppm',rgb,'RGB'),('pgm',gray,'L'),('pbm',gray.convert('1'),'L'),('pam',rgba,'RGBA'),('pnm',rgb,'RGB')):
    p=f'/tmp/retro/p_in.{ext}'
    if ext=='pam':   # Pillow has no PAM writer: made by hand
        open(p,'wb').write(b'P7\nWIDTH %d\nHEIGHT %d\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n'%im.size+bytes(v for px in im.getdata() for v in px))
    else: im.save(p)
    ok1=conv(p,f'/tmp/retro/p_in_{ext}.png'); back=Image.open(f'/tmp/retro/p_in_{ext}.png') if ok1 else None
    check(f'pnm import .{ext}', ok1 and eq(back,im,mode))
    src={'ppm':'m_rgb','pgm':'m_gray','pbm':'m_gray','pam':'m_rgba','pnm':'m_rgb'}[ext]
    ok2=conv(f'/tmp/retro/{src}.png',f'/tmp/retro/p_out.{ext}')
    if ext=='pam':
        d=open('/tmp/retro/p_out.pam','rb').read(); hdr,_,body=d.partition(b'ENDHDR\n')
        check('pnm export .pam (header and RGBA bytes)', ok2 and b'WIDTH 29' in hdr and b'DEPTH 4' in hdr and body==bytes(v for px in rgba.getdata() for v in px)); continue
    try:
        t=Image.open(f'/tmp/retro/p_out.{ext}'); t.load()
        ref={'ppm':rgb,'pgm':gray,'pbm':gray.point(lambda v:0 if v<128 else 255).convert('1'),'pam':rgba,'pnm':rgb}[ext]
        mm={'ppm':'RGB','pgm':'L','pbm':'L','pam':'RGBA','pnm':'RGB'}[ext]
        good = ok2 and eq(t,ref,mm) if ext!='pgm' else ok2 and max(abs(a-b) for a,b in zip(t.convert('L').getdata(),gray.getdata()))<=1
        check(f'pnm export .{ext}', good)
    except Exception as e: check(f'pnm export .{ext} ({e})',False)
# plain (ASCII) P3 / P2 / P1 files by hand
open('/tmp/retro/a.ppm','w').write('P3\n# c\n3 2\n255\n255 0 0  0 255 0  0 0 255\n10 20 30  40 50 60  70 80 90\n'); conv('/tmp/retro/a.ppm','/tmp/retro/a.png')
check('pnm import ASCII P3', list(Image.open('/tmp/retro/a.png').convert('RGB').getdata())==[(255,0,0),(0,255,0),(0,0,255),(10,20,30),(40,50,60),(70,80,90)])
# ---- farbfeld (no Pillow codec: reference written here)
def ff_write(im): 
    w,h=im.size; return b'farbfeld'+struct.pack('>II',w,h)+b''.join(struct.pack('>HHHH',*[v*257 for v in px]) for px in im.getdata())
open('/tmp/retro/f_in.ff','wb').write(ff_write(rgba)); conv('/tmp/retro/f_in.ff','/tmp/retro/f_in.png'); check('farbfeld import', eq(Image.open('/tmp/retro/f_in.png'),rgba,'RGBA'))
conv('/tmp/retro/m_rgba.png','/tmp/retro/f_out.ff'); check('farbfeld export (bytes equal to the reference writer)', open('/tmp/retro/f_out.ff','rb').read()==ff_write(rgba))
# ---- XBM / XPM
# XBM: by the format's definition (least significant bit = leftmost pixel, 1 = black = foreground). (Pillow reads the bits the other way round.)
open('/tmp/retro/x_in.xbm','w').write('#define t_width 10\n#define t_height 2\nstatic unsigned char t_bits[] = {\n   0x01, 0x02, 0x80, 0x03 };\n')
conv('/tmp/retro/x_in.xbm','/tmp/retro/x_in.png'); xi=Image.open('/tmp/retro/x_in.png').convert('L')
black=lambda x,y: xi.getpixel((x,y))<128
check('xbm import (bit 0 of the first byte is the leftmost pixel; 1 = black)', xi.size==(10,2) and black(0,0) and not any(black(x,0) for x in range(1,8)) and black(9,0) and not black(8,0) and black(7,1) and black(8,1) and black(9,1) and not black(6,1))
t=Image.new('L',(10,2),255)
for x,y in ((0,0),(9,0),(7,1),(8,1),(9,1)): t.putpixel((x,y),0)
t.save('/tmp/retro/x_src.png'); conv('/tmp/retro/x_src.png','/tmp/retro/x_out.xbm')
txt=open('/tmp/retro/x_out.xbm').read(); import re
vals=[int(v,16) for v in re.findall(r'0x([0-9a-fA-F]{2})',txt)]
check('xbm export (header and bytes: %s)'%vals, '_width 10' in txt and '_height 2' in txt and vals==[0x01,0x02,0x80,0x03])
small=pal.resize((20,12),Image.NEAREST); small.save('/tmp/retro/s.png')
conv('/tmp/retro/s.png','/tmp/retro/x_out.xpm'); t=Image.open('/tmp/retro/x_out.xpm'); t.load(); check('xpm export (Pillow reads it)', eq(t,small,'RGB'))
conv('/tmp/retro/x_out.xpm','/tmp/retro/x_back.png'); check('xpm round trip (import of our own export)', eq(Image.open('/tmp/retro/x_back.png'),small,'RGB'))
# ---- PSD
rgb.save('/tmp/retro/q_in.psd') if False else None
conv('/tmp/retro/m_rgb.png','/tmp/retro/q_out.psd'); t=Image.open('/tmp/retro/q_out.psd'); t.load(); check('psd export RGB (Pillow reads it)', eq(t,rgb,'RGB'))
conv('/tmp/retro/m_rgba.png','/tmp/retro/q2_out.psd'); t=Image.open('/tmp/retro/q2_out.psd'); t.load(); check('psd export RGBA (Pillow reads it)', eq(t,rgba,'RGBA'))
conv('/tmp/retro/q_out.psd','/tmp/retro/q_back.png'); check('psd import (our own export)', eq(Image.open('/tmp/retro/q_back.png'),rgb,'RGB'))
# a PSD with RLE compression, grey and RGB, made by hand: header + sections + packbits rows
def psd_rle(im,mode):
    w,h=im.size; ch=len(mode); planes=[[px[c] if ch>1 else px for px in im.getdata()] for c in range(ch)]
    rows=[];
    for p in planes:
        for y in range(h):
            row=bytes(p[y*w:(y+1)*w]); out=b''
            i=0
            while i<len(row): out+=bytes([0])+row[i:i+1]; i+=1   # literal runs of 1 (valid PackBits)
            rows.append(out)
    head=b'8BPS'+struct.pack('>H',1)+bytes(6)+struct.pack('>HIIHH',ch,h,w,8,3 if ch>1 else 1)+struct.pack('>III',0,0,0)+struct.pack('>H',1)
    return head+b''.join(struct.pack('>H',len(r)) for r in rows)+b''.join(rows)
open('/tmp/retro/q_rle.psd','wb').write(psd_rle(rgb,'RGB')); conv('/tmp/retro/q_rle.psd','/tmp/retro/q_rle.png'); check('psd import RLE RGB', eq(Image.open('/tmp/retro/q_rle.png'),rgb,'RGB'))
# ---- RAW
rgb.save('/tmp/retro/r_pix.png')
open('/tmp/retro/photo_37x23.rgb','wb').write(bytes(v for px in rgb.getdata() for v in px)); conv_named('/tmp/retro/photo_37x23.rgb','/tmp/retro/r1.png'); check('raw .rgb import (size from the name)', eq(Image.open('/tmp/retro/r1.png'),rgb,'RGB'))
open('/tmp/retro/pic_29x17.rgba','wb').write(bytes(v for px in rgba.getdata() for v in px)); conv_named('/tmp/retro/pic_29x17.rgba','/tmp/retro/r2.png'); check('raw .rgba import', eq(Image.open('/tmp/retro/r2.png'),rgba,'RGBA'))
open('/tmp/retro/g_31x13.gray','wb').write(bytes(gray.getdata())); conv_named('/tmp/retro/g_31x13.gray','/tmp/retro/r3.png'); check('raw .gray import', eq(Image.open('/tmp/retro/r3.png'),gray,'L'))
sq=rnd(16,16); open('/tmp/retro/square.rgb','wb').write(bytes(v for px in sq.getdata() for v in px)); conv_named('/tmp/retro/square.rgb','/tmp/retro/r4.png'); check('raw import of a square without a size in the name', eq(Image.open('/tmp/retro/r4.png'),sq,'RGB'))
open('/tmp/retro/photo.rgb','wb').write(open('/tmp/retro/photo_37x23.rgb','rb').read())
check('raw import without any size: refused', not conv_named('/tmp/retro/photo.rgb','/tmp/retro/nope.png'))
conv('/tmp/retro/m_rgb.png','/tmp/retro/o.rgb'); check('raw .rgb export', open('/tmp/retro/o.rgb','rb').read()==bytes(v for px in rgb.getdata() for v in px))
conv('/tmp/retro/m_rgba.png','/tmp/retro/o.rgba'); check('raw .rgba export', open('/tmp/retro/o.rgba','rb').read()==bytes(v for px in rgba.getdata() for v in px))
conv('/tmp/retro/m_gray.png','/tmp/retro/o.gray'); check('raw .gray export', open('/tmp/retro/o.gray','rb').read()==bytes(gray.getdata()))
print('ALL PASSED' if ok else 'FAILURES'); sys.exit(0 if ok else 1)
