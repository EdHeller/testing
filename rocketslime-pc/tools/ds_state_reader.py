import struct
class DS:
    def __init__(self,path):
        raw=open(path,"rb").read()
        if raw[:7]==b"DeSmuME":
            import zlib; raw=zlib.decompressobj(15).decompress(raw[32:])
        self.raw=raw
        def sec(tag):
            o=raw.find(tag+b"\x01\x00\x00\x00",0x80c000)
            assert o>0,tag
            sz=struct.unpack("<I",raw[o+8:o+12])[0]; return raw[o+12:o+12+sz]
        self.reg=sec(b"9REG"); self.pal=sec(b"VMEM"); self.oam=sec(b"OAMS"); self.vram=sec(b"LCDM")
        self.ram=raw[0xc6a0:0xc6a0+0x400000]
    def r16(self,sub,off): b=0x1000 if sub else 0; return struct.unpack("<H",self.reg[b+off:b+off+2])[0]
    def r32(self,sub,off): b=0x1000 if sub else 0; return struct.unpack("<I",self.reg[b+off:b+off+4])[0]
    def vramcnt(self): return [self.reg[0x240+i] for i in range(7)]+[self.reg[0x248],self.reg[0x249]]
    # linear offsets of banks in lcdm
    BANK=[(0,0x20000),(0x20000,0x20000),(0x40000,0x20000),(0x60000,0x20000),(0x80000,0x10000),(0x90000,0x4000),(0x94000,0x4000),(0x98000,0x8000),(0xA0000,0x4000)]
    def bgmem(self,sub):
        """-> bytearray of the engine's BG VRAM view (0x80000 main / 0x20000 sub), unmapped = 0"""
        cnt=self.vramcnt(); size=0x20000 if sub else 0x80000
        mem=bytearray(size)
        for i,(o,l) in enumerate(self.BANK):
            c=cnt[i]
            if not c&0x80: continue
            mst=c&7; ofs=(c>>3)&3; data=self.vram[o:o+l]
            base=None
            if not sub:
                if i<=3 and mst==1: base=0x20000*ofs
                elif i==4 and mst==1: base=0
                elif i in(5,6) and mst==1: base=0x4000*(ofs&1)+0x10000*(ofs>>1)
            else:
                if i==2 and mst==4: base=0
                elif i==7 and mst==1: base=0
                elif i==8 and mst==1: base=0x8000
            if base is not None: mem[base:base+l]=data
        return mem
    def palette(self,sub,obj=False):
        o=(0x400 if sub else 0)+(0x200 if obj else 0); p=self.pal[o:o+0x200]
        return [(((v:=struct.unpack("<H",p[i:i+2])[0])&31)<<3,((v>>5)&31)<<3,((v>>10)&31)<<3) for i in range(0,0x200,2)]


def objmem(s, sub):
    cnt=s.vramcnt(); size=0x20000 if sub else 0x40000
    mem=bytearray(size)
    for i,(o,l) in enumerate(DS.BANK):
        c=cnt[i]
        if not c&0x80: continue
        mst=c&7; ofs=(c>>3)&3; data=s.vram[o:o+l]; base=None
        if not sub:
            if i in (0,1) and mst==2: base=0x20000*(ofs&1)
            elif i==4 and mst==2: base=0
            elif i in (5,6) and mst==2: base=0x4000*(ofs&1)+0x10000*(ofs>>1)
        else:
            if i==3 and mst==4: base=0
            elif i==8 and mst==2: base=0
        if base is not None and base+l<=size: mem[base:base+l]=data
    return bytes(mem)


def oam_entries(s, sub):
    o=s.oam[0x400 if sub else 0:(0x400 if sub else 0)+0x400]
    ents=[struct.unpack("<3H",o[k:k+6]) for k in range(0,0x400,8)]
    mats=[struct.unpack("<4h",bytes(o[g*32+6:g*32+8]+o[g*32+14:g*32+16]+o[g*32+22:g*32+24]+o[g*32+30:g*32+32])) for g in range(32)]
    return ents,mats
