# Needs: pip install py-desmume (headless). Set RS_WORK to a folder holding rom/<the .nds> and my_ctrl.dst
# (a DeSmuME state at the tutorial "Try controlling your slime!"; reach it by mashing A for ~5400 frames).
import os,sys,struct
os.environ.setdefault("SDL_VIDEODRIVER","dummy"); os.environ.setdefault("SDL_AUDIODRIVER","dummy")
from desmume.emulator import DeSmuME
import desmume.controls as C
D=os.environ.get("RS_WORK", ".") + "/"
emu=DeSmuME(); emu.open(D+"rom/Dragon Quest Heroes - Rocket Slime (USA).nds"); K=C.Keys
A=0x02143b20
def rd(a,n): return bytes(emu.memory.unsigned[a:a+n])
def st():
    x,y,vx,vy,vz,z=struct.unpack("<6i",rd(A,24)); b=rd(A,0x120)
    return f"x{x:7d} y{y:7d} vx{vx:6d} vy{vy:6d} vz{vz:6d} z{z:6d} st{b[0xb6]:3d} dir{b[0x1f]} s20={struct.unpack('b',b[0x20:0x21])[0]:3d} 22={b[0x22]} 23={b[0x23]} 18={b[0x18]:3d}"
def go(label,keys,n,pre=0):
    print("==",label)
    ms=[C.keymask(k) for k in keys]
    for m in ms: emu.input.keypad_add_key(m)
    for i in range(n):
        emu.cycle()
        if i<int(sys.argv[1]) or i%10==0: print(f"{i:4d}",st())
    for m in ms: emu.input.keypad_rm_key(m)
def rel(n,show=0):
    for i in range(n):
        emu.cycle()
        if i<show: print(f"  r{i:3d}",st())
def fresh(): emu.savestate.load_file(D+"my_ctrl.dst")
fresh(); rel(5)
go("walk up (fresh)",[K.KEY_UP],25); rel(30)
fresh(); rel(5)
go("hop A 4f",[K.KEY_A],4); rel(120,0)
fresh(); rel(5); emu.input.keypad_add_key(C.keymask(K.KEY_A)); 
for _ in range(3): emu.cycle()
emu.input.keypad_rm_key(C.keymask(K.KEY_A))
print("== hop then second A in air")
for i in range(40):
    emu.cycle()
    if i==10:
        emu.input.keypad_add_key(C.keymask(K.KEY_A))
    if i==13: emu.input.keypad_rm_key(C.keymask(K.KEY_A))
    print(f"{i:3d}",st())
fresh(); rel(5)
go("charge A+UP 220f",[K.KEY_A,K.KEY_UP],220)
rel(60,40)
