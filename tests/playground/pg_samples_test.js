// The downloaded samples: "GCC c-torture tests" (make check runs them as WASI programs), "C self-test" (opens main.c, with its note) and "C self-test, Windows" (built in the page, run under Wine when installed).
const {start,check,summary}=require('./pg2_lib.js');const fs=require('fs'),os=require('os'),path=require('path'),cp=require('child_process');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
p.on('dialog',d=>d.accept());
const opts=await p.$$eval('#sample option',o=>o.map(x=>x.value));
const tort=opts.find(o=>/c-torture/.test(o)),self=opts.find(o=>/self-test/.test(o));
check(!!tort&&!!self,'the dropdown lists both samples: '+opts.join(' | '));
await p.selectOption('#sample',self);
await p.waitForFunction(()=>vfs.has('main.c'),null,{timeout:30000});
check(await p.evaluate(()=>new TextDecoder().decode(vfs.get('main.c').bytes).includes('C self-test')&&vfs.size===1),'C self-test: main.c holds the test and its note');
await p.selectOption('#sample',tort);
await p.waitForFunction(()=>vfs.has('Makefile')&&vfs.size>1500,null,{timeout:60000});
check(await p.evaluate(()=>vfs.size>1500&&vfs.has('tests.mk')&&vfs.has('tests/20000112-1.c')),'c-torture: Makefile, tests.mk and the tests are in the project');
await p.selectOption('#target','wasi');
await p.click('#tabMake');await p.fill('#makeArgs','check ONLY=20000');await p.click('#makeRun');
await p.waitForFunction(()=>!document.getElementById('run').disabled&&/make finished|make failed/.test(document.getElementById('status').textContent),null,{timeout:600000});
const out=await p.textContent('#makeOut');
const pass=(out.match(/^PASS /gm)||[]).length,fail=(out.match(/^FAIL .* NEW$/gm)||[]).length,exp=(out.match(/\(expected\)/g)||[]).length;
check(pass>=50&&fail===0,`make check ONLY=20000 on WASI: ${pass} PASS, ${exp} expected FAIL, ${fail} NEW FAIL`);
const win=opts.find(o=>/Windows/.test(o));
check(!!win,'the dropdown lists the Windows self-test');
await p.selectOption('#sample',win);
await p.waitForFunction(()=>vfs.has('main.c')&&new TextDecoder().decode(vfs.get('main.c').bytes).includes('win_c_test'),null,{timeout:30000});
if(fs.existsSync('/usr/lib/wine/wine64')){
  // build it for Windows in the page, download program.exe and run it under Wine (a small environment: Wine 9 aborts in a huge one)
  await p.selectOption('#target','windows-x86_64');
  await p.click('#build');
  await p.waitForFunction(()=>document.getElementById('build').disabled,null,{timeout:20000}).catch(()=>{});
  await p.waitForFunction(()=>!document.getElementById('build').disabled,null,{timeout:400000});
  const names=await p.$$eval('#filesBody a.download',a=>a.map(x=>x.download));
  check(names.length>0&&!/failed/i.test(await p.textContent('#buildStatus')),'the Windows self-test builds in the page: '+(await p.textContent('#buildStatus')).slice(0,200));
  if(names.length){
    const last=names[names.length-1];
    const [d]=await Promise.all([p.waitForEvent('download'),p.click(`#filesBody a.download[download="${last}"]`)]);
    const f=path.join(os.tmpdir(),'pg_samples_win.exe');await d.saveAs(f);
    const r=cp.spawnSync('/usr/lib/wine/wine64',[f],{encoding:'utf8',cwd:os.tmpdir(),env:{HOME:process.env.HOME,PATH:process.env.PATH,WINEPREFIX:process.env.WINEPREFIX||'/tmp/wineprefix',WINEDEBUG:'-all',WINEARCH:'win64'},timeout:200000});
    check(r.status===0&&/150 checks, 0 failed/.test(r.stdout),'Windows self-test runs under Wine: '+(r.stdout||r.stderr||'').slice(-300));
  }
}
await t.close();process.exit(summary()?1:0)})();
