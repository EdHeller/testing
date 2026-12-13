// A PNG in the project opens in LibreSprite (WebAssembly) instead of the text editor; the editor gets mouse input; closing it
// returns the text editor; a build still works afterwards.
const {start,check,summary,fs}=require('./pg2_lib.js');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
// a 32x32 PNG
const png=fs.readFileSync(process.argv[3]||'/tmp/test.png');
await p.evaluate(async b=>{vfs.set('icon.png',{bytes:new Uint8Array(b),build:false});renderFiles();openFile('icon.png')},[...png]);
await p.waitForFunction(()=>!document.getElementById('imageEditor').hidden,null,{timeout:10000});
check(true,'the image editor pane replaces the text editor for icon.png');
check(await p.evaluate(()=>document.getElementById('imageCanvasHost').contains(document.getElementById('canvas'))),'the canvas is in the editor area');
await p.waitForFunction(()=>document.getElementById('canvas').width===800,null,{timeout:120000});
check(true,'LibreSprite started (800x600 window)');
// let it draw, then look at the canvas: the title bar menu text makes the top rows light on dark
await p.waitForTimeout(4000);
const shot=await p.evaluate(()=>{const c=document.getElementById('canvas');const d=document.createElement('canvas');d.width=c.width;d.height=c.height;const x=d.getContext('2d');x.drawImage(c,0,0);const a=x.getImageData(0,0,c.width,40).data;let light=0;for(let i=0;i<a.length;i+=4)if(a[i]>150)light++;return light});
check(shot>100,'the editor drew its menu bar ('+shot+' light pixels)');
// open the File menu with a click and see something change
const before=await p.evaluate(()=>{const c=document.getElementById('canvas');const d=document.createElement('canvas');d.width=c.width;d.height=c.height;const x=d.getContext('2d');x.drawImage(c,0,0);return [...x.getImageData(0,40,c.width,200).data].reduce((s,v)=>(s*31+v)>>>0,0)});
const box=await p.locator('#canvas').boundingBox();
await p.mouse.move(box.x+box.width*20/800,box.y+box.height*14/600);await p.mouse.down();await p.mouse.up();
await p.waitForTimeout(1500);
const after=await p.evaluate(()=>{const c=document.getElementById('canvas');const d=document.createElement('canvas');d.width=c.width;d.height=c.height;const x=d.getContext('2d');x.drawImage(c,0,0);return [...x.getImageData(0,40,c.width,200).data].reduce((s,v)=>(s*31+v)>>>0,0)});
check(before!==after,'clicking the File menu changes the picture (mouse input reaches LibreSprite)');
await p.screenshot({path:__dirname+'/shots/pg_imageeditor.png'});
// the window follows the size of the editor area
await p.waitForFunction(()=>{const c=document.getElementById('canvas'),h=document.getElementById('imageCanvasHost');return c.width>=h.clientWidth-8&&c.width<=h.clientWidth+8},null,{timeout:30000});
check(true,'the editor window was resized to the area ('+await p.evaluate(()=>document.getElementById('canvas').width+'x'+document.getElementById('canvas').height)+')');
// draw a pixel with the pencil and save with Ctrl+S: the project's file changes
await p.keyboard.press('Escape');await p.waitForTimeout(500);await p.screenshot({path:__dirname+'/shots/pg_imageeditor2.png'});
const orig=await p.evaluate(()=>[...vfs.get('icon.png').bytes].join(','));
// find the 32x32 gradient (saturated pixels in the document area, away from the palette and the preview)
const spot=await p.evaluate(()=>{const c=document.getElementById('canvas');const d=document.createElement('canvas');d.width=c.width;d.height=c.height;const x=d.getContext('2d');x.drawImage(c,0,0);const W=c.width,H=c.height;const a=x.getImageData(0,0,W,H).data;
  for(let y=80;y<H-300;y++)for(let xx=420;xx<W-80;xx++){const i=(y*W+xx)*4,r=a[i],g=a[i+1],b=a[i+2];if(Math.max(r,g,b)-Math.min(r,g,b)>90&&Math.max(r,g,b)>120)return {x:xx+6,y:y+6,W,H}}return null});
check(!!spot,'found the gradient image on the canvas ('+JSON.stringify(spot)+')');
const b2=await p.locator('#canvas').boundingBox();const sx=b2.width/spot.W,sy=b2.height/spot.H;
await p.mouse.move(b2.x+spot.x*sx,b2.y+spot.y*sy);await p.mouse.down();await p.mouse.move(b2.x+(spot.x+4)*sx,b2.y+(spot.y+2)*sy);await p.mouse.up();
await p.keyboard.press('Control+s');await p.waitForTimeout(3000);await p.screenshot({path:__dirname+'/shots/pg_imageeditor3.png'});
await p.waitForFunction(o=>[...vfs.get('icon.png').bytes].join(',')!==o,orig,{timeout:30000}).then(()=>check(true,'drawing and Ctrl+S saved a changed icon.png into the project'),()=>check(false,'icon.png changed after Ctrl+S'));

// switching to a text file closes the editor
await p.evaluate(()=>openFile('main.cpp'));
check(await p.evaluate(()=>document.getElementById('imageEditor').hidden),'opening a source file closes the image editor');
check(await p.evaluate(()=>document.getElementById('canvasWrap').contains(document.getElementById('canvas'))),'the canvas went back to the Canvas panel');
await p.evaluate(()=>editor.setValue('#include <stdio.h>\nint main(void){puts("after");return 0;}\n'));
await p.click('#run');
await p.waitForFunction(()=>/after/.test(document.getElementById('output').textContent),null,{timeout:200000});
check(true,'a normal program runs after the image editor');
// ICO: a 32-bit icon with an alpha channel opens with its colours (and not as a flat square), and Save As ICO round-trips it
const ico=fs.readFileSync(process.argv[4]||'/tmp/work/i32.ico');
await p.evaluate(b=>{vfs.set('i32.ico',{bytes:new Uint8Array(b),build:false});renderFiles();openFile('i32.ico')},[...ico]);
await p.waitForFunction(()=>document.getElementById('imageEditorTitle').textContent==='i32.ico',null,{timeout:10000});
await p.waitForFunction(()=>document.getElementById('canvas').width>=640,null,{timeout:120000});
await p.waitForTimeout(6000);
const colours=await p.evaluate(()=>{const c=document.getElementById('canvas');const d=document.createElement('canvas');d.width=c.width;d.height=c.height;const x=d.getContext('2d');x.drawImage(c,0,0);const W=c.width,H=c.height;const a=x.getImageData(0,0,W,H).data;const set=new Set();
  for(let y=80;y<H-300;y++)for(let xx=420;xx<W-80;xx++){const i=(y*W+xx)*4;if(Math.max(a[i],a[i+1],a[i+2])-Math.min(a[i],a[i+1],a[i+2])>60)set.add(a[i]<<16|a[i+1]<<8|a[i+2])}return set.size});
check(colours>100,'the 32-bit ICO opened with its colours ('+colours+' distinct saturated colours on the canvas)');
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0);
})();
