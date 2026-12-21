// "Download all": a build with several files offers them as one .zip. Usage: node pg_download_all_test.js <siteDir> [target id]
const {start,check,summary,fs,path,here}=require('./pg2_lib.js');const cp=require('child_process');
(async()=>{
const target=process.argv[3]||'cosmo-x86_64';
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady);
await p.evaluate(()=>editor.setValue('#include <stdio.h>\nint main(void){puts("hi");return 0;}\n',-1));
await p.selectOption('#target',target);await p.click('#build');
await p.waitForFunction(()=>document.getElementById('build').disabled,null,{timeout:20000}).catch(()=>{});
await p.waitForFunction(()=>!document.getElementById('build').disabled,null,{timeout:400000});
const names=await p.$$eval('#filesBody a.download',a=>a.map(x=>x.download));
check(names.length>1,`${target} built ${names.length} files: ${names.join(', ')}`);
const all=await p.$('#filesAll a.downloadAll');check(!!all,'Download all link is shown');
if(all){
  const [dl]=await Promise.all([p.waitForEvent('download'),all.click()]);
  const zip=path.join(here,'dl',dl.suggestedFilename());fs.mkdirSync(path.dirname(zip),{recursive:true});await dl.saveAs(zip);
  check(/\.zip$/.test(zip),`zip name ${path.basename(zip)}`);
  const test=cp.spawnSync('unzip',['-t',zip],{encoding:'utf8'});check(test.status===0,'unzip -t: '+test.stdout.trim().split('\n').pop());
  const list=cp.spawnSync('unzip',['-Z1',zip],{encoding:'utf8'}).stdout.trim().split('\n');
  check(JSON.stringify(list.sort())===JSON.stringify([...names].sort()),'zip holds every built file');
  const out=fs.mkdtempSync(path.join(here,'dl','unz-'));cp.spawnSync('unzip',['-q',zip,'-d',out]);
  for(const n of names){const a=fs.readFileSync(path.join(out,n));
    const b=await p.evaluate(async n=>{const l=[...document.querySelectorAll('#filesBody a.download')].find(x=>x.download===n);return [...new Uint8Array(await (await fetch(l.href)).arrayBuffer())]},n);
    check(Buffer.compare(a,Buffer.from(b))===0,`${n}: same bytes as its own Download link`);}
  const modes=cp.spawnSync('unzip',['-Z',zip],{encoding:'utf8'}).stdout;check(/-rwxr-xr-x/.test(modes),'the program is executable in the zip');
  fs.rmSync(out,{recursive:true,force:true});fs.rmSync(zip);
}
check(t.errs.length===0,'no page errors '+t.errs.join(' | '));
await t.close();process.exit(summary()?1:0);
})();
