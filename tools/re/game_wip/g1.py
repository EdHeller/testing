import sys,os,struct
os.environ.setdefault('COROPATA_EXE','/tmp/claude-0/s/331336060302/scratchpad/src_pc/COROPATA/coropata.exe')
sys.path.insert(0,'/home/user/coropata_port/tools/golden')
import b2exe
from b2exe import *
from emu import Emu
from unicorn.x86_const import *
from unicorn import UC_HOOK_CODE
STAGE_DIR='/tmp/claude-0/s/331336060302/scratchpad/extracted_pc/00/data/stage/'

class GExe(Exe):
    def __init__(self):
        e = self.e = Emu()
        e.run_static_inits()
        e.call(0x466520); e.call(0x461aa0)
        self.dummy = e.malloc(0x4000)
        e.call(TASK_INIT); e.call(RECORD_RESET); e.call(GAME_CREATE_WORLD)
        self.world = e.rd32(WORLD_PTR); self.ground = e.rd32(self.world + W_GROUND)
        self.listener='game'; self.scratch=e.malloc(0x400); self.rec=None
        self.unknown=set()
        STUB=[0x461380,0x45b950,0x470500,0x470710,0x470750,0x4704e0]   # renderer
        for a in STUB: e.hook_func(a, lambda em:(0,0))
def bt(e):
    ebp=e.uc.reg_read(UC_X86_REG_EBP)
    for k in range(12):
        try:
            ret=e.rd32(ebp+4); print('  ret',hex(ret)); ebp=e.rd32(ebp)
        except Exception: break
if __name__=='__main__':
    n=int(sys.argv[1]); steps=int(sys.argv[2]) if len(sys.argv)>2 else 60
    x=GExe(); e=x.e
    objs=load_stage(STAGE_DIR+'stagedata%03d.dat'%n)
    raw=open(STAGE_DIR+'stagedata%03d.dat'%n,'rb').read(); ii=struct.unpack_from('<I',raw,0)[0]
    mood,energy=struct.unpack_from('<II',raw,0x20+ii*4)
    e.uc.mem_write(0x4b170c,struct.pack('<H',mood&0xffff)); e.uc.mem_write(0x4b16ec,struct.pack('<H',energy&0xffff))
    print('mood',mood,'energy',energy)
    order,failed=spawn_stage(x,objs)
    print('failed',failed)
    e.uc.mem_write(0x4bc528, struct.pack('<H',n))
    e.wr32(0x4b19dc,4)
    e.call(0x436a90)
    for i in range(steps):
        try:
            e.call(0x405f80, maxins=0)
            c=e.call(e.rd32(0x49b310+4*n))
            e.call(0x45be90, maxins=0)
        except Exception as ex:
            print('step',i,'ERR',ex,hex(e.uc.reg_read(UC_X86_REG_EIP))); bt(e); break
        cnt=[struct.unpack('<h',bytes(e.uc.mem_read(0x4bc3c0+2*k,2)))[0] for k in range(16)]
        print(i, 'clear',c, 'cnt',cnt, 'bodies', len(x.bodies()), 'hima', e.rds32(0x4babb0)/4096, e.rds32(0x4babb4)/4096)
