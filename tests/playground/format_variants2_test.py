#!/usr/bin/env python3
"""Harder variants of PNG and BMP that Pillow cannot write, built by hand here (Adam7 interlacing, 16-bit RGB(A), 2/4-bit depths, tRNS
colour keys, RLE4/RLE8 BMPs, 16-bit 555/565 BMPs, bitfield 32-bit, top-down, V4/V5 headers), read by LibreSprite and compared with what
Pillow decodes from the same file. usage: WASM=... DATA=... python3 format_variants2_test.py"""
import os, sys, struct, zlib
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'format_variants_test.py')).read().split('cases=[]')[0])

def chunk(t,d): return struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d)&0xffffffff)
def png(w,h,ctype,depth,rows,plte=None,trns=None,interlace=False):
    """rows: list of raw (unfiltered) scanline byte strings; with interlace they are produced from a full-size row list by pass"""
    bpp=max(1,{0:1,2:3,3:1,4:2,6:4}[ctype]*depth//8)
    def filt(rs):
        out=b''; prev=bytes(len(rs[0])) if rs else b''
        for i,r in enumerate(rs):
            ft=i%5   # exercise every filter type
            if ft==0: f=r
            elif ft==1: f=bytes((r[j]-(r[j-bpp] if j>=bpp else 0))&255 for j in range(len(r)))
            elif ft==2: f=bytes((r[j]-prev[j])&255 for j in range(len(r)))
            elif ft==3: f=bytes((r[j]-(((r[j-bpp] if j>=bpp else 0)+prev[j])>>1))&255 for j in range(len(r)))
            else:
                def pa(a,b,c):
                    p=a+b-c; pa_,pb,pc=abs(p-a),abs(p-b),abs(p-c)
                    return a if pa_<=pb and pa_<=pc else (b if pb<=pc else c)
                f=bytes((r[j]-pa(r[j-bpp] if j>=bpp else 0,prev[j],prev[j-bpp] if j>=bpp else 0))&255 for j in range(len(r)))
            out+=bytes([ft])+f; prev=r
        return out
    data=filt(rows) if not interlace else b''.join(interlace)
    d=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,depth,ctype,0,0,1 if interlace else 0))
    if plte: d+=chunk(b'PLTE',plte)
    if trns: d+=chunk(b'tRNS',trns)
    return d+chunk(b'IDAT',zlib.compress(data))+chunk(b'IEND',b'')
def pack(vals,depth,samples):
    """pack a row of sample values (list of ints) at `depth` bits"""
    if depth==8: return bytes(vals)
    if depth==16: return b''.join(struct.pack('>H',v) for v in vals)
    bits=''.join(format(v,'0%db'%depth) for v in vals); bits+='0'*(-len(bits)%8)
    return bytes(int(bits[i:i+8],2) for i in range(0,len(bits),8))
