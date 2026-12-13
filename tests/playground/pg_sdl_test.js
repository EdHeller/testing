const {start,check,summary,here,fs,path}=require('./pg2_lib.js');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady);await p.waitForFunction(()=>window.monacoReady,null,{timeout:60000});
p.once('dialog',d=>d.accept());await p.selectOption('#sample','SDL3 graphics (C)');
await p.click('#run');
await p.waitForFunction(()=>/Running \(|failed|Done/.test(document.getElementById('status').textContent),null,{timeout:300000});
console.log('status:',await p.textContent('#status'));console.log((await p.textContent('#output')).slice(0,800));console.log((await p.textContent('#diagnostics')).slice(0,1500));
await p.waitForTimeout(1000);
const snap=()=>p.evaluate(()=>{const c=document.getElementById('canvas');const d=document.createElement('canvas');d.width=c.width;d.height=c.height;const x=d.getContext('2d');x.drawImage(c,0,0);const px=x.getImageData(0,0,c.width,c.height).data;let s=0,n=0;for(let i=0;i<px.length;i+=4){s=(s*31+px[i]+px[i+1]*3+px[i+2]*7)>>>0;if(px[i]>200&&px[i+2]<50)n++}return {w:c.width,h:c.height,s,orange:n}});
const a=await snap();await p.waitForTimeout(600);const b=await snap();console.log(a,b);
check(a.w===320&&a.h===200,'canvas is 320x200');
check(a.orange>2000,'orange square drawn by SDL');
check(a.s!==b.s,'SDL animation moves between frames');
await p.locator('#canvas').screenshot({path:path.join(here,'shots','pg_sdl.png')});
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
