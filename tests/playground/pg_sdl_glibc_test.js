// The "Linux (glibc)" targets: dynamically linked glibc/libstdc++ programs that load libSDL3.so.0.
// x86-64 is run natively; the other architectures run under qemu-user when GLIBC_ROOTS names the directory with
// the unpacked sysroots (<dir>/<id>/lib/<triplet>, as make_glibc_sysroots.sh leaves them in <work>/root).
// OTHER_SDL3_SO: another libSDL3.so.0 (for example the system's) to try in place of the one offered.
const {start,check,summary,fs,path}=require('./pg2_lib.js');const cp=require('child_process'),os=require('os');
const TRIP={x86_64:'x86_64-linux-gnu',i386:'i386-linux-gnu',aarch64:'aarch64-linux-gnu',arm:'arm-linux-gnueabihf',riscv64:'riscv64-linux-gnu'};
const QEMU={i386:'qemu-i386-static',aarch64:'qemu-aarch64-static',arm:'qemu-arm-static',riscv64:'qemu-riscv64-static'};
const C_SRC=`#include <SDL3/SDL.h>
#include <stdio.h>
int main(void){ if(!SDL_Init(SDL_INIT_VIDEO)){printf("SDL_Init failed: %s\\n",SDL_GetError());return 1;} printf("driver %s\\n",SDL_GetCurrentVideoDriver()); SDL_Quit(); return 0; }
`;
const CPP_SRC=`#include <SDL3/SDL.h>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
int main(){ std::map<std::string,int> m{{"b",2},{"a",1}}; for(auto&[k,v]:m) std::cout<<k<<v<<' ';
 try{ throw std::runtime_error("boom"); }catch(const std::exception&e){ std::cout<<"caught "<<e.what()<<"\\n"; }
 if(!SDL_Init(SDL_INIT_VIDEO)) return 1; std::cout<<"driver "<<SDL_GetCurrentVideoDriver()<<"\\n"; SDL_Quit(); }
`;
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
const targets=await p.$$eval('#target option',o=>o.map(x=>x.value));
for(const id of Object.keys(TRIP))check(targets.includes('glibc-'+id),'target glibc-'+id+' is offered');
await p.selectOption('#target','glibc-x86_64');

for(const id of Object.keys(TRIP)){
  if(id!=='x86_64'&&!process.env.GLIBC_ROOTS)continue;
  for(const [name,src,file] of [['C',C_SRC,'main.c'],['C++',CPP_SRC,'main.cpp']]){
    const r=await p.evaluate(async({id,src,file})=>{
      const r=await request({id:'project',target:'glibc-'+id,files:[{path:file,bytes:new TextEncoder().encode(src).buffer,build:true}],wasm3:[],warn:[],sdlDynamic:true,run:false});
      return {ok:r.ok,msg:r.message,log:r.log,files:(r.files||[]).filter(f=>f.name==='program'||f.name==='libSDL3.so.0').map(f=>({name:f.name,bytes:[...new Uint8Array(f.bytes)]}))};},{id,src,file});
    check(r.ok&&r.files.length===2,`glibc-${id} ${name} builds: `+(r.msg||''));if(!r.ok)continue;
    const dir=fs.mkdtempSync(path.join(os.tmpdir(),'glibc-'));
    for(const f of r.files)fs.writeFileSync(path.join(dir,f.name),Buffer.from(f.bytes),{mode:0o755});
    const root=process.env.GLIBC_ROOTS&&path.join(process.env.GLIBC_ROOTS,id);
    const run=(id==='x86_64')?cp.spawnSync(path.join(dir,'program'),{cwd:dir,encoding:'utf8',timeout:120000})
        :cp.spawnSync(QEMU[id],['-L',root,'-E',`LD_LIBRARY_PATH=${root}/lib/${TRIP[id]}:${root}/usr/lib/${TRIP[id]}`,path.join(dir,'program')],{cwd:dir,encoding:'utf8',timeout:240000});
    check(run.status===0&&/driver dummy/.test(run.stdout)&&(name==='C'||/a1 b2 caught boom/.test(run.stdout)),`glibc-${id} ${name} runs and loads libSDL3.so.0: `+JSON.stringify(run.stdout)+run.stderr.slice(0,120));
    if(id==='x86_64'&&name==='C'){
      const needs=cp.execSync(`readelf -V ${path.join(dir,'program')}`,{encoding:'utf8'}).match(/GLIBC_[0-9.]+/g)||[];
      const max=needs.map(v=>v.slice(6).split('.').map(Number)).sort((a,b)=>a[0]-b[0]||a[1]-b[1]||(a[2]||0)-(b[2]||0)).pop();
      check(max&&(max[0]<2||max[1]<=34),'x86-64 program needs glibc no newer than 2.34 (saw '+(max||[]).join('.')+')');
      if(process.env.OTHER_SDL3_SO){fs.copyFileSync(process.env.OTHER_SDL3_SO,path.join(dir,'libSDL3.so.0'));
        const run2=cp.spawnSync(path.join(dir,'program'),{cwd:dir,encoding:'utf8',timeout:60000});
        check(run2.status===0&&/driver/.test(run2.stdout),'works with another build of libSDL3.so.0 in place of the offered one: '+JSON.stringify(run2.stdout));}
    }
  }
}
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
