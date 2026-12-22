# Dev tool (py-desmume, core rebuilt with HAVE_LIBZ): records the leaf pool (0x0213f060, 0x74-byte records) frame by frame during a blast -> fxpool_long.pkl; tests/data_leaf_trace.json was made from it.
import sys,pickle
sys.argv=[sys.argv[0]]
exec(open("emu_leafplay2.py").read().split("ms=[C.keymask")[0])
ms=[C.keymask(K.KEY_A),C.keymask(K.KEY_RIGHT),C.keymask(K.KEY_DOWN)]
for m in ms: emu.input.keypad_add_key(m)
for i in range(80): emu.cycle()
emu.input.keypad_rm_key(ms[0])
LEAF=0x0213f060; N=14; DUST=0x0213c004
log=[]
for i in range(330):
    emu.cycle()
    log.append((rd(LEAF,0x74*N),rd(DUST,0x24*16),snap()))
pickle.dump(log,open(D+"fxpool_long.pkl","wb"))
