// macOS: with "Link SDL3 dynamically" off, SDL3 must be inside the program, whatever was built before in the
// same page session (an earlier dynamic build leaves libSDL3.dylib in the sysroot, and `-lSDL3` used to pick it).
// Needs llvm-objdump (LLVM_OBJDUMP, default llvm-objdump-20) to list what the program loads.
const {start,check,summary,fs}=require('./pg2_lib.js');const cp=require('child_process');
const SRC='#define SDL_MAIN_USE_CALLBACKS 1\n#include <SDL3/SDL.h>\n#include <SDL3/SDL_main.h>\nSDL_AppResult SDL_AppInit(void **s,int c,char**v){return SDL_Init(SDL_INIT_VIDEO)?SDL_APP_SUCCESS:SDL_APP_FAILURE;}\nSDL_AppResult SDL_AppEvent(void*s,SDL_Event*e){return SDL_APP_CONTINUE;}\nSDL_AppResult SDL_AppIterate(void*s){return SDL_APP_SUCCESS;}\nvoid SDL_AppQuit(void*s,SDL_AppResult r){}\n';
const dump=bytes=>{const f='/tmp/_mac_prog.bin';fs.writeFileSync(f,Buffer.from(bytes));
  return cp.execSync(`${process.env.LLVM_OBJDUMP||'llvm-objdump-20'} --macho --dylibs-used ${f}`,{encoding:'utf8'}).split('\n').map(l=>l.trim().split(' ')[0]).filter(l=>l.startsWith('/')||l.startsWith('@'));};
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady,null,{timeout:60000});
const build=(dyn,headless)=>p.evaluate(async({src,dyn,headless})=>{
  const r=await request({id:'project',target:'macos-x86_64',files:[{path:'main.c',bytes:new TextEncoder().encode((headless?'#define WASMCLANG_SDL_HEADLESS\n':'')+src).buffer,build:true}],wasm3:[],warn:[],sdlDynamic:dyn,run:false});
  return {ok:r.ok,msg:r.message,files:(r.files||[]).map(f=>({name:f.name,bytes:[...new Uint8Array(f.bytes)]}))};},{src:SRC,dyn,headless});
const steps=[['dynamic',true,false],['static, Cocoa (after a dynamic build)',false,false],['static, headless',false,true],['static, Cocoa (after headless)',false,false]];
for(const [label,dyn,headless] of steps){
  const r=await build(dyn,headless);check(r.ok,label+' builds '+(r.msg||''));if(!r.ok)continue;
  const libs=dump(r.files.find(f=>f.name==='program').bytes);const hasSdl=libs.some(l=>/libSDL3/.test(l)),hasAppKit=libs.some(l=>/AppKit/.test(l));
  const names=r.files.map(f=>f.name);
  if(dyn)check(hasSdl&&names.includes('libSDL3.0.dylib'),label+': loads @rpath/libSDL3.0.dylib and offers it');
  else check(!hasSdl&&!names.includes('libSDL3.0.dylib')&&hasAppKit===!headless,label+': SDL3 is inside the program (no libSDL3 dylib needed), '+(headless?'without':'with')+' the Cocoa frameworks: '+libs.join(' '));
}
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
