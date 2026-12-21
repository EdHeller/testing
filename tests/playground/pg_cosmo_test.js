// Cosmopolitan x86-64 (an actually portable executable, made with apelink) and ARM64 (ELF): build a
// C++ program, run it (x86-64 natively, ARM64 under qemu-aarch64-static) and check the Windows side
// statically (there is no Windows here; see pecheck.js). Then a C program with a _Thread_local variable used by two threads,
// and a function that keeps more values live across library calls than there are free callee-saved registers (ARM64: the
// libraries keep the thread pointer in x28, so user code must not use x28; x86-64: they read it through __get_tls_<reg>).
// x86-64: the .com's first line is a whole shell command with no NUL bytes (apeShellFirstLine, for NetBSD's shell), so no program.elf is given;
// it must still start through dash, bash and the APE loader.
const {start,check,summary,fs}=require('./pg2_lib.js');const checkPE=require('./pecheck.js');const cp=require('child_process');
const SRC=`#include <iostream>
#include <string>
#include <vector>
int main() {
  std::vector<std::string> v{"cosmo", "polit", "an"};
  for (auto& s : v) std::cout << s;
  std::cout << " " << 42 << "\\n";
  try { throw std::runtime_error("boom"); } catch (const std::exception& e) { std::cout << "caught " << e.what() << "\\n"; }
}
`;
const TLS_SRC=`#include <errno.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
static _Thread_local int tv = 1;
static void *thr(void *a) { tv += 1; return (void *)(long)tv; }
__attribute__((noinline)) long work(volatile long *a, int n) {
  long v0=a[0],v1=a[1],v2=a[2],v3=a[3],v4=a[4],v5=a[5],v6=a[6],v7=a[7],v8=a[8],v9=a[9],v10=a[10],v11=a[11],v12=a[12],v13=a[13];
  for (int i = 0; i < n; i++) {
    errno = 0; if (strlen(strerror(EINVAL)) == 0) return -1;
    v0+=v1*3; v1+=v2^v0; v2+=v3+i; v3+=v4*v1; v4+=v5-v2; v5+=v6^v3; v6+=v7+v4; v7+=v8*v5; v8+=v9-v6; v9+=v10^v7; v10+=v11+v8; v11+=v12*v9; v12+=v13-v10; v13+=v0^v11;
  }
  return v0+v1+v2+v3+v4+v5+v6+v7+v8+v9+v10+v11+v12+v13;
}
int main(void) {
  pthread_t t; void *r; volatile long a[14];
  for (int i = 0; i < 14; i++) a[i] = i * 7 + 1;
  tv += 10; pthread_create(&t, 0, thr, 0); pthread_join(t, &r);
  printf("tls main %d thread %ld work %ld\\n", tv, (long)r, work(a, 3));
  return 0;
}
`;
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
for(const [target,name] of [['cosmo-x86_64','program.com'],['cosmo-aarch64','program.aarch64.elf']]){
  const r=await p.evaluate(async({target,src,name})=>{
    const r=await request({id:'project',target,files:[{path:'main.cpp',bytes:new TextEncoder().encode(src).buffer,build:true}],wasm3:[],warn:[],run:false});
    return {ok:r.ok,msg:r.message,bytes:(r.files||[]).filter(f=>f.name===name).map(f=>[...new Uint8Array(f.bytes)]),
            elf:(r.files||[]).filter(f=>f.name==='program.elf').map(f=>[...new Uint8Array(f.bytes)])};
  },{target,src:SRC.replace('<string>','<string>\n#include <stdexcept>'),name});
  check(r.ok&&r.bytes.length===1,target+' builds: '+(r.msg||''));if(!r.ok)continue;
  const f=`/tmp/_cosmo_${target}`;fs.writeFileSync(f,Buffer.from(r.bytes[0]));fs.chmodSync(f,0o755);
  const run=target==='cosmo-x86_64'?cp.spawnSync(f,{encoding:'utf8'}):cp.spawnSync('qemu-aarch64-static',[f],{encoding:'utf8'});
  check(run.status===0&&/cosmopolitan 42/.test(run.stdout)&&/caught boom/.test(run.stdout),target+' runs ('+(target==='cosmo-x86_64'?'natively':'qemu-aarch64')+'): '+JSON.stringify(run.stdout)+run.stderr.slice(0,100));
  if(target==='cosmo-x86_64'){const pe=checkPE(Buffer.from(r.bytes[0]));check(pe.length===0,'Windows PE headers and import table are well formed: '+pe.join('; '));
    const c=Buffer.from(r.bytes[0]),line=c.subarray(0,c.indexOf(10));check(r.elf.length===0&&c.subarray(0,8).toString()==="MZqFpD='"&&!line.includes(0)&&/^MZqFpD='';eval .*#x$/.test(line.toString()),'the first line holds no NUL and no program.elf is given: '+JSON.stringify(line.toString()));
    for(const sh of ['dash','bash']){const er=cp.spawnSync(sh,['-c',f],{encoding:'utf8'});check(er.status===0&&er.stdout===run.stdout,sh+' starts it and it prints the same');}
    const ape='/tmp/_cosmo_ape_loader';fs.writeFileSync(ape,cp.execFileSync('tar',['-xJOf',require('path').join(__dirname,'../../sysroot-cosmo-ape.tar.xz'),'sysroots/cosmo-ape/lib/ape-x86_64.elf'],{maxBuffer:1<<26}));
    if(fs.existsSync(ape)){fs.chmodSync(ape,0o755);const er=cp.spawnSync(ape,[f],{encoding:'utf8'});check(er.status===0&&er.stdout===run.stdout,'the APE loader starts it');}}
}
for(const [target,name] of [['cosmo-x86_64','program.com'],['cosmo-aarch64','program.aarch64.elf']]){
  const r=await p.evaluate(async({target,src,name})=>{
    const r=await request({id:'project',target,files:[{path:'main.c',bytes:new TextEncoder().encode(src).buffer,build:true}],wasm3:[],warn:[],run:false});
    return {ok:r.ok,msg:r.message,bytes:(r.files||[]).filter(f=>f.name===name).map(f=>[...new Uint8Array(f.bytes)])};
  },{target,src:TLS_SRC,name});
  check(r.ok&&r.bytes.length===1,target+' builds the thread-local test: '+(r.msg||''));if(!r.ok)continue;
  const f=`/tmp/_cosmo_tls_${target}`;fs.writeFileSync(f,Buffer.from(r.bytes[0]));fs.chmodSync(f,0o755);
  const run=target==='cosmo-x86_64'?cp.spawnSync(f,{encoding:'utf8'}):cp.spawnSync('qemu-aarch64-static',[f],{encoding:'utf8'});
  check(run.status===0&&run.stdout==='tls main 11 thread 2 work 372713529\n',target+' _Thread_local and registers across library calls: '+JSON.stringify(run.stdout)+' '+run.status+' '+(run.stderr||'').slice(0,100));
}
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
