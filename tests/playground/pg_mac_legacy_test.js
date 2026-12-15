// macOS Intel, OS X 10.8+ (macos-legacy-x86_64): the page builds the C self-test and the C++ self-test for it, and the
// programs must be ones OS X 10.8 can load: LC_VERSION_MIN_MACOSX 10.8, LC_MAIN, the classic dyld info (no chained
// fixups, no exports trie command), every symbol bound when the program starts one that 10.8 has, and no instruction
// newer than the Core 2. With DARLING=1 both also run under Darling (a current macOS, so that run does not prove 10.8).
// An SDL3 program must be refused with a message (SDL3 needs 10.13). Needs llvm-objdump (LLVM_OBJDUMP, default llvm-objdump-20).
const {start,check,summary,fs}=require('./pg2_lib.js');const cp=require('child_process');const path=require('path');
const OBJDUMP=process.env.LLVM_OBJDUMP||'llvm-objdump-20';
const ROOT=path.join(__dirname,'..','..');
// Bound when the program starts (not lazily): each must exist on 10.8. Lazily bound symbols fail only when called, and a
// weak import (such as compiler-rt's use of _availability_version_check, macOS 11) is left null where the system lacks it.
const OLD_ENOUGH=new Set(['dyld_stub_binder','__DefaultRuneLocale','___stack_chk_guard','___stderrp','___stdinp','___stdoutp',
  '__tlv_bootstrap','_free','_malloc','_environ','___error','_errno']);
const NEWER_THAN_CORE2=/^(v[a-z0-9]+|ptest|pblend[a-z]*|pmin[su][dw]|pmax[su][dw]|round[sp][sd]|popcnt|crc32|pinsr[bdq]|pextr[bdq]|pmulld|pcmpeqq|blendv?p[sd]|dpp[sd]|insertps|extractps|movntdqa|pcmp[ei]str[im]|lzcnt|tzcnt|andn|bextr|shlx|shrx|sarx|rorx|bzhi|pdep|pext|movbe|aes[a-z]+|pclmulqdq)$/;
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady,null,{timeout:60000});
const build=(name,src)=>p.evaluate(async({name,src})=>{
  const r=await request({id:'project',target:'macos-legacy-x86_64',files:[{path:name,bytes:new TextEncoder().encode(src).buffer,build:true}],wasm3:[],warn:[],sdlDynamic:false,run:false});
  return {ok:r.ok,msg:r.message||'',log:r.log||'',files:(r.files||[]).map(f=>({name:f.name,bytes:[...new Uint8Array(f.bytes)]}))};},{name,src});
for(const [name,file] of [['main.c','tests/mac_c_test.c'],['main.cpp','tests/mac_cxx_test.cpp']]){
  const r=await build(name,fs.readFileSync(path.join(ROOT,file),'utf8'));
  check(r.ok,file+' builds for macOS 10.8+ '+r.msg.slice(0,300));if(!r.ok)continue;
  const prog=r.files.find(f=>f.name==='program');check(!!prog,file+': offers "program"');if(!prog)continue;
  const f=`/tmp/_mac_legacy_${path.basename(file)}.bin`;fs.writeFileSync(f,Buffer.from(prog.bytes),{mode:0o755});
  const hdr=cp.execSync(`${OBJDUMP} --macho --private-headers ${f}`,{encoding:'utf8'});
  const cmds=[...hdr.matchAll(/^ +cmd (LC_\w+)/gm)].map(m=>m[1]);
  check(/cmd LC_VERSION_MIN_MACOSX\n.*\n +version 10\.8\n/.test(hdr)&&!cmds.includes('LC_BUILD_VERSION'),file+': minimum version 10.8 (LC_VERSION_MIN_MACOSX)');
  check(cmds.includes('LC_MAIN')&&cmds.includes('LC_DYLD_INFO_ONLY')&&!cmds.some(c=>/CHAINED_FIXUPS|EXPORTS_TRIE/.test(c)),file+': LC_MAIN and the classic dyld info: '+[...new Set(cmds)].join(' '));
  const bound=cp.execSync(`${OBJDUMP} --macho --bind ${f}`,{encoding:'utf8'}).split('\n').filter(l=>/^__/.test(l)&&!/weak_import/.test(l)).map(l=>l.trim().split(/\s+/)[6]).filter(Boolean);  // segment section address type addend dylib symbol [weak_import]
  const unknown=[...new Set(bound)].filter(s=>!OLD_ENOUGH.has(s)&&!/^__Z/.test(s));
  check(unknown.length===0,file+': every symbol bound at start exists on 10.8 '+unknown.join(' '));
  const insns=cp.execSync(`${OBJDUMP} -d --no-show-raw-insn ${f}`,{encoding:'utf8',maxBuffer:1<<28}).split('\n').map(l=>(l.split('\t')[1]||'').trim().split(/\s+/)[0]).filter(Boolean);
  const newer=[...new Set(insns.filter(i=>NEWER_THAN_CORE2.test(i)))];
  check(newer.length===0,file+': no instruction newer than the Core 2 '+newer.join(' '));
  if(process.env.DARLING==='1'){
    const run=cp.spawnSync('darling',['shell','/bin/sh','-c',`MAC_C_SKIP_SOCKETS=1 /Volumes/SystemRoot${f}`],{encoding:'utf8',timeout:300000});
    check(run.status===0&&/ checks, 0 failed/.test(run.stdout),file+' runs under Darling: '+(run.stdout.trim().split('\n').pop()||'')+' '+(run.stderr||'').slice(0,200));
  }
}
const sdl=await build('main.c','#include <SDL3/SDL.h>\nint main(void){return SDL_Init(0)?0:1;}\n');
check(!sdl.ok&&/SDL3 isn't available for macOS Intel, OS X 10\.8\+/.test(sdl.msg+sdl.log),'an SDL3 program is refused with a message: '+(sdl.msg||sdl.log).slice(0,200));
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
