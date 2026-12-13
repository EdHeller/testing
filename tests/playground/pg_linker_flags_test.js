// Linker options against the real linker: a matrix of flags for the Linux targets (musl static, musl dynamic, glibc),
// project libraries and scripts, and a few for WebAssembly, Windows, macOS and Cosmopolitan. Programs are run when they
// can be on this machine (x86-64 Linux); the rest is checked with readelf and by looking at what the linker produced.
// Needs readelf and llvm-ar (LLVM_AR, default llvm-ar-20).
const {start,check,summary,fs}=require('./pg2_lib.js');const cp=require('child_process');
const sh=c=>{try{return cp.execSync(c,{encoding:'utf8',stdio:['ignore','pipe','pipe'],timeout:120000})}catch(e){return 'ERR '+(e.stdout||'')+(e.stderr||'')}};
const SRC={
 plain:'#include <stdio.h>\n#include <math.h>\nint main(void){ printf("hello %.1f\\n", sqrt(16.0)); return 0; }\n',
 defsym:'#include <stdio.h>\nextern char answer;\nint main(void){ printf("answer=%ld\\n",(long)&answer); return 0; }\n',
 wrap:'#include <stdio.h>\nint __wrap_puts(const char *s){ printf("[wrapped] %s\\n", s); return 0; }\nint main(void){ puts("original"); return 0; }\n',
 threads:'#include <pthread.h>\n#include <stdio.h>\nstatic void*f(void*a){ puts("thread"); return a; }\nint main(void){ pthread_t t; pthread_create(&t,0,f,0); pthread_join(t,0); return 0; }\n',
 cpp:'#include <iostream>\n#include <stdexcept>\nint main(){ try{ throw std::runtime_error("x"); }catch(const std::exception&e){ std::cout<<"caught\\n"; } }\n',
 lib:'#include <stdio.h>\nint triple(int);\nint main(void){printf("triple=%d\\n",triple(14));return 0;}\n',
};
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
const build=(target,files,extra={})=>p.evaluate(async({target,files,extra})=>{
  const fl=files.map(f=>({path:f[0],bytes:(typeof f[1]==='string'?new TextEncoder().encode(f[1]):new Uint8Array(f[1])).buffer,build:f[2]!==undefined?f[2]:/\.(c|cpp)$/.test(f[0])}));
  const r=await request({id:'project',target,files:fl,exceptions:files.some(f=>/\.cpp$/.test(f[0]))?'exnref':undefined,wasm3:[],warn:[],run:false,...extra});
  return {ok:r.ok,msg:r.message,log:r.log,files:(r.files||[]).map(f=>({name:f.name,bytes:[...new Uint8Array(f.bytes)]}))};},{target,files,extra});
