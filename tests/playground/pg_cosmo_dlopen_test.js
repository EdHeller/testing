// jart/cosmopolitan#1478 regression test: a Cosmopolitan program that loads a host shared library
// with cosmo_dlopen() and calls into it must not crash on Linux x86-64. Builds with the playground
// (single-architecture and fat targets) and runs the result natively on this Linux machine.
const {start,check,summary,fs}=require('./pg2_lib.js');const checkPE=require('./pecheck.js');const cp=require('child_process');
const SRC=`#include <stdio.h>
#include <dlfcn.h>
int main(void) {
  void *m = cosmo_dlopen("libm.so.6", RTLD_NOW);
  if (!m) { printf("dlopen libm failed: %s\\n", cosmo_dlerror()); return 1; }
  double (*c)(double) = cosmo_dltramp(cosmo_dlsym(m, "cos"));
  printf("cos(0)=%f\\n", c(0));
  void *l = cosmo_dlopen("libc.so.6", RTLD_NOW);
  if (!l) { printf("dlopen libc failed: %s\\n", cosmo_dlerror()); return 1; }
  unsigned long (*sl)(const char *) = cosmo_dltramp(cosmo_dlsym(l, "strlen"));
  printf("strlen=%lu\\n", sl("hello"));
  return 0;
}
`;
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
for(const target of ['cosmo-x86_64','cosmo-fat']){
  const r=await p.evaluate(async({target,src})=>{
    const bytes=new TextEncoder().encode(src).buffer;
    const r=await request({id:'project',target,files:[{path:'main.c',bytes,build:true}],wasm3:[],warn:[],run:false});
    return {ok:r.ok,msg:r.message,files:(r.files||[]).filter(f=>f.name==='program.com').map(f=>[...new Uint8Array(f.bytes)])};
  },{target,src:SRC});
  check(r.ok&&r.files.length===1,target+' builds: '+(r.msg||''));
  if(!r.ok)continue;
  const f=`/tmp/_dl_${target}.com`;fs.writeFileSync(f,Buffer.from(r.files[0]));fs.chmodSync(f,0o755);
  const pe=checkPE(Buffer.from(r.files[0]));check(pe.length===0,target+': Windows PE headers and import table are well formed: '+pe.join('; '));
  const run=cp.spawnSync(f,{encoding:'utf8'});
  check(run.status===0&&/cos\(0\)=1\.0+/.test(run.stdout)&&/strlen=5/.test(run.stdout),target+' cosmo_dlopen + cosmo_dltramp work on Linux x86-64: '+JSON.stringify(run.stdout)+' status '+run.status);
}
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
