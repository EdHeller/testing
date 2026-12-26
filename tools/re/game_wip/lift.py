"""Tiny lifter: MSVC /Od x86 -> pseudo C (for reading only)."""
import sys, re, d, rx
N=d.N
REG32=['eax','ebx','ecx','edx','esi','edi']
SUB={'ax':'eax','al':'eax','cx':'ecx','cl':'ecx','dx':'edx','dl':'edx','bx':'ebx','bl':'ebx','si':'esi','di':'edi','ah':'eax','ch':'ecx','dh':'edx'}
CC={'je':'==','jne':'!=','jl':'<','jle':'<=','jg':'>','jge':'>=','jb':'<u','jbe':'<=u','ja':'>u','jae':'>=u','js':'<0s','jns':'>=0s'}
def fname(a):
    return N.get(a, 'f_%x'%a)
def collect(start):
    ins=[]
    end=None
    for i in rx.md.disasm(rx.rd(start,60000),start):
        if i.mnemonic=='int3': break
        ins.append(i)
    return ins
class L:
    def __init__(s, start):
        s.ins=collect(start)
        s.labels=set()
        for i in s.ins:
            if i.mnemonic.startswith('j') and i.op_str.startswith('0x'):
                s.labels.add(int(i.op_str,16))
        s.out=[]
        s.reset()
    def reset(s):
        s.r={k:k for k in REG32}
        s.push=[]
        s.cmp=None
    def mem(s, op):
        m=re.match(r'(byte|word|dword|qword|xmmword) ptr (?:(\w+):)?\[(.*)\]',op)
        if not m: return None
        sz,seg,inner=m.group(1),m.group(2),m.group(3)
        if seg=='fs': return 'FS[%s]'%inner
        inner=inner.replace(' ','')
        mm=re.match(r'^ebp([+-])0x([0-9a-f]+)$',inner) or re.match(r'^ebp([+-])(\d+)$',inner)
        pfx={'byte':'B','word':'W','dword':'','qword':'Q','xmmword':'X'}[sz]
        if mm:
            off=int(mm.group(2),16 if '0x' in inner else 10)
            if mm.group(1)=='+': return pfx+('arg%d'%((off-8)//4) if off>=8 else 'ret?')
            return pfx+'loc_%x'%off
        if re.match(r'^0x[0-9a-f]+$',inner): return pfx+'G_%s'%inner[2:]
        # base+index*scale+disp
        terms=re.findall(r'[+-]?[^+-]+',inner)
        parts=[]
        for t in terms:
            sg=''
            if t[0] in '+-': sg,t=t[0],t[1:]
            if t in REG32: parts.append(sg+'('+s.r[t]+')' if sg!='-' else '-('+s.r[t]+')')
            elif '*' in t:
                a,b=t.split('*'); parts.append(sg+'('+s.r.get(a,a)+')*'+b)
            else: parts.append(sg+t)
        e=''.join(p if p[0] in '+-' else '+'+p for p in parts).lstrip('+')
        return pfx+'['+e+']'
    def val(s, op):
        op=op.strip()
        if op in REG32: return s.r[op]
        if op in SUB: return s.r[SUB[op]]+('.'+op)
        m=s.mem(op)
        if m: return m
        if re.match(r'^-?0x[0-9a-f]+$',op) or re.match(r'^-?\d+$',op):
            v=int(op,0)
            if v>=0x400000 and v<0x4d0000 and v in N: return N[v]
            return hex(v) if abs(v)>9 else str(v)
        return op
    def setr(s, reg, e):
        if reg in SUB: reg=SUB[reg]
        if len(e)>220: e='<expr>'
        s.r[reg]=e
    def emit(s, a, t): s.out.append('  %x: %s'%(a,t))
    def run(s):
        ops=None
        for i in s.ins:
            a=i.address; m=i.mnemonic; o=i.op_str
            if a in s.labels:
                s.out.append('L_%x:'%a); s.reset()
            ops=[x.strip() for x in o.split(',')] if o else []
            if m in('push',):
                if o in ('ebp',) : continue
                s.push.append(s.val(o)); continue
            if m=='pop': continue
            if 'esp' in o and m in('sub','add','mov') and ops[0]=='esp': continue
            if ops and ops[0]=='ebp' and m=='mov': continue
            if 'fs:' in o or 'cookie' in o or '0x49a040' in o: continue
            if m=='mov' or m in('movzx','movsx','movss','movsd'):
                dst,src=ops
                v=s.val(src)
                if m=='movsx': v='sx(%s)'%v
                if dst in REG32 or dst in SUB:
                    if dst in SUB and dst.endswith('l') and m=='mov': s.setr(dst,v)
                    else: s.setr(dst,v)
                elif dst.startswith('xmm'): s.r[dst]=v
                else:
                    s.emit(a,'%s = %s;'%(s.val(dst),v))
                continue
            if m=='lea':
                dst,src=ops
                mm=s.mem('dword ptr '+src)
                if mm and mm[0]=='[': s.setr(dst,'&'+mm)
                elif mm: s.setr(dst,'&'+mm)
                continue
            if m in('add','sub','and','or','xor','shl','sar','shr','imul') and len(ops)==2:
                dst,src=ops
                sym={'add':'+','sub':'-','and':'&','or':'|','xor':'^','shl':'<<','sar':'>>','shr':'>>>','imul':'*'}[m]
                if m=='xor' and dst==src:
                    if dst in REG32 or dst in SUB: s.setr(dst,'0'); continue
                if dst in REG32 or dst in SUB:
                    s.setr(dst,'(%s %s %s)'%(s.val(dst),sym,s.val(src)))
                else:
                    s.emit(a,'%s %s= %s;'%(s.val(dst),sym,s.val(src)))
                continue
            if m=='imul' and len(ops)==3:
                s.setr(ops[0],'(%s * %s)'%(s.val(ops[1]),s.val(ops[2]))); continue
            if m=='neg': s.setr(ops[0],'-(%s)'%s.val(ops[0])) if ops[0] in REG32 else s.emit(a,'%s = -%s;'%(s.val(ops[0]),s.val(ops[0]))); continue
            if m=='not': s.setr(ops[0],'~(%s)'%s.val(ops[0])); continue
            if m=='cdq': s.r['edx']='sign(%s)'%s.r['eax']; continue
            if m in('idiv','div'):
                s.r['edx']='(%s %% %s)'%(s.r['eax'],s.val(o)); s.r['eax']='(%s / %s)'%(s.r['eax'],s.val(o)); continue
            if m in('cmp','test'):
                s.cmp=(m,s.val(ops[0]),s.val(ops[1])); continue
            if m in CC:
                t=int(o,16)
                if s.cmp:
                    k,x,y=s.cmp
                    if k=='test':
                        c=('(%s)'%x if x==y else '(%s & %s)'%(x,y))+' '+CC[m]+' 0'
                    else: c='%s %s %s'%(x,CC[m],y)
                else: c='?'+m
                s.emit(a,'if (%s) goto L_%x;'%(c,t)); continue
            if m=='jmp':
                if o.startswith('0x'): s.emit(a,'goto L_%x;'%int(o,16))
                else: s.emit(a,'goto *%s;'%s.val(o))
                s.reset(); continue
            if m.startswith('cmov') or m.startswith('set'):
                s.emit(a,'%s %s'%(m,o)); continue
            if m=='call':
                tgt=o
                if o.startswith('0x'):
                    tv=int(o,16)
                    if tv in (0x4734b0,):  # _allmul: push hi2 lo2 hi1 lo1 -> pushes order
                        p=s.push[-4:]; s.push=s.push[:-4]
                        s.r['eax']='MUL64(%s,%s)'%(p[3],p[1]); s.r['edx']='hi(MUL64)'; continue
                    if tv==0x4735d0:
                        s.r['eax']='(%s >> %s)'%(s.r['eax'],s.r['ecx']); continue
                    tgt=fname(tv)
                else: tgt='(*%s)'%s.val(o)
                args=list(reversed(s.push)); s.push=[]
                this=s.r['ecx']
                txt='%s(%s)'%(tgt,', '.join(args))
                if this!='ecx': txt+=' [this=%s]'%this
                s.emit(a,'eax = '+txt+';')
                s.r['eax']='r%x'%a; s.r['ecx']='ecx'; s.r['edx']='edx'
                continue
            if m=='ret':
                s.emit(a,'return %s;'%s.r['eax']); continue
            if m=='rep movsd':
                s.emit(a,'memcpy(%s, %s, %s*4);'%(s.r['edi'],s.r['esi'],s.r['ecx'])); continue
            if m=='nop': continue
            if m=='adc': continue
            if m in('cvtsi2ss','cvttss2si','addss','subss','mulss','divss','comiss','cvtss2sd'):
                s.emit(a,'%s %s  [%s]'%(m,o,s.val(ops[1]) if len(ops)>1 else '')); 
                if ops[0] in REG32: s.r[ops[0]]='float->'+s.val(ops[1])
                continue
            s.emit(a,'?? %s %s'%(m,o))
        return s.out
if __name__=='__main__':
    for a in sys.argv[1:]:
        print('==== %s'%a)
        print('\n'.join(L(int(a,16)).run()))
