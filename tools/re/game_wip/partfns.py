import sys,os
os.environ.setdefault('COROPATA_EXE','/tmp/claude-0/s/331336060302/scratchpad/src_pc/COROPATA/coropata.exe')
sys.path.insert(0,'/home/user/coropata_port/tools/re')
from partrec import Rec
import d, rx
out=[]
for t in range(80):
    r=Rec(); e=r.e
    desc=0x49a4f8+t*0x2c
    task=e.rd32(desc)
    obj=e.malloc(0x400)
    try:
        e.call(task,[obj])
        f0=e.rd32(obj+0x34); cb=e.rd32(obj+0x5c)
        if cb: e.call(cb,[obj,0x100000,0x100000,0,0x20])
        print(t, 'task',hex(task),'edit34',hex(f0),'cb',hex(cb),'run34',hex(e.rd32(obj+0x34)),'p60',hex(e.rd32(obj+0x60)),'r64',hex(e.rd32(obj+0x64)), 'type50', e.rd32(obj+0x50))
    except Exception as ex:
        print(t,'ERR',ex)
