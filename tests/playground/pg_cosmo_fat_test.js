// Builds the "Cosmopolitan fat" target in the playground and runs both halves:
// the x86-64 half natively (Linux) and the ARM64 half under qemu-aarch64-static with
// Cosmopolitan's ape-aarch64.elf loader (path in APE_AARCH64_LOADER).
const {start,check,summary,path,fs}=require('./pg2_lib.js');const checkPE=require('./pecheck.js');const cp=require('child_process');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
await p.selectOption('#target','cosmo-fat');
await p.evaluate(()=>editor.setValue('#include <stdio.h>\nint main(void){ puts("fat hello"); return 0; }\n'));
await p.hover('#fileList li[data-path="main.cpp"]');await p.click('#fileList li[data-path="main.cpp"] .file-rename');await p.fill('#fileList input.rename','main.c');await p.press('#fileList input.rename','Enter');
await p.click('#build');await p.waitForFunction(()=>/Built for|failed/.test(document.getElementById('buildStatus').textContent),null,{timeout:300000});
check(/Built for/.test(await p.textContent('#buildStatus')),'fat build succeeded: '+(await p.textContent('#buildStatus')).slice(0,200));
const names=await p.$$eval('#files a.download',a=>a.map(x=>x.download));
check(names.includes('program.com'),'program.com offered: '+names.join());
check(/Apple silicon/.test(await p.textContent('#chmodHint')),'run hint mentions Apple silicon');
const [dl]=await Promise.all([p.waitForEvent('download'),p.click('#files a.download[download="program.com"]')]);
const f='/tmp/_fat.com';await dl.saveAs(f);fs.chmodSync(f,0o755);
const a=cp.spawnSync(f,{encoding:'utf8'});
check(a.status===0&&/fat hello/.test(a.stdout),'x86-64 half runs natively: '+JSON.stringify(a.stdout));
const loader=process.env.APE_AARCH64_LOADER;
if(loader){const b=cp.spawnSync('qemu-aarch64-static',[loader,f],{encoding:'utf8'});
 check(b.status===0&&/fat hello/.test(b.stdout),'ARM64 half runs under qemu (ape loader): '+JSON.stringify(b.stdout));}
const head=fs.readFileSync(f).subarray(0,2).toString();check(head==='MZ','starts with the MZ/shell header');
const pe=checkPE(fs.readFileSync(f));check(pe.length===0,'Windows PE headers and import table are well formed: '+pe.join('; '));
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
