# Dev tool (py-desmume): diffs main RAM between frames to find where the game keeps state (found the leaf tilemap shadow at 0x02236a00).
import sys,pickle,collections
sys.argv=[sys.argv[0]]
exec(open("emu_leafplay2.py").read().split("ms=[C.keymask")[0])
ms=[C.keymask(K.KEY_A),C.keymask(K.KEY_RIGHT),C.keymask(K.KEY_DOWN)]
for m in ms: emu.input.keypad_add_key(m)
for i in range(80): emu.cycle()
emu.input.keypad_rm_key(ms[0])
def ram(): return bytes(emu.memory.unsigned[0x02000000:0x02400000])
def diffs(a,b):
    out=[]
    for off in range(0,len(a),4096):
        if a[off:off+4096]!=b[off:off+4096]:
            for i in range(4096):
                if a[off+i]!=b[off+i]: out.append(off+i)
    return out
snaps=[]
for i in range(10):
    emu.cycle(); snaps.append(ram())
for k in range(1,10):
    d=diffs(snaps[k],snaps[k-1])
    cl=[]
    for a in d:
        if cl and a-cl[-1][1]<=16: cl[-1][1]=a
        else: cl.append([a,a])
    tilehit=[]
    for a,b in cl:
        seg=snaps[k][a:b+2]
        if b"\xe2\x51" in seg or b"\x42\x52" in seg: tilehit.append((hex(0x02000000+a),b-a+1))
    print("frame",k,"changed bytes",len(d),"clusters",len(cl),"with tile 0x51e2/0x5242:",tilehit[:10],"first clusters",[(hex(0x02000000+a),b-a+1) for a,b in cl[:6]])
