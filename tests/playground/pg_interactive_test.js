// A program with its own blocking loop (SDL_WaitEventTimeout, SDL_Delay) running in the playground: it is suspended while
// it waits (JavaScript Promise Integration), the page's mouse and keyboard events reach it, and Stop ends it.
const {start,check,summary,fs}=require('./pg2_lib.js');
const SRC=fs.readFileSync(process.argv[3]||__dirname+'/interactive_main.c','utf8');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
check(await p.evaluate(()=>typeof WebAssembly.Suspending==='function'&&typeof WebAssembly.promising==='function'),'this browser has JSPI');
await p.evaluate(s=>editor.setValue(s),SRC);
await p.click('#run');
await p.waitForFunction(()=>document.getElementById('canvasWrap')&&!document.getElementById('canvasWrap').hidden,null,{timeout:300000});
const out=()=>p.textContent('#output');
await p.waitForFunction(()=>/frames ok/.test(document.getElementById('output').textContent),null,{timeout:60000});
check(true,'the blocking loop runs and the page stays responsive (frames ok)');
const px=()=>p.evaluate(()=>{const c=document.getElementById('canvas');const d=document.createElement('canvas');d.width=c.width;d.height=c.height;const x=d.getContext('2d');x.drawImage(c,0,0);const a=x.getImageData(0,0,c.width,c.height).data;let g=0;for(let i=0;i<a.length;i+=4)if(a[i+1]>150&&a[i]<120)g++;return {w:c.width,g}});
check((await p.evaluate(()=>document.getElementById('canvas').width))===320,'canvas is 320 wide');
await p.waitForTimeout(1500);const box=await p.locator('#canvas').boundingBox();
await p.mouse.move(box.x+100,box.y+100);await p.mouse.down();await p.mouse.up();
console.log('box',JSON.stringify(box));const ex=Math.round(100*320/box.width),ey=Math.round(100*200/box.height);
try{await p.waitForFunction(([x,y])=>new RegExp('down 1 at '+x+','+y).test(document.getElementById('output').textContent),[ex,ey],{timeout:20000});}catch(e){console.log('OUT TAIL',(await out()).slice(-300),ex,ey,await p.evaluate(()=>document.getElementById('status').textContent));throw e}
check(true,'a mouse click reaches the program with the right position');
await p.waitForTimeout(300);
const s=await p.evaluate(([x,y])=>{const c=document.getElementById('canvas');const d=document.createElement('canvas');d.width=c.width;d.height=c.height;const g=d.getContext('2d');g.drawImage(c,0,0);const a=g.getImageData(x,y,1,1).data;return [a[0],a[1],a[2]]},[ex,ey]);
check(s[0]>200&&s[1]>150,'the program drew the click (pixel under the pointer is the pressed colour): '+s);
await p.mouse.wheel(0,-80);
await p.keyboard.type('hi');
await p.keyboard.press('Enter');
await p.waitForFunction(()=>/text i/.test(document.getElementById('output').textContent),null,{timeout:20000});
const o=await out();
check(/text h/.test(o)&&/text i/.test(o),'typed characters arrive as text input');
check(/key 40 Return/.test(o)||/key 40/.test(o),'Enter arrives as scancode 40');
check(/wheel/.test(o),'the wheel arrives');
await p.keyboard.press('Escape');
await p.waitForFunction(()=>/bye keys=/.test(document.getElementById('output').textContent),null,{timeout:20000});
check(/text=hi/.test(await out()),'the program ends itself on Escape and reports what it got');
// Stop ends a program that waits
await p.click('#run');
await p.waitForFunction(()=>/frames ok/.test(document.getElementById('output').textContent),null,{timeout:60000});
await p.click('#stop');
await p.waitForFunction(()=>!document.getElementById('stop')||document.getElementById('stop').hidden||document.getElementById('stop').offsetParent===null,null,{timeout:20000});
check(true,'Stop ends a waiting program');
// the worker is usable afterwards
await p.evaluate(()=>editor.setValue('#include <stdio.h>\nint main(void){puts("after");return 0;}\n'));
await p.click('#run');
await p.waitForFunction(()=>/after/.test(document.getElementById('output').textContent),null,{timeout:120000});
check(true,'a normal program runs after Stop');
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0);
})();