let n=0;const prog=r=>{const f=r.files.find(x=>x.name==='program');const path='/tmp/_lf'+(n++);fs.writeFileSync(path,Buffer.from(f.bytes),{mode:0o755});return path};
const linux=async(label,target,src,flags,verify,file='main.c',more=[])=>{
  const r=await build(target,[[file,src],...more],{linkFlags:flags});
  if(!r.ok){check(false,`${label}: build failed: `+(r.log.split('\n').filter(l=>/^\S*ld\S*: error|wasm-ld: error/.test(l)).join(' | ')||r.msg));return}
  check(await verify(r,r.files.some(f=>f.name==='program')?prog(r):null),label);
};
const M='musl static';
await linux(`${M}: -s strips the symbol table`,'linux-x86_64',SRC.plain,'-s',(r,f)=>!/\.symtab/.test(sh(`readelf -SW ${f}`))&&/hello 4.0/.test(sh(f)));
await linux(`${M}: --build-id adds a build id`,'linux-x86_64',SRC.plain,'--build-id',(r,f)=>/Build ID: [0-9a-f]{20,}/.test(sh(`readelf -n ${f}`)));
await linux(`${M}: -z execstack changes the stack permissions`,'linux-x86_64',SRC.plain,'-z execstack',(r,f)=>/GNU_STACK.*RWE/.test(sh(`readelf -lW ${f}`)));
await linux(`${M}: --defsym=answer=42`,'linux-x86_64',SRC.defsym,'--defsym=answer=42',(r,f)=>/answer=42/.test(sh(f)));
await linux(`${M}: --wrap=puts`,'linux-x86_64',SRC.wrap,'--wrap=puts',(r,f)=>/\[wrapped\] original/.test(sh(f)));
await linux(`${M}: -Ttext=0x700000 moves .text`,'linux-x86_64',SRC.plain,'-Ttext=0x700000',(r,f)=>/\.text\s+PROGBITS\s+0*700000/.test(sh(`readelf -SW ${f}`))&&/hello 4.0/.test(sh(f)));
await linux(`${M}: -lm -lpthread -lrt -ldl all resolve (musl keeps them in libc)`,'linux-x86_64',SRC.threads,'-lm -lpthread -lrt -ldl',(r,f)=>/thread/.test(sh(f)));
await linux(`${M}: --gc-sections --icf=all -O2 --print-gc-sections`,'linux-x86_64',SRC.plain,'--gc-sections --icf=all -O2 --print-gc-sections',(r,f)=>/hello 4.0/.test(sh(f))&&/removing unused section/.test(r.log));
await linux(`${M}: -Wl,-s and -Xlinker are understood like a compiler would`,'linux-x86_64',SRC.plain,'-Wl,-s,--build-id -Xlinker -z -Xlinker execstack',(r,f)=>!/\.symtab/.test(sh(`readelf -SW ${f}`))&&/Build ID/.test(sh(`readelf -n ${f}`))&&/RWE/.test(sh(`readelf -lW ${f}`)));
await linux(`${M}: quotes inside an argument: --defsym="answer=7"`,'linux-x86_64',SRC.defsym,'--defsym="answer=7"',(r,f)=>/answer=7/.test(sh(f)));
await linux(`${M}: -Map=out.map is handed back`,'linux-x86_64',SRC.plain,'-Map=out.map',(r)=>r.files.some(f=>f.name==='out.map'&&f.bytes.length>1000));
await linux(`${M}: C++ with exceptions, --gc-sections and -Map`,'linux-x86_64',SRC.cpp,'--gc-sections -Map=m.map',(r,f)=>/caught/.test(sh(f))&&r.files.some(f=>f.name==='m.map'),'main.cpp');
// A library that is part of the project
const util=await build('linux-x86_64',[['util.c','int triple(int x){return 3*x;}\n'],['m.c','int main(void){return 0;}\n']]);
fs.writeFileSync('/tmp/_util.o',Buffer.from(util.files.find(f=>f.name==='util.o').bytes));sh(`${process.env.LLVM_AR||'llvm-ar-20'} rcs /tmp/_libmine.a /tmp/_util.o`);
const LIB=[...fs.readFileSync('/tmp/_libmine.a')];
await linux(`${M}: a project library with -L. -lmine`,'linux-x86_64',SRC.lib,'-L. -lmine',(r,f)=>/triple=42/.test(sh(f)),'main.c',[['libmine.a',LIB,false]]);
await linux(`${M}: a library in a project folder with -Llibs -lmine`,'linux-x86_64',SRC.lib,'-Llibs -lmine',(r,f)=>/triple=42/.test(sh(f)),'main.c',[['libs/libmine.a',LIB,false]]);
await linux(`${M}: a library named by its path`,'linux-x86_64',SRC.lib,'libmine.a',(r,f)=>/triple=42/.test(sh(f)),'main.c',[['libmine.a',LIB,false]]);
let r=await build('linux-x86_64',[['main.c',SRC.lib]],{linkFlags:''});
check(!r.ok&&/undefined symbol: triple/.test(r.log),`${M}: without the library the link fails (the library flags are what fixes it)`);
// glibc
const G='glibc';
await linux(`${G}: baseline links libm and libc dynamically`,'glibc-x86_64',SRC.plain,'',(r,f)=>/hello 4.0/.test(sh(f))&&/libm\.so\.6/.test(sh(`readelf -d ${f}`)));
await linux(`${G}: -s -z now`,'glibc-x86_64',SRC.plain,'-s -z now',(r,f)=>/BIND_NOW/.test(sh(`readelf -d ${f}`))&&!/\.symtab/.test(sh(`readelf -SW ${f}`))&&/hello 4.0/.test(sh(f)));
await linux(`${G}: -rpath=/opt/lib is added next to $ORIGIN`,'glibc-x86_64',SRC.plain,'-rpath=/opt/lib',(r,f)=>/\$ORIGIN:\/opt\/lib/.test(sh(`readelf -d ${f}`)));
await linux(`${G}: --export-dynamic exports main`,'glibc-x86_64',SRC.plain,'--export-dynamic',(r,f)=>/ main\b/.test(sh(`readelf --dyn-syms ${f}`)));
await linux(`${G}: --wrap=puts`,'glibc-x86_64',SRC.wrap,'--wrap=puts',(r,f)=>/\[wrapped\] original/.test(sh(f)));
await linux(`${G}: -lpthread -lm`,'glibc-x86_64',SRC.threads,'-lpthread -lm',(r,f)=>/thread/.test(sh(f)));
await linux(`${G}: C++ with -lstdc++ -lm`,'glibc-x86_64',SRC.cpp,'-lstdc++ -lm',(r,f)=>/caught/.test(sh(f)),'main.cpp');
await linux(`${G}: --version-script=v.map names a file of the project`,'glibc-x86_64',SRC.plain,'--version-script=v.map',(r,f)=>/hello 4.0/.test(sh(f)),'main.c',[['v.map','{ global: main; local: *; };\n']]);
await linux(`${G}: a project library with -L. -lmine`,'glibc-x86_64',SRC.lib,'-L. -lmine',(r,f)=>/triple=42/.test(sh(f)),'main.c',[['libmine.a',LIB,false]]);
await linux('musl dynamic: -rpath=/opt/lib','linux-x86_64','#include <SDL3/SDL.h>\nint main(void){return SDL_GetVersion()>0?0:1;}\n','-rpath=/opt/lib',(r)=>true,'main.c');
r=await build('linux-x86_64',[['main.c','#include <SDL3/SDL.h>\nint main(void){return SDL_GetVersion()>0?0:1;}\n']],{linkFlags:'-rpath=/opt/lib',sdlDynamic:true});
const dyn=r.ok&&prog(r);check(r.ok&&/\$ORIGIN:\/opt\/lib/.test(sh(`readelf -d ${dyn}`))&&/libSDL3\.so\.0/.test(sh(`readelf -d ${dyn}`)),'musl dynamic (SDL3): -rpath adds to $ORIGIN and the program needs libSDL3.so.0');
// Errors are the linker's own words
for(const [label,target,flags,pattern] of [['an unknown option','linux-x86_64','--no-such-flag',/unknown argument '--no-such-flag'/],['a missing library','linux-x86_64','-lnothere',/unable to find library -lnothere/]]){
  const e=await build(target,[['main.c','int g=5; int *pg=&g; int main(void){return *pg;}\n']],{linkFlags:flags});
  check(!e.ok&&pattern.test(e.log+e.msg),`error shown for ${label}`);
}
// WebAssembly
const W=['main.c','#include <stdio.h>\nint main(void){puts("wasm ok");return 0;}\nint exported(void){return 7;}\n'];
const wasmInfo=async(flags)=>{const e=await build('wasi',[W],{linkFlags:flags});if(!e.ok)return {ok:false,log:e.log};
  const bytes=e.files.find(f=>f.name==='program.wasm').bytes;
  return {ok:true,files:e.files.map(f=>f.name),size:bytes.length,exports:await p.evaluate(async b=>WebAssembly.Module.exports(await WebAssembly.compile(new Uint8Array(b).buffer)).map(x=>x.name),bytes)};};
