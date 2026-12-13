// Compiler options (the Compiler panel): driver-style flags are translated for clang -cc1 and used for every source file.
// Runs x86-64 Linux programs here; checks other things with readelf. Needs readelf.
const {start,check,summary,fs}=require('./pg2_lib.js');const cp=require('child_process');
const sh=c=>{try{return cp.execSync(c,{encoding:'utf8',stdio:['ignore','pipe','pipe'],timeout:120000})}catch(e){return 'ERR '+(e.stdout||'')+(e.stderr||'')}};
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
const req=(msg,files)=>p.evaluate(async({msg,files})=>{
  const fl=files.map(f=>({path:f[0],bytes:new TextEncoder().encode(f[1]).buffer,build:/\.(c|cpp)$/.test(f[0])}));
  const r=await request({exceptions:undefined,wasm3:[],warn:[],run:false,files:fl,...msg});
  return {ok:r.ok,msg:r.message,log:r.log,command:r.command,out:r.output,files:(r.files||[]).map(f=>({name:f.name,bytes:[...new Uint8Array(f.bytes)]}))};},{msg,files});
let n=0;const prog=r=>{const f=r.files.find(x=>x.name==='program');const path='/tmp/_cf'+(n++);fs.writeFileSync(path,Buffer.from(f.bytes),{mode:0o755});return path};
const build=(target,files,compilerFlags,extra={})=>req({id:'project',target,compilerFlags,...extra},files);
const fail=r=>r.log.split('\n').filter(l=>/error/.test(l)).slice(0,3).join(' | ')||r.msg;
const MAIN='#include <stdio.h>\nint main(void){\n#ifdef GREETING\n puts(GREETING);\n#endif\n#if defined(__PIC__)\n puts("pic");\n#endif\n#if defined(__PIE__)\n puts("pie");\n#endif\n return 0; }\n';
let r=await build('linux-x86_64',[['main.c',MAIN]],'-DGREETING="\\"hello flags\\"" -fPIC');
check(r.ok&&/hello flags/.test(sh(prog(r)))&&/pic/.test(sh(prog(r))),'musl static: -DGREETING=... and -fPIC define __PIC__ ('+(r.ok?'':fail(r))+')');
r=await build('linux-x86_64',[['main.c',MAIN]],'-fPIE');
let f=r.ok&&prog(r);check(r.ok&&/pie/.test(sh(f)),'-fPIE defines __PIE__');
r=await build('linux-x86_64',[['main.c',MAIN]],'-fPIC','');
r=await build('linux-x86_64',[['main.c',MAIN]],'-fPIC',{linkFlags:'-pie'});
f=r.ok&&prog(r);check(r.ok&&/Type:\s+DYN/.test(sh(`readelf -h ${f}`))&&/pic/.test(sh(f)),'musl static: -fPIC with -pie is a static-pie that runs ('+(r.ok?'':fail(r))+')');
r=await build('linux-x86_64',[['main.c',MAIN]],'-fPIC',{linkFlags:'-pie',sdlDynamic:true});
r=await build('glibc-x86_64',[['main.c',MAIN]],'-fPIC -DGREETING="\\"glibc\\""',{linkFlags:'-pie'});
f=r.ok&&prog(r);check(r.ok&&/Type:\s+DYN/.test(sh(`readelf -h ${f}`))&&/INTERP/.test(sh(`readelf -lW ${f}`))&&/glibc/.test(sh(f)),'glibc: -fPIC with -pie is a PIE executable that runs ('+(r.ok?'':fail(r))+')');
r=await build('glibc-x86_64',[['main.c',MAIN]],'-fPIC');
f=r.ok&&prog(r);check(r.ok&&/pic/.test(sh(f)),'glibc: -fPIC alone');
// Standards: a -std=c++20 reaches C++ files only, -std=c11 only C files
r=await build('linux-x86_64',[['a.c','int main(void){return 0;}\n'],['b.cpp','#include <version>\nint f(){return __cplusplus>=202002L?0:1;}\n']],'-std=c11 -std=c++20');
check(r.ok,'-std=c11 and -std=c++20 together: each language gets its own ('+(r.ok?'':fail(r))+')');
// Include folders and -include
r=await build('linux-x86_64',[['inc/val.h','#define VAL 41\n'],['cfg.h','#define EXTRA 1\n'],['main.c','#include <stdio.h>\n#include "val.h"\nint main(void){printf("%d\\n",VAL+EXTRA);return 0;}\n']],'-Iinc -include cfg.h');
check(r.ok&&/^42/.test(sh(prog(r))),'-Iinc and -include cfg.h name files of the project ('+(r.ok?'':fail(r))+')');
// Optimisation and debug information
r=await build('linux-x86_64',[['main.c','int main(void){return 0;}\n']],'-O3 -g');
f=r.ok&&prog(r);check(r.ok&&/debug_info/.test(sh(`readelf -S ${f}`)),'-g adds DWARF debug information');
// Warnings are the compiler's own
r=await build('linux-x86_64',[['main.c','int main(void){int unused; return 0;}\n']],'-Wall -Werror');
check(!r.ok&&/unused/.test(r.log+r.msg),'-Wall -Werror turns a warning into an error');
// Driver options that clang -cc1 spells differently (it said "unknown argument" for them): they are translated, or dropped when cc1 does it anyway
const CHAR='#include <stdio.h>\nint main(void){char c=200;printf("%d\\n",c>0);return 0;}\n';
r=await build('linux-x86_64',[['main.c',CHAR]],'-fno-strict-aliasing -fstrict-aliasing -fsigned-char -fno-math-errno -ftrapping-math -fno-trapping-math');
check(r.ok&&/^0/.test(sh(prog(r))),'-fno-strict-aliasing, -fsigned-char, -fno-math-errno and the trapping-math options are accepted ('+(r.ok?'':fail(r))+')');
r=await build('linux-x86_64',[['main.c',CHAR]],'-funsigned-char');
check(r.ok&&/^1/.test(sh(prog(r))),'-funsigned-char makes char unsigned ('+(r.ok?'':fail(r))+')');
r=await build('linux-x86_64',[['main.c','int f(int *a, short *b){*a=1;*b=2;return *a;}\nint main(void){int x=0;return f(&x,(short*)&x)==2?0:1;}\n']],'-O2 -fno-strict-aliasing');
check(r.ok&&sh(prog(r)+'; echo exit=$?').includes('exit=0'),'-fno-strict-aliasing: the store through the short pointer is seen ('+(r.ok?'':fail(r))+')');
// Bad option is reported
r=await build('linux-x86_64',[['main.c','int main(void){return 0;}\n']],'-fno-such-thing');
check(!r.ok,'an unknown option is an error ('+(r.log||r.msg).split('\n')[0]+')');
// -fno-exceptions in C++
r=await build('linux-x86_64',[['main.cpp','int main(){return 0;}\n']],'-fno-exceptions -fno-rtti');
check(r.ok,'C++ with -fno-exceptions -fno-rtti ('+(r.ok?'':fail(r))+')');
// WebAssembly
r=await build('wasi',[['main.c','#include <stdio.h>\nint main(void){puts(MSG);return 0;}\n']],'-DMSG="\\"wasm flags\\"" -O2');
check(r.ok,'wasm: -DMSG=... builds ('+(r.ok?'':fail(r))+')');
// Previews
const pv=await req({id:'compilepreview',target:'linux-x86_64',path:'main.c',compilerFlags:'-fPIC -O3 -DX=1 -Iinc'},[['main.c','int main(void){return 0;}\n'],['inc/a.h','']]);
check(pv.ok&&/-pic-level 2/.test(pv.command)&&/-DX=1/.test(pv.command)&&/-I \/\S*\/inc/.test(pv.command),'preview shows the translated command: '+(pv.command||pv.msg).split('\n')[0].slice(0,200));
const pw=await req({id:'compilepreview',target:'wasi',path:'main.cpp',compilerFlags:'-std=c++20 -O3'},[['main.cpp','int main(){}\n']]);
check(pw.ok&&/-std=c\+\+20/.test(pw.command),'wasm preview contains -std=c++20');
// The panel
await p.click('#tabCompiler');await p.fill('#compileFlags','-fPIC -DZ=9');
await p.waitForFunction(()=>/-DZ=9/.test(document.getElementById('compileCommandRun').textContent),null,{timeout:20000});
check(true,'panel: the command preview follows the box');
check(await p.evaluate(()=>localStorage.getItem('playground-compileflags'))==='-fPIC -DZ=9','panel: the box is remembered');
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0);
})();
