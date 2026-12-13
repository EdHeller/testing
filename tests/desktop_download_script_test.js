const {chromium}=require('playwright');const fs=require('fs');
(async()=>{const b=await chromium.launch();const p=await b.newPage();
await p.addInitScript('window.ipc={postMessage:m=>{(window.__m=window.__m||[]).push(m)}};');
await p.addInitScript(fs.readFileSync(require('path').join(__dirname,'..','native','shell','src','dl.js'),'utf8'));
await p.goto('data:text/html,<a id=x download="hello world.txt">x</a><button id=y>y</button>');
const r=await p.evaluate(async()=>{
  const bytes=new Uint8Array(70000).map((_,i)=>i%251);
  const mk=(n)=>{const a=document.createElement('a');a.download=n;a.href=URL.createObjectURL(new Blob([bytes]));return a};
  mk('a/b:c.tar').click();                         // programmatic, detached (what downloadBytes does)
  const l=mk('real.bin');document.body.append(l);l.click();  // attached link, real click path
  await new Promise(r=>setTimeout(r,1500));
  return window.__m;});
const dec=m=>{const i=m.indexOf('\n');return [m.slice(0,i),Buffer.from(m.slice(i+1),'base64')]};
const out=r.map(dec);console.log(out.map(([n,d])=>n+' '+d.length+' '+(d[250]===250&&d[251]===0)));
await b.close();})();