rnd=random.Random(5)
def sample_rows(w,h,ch,depth): return [[rnd.randrange(1<<depth) for _ in range(w*ch)] for _ in range(h)]
def adam7(w,h,ch,depth,full):
    passes=[(0,0,8,8),(4,0,8,8),(0,4,4,8),(2,0,4,4),(0,2,2,4),(1,0,2,2),(0,1,1,2)]
    bpp=max(1,ch*depth//8); chunks=[]
    for x0,y0,dx,dy in passes:
        xs=list(range(x0,w,dx)); ys=list(range(y0,h,dy))
        if not xs or not ys: continue
        rows=[pack([v for x in xs for v in full[y][x*ch:(x+1)*ch]],depth,ch) for y in ys]
        # (filter 0 only inside the interlaced passes)
        chunks.append(b''.join(b'\0'+r for r in rows))
    return chunks
T='/tmp/retro/var2'; os.makedirs(T,exist_ok=True)
cases=[]
def addraw(name,data,ext='png',tol=0): p=f'{T}/{name}.{ext}'; open(p,'wb').write(data); cases.append((name,p,tol))
W_,H_=37,29   # odd sizes so that the passes and padding bits are exercised
for ct,depth,ch,nm in [(0,1,1,'gray1'),(0,2,1,'gray2'),(0,4,1,'gray4'),(0,8,1,'gray8'),(0,16,1,'gray16'),(2,8,3,'rgb8'),(2,16,3,'rgb16'),(4,8,2,'graya8'),(4,16,2,'graya16'),(6,8,4,'rgba8'),(6,16,4,'rgba16'),(3,1,1,'pal1'),(3,2,1,'pal2'),(3,4,1,'pal4'),(3,8,1,'pal8')]:
    full=sample_rows(W_,H_,ch,depth)
    plte=bytes(rnd.randrange(256) for _ in range(3*(1<<depth))) if ct==3 else None
    rows=[pack(r,depth,ch) for r in full]
    addraw(f'png_{nm}',png(W_,H_,ct,depth,rows,plte))
    addraw(f'png_{nm}_adam7',png(W_,H_,ct,depth,None,plte,interlace=adam7(W_,H_,ch,depth,full)))
# colour keys
full=sample_rows(W_,H_,1,8); full=[[v%4 for v in r] for r in full]
addraw('png_gray_trns',png(W_,H_,0,8,[pack(r,8,1) for r in full],trns=struct.pack('>H',2)))
full=[[ (v%2)*200 for v in rnd.choices(range(2),k=W_*3)] for _ in range(H_)]
addraw('png_rgb_trns',png(W_,H_,2,8,[pack(r,8,3) for r in full],trns=struct.pack('>HHH',200,0,200)))
pl=bytes(rnd.randrange(256) for _ in range(3*16)); full=sample_rows(W_,H_,1,4)
addraw('png_pal_trns_partial',png(W_,H_,3,4,[pack(r,4,1) for r in full],pl,trns=bytes([0,40,80,120,255,255])))
# ---- BMP ----
def bmp(w,h,bpp,pix,palette=b'',comp=0,hdr=40,masks=None,topdown=False,colors=0):
    rowb=((w*bpp+31)//32)*4
    if comp in (0,3): body=b''
    off=14+hdr+len(palette)+(12 if (hdr==40 and masks) else 0)
    hd=struct.pack('<IiiHHIIiiII',hdr,w,-h if topdown else h,1,bpp,comp,len(pix),2835,2835,colors,0)
    if hdr>40: hd+=struct.pack('<IIII',*(masks or (0,0,0,0)))+bytes(hdr-56)
    elif masks: hd+=struct.pack('<III',*masks[:3])
    return b'BM'+struct.pack('<IHHI',off+len(pix),0,0,off)+hd+palette+pix
def rows_to_bmp(rows,topdown=False): return b''.join(rows if topdown else rows[::-1])
def padrow(b,w_bits): return b+bytes(((w_bits+31)//32*4)-len(b))
pal=bytes(v for i in range(256) for v in (i,(i*3)&255,(255-i),0))
w,h=33,21
g=[[ (x*7+y*13)%251 for x in range(w)] for y in range(h)]
addraw('bmp_8_pal',bmp(w,h,8,rows_to_bmp([padrow(bytes(r),w*8) for r in g]),pal,colors=256),'bmp')
addraw('bmp_8_topdown',bmp(w,h,8,rows_to_bmp([padrow(bytes(r),w*8) for r in g],True),pal,colors=256,topdown=True),'bmp')
g4=[[ (x+y)%16 for x in range(w)] for y in range(h)]
addraw('bmp_4_pal',bmp(w,h,4,rows_to_bmp([padrow(pack(r,4,1),w*4) for r in g4]),pal[:64],colors=16),'bmp')
g1=[[ (x//3+y)%2 for x in range(w)] for y in range(h)]
addraw('bmp_1_pal',bmp(w,h,1,rows_to_bmp([padrow(pack(r,1,1),w) for r in g1]),bytes([200,10,10,0,10,200,10,0]),colors=2),'bmp')
def rle8(rows):
    out=b''
    for r in reversed(rows):
        i=0
        while i<len(r):
            run=1
            while i+run<len(r) and r[i+run]==r[i] and run<255: run+=1
            if run>1: out+=bytes([run,r[i]]); i+=run
            else:
                n=min(len(r)-i,3) # absolute mode needs >=3
                if n>=3:
                    out+=bytes([0,n])+bytes(r[i:i+n])+(b'\0' if n%2 else b''); i+=n
                else: out+=bytes([1,r[i]]); i+=1
        out+=b'\0\0'
    return out+b'\0\1'
rg=[[ (x//4+y)%32 if (y%2) else (x*5+y)%200 for x in range(w)] for y in range(h)]
addraw('bmp_rle8',bmp(w,h,8,rle8(rg),pal,comp=1,colors=256),'bmp')
def rle4(rows):
    out=b''
    for r in reversed(rows):
        i=0
        while i<len(r):
            run=1
            while i+run<len(r) and r[i+run]==r[i] and run<255: run+=1
            if run>1: out+=bytes([run,(r[i]<<4)|r[i]]); i+=run
            else:
                out+=bytes([1,r[i]<<4]); i+=1
        out+=b'\0\0'
    return out+b'\0\1'
r4=[[ (x//3+y)%16 for x in range(w)] for y in range(h)]
addraw('bmp_rle4',bmp(w,h,4,rle4(r4),pal[:64],comp=2,colors=16),'bmp')
def rgb16(fmt):
    rows=[]
    for y in range(h):
        px=[]
        for x in range(w):
            r_,g_,b_=(x*8)%32,(y*11)%(64 if fmt==565 else 32),((x+y)*3)%32
            px.append((r_<<11|g_<<5|b_) if fmt==565 else (r_<<10|g_<<5|b_))
        rows.append(padrow(b''.join(struct.pack('<H',p) for p in px),w*16))
    return rows_to_bmp(rows)
addraw('bmp_16_555',bmp(w,h,16,rgb16(555)),'bmp')
addraw('bmp_16_565_bitfields',bmp(w,h,16,rgb16(565),comp=3,masks=(0xf800,0x07e0,0x001f)),'bmp')
rows32=[b''.join(struct.pack('<I',(((x*8)&255)<<16)|(((y*9)&255)<<8)|((x+y)&255)) for x in range(w)) for y in range(h)]
addraw('bmp_32_bitfields',bmp(w,h,32,rows_to_bmp(rows32),comp=3,masks=(0xff0000,0xff00,0xff)),'bmp')
rows24=[padrow(b''.join(bytes([(x+y)&255,(y*9)&255,(x*8)&255]) for x in range(w)),w*24) for y in range(h)]
addraw('bmp_24_v4',bmp(w,h,24,rows_to_bmp(rows24),hdr=108),'bmp')
addraw('bmp_24_v5',bmp(w,h,24,rows_to_bmp(rows24),hdr=124),'bmp')
addraw('bmp_24_topdown',bmp(w,h,24,rows_to_bmp(rows24,True),topdown=True),'bmp')
for name,path,tol in cases:
    try: ref=Image.open(path); ref.load(); refa=rgba(ref)
    except Exception as e: print('SKIP',name,'(Pillow cannot read it:',e,')'); continue
    outs=run(path)
    if not outs: check(f'{name}: LibreSprite reads it',False); continue
    got=rgba(Image.open(outs[0]))
    if '16' in name and name.startswith('png_'):   # LibreSprite keeps 8 bits: compare with Pillow's value shifted down
        a=np.array(Image.open(path)); 
        if a.dtype==np.uint16 or ref.mode.startswith('I'):
            if a.ndim==2: a8=(a.astype(int)>>8); refa=np.dstack([a8,a8,a8,np.full(a8.shape,255)])
    d=np.abs(got-refa)[...,:3].max() if got.shape==refa.shape else -1
    tol_=1 if '16' in name else tol   # 16 -> 8 bit may round differently by one
    check(f'{name}: pixels equal to Pillow\'s (max diff {d})',same(got,refa,tol_))
print('ALL PASSED' if ok else 'FAILURES'); sys.exit(0 if ok else 1)
