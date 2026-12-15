// The old-Intel-Mac targets, macOS Intel, OS X 10.8+ (macos-legacy-x86_64) and OS X 10.6+ (macos-legacy106-x86_64): the page
// builds the C self-test and the C++ self-test for each, and the programs must be ones that OS X version can load:
// LC_VERSION_MIN_MACOSX with that version, the entry point command it reads (LC_MAIN from 10.8 on; LC_UNIXTHREAD, whose rip is
// crt1.o's `start`, for 10.6), the classic dyld info (no chained fixups, no exports trie command), every symbol bound when the
// program starts one that version has (no thread-local storage before 10.7), and no instruction newer than the Core 2. With
// DARLING=1 they also run under Darling (a current macOS, so that run does not prove 10.6 or 10.8). An SDL3 program must be
// refused with a message (SDL3 needs 10.13), and thread_local is a compile error for 10.6. Needs llvm-objdump and llvm-nm
// (LLVM_OBJDUMP, LLVM_NM; default llvm-objdump-20, llvm-nm-20).
const {start,check,summary,fs}=require('./pg2_lib.js');const cp=require('child_process');const path=require('path');
const OBJDUMP=process.env.LLVM_OBJDUMP||'llvm-objdump-20',NM=process.env.LLVM_NM||'llvm-nm-20';
const ROOT=path.join(__dirname,'..','..');
// Bound when the program starts (not lazily): each must exist on that version. Lazily bound symbols fail only when called, and a
// weak import (such as compiler-rt's use of _availability_version_check, macOS 11) is left null where the system lacks it.
const OLD_ENOUGH=new Set(['dyld_stub_binder','__DefaultRuneLocale','___stack_chk_guard','___stderrp','___stdinp','___stdoutp',
  '_free','_malloc','_environ','___error','_errno']);
const NEWER_THAN_CORE2=/^(v[a-z0-9]+|ptest|pblend[a-z]*|pmin[su][dw]|pmax[su][dw]|round[sp][sd]|popcnt|crc32|pinsr[bdq]|pextr[bdq]|pmulld|pcmpeqq|blendv?p[sd]|dpp[sd]|insertps|extractps|movntdqa|pcmp[ei]str[im]|lzcnt|tzcnt|andn|bextr|shlx|shrx|sarx|rorx|bzhi|pdep|pext|movbe|aes[a-z]+|pclmulqdq)$/;
const TARGETS=[{id:'macos-legacy-x86_64',label:'OS X 10.8+',min:'10.8',entry:'LC_MAIN',tlv:true},
               {id:'macos-legacy106-x86_64',label:'OS X 10.6+',min:'10.6',entry:'LC_UNIXTHREAD',tlv:false}];
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady,null,{timeout:60000});
const build=(target,name,src)=>p.evaluate(async({target,name,src})=>{
  const r=await request({id:'project',target,files:[{path:name,bytes:new TextEncoder().encode(src).buffer,build:true}],wasm3:[],warn:[],sdlDynamic:false,run:false});
  return {ok:r.ok,msg:r.message||'',log:r.log||'',files:(r.files||[]).map(f=>({name:f.name,bytes:[...new Uint8Array(f.bytes)]}))};},{target,name,src});
