import struct, sys
from PIL import Image
def load(path, pal_first=True):
    d=open(path,'rb').read()
    assert d[:8]==b'LUK_TIMG'
    _,w,h,fmt,ncol,size=struct.unpack_from('<IIIIII',d,8)
    body=d[32:32+size]
    bpp = 4 if ncol<=16 else 8
    palsz = (16 if bpp==4 else 256)*4
    if pal_first: pal=body[:palsz]; px=body[palsz:]
    else: px=body[:-palsz]; pal=body[-palsz:]
    cols=[tuple(pal[i*4:i*4+4]) for i in range(palsz//4)]
    im=Image.new('RGBA',(w,h))
    out=[]
    for i in range(w*h):
        if bpp==8: idx=px[i]
        else:
            b=px[i>>1]; idx=(b&15) if (i&1)==0 else (b>>4)
        out.append(cols[idx])
    im.putdata(out)
    return im,(w,h,fmt,ncol,size,bpp),cols[:4]
if __name__=='__main__':
    im,info,c=load(sys.argv[1], sys.argv[3]=='1' if len(sys.argv)>3 else True)
    print(info,c); im.save(sys.argv[2])
