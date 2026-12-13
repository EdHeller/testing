// Builds a C hello world in the playground for several targets and saves the downloads.
// usage: node build_binaries.js <repo> <outdir> [target ...]
const {start,fs,path}=require('../playground/pg2_lib.js');
const [repo,out,...targets]=process.argv.slice(2);
const SRC='#include <stdio.h>\nint main(void){ puts("hello from the playground"); return 0; }\n';
(async()=>{
const t=await start(repo);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
await p.evaluate(s=>editor.setValue(s),SRC);
await p.hover('#fileList li[data-path="main.cpp"]');await p.click('#fileList li[data-path="main.cpp"] .file-rename');await p.fill('#fileList input.rename','main.c');await p.press('#fileList input.rename','Enter');
for(const tg of targets){
  await p.selectOption('#target',tg);
  await p.click('#build');await p.waitForFunction(()=>/Built for|failed/.test(document.getElementById('buildStatus').textContent),null,{timeout:400000});
  const st=await p.textContent('#buildStatus');console.log(tg,'->',st.split('\n')[0].slice(0,100));
  if(!/Built for/.test(st))continue;
  const dir=path.join(out,tg);fs.mkdirSync(dir,{recursive:true});
  const names=await p.$$eval('#files a.download',a=>a.map(x=>x.download));
  for(const n of names){if(n.endsWith('.o'))continue;const [d]=await Promise.all([p.waitForEvent('download'),p.click(`#files a.download[download="${n}"]`)]);await d.saveAs(path.join(dir,n))}
  console.log('  files:',fs.readdirSync(dir).join(' '));
}
await t.close();})();
