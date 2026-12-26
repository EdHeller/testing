import sys; sys.argv=[sys.argv[0]]+sys.argv[1:]
from g1 import *
n=int(sys.argv[1])
x=GExe(); e=x.e
objs=load_stage(STAGE_DIR+'stagedata%03d.dat'%n)
raw=open(STAGE_DIR+'stagedata%03d.dat'%n,'rb').read(); ii=struct.unpack_from('<I',raw,0)[0]
mood,energy=struct.unpack_from('<II',raw,0x20+ii*4)
e.uc.mem_write(0x4b170c,struct.pack('<H',mood&0xffff)); e.uc.mem_write(0x4b16ec,struct.pack('<H',energy&0xffff))
order,failed=spawn_stage(x,objs)
log=[]
def h(uc,a,s,u):
    if a==0x45bf0c:
        t=e.rd32(uc.reg_read(UC_X86_REG_ESP))
        log.append((t, e.rd32(t+0x2c), e.rd32(t+0x50) if e.rd32(t+0x34)!=0x441330 else 'mgr', hex(e.rd32(t+0x34))))
e.uc.hook_add(UC_HOOK_CODE,h,begin=0x45bf0c,end=0x45bf0c)
e.call(0x45be90, maxins=0)
print('file types', [o['type'] for o in objs])
print('spawn order', order)
for l in log: print(hex(l[0]), hex(l[1]), l[2], l[3])
