// The Linker panel: the commands shown, extra options and a linker script from the project reaching the real link,
// and the Run button at the top right, in the row of the file tabs.
const {start,check,summary,fs}=require('./pg2_lib.js');const cp=require('child_process');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
check(await p.isVisible('#tabrow #editorActions #run')&&!(await p.$('#activitybar #run')),'Run is the play button at the top right of the editor, not in the activity bar');
await p.click('#tabLinker');
await p.waitForFunction(()=>/wasm-ld/.test(document.getElementById('linkCommandRun').textContent)&&/ld\.lld/.test(document.getElementById('linkCommandBuild').textContent),null,{timeout:120000});
const run0=await p.textContent('#linkCommandRun'),build0=await p.textContent('#linkCommandBuild');
check(/-z stack-size=1048576/.test(run0)&&/<object files>/.test(run0),'Run command shown: '+run0.slice(0,90));
check(/ld\.lld .*-static/.test(build0),'Build command shown for the chosen system: '+build0.slice(0,90));
await p.fill('#linkFlags','--stack-first -z stack-size=65536');
await p.waitForFunction(()=>/stack-size=65536/.test(document.getElementById('linkCommandRun').textContent)&&/--stack-first/.test(document.getElementById('linkCommandBuild').textContent),null,{timeout:60000});
check(true,'extra options appear in both commands at once');
const link=(target,files,extra)=>p.evaluate(async({target,files,extra})=>{
  const r=await request({id:'project',target,files:files.map(f=>({path:f[0],bytes:new TextEncoder().encode(f[1]).buffer,build:/\.(c|cpp)$/.test(f[0])})),wasm3:[],warn:[],run:false,...extra});
  return {ok:r.ok,msg:r.message,log:r.log,files:(r.files||[]).filter(f=>f.name==='program'||f.name==='program.wasm').map(f=>[...new Uint8Array(f.bytes)])};},{target,files,extra});
const MAIN=['main.c','#include <stdio.h>\nint main(void){puts("hi");return 0;}\n'];
let r=await link('wasi',[MAIN],{linkFlags:'--stack-first -z stack-size=65536'});
check(r.ok&&/-z stack-size=65536/.test(r.log)&&/--stack-first/.test(r.log),'the options reach the real wasm-ld command');
r=await link('wasi',[MAIN],{linkFlags:'--no-such-option'});
check(!r.ok||/unknown argument|no-such-option/.test(r.log+r.msg),'a bad option makes the link fail, so the options really are used');
r=await link('linux-x86_64',[MAIN,['note.ld','SECTIONS { .mynote : { BYTE(0x42) BYTE(0x43) } }\nINSERT AFTER .rodata;\n']],{linkScript:'note.ld'});
let ok=false;if(r.ok&&r.files[0]){fs.writeFileSync('/tmp/_ldscript_prog',Buffer.from(r.files[0]));ok=/\.mynote/.test(cp.execSync('readelf -SW /tmp/_ldscript_prog',{encoding:'utf8'}));}
check(r.ok&&/-T \/work\/note\.ld/.test(r.log)&&ok,'a linker script from the project is used: the output has its .mynote section');
r=await link('linux-x86_64',[MAIN,['bad.ld','this is { not a script\n']],{linkScript:'bad.ld'});
check(!r.ok&&/bad\.ld/.test(r.log+r.msg),'a broken script is reported by the linker');
// The script list follows the Explorer, and the choice is sent with Run and Build.
await p.evaluate(()=>{addFile('mine.ld',new TextEncoder().encode('SECTIONS {}\n'));renderFiles();});
check((await p.$$eval('#linkScript option',o=>o.map(x=>x.value))).includes('mine.ld'),'.ld files in the project are offered as linker scripts');
await p.selectOption('#linkScript','mine.ld');
await p.waitForFunction(()=>/-T \/work\/mine\.ld/.test(document.getElementById('linkCommandBuild').textContent),null,{timeout:60000});
check(!/-T/.test(await p.textContent('#linkCommandRun')),'the script is not added to the WebAssembly command (wasm-ld has no scripts)');
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
