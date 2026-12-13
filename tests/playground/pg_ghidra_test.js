// Build for several targets and look at the C that Ghidra's decompiler (WebAssembly) recovers in the Decompile panel.
const {start,check,summary}=require('./pg2_lib.js');
const SRC=`#include <stdio.h>
int fib(int n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }
int sum(const int* a, int n) { int s = 0; for (int i = 0; i < n; ++i) s += a[i] * 2; return s; }
int main(void) { int v[5] = {1,2,3,4,5}; printf("%d %d\\n", fib(10), sum(v, 5)); return 0; }
`;
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
await p.evaluate(s=>{vfs.delete('main.cpp');vfs.set('main.c',{bytes:new TextEncoder().encode(s),build:true});renderFiles();openFile('main.c')},SRC);
const targets=[['linux-x86_64','x86:LE:64','x86-64'],['linux-aarch64','AARCH64','AArch64'],['glibc-x86_64','x86:LE:64','glibc x86-64'],['windows-x86_64','x86:LE:64','Windows x86-64'],['macos-arm64','AARCH64','macOS arm64'],['linux-riscv64','RISCV','RISC-V'],['linux-arm','ARM','ARM'],['linux-i386','x86:LE:32','Linux i386'],['glibc-i386','x86:LE:32','glibc i386'],['windows-aarch64','AARCH64','Windows ARM64'],['macos-x86_64','x86:LE:64','macOS Intel'],['glibc-aarch64','AARCH64','glibc ARM64'],['glibc-arm','ARM','glibc ARM'],['glibc-riscv64','RISCV','glibc RISC-V']];
for(const [id,arch,label] of targets){
  await p.selectOption('#target',id);
  await p.click('#build');
  await p.waitForFunction(()=>/Built for|failed/.test(document.getElementById('status').textContent),null,{timeout:600000});
  if(/failed/.test(await p.textContent('#status'))){check(false,label+': build failed');continue}
  await p.click('#tabDecompile');
  await p.waitForFunction(()=>document.getElementById('decompFunc').options.length>0,null,{timeout:30000}).catch(()=>{});
  const funcs=await p.evaluate(()=>[...document.getElementById('decompFunc').options].map(o=>o.value).slice(0,6));
  check(funcs.includes('fib')&&funcs.includes('main')&&funcs[0]==='main','%s: your functions come first (%s)'.replace('%s',label).replace('%s',funcs.join(',')));
  await p.selectOption('#decompFunc','fib');
  await p.waitForFunction(()=>/fib\(/.test(document.getElementById('decompOut').textContent)&&!/Decompiling/.test(document.getElementById('decompOut').textContent),null,{timeout:120000}).catch(()=>{});
  const c=await p.textContent('#decompOut');
  check(/fib\(/.test(c)&&/return/.test(c)&&/(if|while|for)/.test(c),label+': fib decompiled to C ('+c.replace(/\s+/g,' ').slice(0,110)+')');
  const note=await p.textContent('#decompNote');check(note.includes(arch),label+': the note names the architecture ('+note.slice(0,70)+')');
  if(id==='linux-x86_64'){
    await p.selectOption('#decompFunc','sum');
    await p.waitForFunction(()=>/sum\(/.test(document.getElementById('decompOut').textContent),null,{timeout:60000}).catch(()=>{});
    check(/sum\(/.test(await p.textContent('#decompOut')),'sum decompiled too');
  }
  await p.click('#tabBuild');
}
// Cosmopolitan: the x86-64 .com, ARM64 and fat builds are decompiled from the ELF files they were made from
for(const [id,labels] of [['cosmo-x86_64',['x86-64']],['cosmo-aarch64',[]],['cosmo-fat',['x86-64','ARM64']]]){
  await p.selectOption('#target',id);await p.click('#build');
  await p.waitForFunction(()=>/Built for|failed/.test(document.getElementById('status').textContent),null,{timeout:900000});
  if(/failed/.test(await p.textContent('#status'))){check(false,id+': build failed');continue}
  await p.click('#tabDecompile');
  await p.waitForFunction(()=>document.getElementById('decompFunc').options.length>0,null,{timeout:30000}).catch(()=>{});
  const opts=await p.evaluate(()=>[...document.getElementById('decompImage').options].map(o=>o.textContent));
  check(labels.length<2?true:JSON.stringify(opts)===JSON.stringify(labels),id+': program choice '+JSON.stringify(opts));
  for(let i=0;i<Math.max(1,opts.length);i++){
    if(opts.length>1)await p.selectOption('#decompImage',String(i));
    await p.selectOption('#decompFunc','fib');
    await p.waitForFunction(()=>/fib\(/.test(document.getElementById('decompOut').textContent)&&!/Decompiling/.test(document.getElementById('decompOut').textContent),null,{timeout:120000}).catch(()=>{});
    const c=await p.textContent('#decompOut'),note=await p.textContent('#decompNote');
    check(/fib\(/.test(c)&&/return/.test(c),id+' '+(opts[i]||'')+': fib decompiled ('+note.slice(0,80)+')');
  }
  await p.click('#tabBuild');
}
// A universal Mach-O (as lipo makes) built from the two macOS builds: both slices can be chosen
const thin={};
for(const id of ['macos-x86_64','macos-arm64']){
  await p.selectOption('#target',id);await p.click('#build');
  await p.waitForFunction(()=>/Built for|failed/.test(document.getElementById('status').textContent),null,{timeout:600000});
  thin[id]=await p.evaluate(()=>[...lastExe.bytes]);
}
await p.evaluate(([a,b])=>{
  const A=new Uint8Array(a),B=new Uint8Array(b),pad=n=>Math.ceil(n/16384)*16384;
  const offA=16384,offB=offA+pad(A.length),out=new Uint8Array(offB+B.length),d=new DataView(out.buffer);
  d.setUint32(0,0xcafebabe);d.setUint32(4,2);
  d.setUint32(8,0x01000007);d.setUint32(12,3);d.setUint32(16,offA);d.setUint32(20,A.length);d.setUint32(24,14);
  d.setUint32(28,0x0100000c);d.setUint32(32,0);d.setUint32(36,offB);d.setUint32(40,B.length);d.setUint32(44,14);
  out.set(A,offA);out.set(B,offB);
  lastExe={name:'universal',bytes:out,target:lastExe.target,images:[]};decompiled=null;imageListFor=null;refreshDecompile();
},[thin['macos-x86_64'],thin['macos-arm64']]);
await p.waitForFunction(()=>document.getElementById('decompFunc').options.length>0,null,{timeout:30000});
await p.click('#tabDecompile');
check(JSON.stringify(await p.evaluate(()=>[...document.getElementById('decompImage').options].map(o=>o.textContent)))===JSON.stringify(['x86-64','ARM64']),'a universal Mach-O offers its two slices');
for(const [i,arch] of [[0,'x86:LE:64'],[1,'AARCH64']]){
  await p.selectOption('#decompImage',String(i));
  await p.waitForFunction(a=>document.getElementById('decompNote').textContent.includes(a),arch,{timeout:30000}).catch(()=>{});
  await p.selectOption('#decompFunc','fib');
  await p.waitForFunction(()=>/fib\(/.test(document.getElementById('decompOut').textContent)&&!/Decompiling/.test(document.getElementById('decompOut').textContent),null,{timeout:120000}).catch(()=>{});
  check(/fib\(/.test(await p.textContent('#decompOut'))&&(await p.textContent('#decompNote')).includes(arch),'universal Mach-O slice '+i+' ('+arch+') decompiles');
}
// WebAssembly has no program to decompile here
await p.selectOption('#target','wasi');await p.click('#build');
await p.waitForFunction(()=>/Built for|failed/.test(document.getElementById('status').textContent),null,{timeout:300000});
await p.click('#tabDecompile');
const wnote=await p.textContent('#decompNote');check(/not supported|can't|reads ELF/i.test(wnote)||/wasm/i.test(wnote),'a WebAssembly build gets an explanation ('+wnote.slice(0,100)+')');
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0);
})();
