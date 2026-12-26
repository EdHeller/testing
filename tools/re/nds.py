import struct, sys, os
def parse(path):
    d=open(path,'rb').read()
    title=d[0:12]; code=d[12:16]
    fnt_off,fnt_sz,fat_off,fat_sz=struct.unpack_from('<IIII',d,0x40)
    arm9=struct.unpack_from('<IIII',d,0x20); arm7=struct.unpack_from('<IIII',d,0x30)
    ovt9=struct.unpack_from('<II',d,0x50)
    fat=[struct.unpack_from('<II',d,fat_off+i*8) for i in range(fat_sz//8)]
    files={}
    def walk(dirid,prefix):
        off,first,_=struct.unpack_from('<IHH',d,fnt_off+(dirid&0xfff)*8)
        p=fnt_off+off; fid=first
        while True:
            l=d[p]; p+=1
            if l==0: break
            name=d[p:p+(l&0x7f)].decode('latin1'); p+=l&0x7f
            if l&0x80:
                sub=struct.unpack_from('<H',d,p)[0]; p+=2
                walk(sub,prefix+name+'/')
            else:
                files[prefix+name]=fid; fid+=1
    walk(0xf000,'')
    return d,title,code,arm9,arm7,ovt9,fat,files
if __name__=='__main__':
    d,title,code,arm9,arm7,ovt9,fat,files=parse(sys.argv[1])
    print(title,code,'arm9',[hex(x) for x in arm9],'ovt',ovt9, len(files))
    if len(sys.argv)>2:
        out=sys.argv[2]
        for n,fid in files.items():
            s,e=fat[fid]; p=os.path.join(out,'fs',n); os.makedirs(os.path.dirname(p),exist_ok=True); open(p,'wb').write(d[s:e])
        open(os.path.join(out,'arm9.bin'),'wb').write(d[arm9[0]:arm9[0]+arm9[3]])
        # overlays
        o,sz=ovt9
        for i in range(sz//32):
            ov=struct.unpack_from('<8I',d,o+i*32)
            s,e=fat[ov[6]]; open(os.path.join(out,'ov9_%02d_%08x.bin'%(ov[0],ov[1])),'wb').write(d[s:e])
    for n in list(files)[:400]: print(n, fat[files[n]][1]-fat[files[n]][0])
