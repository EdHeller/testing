# Dev tool (py-desmume): records Rocket + BG0/BG1 tile rewrites over several dashes -> leaf_data.pkl (feed it to tools/leaf_rule_check.py). Paths point at the author scratch dir.
import sys,pickle
sys.argv=[sys.argv[0]]
exec(open("emu_leafplay2.py").read().split("ms=[C.keymask")[0])
KM={"A":K.KEY_A,"L":K.KEY_LEFT,"R":K.KEY_RIGHT,"U":K.KEY_UP,"D":K.KEY_DOWN}
prevm=[bgmap(0),bgmap(1)]; log=[]; F=[0]
def frame(tag):
    global prevm
    emu.cycle(); s=snap(); cur=[bgmap(0),bgmap(1)]
    ch=[(b,k%32,k//32,p,q) for b in (0,1) for k,(p,q) in enumerate(zip(prevm[b],cur[b])) if p!=q]
    log.append((F[0],tag,s["st"],s["x"],s["y"],s["dir"],ch)); F[0]+=1; prevm=cur
def hold(keys,n,tag):
    ms=[C.keymask(KM[k]) for k in keys]
    for m in ms: emu.input.keypad_add_key(m)
    for _ in range(n): frame(tag)
    for m in ms: emu.input.keypad_rm_key(m)
def wait(n,tag="wait"):
    for _ in range(n): frame(tag)
wait(30)
hold("R",40,"walk R"); wait(10)
hold("D",30,"walk D"); wait(10)
for keys in ("A+R+D","A+D","A+L+D","A+L","A+U+L","A+U","A+U+R","A+R"):
    ks=keys.split("+")
    hold(ks,60,"charge "+keys); wait(150,"dash "+keys)
pickle.dump(log,open(D+"leaf_data.pkl","wb"))
print("frames",len(log),"clear events",sum(1 for l in log if l[6]))
