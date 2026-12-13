// Builds a real project with its own Makefile in the page: node page_make.js <site folder> <project folder> <make arguments...>
// Uploads the folder, runs the MAKE tab with "-C <name> <arguments>", saves the files make offers to $OUT (default a temp folder) and prints the outcome as JSON.
const {chromium}=require('playwright');const http=require('http'),fs=require('fs'),path=require('path'),os=require('os');
const mime={'.html':'text/html','.js':'text/javascript','.css':'text/css','.wasm':'application/wasm','.json':'application/json','.xz':'application/x-xz','.tar':'application/x-tar'};
(async()=>{
const [site,project,...rest]=process.argv.slice(2);const name=path.basename(project);
const server=http.createServer((q,r)=>{let f=path.join(site,decodeURIComponent(q.url.split('?')[0]));if(f.endsWith('/'))f+='index.html';fs.readFile(f,(e,d)=>{if(e){r.writeHead(404);r.end();return}r.writeHead(200,{'Content-Type':mime[path.extname(f)]||'application/octet-stream'});r.end(d)})}).listen(0);
const url='http://127.0.0.1:'+server.address().port;
const b=await chromium.launch();const ctx=await b.newContext({acceptDownloads:true});const p=await ctx.newPage();
const errors=[];p.on('pageerror',e=>errors.push(String(e)));
await p.goto(url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
await p.setInputFiles('#uploadDirInput',project);
await p.waitForFunction(n=>[...vfs.keys()].filter(k=>k.startsWith(n+'/')).length>0,name,{timeout:60000});
await p.waitForTimeout(1500);
const count=await p.evaluate(n=>[...vfs.keys()].filter(k=>k.startsWith(n+'/')).length,name);
if(process.env.TARGET)await p.selectOption('#target',process.env.TARGET);
await p.click('#tabMake');await p.fill('#makeArgs',`-C ${name} ${rest.join(' ')}`);
const t0=Date.now();await p.click('#makeRun');
await p.waitForFunction(()=>!document.getElementById('run').disabled&&/make finished|make failed/.test(document.getElementById('status').textContent),null,{timeout:+process.env.TIMEOUT||1500000});
const out=await p.textContent('#makeOut');const failed=await p.$eval('#makeOut',e=>e.classList.contains('failed'));
const links=await p.$$eval('#makeFiles a',a=>a.map(x=>x.download));
const dir=process.env.OUT||fs.mkdtempSync(path.join(os.tmpdir(),'pm-'));fs.mkdirSync(dir,{recursive:true});
for(const n of links){const [d]=await Promise.all([p.waitForEvent('download'),p.click(`#makeFiles a[download="${n}"]`)]);await d.saveAs(path.join(dir,n))}
console.log(JSON.stringify({files:count,failed,seconds:Math.round((Date.now()-t0)/1000),products:links,dir,errors,tail:out.slice(-(+process.env.TAIL||1500))}));
await b.close();server.close();
})().catch(e=>{console.error(e);process.exit(1)});
