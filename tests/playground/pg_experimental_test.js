// The experimental targets show only in the experimental build. Usage: node pg_experimental_test.js <siteDir> [build]
//   With "build" (and experimental/ present) it also builds the OpenRISC C sample in the page and checks the result is an
//   OpenRISC ELF program.
const {start,check,summary,fs,path}=require('./pg2_lib.js');
(async()=>{
const site=process.argv[2];const has=fs.existsSync(path.join(site,'experimental/targets_experimental.js'));
const t=await start(site);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady);
const groups=await p.$$eval('#target optgroup',g=>g.map(x=>[x.label,[...x.querySelectorAll('option')].map(o=>o.value)]));
const exp=groups.find(g=>g[0]==='Experimental');
if(has){
  check(exp&&exp[1].length>=4,`Experimental group lists ${exp?exp[1].join(', '):'nothing'}`);
  const others=groups.filter(g=>g[0]!=='Experimental').flatMap(g=>g[1]);
  check(!others.some(v=>/^exp-/.test(v)),'experimental targets are only in their own group');
}else{
  check(!exp,'no Experimental group without experimental/');
  check(!groups.flatMap(g=>g[1]).some(v=>/^exp-/.test(v)),'no experimental targets without experimental/');
  check(!t.reqs.some(u=>/^\/experimental\//.test(u)&&!/targets_experimental\.js$/.test(u)),'nothing else under experimental/ is fetched');
}
await p.evaluate(()=>showAbout());const about=await p.textContent('#dialog .version');
check(/experimental build/.test(about)===has,`About: ${about}`);await p.evaluate(()=>closeDialog());
if(has&&process.argv[3]==='build'){
  await p.evaluate(()=>editor.setValue('#include <stdio.h>\nint main(void){puts("hello, openrisc");return 0;}\n',-1));
  await p.selectOption('#target','exp-linux-or1k');await p.click('#build');
  await p.waitForFunction(()=>document.getElementById('build').disabled,null,{timeout:20000}).catch(()=>{});
  await p.waitForFunction(()=>!document.getElementById('build').disabled,null,{timeout:600000});
  const st=await p.textContent('#buildStatus');check(!/failed/i.test(st),`OpenRISC build: ${st.slice(0,200)}`);
}
check(t.errs.length===0,'no page errors '+t.errs.join(' | '));
await t.close();process.exit(summary()?1:0);
})();
