# Emulated coropata.exe with a tiny fixed-function OpenGL recorder.
# Every glDrawElements call is captured with its fully transformed vertices
# (modelview applied), texture coords, bound texture and colour.  Use with
# python3 -I; set COROPATA_EXE to point at your own copy of the game.
import struct, math, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from emu import *
from unicorn.x86_const import *

GL_NARGS = {  # stdcall: callee pops 4*n bytes
    'glDeleteTextures':2,'glGenTextures':2,'glTexSubImage2D':9,'glFinish':0,'glTexParameteri':3,
    'glDepthFunc':1,'glClearDepth':2,'glTexEnvi':3,'glRotatef':4,'glTranslatef':3,'glTexImage2D':9,
    'glClearColor':4,'glTexCoordPointer':4,'glOrtho':12,'glLoadIdentity':0,'glBlendFunc':2,
    'glMatrixMode':1,'glDisableClientState':1,'glScissor':4,'glBindTexture':2,'glClear':1,
    'glEnableClientState':1,'glViewport':4,'glPushMatrix':0,'glDisable':1,'glScalef':3,
    'glDrawElements':4,'glLineWidth':1,'glAlphaFunc':2,'glPopMatrix':0,'glColor4f':4,'glEnable':1,
    'glVertexPointer':4,
}

def mat_mul(a, b):
    return [[sum(a[i][k]*b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]
def ident():
    return [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]

class GLEmu(Emu):
    def __init__(self):
        super().__init__()
        self.mv = ident(); self.stack = []
        self.tex = 0; self.color = (1, 1, 1, 1)
        self.vp = None; self.tp = None
        self.draws = []
        self.gl_log = False
        self.uc.hook_add(UC_HOOK_CODE, self._gl_hook, begin=STUBS, end=STUBS + 0x100000 - 1)
        # replace generic stub handler for GL names (it raises on unknown imports)
        self._orig_stub = self._stub_hook
    def _stub_hook(self, uc, addr, size, ud):
        name = self.stub_names.get(addr)
        if name in GL_NARGS: return
        return Emu._stub_hook(self, uc, addr, size, ud)
    def _f(self, i):
        return struct.unpack('<f', struct.pack('<I', self._arg(i)))[0]
    def _gl_hook(self, uc, addr, size, ud):
        name = self.stub_names.get(addr)
        if name not in GL_NARGS: return
        n = GL_NARGS[name]
        f = self._f; a = self._arg
        if name == 'glPushMatrix': self.stack.append([r[:] for r in self.mv])
        elif name == 'glPopMatrix': self.mv = self.stack.pop() if self.stack else ident()
        elif name == 'glLoadIdentity': self.mv = ident(); self.stack = []
        elif name == 'glTranslatef':
            t = ident(); t[0][3], t[1][3], t[2][3] = f(0), f(1), f(2); self.mv = mat_mul(self.mv, t)
        elif name == 'glScalef':
            t = ident(); t[0][0], t[1][1], t[2][2] = f(0), f(1), f(2); self.mv = mat_mul(self.mv, t)
        elif name == 'glRotatef':
            ang = math.radians(f(0)); x, y, z = f(1), f(2), f(3)
            assert x == 0 and y == 0, 'only z rotations expected'
            c, s = math.cos(ang), math.sin(ang)
            if z < 0: s = -s
            t = ident(); t[0][0], t[0][1], t[1][0], t[1][1] = c, -s, s, c; self.mv = mat_mul(self.mv, t)
        elif name == 'glBindTexture': self.tex = a(1)
        elif name == 'glColor4f': self.color = (f(0), f(1), f(2), f(3))
        elif name == 'glVertexPointer': self.vp = (a(0), a(1), a(2), a(3))
        elif name == 'glTexCoordPointer': self.tp = (a(0), a(1), a(2), a(3))
        elif name == 'glDrawElements':
            mode, count, typ, ptr = a(0), a(1), a(2), a(3)
            isz = {0x1401: 1, 0x1403: 2, 0x1405: 4}[typ]
            idx = [int.from_bytes(bytes(uc.mem_read(ptr + i * isz, isz)), 'little') for i in range(count)]
            verts = []; tcs = []
            for i in idx:
                vs, vt, vst, vptr = self.vp
                assert vt == 0x1406
                st = vst or 4 * vs
                v = struct.unpack('<%df' % vs, bytes(uc.mem_read(vptr + i * st, 4 * vs)))
                x, y = v[0], v[1]
                m = self.mv
                verts.append((m[0][0]*x + m[0][1]*y + m[0][3], m[1][0]*x + m[1][1]*y + m[1][3]))
                if self.tp:
                    ts, tt, tst, tptr = self.tp
                    st = tst or 4 * ts
                    tcs.append(struct.unpack('<%df' % ts, bytes(uc.mem_read(tptr + i * st, 4 * ts)))[:2])
            self.draws.append(dict(mode=mode, tex=self.tex, color=self.color, verts=verts, tc=tcs, idx=idx))
        if self.gl_log: print('GL', name)
        # stdcall return: pop ret + args
        esp = uc.reg_read(UC_X86_REG_ESP)
        ret = struct.unpack('<I', uc.mem_read(esp, 4))[0]
        uc.reg_write(UC_X86_REG_ESP, esp + 4 + 4 * n)
        uc.reg_write(UC_X86_REG_EIP, ret)
