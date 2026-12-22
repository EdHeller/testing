"""Part of the automation pipeline (docs/PIPELINE.md). Set RSPC_WORK to the working directory (states lf/*.dst, plans, outputs) and RSPC_ROM to the ROM; run with the py-desmume venv."""
import os
import os,glob,struct,sys,json
os.environ["SDL_VIDEODRIVER"]="dummy"; os.environ["SDL_AUDIODRIVER"]="dummy"
from desmume.emulator import DeSmuME
import desmume.controls as C
D=os.environ.get("RSPC_WORK",os.getcwd()).rstrip("/")+"/"
emu=DeSmuME(); emu.open(os.environ["RSPC_ROM"]); K=C.Keys
exits=json.load(open(D+"stage_exits.json"))
def room(): return struct.unpack("<h",bytes(emu.memory.unsigned[0x213b068:0x213b06a]))[0]
def pos():
    x,y=struct.unpack("<ii",bytes(emu.memory.unsigned[0x2143b20:0x2143b28])); return x/256,y/256
def clear():
    for k in dir(K):
        if k.startswith("KEY_"): emu.input.keypad_rm_key(C.keymask(getattr(K,k)))
def poke(x,y):
    emu.memory.write_long(0x2143b20,int(x*256)&0xffffffff); emu.memory.write_long(0x2143b24,int(y*256)&0xffffffff)
DIR={"U":"KEY_UP","D":"KEY_DOWN","L":"KEY_LEFT","R":"KEY_RIGHT"}
queue=[(67,D+"lf/e4_blast.dst")]
seen={}
graph={}
log=open(D+"explore.log","w")
while queue:
    rid,st=queue.pop(0)
    if rid in seen: continue
    seen[rid]=st
    ex=exits.get(str(rid),{}).get("exits",[])
    for e in ex:
        if e["side"]=="?": continue
        got=None
        for layer in (0,1):
            emu.savestate.load_file(st); clear()
            emu.memory.unsigned[0x2143b20+0x23]=layer
            poke(e["cx"],e["cy"])
            for _ in range(3): emu.cycle()
            emu.input.keypad_add_key(C.keymask(getattr(K,DIR[e["side"]])))
            r0=room(); ok=False
            for i in range(40):
                emu.cycle()
                if room()!=r0: ok=True; break
            if not ok: continue
            clear()
            emu.cycle(); p0=pos()
            for _ in range(70): emu.cycle()
            nr=room(); p=p0
            fn=D+f"lf/rm_{rid}_{e['code']:x}_{nr}.dst"; emu.savestate.save_file(fn)
            got=(nr,p,layer,fn); break
        rec=dict(frm=rid,code=e["code"],side=e["side"],to=got[0] if got else None,arrive=got[1] if got else None,layer=got[2] if got else None)
        graph.setdefault(rid,[]).append(rec); log.write(json.dumps(rec)+"\n"); log.flush()
        print("G",rec,flush=True)
        if got and got[0] not in seen: queue.append((got[0],got[3]))
json.dump(graph,open(D+"room_graph.json","w"))
print("G done",sorted(seen))
