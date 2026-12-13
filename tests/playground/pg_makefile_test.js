// The Makefile and sdl3.ld of the SDL3 sample, run with GNU make on this machine: the target comes from the compiler, SDL=static or
// SDL=dynamic picks the link. SDL_DIR names an SDL3 install (include/ and lib/ with libSDL3.a and libSDL3.so) for this machine's own
// compiler; without it only the dry runs for the other targets are checked.
const {start,check,summary,fs,path}=require('./pg2_lib.js');const cp=require('child_process'),os=require('os');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
for(const sample of ['SDL3 graphics (C)','SDL3 tour, fat Cosmopolitan (C)']){
  p.once('dialog',d=>d.accept());await p.selectOption('#sample',sample);
  await p.waitForFunction(()=>document.querySelector('#fileList li[data-path="Makefile"]'));
  const files=await p.evaluate(()=>[...vfs].map(([n,f])=>[n,new TextDecoder().decode(f.bytes)]));
  check(files.some(([n])=>n==='Makefile')&&files.some(([n])=>n==='sdl3.ld'),sample+': the project has a Makefile and sdl3.ld');
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mk-'));
  for(const [n,c] of files)fs.writeFileSync(path.join(dir,n),c);
  const make=(args,env)=>cp.spawnSync('make',args,{cwd:dir,encoding:'utf8',env:{...process.env,...env},timeout:300000});
  const info=cc=>make(['-s','info','CC='+cc]);
  const want=(cc,sdl,re)=>{const r=make(['-s','info','CC='+cc,'SDL='+sdl]);return r.status===0&&re.test(r.stdout)};
  check(want('clang --target=x86_64-w64-windows-gnu','static',/target windows[\s\S]*-static -lSDL3 -lgdi32/),'Windows target found from the compiler, static: -static and the system libraries');
  check(want('clang --target=x86_64-w64-windows-gnu','dynamic',/target windows[\s\S]*-o program\.exe[\s\S]*-lSDL3\s*$/),'Windows, dynamic: just -lSDL3, program.exe');
  check(want('clang --target=arm64-apple-macosx11.0.0','static',/target macos[\s\S]*libSDL3\.a -framework Cocoa/),'macOS target, static: libSDL3.a and the frameworks');
  check(want('clang --target=arm64-apple-macosx11.0.0','dynamic',/-lSDL3 -Wl,-rpath,@executable_path/),'macOS, dynamic: -lSDL3 and an rpath');
  check(want('clang --target=x86_64-linux-musl','static',/target musl[\s\S]*-Bstatic sdl3\.ld -Wl,-Bdynamic/),'musl target, static: -Bstatic around sdl3.ld');
  check(want('cosmocc','dynamic',/target cosmo[\s\S]*program\.com[\s\S]*-lSDL3\s*$/),'Cosmopolitan: program.com, linked with the SDL3 loader library');
  const bad=make(['-s','info','CC=cosmocc','SDL=static']);check(bad.status!==0&&/not possible for Cosmopolitan/.test(bad.stderr),'Cosmopolitan with SDL=static stops with a message');
  const bad2=make(['-s','info','SDL=both']);check(bad2.status!==0&&/static or dynamic/.test(bad2.stderr),'SDL=both is refused');
  if(process.env.SDL_DIR&&sample==='SDL3 graphics (C)'){
    const sdl=process.env.SDL_DIR;
    for(const mode of ['static','dynamic']){
      let r=make(['SDL='+mode,'SDL_DIR='+sdl]);
      check(r.status===0,'make SDL='+mode+' builds with this machine\'s compiler '+(r.status?r.stderr.slice(-300):''));
      if(mode==='dynamic')for(const f of fs.readdirSync(path.join(sdl,'lib')))if(/^libSDL3\.so\.0$/.test(f))fs.copyFileSync(path.join(sdl,'lib',f),path.join(dir,f));
      const run=cp.spawnSync(path.join(dir,'program'),{cwd:dir,encoding:'utf8',timeout:60000,env:{...process.env,SDL_VIDEODRIVER:'dummy'}});
      check(run.status===0&&/Drew 60 frames/.test(run.stdout),'the SDL='+mode+' program runs: '+JSON.stringify((run.stdout||'')+(run.stderr||'')).slice(0,100));
      const ldd=cp.spawnSync('ldd',[path.join(dir,'program')],{encoding:'utf8'}).stdout;
      check(mode==='static'?!/SDL3/.test(ldd):/SDL3/.test(ldd),'ldd '+(mode==='static'?'shows no':'shows')+' libSDL3');
    }
    make(['SDL=static','SDL_DIR='+sdl]);
    const again=make(['SDL=dynamic','SDL_DIR='+sdl]);check(/-Wl,-rpath/.test(again.stdout),'switching SDL=static to SDL=dynamic relinks');
    const same=make(['SDL=dynamic','SDL_DIR='+sdl]);check(same.status===0&&!/-o program/.test(same.stdout),'and the same flag again does nothing');
  }
  fs.rmSync(dir,{recursive:true,force:true});
}
await t.close();process.exit(summary()?1:0)
})();
