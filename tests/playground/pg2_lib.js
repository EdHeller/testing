// Shared helpers for the playground browser tests.
const http=require('http'),fs=require('fs'),path=require('path');const {chromium}=require('playwright');
const here=__dirname;
const mime={'.html':'text/html','.js':'text/javascript','.css':'text/css'};
async function start(repo,opts0={}){
  // The Run and Build options are in folded sections; the tests open them all unless foldedSections is asked for (pg_sections_test.js does).
  const {foldedSections,...opts}=opts0;
  const reqs=[];
  const srv=http.createServer((q,r)=>{const u=q.url.split('?')[0];reqs.push(u);const f=path.join(repo,u);if(!fs.existsSync(f)||fs.statSync(f).isDirectory()){r.writeHead(404);return r.end()}r.writeHead(200,{'content-type':mime[path.extname(f)]||'application/octet-stream'});fs.createReadStream(f).pipe(r)});
  if(!process.env.PG_URL)await new Promise(r=>srv.listen(0,r));   // PG_URL: test a server that is already running (the native app) instead
  const b=await chromium.launch();
  const ctx=await b.newContext({serviceWorkers:'block',acceptDownloads:true,viewport:{width:1300,height:1500},...opts});
  await ctx.route('https://cdn.jsdelivr.net/**',async rt=>{const u=new URL(rt.request().url());const m=u.pathname.match(/^\/npm\/((?:@[^/]+\/)?[^@/]+)@([^/]+)\/(.*)$/);const f=m&&path.join(here,'npm/node_modules',m[1],m[3]);if(f&&fs.existsSync(f))return rt.fulfill({status:200,body:fs.readFileSync(f),headers:{'content-type':'text/javascript','access-control-allow-origin':'*'}});return rt.fulfill({status:404,body:''})});
  if(!foldedSections)await ctx.addInitScript(()=>{document.addEventListener('DOMContentLoaded',()=>{try{if(localStorage.getItem('playground-sections')===null)document.querySelectorAll('details.rsec').forEach(d=>{d.open=true})}catch(e){}})});
  const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
  const url=process.env.PG_URL||'http://localhost:'+srv.address().port;
  return {srv,b,ctx,page,errs,url,reqs,close:async()=>{await b.close();if(!process.env.PG_URL)srv.close()}};
}
let fails=0;const check=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)fails++};
const summary=()=>{console.log(fails?fails+' FAILURE(S)':'ALL PASSED');return fails};
module.exports={start,check,summary,here,fs,path};
