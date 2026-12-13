// Builds a sample in the playground and saves the downloads. usage: node build_sample.js <site> <sample> <target> <outdir> [1 = dynamic SDL3, 0 = static]
const {start,fs,path}=require('./pg2_lib.js');
(async()=>{const [site,sample,target,dir,dyn]=process.argv.slice(2);const t=await start(site);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
p.once('dialog',d=>d.accept());await p.selectOption('#sample',sample);
await p.waitForFunction(()=>document.querySelector('#fileList li[data-path="main.c"]'));
await p.selectOption('#target',target);
if(dyn){await p.evaluate(m=>{const e=document.getElementById('linkFlags');e.value=m?'SDL=dynamic':'SDL=static';e.dispatchEvent(new Event('input'))},dyn==='1');}
await p.click('#build');await p.waitForFunction(()=>/Built for|failed/.test(document.getElementById('buildStatus').textContent),null,{timeout:400000});
console.log(await p.textContent('#buildStatus'));
const names=await p.$$eval('#files a.download',a=>a.map(x=>x.download));fs.rmSync(dir,{recursive:true,force:true});fs.mkdirSync(dir,{recursive:true});
for(const n of names){if(n.endsWith('.o'))continue;const [d]=await Promise.all([p.waitForEvent('download'),p.click(`#files a.download[download="${n}"]`)]);await d.saveAs(path.join(dir,n))}
console.log(fs.readdirSync(dir));await t.close();})();