for(const T of TARGETS){
  for(const [name,file] of [['main.c','tests/mac_c_test.c'],['main.cpp','tests/mac_cxx_test.cpp']]){
    const what=`${T.label}, ${file}`;
    const r=await build(T.id,name,fs.readFileSync(path.join(ROOT,file),'utf8'));
    check(r.ok,what+' builds '+r.msg.slice(0,300));if(!r.ok)continue;
    const prog=r.files.find(f=>f.name==='program');check(!!prog,what+': offers "program"');if(!prog)continue;
    const f=`/tmp/_mac_legacy_${T.min}_${path.basename(file)}.bin`;fs.writeFileSync(f,Buffer.from(prog.bytes),{mode:0o755});
    const hdr=cp.execSync(`${OBJDUMP} --macho --private-headers ${f}`,{encoding:'utf8'});
    const cmds=[...hdr.matchAll(/^ +cmd (LC_\w+)/gm)].map(m=>m[1]);
    check(new RegExp(`cmd LC_VERSION_MIN_MACOSX\\n.*\\n +version ${T.min.replace('.','\\.')}\\n`).test(hdr)&&!cmds.includes('LC_BUILD_VERSION'),what+': minimum version '+T.min+' (LC_VERSION_MIN_MACOSX)');
    check(cmds.includes(T.entry)&&!cmds.includes(T.entry==='LC_MAIN'?'LC_UNIXTHREAD':'LC_MAIN')&&cmds.includes('LC_DYLD_INFO_ONLY')&&!cmds.some(c=>/CHAINED_FIXUPS|EXPORTS_TRIE/.test(c)),
          what+': '+T.entry+' and the classic dyld info: '+[...new Set(cmds)].join(' '));
    if(T.entry==='LC_UNIXTHREAD'){
      const rip=BigInt((/ rip +(0x[0-9a-f]+)/.exec(hdr)||[])[1]||'0');
      const startSym=cp.execSync(`${NM} ${f}`,{encoding:'utf8'}).split('\n').find(l=>/ T start$/.test(l));
      check(startSym&&BigInt('0x'+startSym.split(' ')[0])===rip,what+': LC_UNIXTHREAD starts at crt1.o\'s start '+(startSym||'(no start symbol)')+' rip 0x'+rip.toString(16));
    }
    const bound=cp.execSync(`${OBJDUMP} --macho --bind ${f}`,{encoding:'utf8'}).split('\n').filter(l=>/^__/.test(l)&&!/weak_import/.test(l)).map(l=>l.trim().split(/\s+/)[6]).filter(Boolean);  // segment section address type addend dylib symbol [weak_import]
    const unknown=[...new Set(bound)].filter(s=>!(OLD_ENOUGH.has(s)||(T.tlv&&s==='__tlv_bootstrap'))&&!/^__Z/.test(s));
    check(unknown.length===0,what+': every symbol bound at start exists on '+T.min+' '+unknown.join(' '));
    if(!T.tlv)check(!/__thread_vars/.test(hdr),what+': no thread-local variables (10.6 has none)');
    if(!T.tlv&&/\.cpp$/.test(file)){   // libc++'s wide conversions: 10.6's own copies of mbsnrtowcs_l and wcsnrtombs_l (10.7) are inside
      const defined=cp.execSync(`${NM} ${f}`,{encoding:'utf8'});
      check(/ T _mbsnrtowcs_l$/m.test(defined)&&/ T _wcsnrtombs_l$/m.test(defined),what+': mbsnrtowcs_l and wcsnrtombs_l are in the program');
    }
    const insns=cp.execSync(`${OBJDUMP} -d --no-show-raw-insn ${f}`,{encoding:'utf8',maxBuffer:1<<28}).split('\n').map(l=>(l.split('\t')[1]||'').trim().split(/\s+/)[0]).filter(Boolean);
    const newer=[...new Set(insns.filter(i=>NEWER_THAN_CORE2.test(i)))];
    check(newer.length===0,what+': no instruction newer than the Core 2 '+newer.join(' '));
    if(process.env.DARLING==='1'){
      const run=cp.spawnSync('darling',['shell','/bin/sh','-c',`MAC_C_SKIP_SOCKETS=1 /Volumes/SystemRoot${f} one two`],{encoding:'utf8',timeout:300000});
      check(run.status===0&&/ checks, 0 failed/.test(run.stdout),what+' runs under Darling: '+(run.stdout.trim().split('\n').pop()||'')+' '+(run.stderr||'').slice(0,200));
    }
  }
  const sdl=await build(T.id,'main.c','#include <SDL3/SDL.h>\nint main(void){return SDL_Init(0)?0:1;}\n');
  check(!sdl.ok&&new RegExp(`SDL3 isn't available for macOS Intel, OS X ${T.min.replace('.','\\.')}\\+`).test(sdl.msg+sdl.log),T.label+': an SDL3 program is refused with a message: '+(sdl.msg||sdl.log).slice(0,200));
}
// 10.6: environ, argv and the exit status through crt1.o's start and the ProgramVars record.
const env=await build('macos-legacy106-x86_64','main.c','#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\nextern char **environ;\nint main(int argc,char **argv){int n=0;for(char **e=environ;*e;e++)n+=strncmp(*e,"LEGACY_T=",9)==0;printf("%d %s %s %d %s\\n",argc,argv[1],argv[2],n,getenv("LEGACY_T"));return 7;}\n');
check(env.ok,'OS X 10.6+: the environ program builds '+env.msg.slice(0,200));
if(env.ok&&process.env.DARLING==='1'){
  const f='/tmp/_mac_legacy_env.bin';fs.writeFileSync(f,Buffer.from(env.files.find(x=>x.name==='program').bytes),{mode:0o755});
  const run=cp.spawnSync('darling',['shell','/bin/sh','-c',`LEGACY_T=yes /Volumes/SystemRoot${f} a b`],{encoding:'utf8',timeout:120000});
  check(run.status===7&&run.stdout.trim()==='3 a b 1 yes','OS X 10.6+: argv, environ, getenv and the exit status under Darling: '+JSON.stringify(run.stdout)+' status '+run.status);
}
const tl=await build('macos-legacy106-x86_64','main.c','_Thread_local int x;\nint main(void){return x;}\n');
check(!tl.ok&&/thread-local storage is not supported/.test(tl.msg+tl.log),'OS X 10.6+: _Thread_local is refused by the compiler');
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
