// A whole project uploaded as a folder (examples/sdl3-cosmo: src/, include/, Makefile, sdl3.ld), built by its own Makefile in the page for
// Cosmopolitan, and the program run here. Also: the same project with the make that is installed here (native compiler), both SDL3 ways.
const {start,check,summary,fs,path}=require('./pg2_lib.js');const cp=require('child_process'),os=require('os');
(async()=>{
const project=path.join(__dirname,'..','..','examples','sdl3-cosmo');
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
await p.setInputFiles('#uploadDirInput',project);
await p.waitForFunction(()=>vfs.size>=6,null,{timeout:30000});
const names=await p.evaluate(()=>[...vfs.keys()].sort());
check(names.join()===['main.cpp','sdl3-cosmo/Makefile','sdl3-cosmo/include/ball.h','sdl3-cosmo/sdl3.ld','sdl3-cosmo/src/ball.c','sdl3-cosmo/src/main.c'].sort().join(),'the folder arrives with its structure: '+names.join(' '));
const flags=await p.evaluate(()=>Object.fromEntries([...vfs].map(([k,f])=>[k,f.build])));
check(flags['sdl3-cosmo/src/main.c']&&flags['sdl3-cosmo/src/ball.c']&&!flags['sdl3-cosmo/include/ball.h']&&!flags['sdl3-cosmo/Makefile']&&!flags['sdl3-cosmo/sdl3.ld'],'the .c files are ticked for builds, the header, Makefile and script are not');
const rows=await p.$$eval('#fileList li',l=>l.map(x=>(x.classList.contains('folder')?'[dir] ':'')+x.dataset.path));
check(rows.includes('[dir] sdl3-cosmo')&&rows.includes('[dir] sdl3-cosmo/src')&&rows.includes('[dir] sdl3-cosmo/include'),'the Explorer shows the folders: '+rows.join(' '));
check(await p.evaluate(()=>{const m=monaco.editor.getModels();return true}),'(editor up)');
await p.click('#fileList li[data-path="sdl3-cosmo/Makefile"]');
check(await p.evaluate(()=>editor.getValue().startsWith('# make [SDL=static|dynamic]')),'opening the uploaded Makefile shows it');
const make=async args=>{
  await p.click('#tabMake');await p.fill('#makeArgs',args);await p.click('#makeRun');
  await p.waitForFunction(()=>!document.getElementById('run').disabled&&/make finished|make failed/.test(document.getElementById('status').textContent),null,{timeout:900000});
  const r={out:await p.textContent('#makeOut'),links:await p.$$eval('#makeFiles a',a=>a.map(x=>x.download)),failed:await p.$eval('#makeOut',e=>e.classList.contains('failed'))};
  await p.evaluate(()=>{document.getElementById('status').textContent=''});return r;
};
let r=await make('-C sdl3-cosmo info CC=cosmocc');
check(!r.failed&&/Entering directory 'sdl3-cosmo'/.test(r.out)&&/cosmocc -Iinclude [^\n]*src\/ball\.c src\/main\.c -o program\.com [^\n]*-lSDL3/.test(r.out),'make -C sdl3-cosmo info: the Makefile finds both sources and the include folder: '+r.out.slice(0,300));
r=await make('-C sdl3-cosmo CC=cosmocc');
check(!r.failed&&r.links.includes('program.com')&&r.links.includes('libSDL3.so.0')&&r.links.includes('SDL3.dll')&&r.links.includes('libSDL3.0.dylib'),'make -C sdl3-cosmo CC=cosmocc builds program.com and offers the SDL3 libraries: '+r.links.join()+' | '+r.out.slice(-300));
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'sdlp-'));
for(const n of r.links){const [d]=await Promise.all([p.waitForEvent('download'),p.click(`#makeFiles a[download="${n}"]`)]);await d.saveAs(path.join(dir,n))}
fs.chmodSync(path.join(dir,'program.com'),0o755);
const run=cp.spawnSync(path.join(dir,'program.com'),{cwd:dir,encoding:'utf8',timeout:120000});
check(run.status===0&&/Drew 120 frames with 4 balls, saved frame\.bmp/.test(run.stdout)&&fs.existsSync(path.join(dir,'frame.bmp')),'the program built from the uploaded project runs here with the downloaded libSDL3.so.0 and saves frame.bmp: '+JSON.stringify(run.stdout)+run.stderr.slice(0,200));
const bmp=fs.existsSync(path.join(dir,'frame.bmp'))?fs.readFileSync(path.join(dir,'frame.bmp')):Buffer.alloc(0);
check(bmp.length>640*400*3&&bmp.toString('latin1',0,2)==='BM','frame.bmp is a '+bmp.length+' byte bitmap');
// a compile error in one file of the project shows up in the make output with the file name
await p.evaluate(()=>{const f=vfs.get('sdl3-cosmo/src/ball.c');dropModel('sdl3-cosmo/src/ball.c');f.bytes=new TextEncoder().encode(decoder.decode(f.bytes)+'\nint broken( {\n')});
r=await make('-C sdl3-cosmo CC=cosmocc');
check(r.failed&&/ball\.c/.test(r.out)&&/Error 1/.test(r.out),'a compile error in src/ball.c stops make and names the file: '+JSON.stringify(r.out.slice(-200)));
fs.rmSync(dir,{recursive:true,force:true});
// the same project, GNU make and the compiler of this machine
const work=fs.mkdtempSync(path.join(os.tmpdir(),'sdlq-'));
cp.execSync(`cp -r ${project}/. ${work}/`);
if(process.env.SDL_DIR){
  for(const mode of ['static','dynamic']){
    cp.spawnSync('make',['clean'],{cwd:work});
    const b=cp.spawnSync('make',['SDL='+mode,'SDL_DIR='+process.env.SDL_DIR],{cwd:work,encoding:'utf8'});
    if(mode==='dynamic')fs.copyFileSync(path.join(process.env.SDL_DIR,'lib','libSDL3.so.0'),path.join(work,'libSDL3.so.0'));
    const q=cp.spawnSync(path.join(work,'program'),{cwd:work,encoding:'utf8',env:{...process.env,SDL_VIDEODRIVER:'dummy'}});
    check(b.status===0&&!/warning/.test(b.stderr)&&q.status===0&&/Drew 120 frames/.test(q.stdout),'GNU make, SDL='+mode+', native compiler: builds without warnings and runs '+(b.stderr||'').slice(0,150));
  }
}
fs.rmSync(work,{recursive:true,force:true});
await t.close();process.exit(summary()?1:0)})();
