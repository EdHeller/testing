import sys, struct, json
sys.path.insert(0, __import__('os').path.dirname(__file__))
from emu import *
from unicorn.x86_const import *
import rx

CREATE_BODY=0x44dd50; CREATE_SHAPE=0x44bbb0; CREATE_JOINT=0x44dfc0; SET_MASS_SHAPES=0x44bd00; SET_XFORM=0x44bf90
DESTROY_BODY=0x44de10
def s32(v): return v-(1<<32) if v&0x80000000 else v

class Rec:
    def __init__(self):
        e=Emu(); e.run_static_inits(); self.e=e
        e.call(0x405d50)  # create world
        self.world=e.rd32(0x4b153c)
        self.log=[]
        uc=e.uc
        def entry(addr, fn):
            def h(uc,a,s,ud):
                if a==addr: fn()
            uc.hook_add(UC_HOOK_CODE,h,begin=addr,end=addr)
        def sp(i): return e.rd32(uc.reg_read(UC_X86_REG_ESP)+4+4*i)
        def ecx(): return uc.reg_read(UC_X86_REG_ECX)
        entry(CREATE_BODY, lambda: self.log.append(('body', ecx(), self.rdmem(sp(0),0x40))))
        entry(CREATE_SHAPE, lambda: self.log.append(('shape', ecx(), self.rdmem(sp(0),0xa0))))
        entry(CREATE_JOINT, lambda: self.log.append(('joint', ecx(), self.rdmem(sp(0),0x80))))
        entry(SET_MASS_SHAPES, lambda: self.log.append(('massFromShapes', ecx())))
        entry(SET_XFORM, lambda: self.log.append(('setXForm', ecx(), self.rdmem(sp(0),8), s32(sp(1)))))
        entry(DESTROY_BODY, lambda: self.log.append(('destroyBody', ecx(), sp(0))))
        # sprite/graphics stubs: return dummy objects
        self.dummy=e.malloc(0x4000)
        for a,pop in [(0x466570,0),(0x466670,0),(0x466630,0)]:
            e.hook_func(a, lambda em,pop=pop: (self.dummy,0))
    def rdmem(self,a,n):
        return list(struct.unpack('<%di'%(n//4), bytes(self.e.uc.mem_read(a,n))))
    def make(self, t, x, y, ang, param):
        e=self.e
        desc=0x49a4f8+t*0x2c
        task=e.rd32(desc)
        obj=e.malloc(0x400)
        self.log=[]
        e.call(task,[obj])
        cb=e.rd32(obj+0x5c)
        if not cb: return obj,None
        e.call(cb,[obj,x,y,ang,param])
        return obj,self.log
