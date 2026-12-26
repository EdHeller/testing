import struct, sys, zlib
def read_pac(path):
    d=open(path,'rb').read()
    assert d[:8]==b'DW_PACK\0'
    _, cnt, packidx = struct.unpack_from('<III', d, 8)
    ents=[]
    base=0x14+cnt*0x120
    for i in range(cnt):
        o=0x14+i*0x120
        unk,idx,pk=struct.unpack_from('<IHH',d,o)
        name=d[o+8:o+8+264].split(b'\0')[0].decode('latin1')
        cs,us,fl,off=struct.unpack_from('<IIII',d,o+8+264)
        ents.append(dict(off=off,unk=unk,idx=idx,pack=pk,name=name,cs=cs,us=us,fl=fl,data=d[base+off:base+off+cs]))
    return packidx,ents
if __name__=='__main__':
    pi,e=read_pac(sys.argv[1])
    print(pi,len(e))
    for x in e[:int(sys.argv[2]) if len(sys.argv)>2 else 10]:
        print(x['idx'],x['pack'],x['name'],x['cs'],x['us'],x['fl'],x['unk'],x['data'][:24].hex(' '))
