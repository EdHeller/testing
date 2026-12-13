// The "SDL3 tour, fat Cosmopolitan (C)" sample: builds for cosmo-fat (x86-64 + ARM64 in one file, SDL3 loaded
// at run time with cosmo_dlopen) and runs natively on Linux x86-64 with SDL's dummy drivers.
// usage: node pg_sdl_tour_test.js <site dir>
const {start,check,summary,fs,path}=require('./pg2_lib.js');const cp=require('child_process'),os=require('os');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
p.once('dialog',d=>d.accept());await p.selectOption('#sample','SDL3 tour, fat Cosmopolitan (C)');
await p.waitForFunction(()=>document.querySelector('#fileList li[data-path="main.c"]'));
await p.selectOption('#target','cosmo-fat');
await p.click('#build');await p.waitForFunction(()=>/Built for|failed/.test(document.getElementById('buildStatus').textContent),null,{timeout:400000});
const status=await p.textContent('#buildStatus');check(/Built for/.test(status),'builds for the fat Cosmopolitan target: '+status+(/failed/.test(status)?await p.textContent('#problemsList').catch(()=>''):''));
const names=await p.$$eval('#files a.download',a=>a.map(x=>x.download));
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'tour-'));
for(const n of names){if(n.endsWith('.o'))continue;const [d]=await Promise.all([p.waitForEvent('download'),p.click(`#files a.download[download="${n}"]`)]);await d.saveAs(path.join(dir,n))}
check(['program.com','SDL3.dll','libSDL3.0.dylib','libSDL3.so.0'].every(n=>fs.existsSync(path.join(dir,n))),'program.com and the SDL3 libraries are offered: '+names.join());
const prog=path.join(dir,'program.com');
if(fs.existsSync(prog)){
  fs.chmodSync(prog,0o755);
  const env={...process.env,SDL_VIDEODRIVER:'dummy',SDL_AUDIODRIVER:'dummy'};
  let r=cp.spawnSync(prog,[],{cwd:dir,encoding:'utf8',timeout:120000,env});
  const out=r.stdout+r.stderr;
  check(r.status===0&&fs.existsSync(path.join(dir,'sdl_frame.bmp')),'runs headless and saves sdl_frame.bmp: '+out.slice(0,300));
  check(/SDL 3\.\d+\.\d+/.test(out)&&/video driver "dummy"/.test(out)&&/renderer "/.test(out)&&/CPU features/.test(out)&&/display 0/.test(out),'prints the version, drivers, renderer and displays: '+out.slice(0,500));
  const bmp=fs.readFileSync(path.join(dir,'sdl_frame.bmp'));check(bmp.toString('latin1',0,2)==='BM'&&bmp.length>10000,'the saved frame is a real BMP ('+bmp.length+' bytes)');
  fs.unlinkSync(path.join(dir,'sdl_frame.bmp'));
  r=cp.spawnSync(prog,['audio=0','vsync=0','width=320','height=200','frames=5','joystick=0','sensor=0','haptic=0'],{cwd:dir,encoding:'utf8',timeout:120000,env});
  check(r.status===0&&/saved the last one/.test(r.stdout+r.stderr)&&/drew 5 frames/.test(r.stdout+r.stderr),'command line words change the options (5 frames, no audio): '+(r.stdout+r.stderr).slice(-200));
  fs.unlinkSync(path.join(dir,'libSDL3.so.0'));
  r=cp.spawnSync(prog,[],{cwd:dir,encoding:'utf8',timeout:60000,env});
  check(r.status!==0,'without the library next to it the program stops with an error ('+r.status+'): '+(r.stdout+r.stderr).slice(0,200));
}
check(t.errs.length===0,"no page errors "+t.errs.join("|"));await t.close();process.exit(summary()?1:0);
})();
