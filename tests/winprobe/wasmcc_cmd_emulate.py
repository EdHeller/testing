# runs the same command lines as wasmcc.cmd, with the python wasmtime standing in for wasmtime.exe
import sys, shlex, subprocess, os
sys.path.insert(0,'.')
import gen
from wasmtime import Engine, Store, Module, Linker, WasiConfig
def run(mod, argv, dirs):
    eng=Engine(); m=Module.from_file(eng, mod); st=Store(eng); lk=Linker(eng); lk.define_wasi()
    w=WasiConfig(); w.argv=[mod]+argv; w.inherit_stdout(); w.inherit_stderr()
    for h,g in dirs: w.preopen_dir(h,g)
    st.set_wasi(w)
    try: lk.instantiate(st,m).exports(st)['_start'](st)
    except Exception as e:
        if 'exit status 0' not in str(e): print('FAIL',str(e)[:200]); return 1
    return 0
sysd, pkg, src, ext = sys.argv[1:5]
C = ext=='.c'
cc=(gen.CC_COMMON+' '+(gen.CC_C if C else gen.CC_CPP)+' -O2 -o /work/_wasmcc.o -x '+('c' if C else 'c++')+' /work/'+src).split()
ld=(gen.LD_COMMON+' /work/_wasmcc.o '+(gen.LD_LIBS_C if C else gen.LD_LIBS_CPP)+' -o /work/out.wasm').split()
dirs=[(sysd,'/'),('.','/work')]
print('clang',run(pkg+'/clang.wasm',cc,dirs)); print('ld',run(pkg+'/wasm-ld.wasm',ld,dirs))
print('run',run('out.wasm',[],[('.','/')]))