let w=await wasmInfo('--export=exported');check(w.ok&&w.exports.includes('exported'),'wasm: --export=exported');
const base=await wasmInfo('');const stripped=await wasmInfo('--strip-all');check(stripped.ok&&stripped.size<base.size/4,`wasm: --strip-all shrinks the program (${base.size} -> ${stripped.size})`);
w=await wasmInfo('--stack-first -z stack-size=262144 --initial-memory=33554432 --max-memory=134217728');check(w.ok,'wasm: --stack-first, a smaller stack and memory limits link');
w=await wasmInfo('-Map=w.map');check(w.ok&&w.files.includes('w.map'),'wasm: -Map=w.map is handed back');
w=await wasmInfo('--bogus');check(!w.ok&&/unknown argument/.test(w.log),'wasm: an unknown option is the linker\'s error');
// Windows, macOS, Cosmopolitan
const HELLO=['main.c','#include <stdio.h>\nint main(void){puts("hi");return 0;}\n'];
let o=await build('windows-x86_64',[HELLO],{linkFlags:'-Map=win.map --gc-sections'});check(o.ok&&o.files.some(f=>f.name==='win.map'),'Windows: --gc-sections and -Map=win.map');
const sm=await build('windows-x86_64',[HELLO],{linkFlags:'-s'});check(sm.ok&&sm.files.find(f=>f.name==='program.exe').bytes.length<o.files.find(f=>f.name==='program.exe').bytes.length,'Windows: -s strips the program');
o=await build('macos-x86_64',[HELLO],{linkFlags:'-dead_strip -map m.map -rpath @loader_path/lib'});check(o.ok&&o.files.some(f=>f.name==='m.map'),'macOS: -dead_strip, -map and -rpath');
o=await build('cosmo-x86_64',[HELLO],{linkFlags:'--gc-sections -Map=c.map'});check(o.ok&&o.files.some(f=>f.name==='c.map'),'Cosmopolitan: --gc-sections and -Map');
o=await build('cosmo-fat',[HELLO],{linkFlags:'-Map=f.map'});check(o.ok&&o.files.some(f=>f.name==='f.map'),'Cosmopolitan fat: -Map applies to both links');
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
