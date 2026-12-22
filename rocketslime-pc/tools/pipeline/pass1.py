"""Part of the automation pipeline (docs/PIPELINE.md). Set RSPC_WORK to the working directory (states lf/*.dst, plans, outputs) and RSPC_ROM to the ROM; run with the py-desmume venv."""
import os
"""pass1 STATE PREFIX_PLAN OUT.json MAXF ENDSTATE: prefix key plan [[frame,len,[keys]]] then adaptive A presses (when a page is typed and quiet for 20 frames). Records text calls, camera target, press frames, Rocket state per frame."""
import os,sys,struct,json
os.environ["SDL_VIDEODRIVER"]="dummy"; os.environ["SDL_AUDIODRIVER"]="dummy"
from desmume.emulator import DeSmuME
import desmume.controls as C
D=os.environ.get("RSPC_WORK",os.getcwd()).rstrip("/")+"/"
emu=DeSmuME(); emu.open(os.environ["RSPC_ROM"])
emu.savestate.load_file(sys.argv[1]); plan=json.load(open(sys.argv[2])); out=sys.argv[3]; MAXF=int(sys.argv[4])
for _k in ('KEY_A','KEY_B','KEY_X','KEY_Y','KEY_L','KEY_R','KEY_SELECT','KEY_START','KEY_UP','KEY_DOWN','KEY_LEFT','KEY_RIGHT'): emu.input.keypad_rm_key(C.keymask(getattr(C.Keys,_k)))
rd=lambda a,n: bytes(emu.memory.unsigned[a:a+n])
s32=lambda a: struct.unpack("<i",rd(a,4))[0]
F=[0]; calls=[]; reqs=[]
emu.memory.register_exec(0x020e0364,lambda a,s=0: calls.append(F[0]))
def rq(a,s=0):
    R=emu.memory.register_arm9; reqs.append((F[0],R.r0&0xffff,R.r1&0xffffffff))
emu.memory.register_exec(0x20ace94,rq)
A=C.keymask(C.Keys.KEY_A)
cam=[];rst=[];presses=[];shots={}
pressed_until=-1; last_press=-99; started=False; idle_after=0
for f in range(MAXF):
    for st,ln,ks in plan:
        for k in ks:
            if f==st: emu.input.keypad_add_key(C.keymask(getattr(C.Keys,k)))
            if f==st+ln: emu.input.keypad_rm_key(C.keymask(getattr(C.Keys,k)))
    F[0]=f
    # adaptive A
    if (reqs or calls) and f>max(p[0]+p[1] for p in plan if p[2]) :
        quiet=calls and f-calls[-1]>=20
        if quiet and f-last_press>=30 and len(calls)>0 and (not presses or calls[-1]>presses[-1]):
            emu.input.keypad_add_key(A); pressed_until=f+6; presses.append(f); last_press=f
    if f==pressed_until: emu.input.keypad_rm_key(A)
    emu.cycle()
    p=struct.unpack("<I",rd(0x213b00c,4))[0]
    cam.append((s32(p)/256,s32(p+4)/256) if 0x2000000<p<0x2400000 else None)
    rs=rd(0x02143b20+0xb6,1)[0]; rst.append(rs)
    if f%16==0: shots[f]=bytes(emu.display_buffer_as_rgbx())[256*192*4:]
    if (reqs or calls) and f>200 and rs==0 and calls and f-calls[-1]>90 and f-last_press>90 and len(presses)>0:
        break
import pickle
emu.savestate.save_file(D+sys.argv[5])
pickle.dump(dict(calls=calls,reqs=reqs,cam=cam,rst=rst,presses=presses,shots=shots,end=f),open(out,"wb"))
print("end",f,"reqs",reqs,"presses",len(presses),"text calls",len(calls))
