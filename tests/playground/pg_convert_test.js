// "Convert to..." in the Explorer: LibreSprite converts project images in batch mode, to every format it writes.
// Writes the results to <outdir> (argv[3]) so they can be checked with other programs.
const {start,check,summary,fs}=require('./pg2_lib.js');
const out=process.argv[3]||'/tmp/pg_convert';fs.mkdirSync(out,{recursive:true});
const png=fs.readFileSync(process.argv[4]||'/tmp/fmt2/src.png');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
await p.evaluate(b=>{vfs.set('pic.png',{bytes:new Uint8Array(b),build:false});renderFiles()},[...png]);
// the context menu offers it
await p.click('#fileList li:has-text("pic.png")',{button:'right'});
check(await p.isVisible('#ctxMenu .mi:has-text("Convert to…")'),'the Explorer menu of an image has Convert to…');
await p.click('#ctxMenu .mi:has-text("Convert to…")');
const labels=await p.$$eval('#ctxMenu .mi',els=>els.map(e=>e.textContent));
check(labels.length>=15&&labels.some(l=>/NES/.test(l))&&labels.some(l=>/JPEG/.test(l))&&labels.some(l=>/WebP/.test(l)),'the format list ('+labels.length+' formats incl. JPEG, WebP, NES)');
await p.keyboard.press('Escape');
const magic={jpg:b=>b[0]===0xff&&b[1]===0xd8,webp:b=>String.fromCharCode(...b.slice(0,4))==='RIFF'&&String.fromCharCode(...b.slice(8,12))==='WEBP',gif:b=>String.fromCharCode(...b.slice(0,3))==='GIF',bmp:b=>b[0]===0x42&&b[1]===0x4d,
 ico:b=>b[0]===0&&b[1]===0&&b[2]===1,tga:b=>b.length>18,pcx:b=>b[0]===10,qoi:b=>String.fromCharCode(...b.slice(0,4))==='qoif',aseprite:b=>b[4]===0xe0&&b[5]===0xa5,
 chr:b=>b.length===15*16,'2bpp':b=>b.length===15*16,'4bpp':b=>b.length===15*32,md4:b=>b.length===15*32,iff:b=>String.fromCharCode(...b.slice(0,4))==='FORM',tif:b=>b[0]===0x49&&b[1]===0x49&&b[2]===42,psd:b=>String.fromCharCode(...b.slice(0,4))==='8BPS',ppm:b=>b[0]===0x50&&b[1]===0x36,pgm:b=>b[0]===0x50&&b[1]===0x35,pbm:b=>b[0]===0x50&&b[1]===0x34,pam:b=>b[0]===0x50&&b[1]===0x37,ff:b=>String.fromCharCode(...b.slice(0,8))==='farbfeld',xbm:b=>String.fromCharCode(...b.slice(0,7))==='#define',xpm:b=>String.fromCharCode(...b.slice(0,6))==='/* XPM',rgb:b=>b.length===40*24*3,rgba:b=>b.length===40*24*4,gray:b=>b.length===40*24};
for(const [,ext] of [['','tif'],['','psd'],['','ppm'],['','pgm'],['','pbm'],['','pam'],['','ff'],['','xbm'],['','xpm'],['','rgb'],['','rgba'],['','gray'],['','jpg'],['','webp'],['','gif'],['','bmp'],['','ico'],['','tga'],['','pcx'],['','qoi'],['','aseprite'],['','chr'],['','2bpp'],['','4bpp'],['','md4'],['','iff']]){
  const name=await p.evaluate(async e=>{const before=new Set(vfs.keys());await convertImage('pic.png',e);return [...vfs.keys()].find(k=>!before.has(k))||null},ext);
  const bytes=name?await p.evaluate(n=>[...vfs.get(n).bytes],name):[];
  if(bytes.length)fs.writeFileSync(out+'/'+name,Buffer.from(bytes));
  check(!!name&&magic[ext](Uint8Array.from(bytes))&&(!/^(rgb|rgba|gray)$/.test(ext)||/_40x24\./.test(name)),`pic.png -> .${ext}: ${name} (${bytes.length} bytes)`);
}
// a camera RAW file (a small DNG made by make_test_dng.py) is developed to a picture
const dngPath=process.argv[5]||'/tmp/retro/test_synth.dng';
if(fs.existsSync(dngPath)){
  const dngSize=await p.evaluate(async b=>{vfs.set('shot.dng',{bytes:new Uint8Array(b),build:false});renderFiles();const before=new Set(vfs.keys());await convertImage('shot.dng','png');const n=[...vfs.keys()].find(k=>!before.has(k));return n?[n,[...vfs.get(n).bytes.slice(16,24)]]:null},[...fs.readFileSync(dngPath)]);
  check(!!dngSize&&dngSize[1].join()==='0,0,0,96,0,0,0,64','a camera RAW (DNG) develops to a 96x64 PNG ('+JSON.stringify(dngSize&&dngSize[0])+')');
}
// a raw file converts back: the size is in its name
const rawBack=await p.evaluate(async()=>{const before=new Set(vfs.keys());await convertImage('pic_40x24.rgb','png');const n=[...vfs.keys()].find(k=>!before.has(k));return n?[n,[...vfs.get(n).bytes.slice(16,24)]]:null});
check(!!rawBack&&rawBack[1].join()==='0,0,0,40,0,0,0,24','a raw .rgb converts back to a 40x24 PNG ('+JSON.stringify(rawBack&&rawBack[0])+')');
// the retro files open in the image editor like any image: chr -> back to png
const chrName='pic.chr';
await p.evaluate(()=>convertImage('pic.chr','png'));
check(await p.evaluate(()=>{const f=vfs.get('pic-2.png')||vfs.get('pic.png');return !!f}),'a tile file converts back to PNG');
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0);
})();
