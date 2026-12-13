// PWA checks: manifest, icons, installability (Chrome's own check via CDP), service worker activation, offline reload and an offline build.
// The site is served under a sub-path (/sub/app/) to prove that all URLs are relative. usage: node pwa_test.js <repo>
const http=require('http'),fs=require('fs'),path=require('path');const {chromium}=require('playwright');
const repo=path.resolve(process.argv[2]||'.');const PREFIX='/sub/app/';
const mime={'.html':'text/html','.js':'text/javascript','.css':'text/css','.png':'image/png','.webmanifest':'application/manifest+json','.json':'application/json','.wasm':'application/wasm'};
let fails=0;const check=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)fails++};
(async()=>{
const srv=http.createServer((q,r)=>{let u=decodeURIComponent(q.url.split('?')[0]);if(!u.startsWith(PREFIX)){r.writeHead(404);return r.end()}u=u.slice(PREFIX.length)||'index.html';const f=path.join(repo,u);
  if(!fs.existsSync(f)||fs.statSync(f).isDirectory()){r.writeHead(404);return r.end()}r.writeHead(200,{'content-type':mime[path.extname(f)]||'application/octet-stream'});fs.createReadStream(f).pipe(r)});
await new Promise(r=>srv.listen(0,r));const base='http://localhost:'+srv.address().port+PREFIX;
const b=await chromium.launch();const ctx=await b.newContext({viewport:{width:1280,height:800}});const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
await p.goto(base+'index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
// manifest
const mhref=await p.evaluate(()=>document.querySelector('link[rel=manifest]').href);
check(mhref===base+'manifest.webmanifest','manifest linked relatively: '+mhref);
const man=await (await ctx.request.get(mhref)).json();
for(const k of ['name','short_name','start_url','display','theme_color','background_color','icons','scope','id'])check(man[k]!==undefined,'manifest has '+k);
check(man.display==='standalone','display standalone');
const su=new URL(man.start_url,mhref).href;check(su.startsWith(base)&&!man.start_url.startsWith('/'),'start_url is relative and inside the sub-path: '+su);
check((await ctx.request.get(su)).ok(),'start_url loads');
const sizes={};for(const ic of man.icons){const r=await ctx.request.get(new URL(ic.src,mhref).href);const buf=await r.body();check(r.ok()&&buf.subarray(1,4).toString()==='PNG','icon '+ic.src+' is a PNG');
  const w=buf.readUInt32BE(16),h=buf.readUInt32BE(20);check(ic.sizes===w+'x'+h,ic.src+' real size '+w+'x'+h+' matches declared '+ic.sizes);sizes[ic.sizes+ic.purpose]=1}
check(sizes['192x192any']&&sizes['512x512any']&&sizes['512x512maskable'],'192, 512 and maskable 512 icons present');
// service worker
const ctl=await p.evaluate(async()=>{const reg=await navigator.serviceWorker.ready;return {scope:reg.scope,state:reg.active&&reg.active.state}});
check(ctl.scope===base&&ctl.state==='activated','service worker active with scope '+ctl.scope);
await p.reload();await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
check(await p.evaluate(()=>!!navigator.serviceWorker.controller),'page is controlled by the worker after one reload');
// installability as Chrome sees it
const cdp=await ctx.newCDPSession(p);const inst=await cdp.send('Page.getInstallabilityErrors');
check(inst.installabilityErrors.length===0,'Chrome installability errors: '+JSON.stringify(inst.installabilityErrors.map(e=>e.errorId)));
const mm=await cdp.send('Page.getAppManifest');check((mm.errors||[]).length===0,'manifest parse errors: '+JSON.stringify(mm.errors));
// install hint (synthetic beforeinstallprompt: Chrome only fires the real one on a real profile)
await p.evaluate(()=>{try{localStorage.removeItem('pwa-hint-dismissed')}catch(e){}const e=new Event('beforeinstallprompt');e.prompt=()=>{};e.userChoice=Promise.resolve({});window.dispatchEvent(e)});
check(await p.isVisible('#pwaHint button:has-text("Install")'),'install hint with an Install button appears');
await p.screenshot({path:process.env.PWA_SHOT||'/tmp/_pwa_hint.png'});await p.click('#pwaHint button:has-text("Not now")');
// keep offline
const res=await p.evaluate(()=>window.pwaKeepOffline());check(res.failed===0&&res.done>=6,'keep-offline cached '+res.done+'/'+res.total+' files');
const SW=fs.readFileSync(path.join(process.argv[2],'service_worker.js'),'utf8'),shellV=/SHELL_VERSION = '([^']+)'/.exec(SW)[1],assetV=/ASSET_VERSION = '([^']+)'/.exec(SW)[1];
const names=await p.evaluate(async()=>await caches.keys());check(names.length===2&&names.includes('wasm-clang-shell-'+shellV)&&names.includes('wasm-clang-assets-'+assetV),'caches are the current ones (shell '+shellV+', assets '+assetV+'): '+names);
// go offline and reload
p.on('requestfailed',r=>console.log('REQFAIL',r.url(),r.failure()&&r.failure().errorText));p.on('console',m=>/fetch|fail/i.test(m.text())&&console.log('CONSOLE',m.text().slice(0,200)));
await ctx.setOffline(true);
await p.reload();await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
check(true,'index.html reloads and the editor starts while offline');
await p.evaluate(()=>document.getElementById('build').click());
await p.waitForFunction(()=>/Built for|failed|rror/.test(document.getElementById('buildStatus').textContent),null,{timeout:120000});
const st=await p.textContent('#buildStatus');check(/Built for/.test(st),'build works offline: '+st.slice(0,80));
for(const pg of ['classic.html','targets.html']){const q=await ctx.newPage();const r=await q.goto(base+pg).catch(e=>null);check(r&&r.ok(),pg+' loads offline (existing pages keep working)');await q.close()}
const q=await ctx.newPage();await q.goto(base+'nonexistent-xyz.html').catch(()=>{});await q.close();
await ctx.setOffline(false);
check(errs.length===0,'no page errors '+errs.join('|'));
await b.close();srv.close();console.log(fails?fails+' FAILURE(S)':'ALL PASSED');process.exit(fails?1:0)})();
