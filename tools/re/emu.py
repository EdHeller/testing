# Unicorn harness that loads coropata.exe and lets us call its functions directly.
import struct, sys
sys.path.insert(0, __import__('os').path.dirname(__file__))
import pefile
from unicorn import *
from unicorn.x86_const import *
import os
EXE=os.environ.get('COROPATA_EXE',__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', 'gamedata/coropata.exe'))
IB=0x400000
STACK=0x00200000; STACK_SZ=0x00100000
HEAP=0x10000000; HEAP_SZ=0x08000000
STUBS=0x0f000000
TEB=0x0e000000
GDT=0x0e100000
RET_MAGIC=0x0f0ffff0

class Emu:
    def __init__(self):
        pe=pefile.PE(EXE)
        self.pe=pe
        uc=Uc(UC_ARCH_X86, UC_MODE_32)
        self.uc=uc
        size=(pe.OPTIONAL_HEADER.SizeOfImage+0xfff)&~0xfff
        uc.mem_map(IB,size)
        uc.mem_write(IB, pe.get_memory_mapped_image()[:size])
        uc.mem_map(STACK,STACK_SZ); uc.mem_map(HEAP,HEAP_SZ); uc.mem_map(STUBS,0x100000)
        uc.mem_map(TEB,0x10000); uc.mem_map(GDT,0x1000)
        self.heap_ptr=HEAP+0x1000
        self.sizes={}
        # imports
        self.stub_names={}
        n=0
        for imp in pe.DIRECTORY_ENTRY_IMPORT:
            for f in imp.imports:
                name=(f.name or b'ord%d'%f.ordinal).decode()
                addr=STUBS+n*16; n+=1
                uc.mem_write(f.address, struct.pack('<I',addr))
                uc.mem_write(addr, b'\xc3')  # ret (we handle in hook)
                self.stub_names[addr]=name
        uc.mem_write(RET_MAGIC, b'\xf4')
        uc.hook_add(UC_HOOK_CODE, self._stub_hook, begin=STUBS, end=STUBS+0x100000-1)
        self.extra_hooks={}
        self._setup_fs()
        self.trace=None
    def _setup_fs(self):
        uc=self.uc
        # flat descriptors: index 1 code, 2 data, 3 fs(teb)
        def desc(base,limit,access,flags):
            return struct.pack('<HHBBBB', limit&0xffff, base&0xffff, (base>>16)&0xff, access, ((limit>>16)&0xf)|(flags<<4), (base>>24)&0xff)
        gdt=b'\0'*8+desc(0,0xfffff,0x9a,0xc)+desc(0,0xfffff,0x92,0xc)+desc(TEB,0xfff,0x92,0x4)
        uc.mem_write(GDT,gdt)
        uc.reg_write(UC_X86_REG_GDTR,(0,GDT,len(gdt)-1,0))
        uc.reg_write(UC_X86_REG_FS,(3<<3))
        uc.reg_write(UC_X86_REG_DS,(2<<3)); uc.reg_write(UC_X86_REG_ES,(2<<3)); uc.reg_write(UC_X86_REG_SS,(2<<3))
        uc.mem_write(TEB, struct.pack('<I',0xffffffff))
    def malloc(self,n):
        n=max(n,1); p=self.heap_ptr; self.heap_ptr=(self.heap_ptr+n+15)&~15
        import os
        g=os.environ.get('EMU_GARBAGE')
        fill=(bytes([int(g,0)&0xff])*n) if g else b'\0'*n
        self.uc.mem_write(p,fill); self.sizes[p]=n; return p
    def _arg(self,i):
        esp=self.uc.reg_read(UC_X86_REG_ESP)
        return struct.unpack('<I',self.uc.mem_read(esp+4+4*i,4))[0]
    def _stub_hook(self,uc,addr,size,ud):
        name=self.stub_names.get(addr)
        if name is None: return
        r=0
        if name in('malloc','HeapAlloc'):
            r=self.malloc(self._arg(0) if name=='malloc' else self._arg(2))
        elif name in('free','HeapFree'): r=1
        elif name=='memset':
            d,c,n=self._arg(0),self._arg(1),self._arg(2); uc.mem_write(d,bytes([c&0xff])*n); r=d
        elif name in('memcpy','memmove'):
            d,s,n=self._arg(0),self._arg(1),self._arg(2); uc.mem_write(d,bytes(uc.mem_read(s,n))); r=d
        elif name in('_callnewh','_register_onexit_function','_crt_atexit','_initialize_onexit_table','InitializeCriticalSection','InitializeCriticalSectionEx','EnterCriticalSection','LeaveCriticalSection','AcquireSRWLockExclusive','ReleaseSRWLockExclusive','WakeAllConditionVariable','OutputDebugStringW','srand','_errno','_invalid_parameter_noinfo','GetLastError','tolower','GetAsyncKeyState'): r=0
        elif name=='__stdio_common_vsprintf' or name=='__stdio_common_vfprintf': r=0
        elif name in ('_libm_sse2_sqrt_precise', '_libm_sse2_log10_precise'):
            # SSE2 CRT maths: the double argument and the result are in xmm0
            import math
            lo = uc.reg_read(UC_X86_REG_XMM0) & 0xffffffffffffffff
            v = struct.unpack('<d', struct.pack('<Q', lo))[0]
            v = math.sqrt(v) if 'sqrt' in name else math.log10(v)
            uc.reg_write(UC_X86_REG_XMM0, struct.unpack('<Q', struct.pack('<d', v))[0])
            return
        elif name=='__acrt_iob_func': r=self.malloc(64)
        elif name=='rand': r=0
        elif name=='_purecall': raise RuntimeError('purecall')
        else:
            raise RuntimeError('unhandled import %s'%name)
        uc.reg_write(UC_X86_REG_EAX,r&0xffffffff)
    def rd32(self,a): return struct.unpack('<I',self.uc.mem_read(a,4))[0]
    def rds32(self,a): return struct.unpack('<i',self.uc.mem_read(a,4))[0]
    def wr32(self,a,v): self.uc.mem_write(a,struct.pack('<I',v&0xffffffff))
    def call(self,addr,args=(),this=None,maxins=50_000_000):
        uc=self.uc
        esp=STACK+STACK_SZ-0x1000
        data=struct.pack('<I',RET_MAGIC)+b''.join(struct.pack('<I',a&0xffffffff) for a in args)
        esp-=len(data); uc.mem_write(esp,data)
        uc.reg_write(UC_X86_REG_ESP,esp); uc.reg_write(UC_X86_REG_EBP,0)
        if this is not None: uc.reg_write(UC_X86_REG_ECX,this)
        uc.emu_start(addr, RET_MAGIC, count=maxins)
        return uc.reg_read(UC_X86_REG_EAX)
    def hook_func(self, addr, fn):
        """Replace function at addr: fn(emu) -> eax; we emulate 'ret' (caller cleans or callee? caller must specify pop)"""
        def h(uc,a,s,ud):
            if a!=addr: return
            r,pop=fn(self)
            esp=uc.reg_read(UC_X86_REG_ESP)
            ret=struct.unpack('<I',uc.mem_read(esp,4))[0]
            uc.reg_write(UC_X86_REG_ESP,esp+4+pop)
            uc.reg_write(UC_X86_REG_EAX,(r or 0)&0xffffffff)
            uc.reg_write(UC_X86_REG_EIP,ret)
        self.uc.hook_add(UC_HOOK_CODE,h,begin=addr,end=addr)
    def run_static_inits(self, lo=0x401000, hi=0x404800):
        for k in range(325):
            f=self.rd32(0x47632c+4*k)
            if lo<=f<hi:
                self.call(f)

if __name__=='__main__':
    e=Emu(); e.run_static_inits()
    print('linearSlop-ish globals:', [hex(e.rd32(0x4bb0f4+4*i)) for i in range(4)])
