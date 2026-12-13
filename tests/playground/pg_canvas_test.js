const {start,check,summary,here,fs,path}=require('./pg2_lib.js');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady);await p.waitForFunction(()=>window.monacoReady,null,{timeout:60000});
const out=()=>p.textContent('#output');
const loadSample=async name=>{p.once('dialog',d=>d.accept());await p.selectOption('#sample',name)};
const waitDone=async()=>{await p.waitForFunction(()=>!document.getElementById('run').disabled&&!/Compiling|Running…|Building/.test(document.getElementById('status').textContent)||/Running \(/.test(document.getElementById('status').textContent),null,{timeout:300000})};
// snapshot of the canvas as seen by the page: draw the element onto a plain canvas and read pixels
const snap=()=>p.evaluate(()=>{const c=document.getElementById('canvas');const w=c.width,h=c.height;const d=document.createElement('canvas');d.width=w;d.height=h;const x=d.getContext('2d');x.drawImage(c,0,0);const px=x.getImageData(0,0,w,h).data;let sum=0,nonzero=0;for(let i=0;i<px.length;i+=4){sum=(sum*31+px[i]+px[i+1]*3+px[i+2]*7)>>>0;if(px[i]||px[i+1]||px[i+2])nonzero++}return {w,h,sum,nonzero,center:Array.from(px.slice(((h>>1)*w+(w>>1))*4,((h>>1)*w+(w>>1))*4+4))}});

// 1. static canvas drawing
await loadSample('Canvas graphics (C++)');
await p.click('#run');await p.waitForFunction(()=>/Done\.|failed|Running/.test(document.getElementById('status').textContent),null,{timeout:300000});
await p.waitForTimeout(1500);
check(await p.$eval('#canvasWrap',e=>!e.hidden),'the Canvas tab opens by itself when the program draws');
const s1=await snap();console.log('  canvas',s1.w+'x'+s1.h,'non-black pixels:',s1.nonzero);
check(s1.w===640&&s1.h===400,'the program set the canvas size (640x400)');
check(s1.nonzero>200000,'gradient + text were drawn on the canvas ('+s1.nonzero+' of '+(s1.w*s1.h)+' pixels are not black)');
await p.locator('#canvas').screenshot({path:path.join(here,'shots','pg_canvas_static.png')});

// 2. animation: frames keep coming until Stop
await loadSample('Canvas animation (C++)');
await p.click('#run');await p.waitForFunction(()=>/Running \(/.test(document.getElementById('status').textContent),null,{timeout:300000});
await p.waitForTimeout(800);const a1=await snap();await p.waitForTimeout(700);const a2=await snap();
check(a1.sum!==a2.sum,'the animation changes between frames');
check(await p.$eval('#stop',e=>!e.hidden),'Stop is available while animating');
await p.click('#stop');await p.waitForTimeout(500);const b1=await snap();await p.waitForTimeout(700);const b2=await snap();
check(b1.sum===b2.sum,'after Stop the picture stays still');
check(/Stopped/.test(await p.textContent('#status')),'status says it stopped');
await p.locator('#canvas').screenshot({path:path.join(here,'shots','pg_canvas_anim.png')});

// 3. running something else afterwards works and stops nothing wrongly
await loadSample('Hello (C)');
await p.click('#run');await p.waitForFunction(()=>/fib\(10\) = 55/.test(document.getElementById('output').textContent),null,{timeout:300000});
check(/fib\(10\) = 55/.test(await out()),'a normal program still runs after the animation');

// 4. exceptions
await loadSample('Exceptions (C++)');
check(await p.isChecked('#exceptions'),'loading the exceptions sample ticks "C++ exceptions"');
await p.click('#run');await p.waitForFunction(()=>!document.getElementById('run').disabled,null,{timeout:300000});
{const o=await out();check(/caught: n is too big/.test(o)&&/vector::at threw/.test(o)&&(o.match(/cleaned up/g)||[]).length===2,'throw/catch works in the WebAssembly run (exnref, the Wasm 3.0 encoding); destructors ran while unwinding');}
await p.uncheck('#exceptions');
await p.click('#run');await p.waitForFunction(()=>/failed/.test(document.getElementById('status').textContent),null,{timeout:300000});
check(/exceptions disabled/.test(await p.textContent('#diagnostics')),'with the option off, throw gives the clear compile error');
check(t.errs.length===0,'no page errors'+(t.errs.length?': '+t.errs.join(' | '):''));
await t.close();process.exit(summary()?1:0)})();
