"""Part of the automation pipeline (docs/PIPELINE.md). Set RSPC_WORK to the working directory (states lf/*.dst, plans, outputs) and RSPC_ROM to the ROM; run with the py-desmume venv."""
import os
def acts():
    out=[]
    for slot in range(64):
        b=0x02143b20+slot*0x11c
        typ=emu.memory.unsigned[b+0xb4]; x=struct.unpack("<i",bytes(emu.memory.unsigned[b:b+4]))[0]; y=struct.unpack("<i",bytes(emu.memory.unsigned[b+4:b+8]))[0]
        if typ: out.append((slot,typ,x//256,y//256,emu.memory.unsigned[b+0xb6]))
    return out
def b(slot=8):
    base=0x02143b20+slot*0x11c
    x,y,z=struct.unpack("<iii",bytes(emu.memory.unsigned[base:base+12]))
    return (round(x/256,1),round(y/256,1),round(z/256,1),emu.memory.unsigned[base+0xb6])
def rk(): return b(0)
def hold(*ks):
    for k in ks: emu.input.keypad_add_key(C.keymask(getattr(K,"KEY_"+k)))
def rel(*ks):
    for k in ks: emu.input.keypad_rm_key(C.keymask(getattr(K,"KEY_"+k)))
