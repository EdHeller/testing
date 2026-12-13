// "SDL3 linking" (Static or Dynamic) and SDL3 on Cosmopolitan (loaded with cosmo_dlopen at run time).
// Runs what it can on this machine: Cosmopolitan natively on Linux x86-64, the Windows program under
// Wine (set WINE=/usr/lib/wine/wine64), the macOS program under Darling (set DARLING=1).
const {start,check,summary,fs,path}=require('./pg2_lib.js');const cp=require('child_process'),os=require('os');
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
p.once('dialog',d=>d.accept());await p.selectOption('#sample','SDL3 graphics (C)');
await p.waitForFunction(()=>document.querySelector('#fileList li[data-path="main.c"]'));
const setMode=dyn=>p.evaluate(m=>{const e=document.getElementById('linkFlags');e.value=m?'SDL=dynamic  ':'SDL=static';e.dispatchEvent(new Event('input'))},dyn);
// The SDL=static / SDL=dynamic flag in the Linker options (the one the Makefile takes) picks the link; it is not passed to the linker itself.
await p.evaluate(()=>{document.getElementById('linkerWrap').hidden=false});
async function cmd(id,dyn){await setMode(dyn);await p.selectOption('#target',id);await p.evaluate(()=>{document.getElementById('linkCommandBuild').textContent=''});await p.waitForFunction(()=>document.getElementById('linkCommandBuild').textContent.length>0,null,{timeout:90000});return p.textContent('#linkCommandBuild')}
let c=await cmd('windows-x86_64',false);check(/-lSDL3 -lgdi32/.test(c)&&!/SDL=/.test(c),'Windows, SDL=static: static libraries, and the flag is not passed on');
c=await cmd('windows-x86_64',true);check(/libSDL3\.dll\.a/.test(c)&&!/-lgdi32/.test(c),'Windows, SDL=dynamic: the import library');
c=await cmd('linux-x86_64',false);check(/ -static /.test(c)&&/-lSDL3/.test(c),'Linux musl, SDL=static');
c=await cmd('linux-x86_64',true);check(/--dynamic-linker/.test(c)&&/dyn\/libSDL3\.so/.test(c),'Linux musl, SDL=dynamic');
c=await cmd('glibc-x86_64',false);check(/dyn\/libSDL3\.so/.test(c),'glibc: always dynamic, whatever the flag says');
c=await cmd('macos-arm64',false);check(/libSDL3\.a/.test(c)&&/-framework/.test(c),'macOS, SDL=static');
c=await cmd('macos-arm64',true);check(/-lSDL3/.test(c)&&/rpath/.test(c),'macOS, SDL=dynamic');
await p.evaluate(()=>{document.getElementById('linkerWrap').hidden=true});
async function build(id,dynamic){
  await p.selectOption('#target',id);
  if(dynamic!==undefined)await setMode(dynamic);
  await p.click('#build');await p.waitForFunction(()=>/Built for|failed/.test(document.getElementById('buildStatus').textContent),null,{timeout:400000});
  const status=await p.textContent('#buildStatus');if(!/Built for/.test(status))return {status,files:{}};
  const names=await p.$$eval('#files a.download',a=>a.map(x=>x.download));const dir=fs.mkdtempSync(path.join(os.tmpdir(),'sdl-'));const files={};
  for(const n of names){if(n.endsWith('.o'))continue;const [d]=await Promise.all([p.waitForEvent('download'),p.click(`#files a.download[download="${n}"]`)]);await d.saveAs(path.join(dir,n));files[n]=fs.statSync(path.join(dir,n)).size}
  return {status,dir,files,hint:await p.textContent('#chmodHint')};
}
// Windows
let r=await build('windows-x86_64',true);
check(r.files['SDL3.dll']>1e6&&r.files['program.exe']<200000,'Windows (dynamic): small program.exe + SDL3.dll offered '+JSON.stringify(r.files));
if(process.env.WINE&&r.dir){
  const run=cp.spawnSync(process.env.WINE,[path.join(r.dir,'program.exe')],{cwd:r.dir,encoding:'utf8',timeout:250000,env:{HOME:process.env.HOME,PATH:process.env.PATH,SDL_VIDEODRIVER:'dummy',WINEPREFIX:'/tmp/wineprefix',WINEDEBUG:'-all',WINEARCH:'win64'}});
  check(run.status===0&&/video driver "dummy"/.test(run.stdout)&&fs.existsSync(path.join(r.dir,'sdl_frame.bmp')),'Windows (dynamic) runs under Wine and saves a frame: '+JSON.stringify(run.stdout));
  fs.unlinkSync(path.join(r.dir,'SDL3.dll'));
  const run2=cp.spawnSync(process.env.WINE,[path.join(r.dir,'program.exe')],{cwd:r.dir,encoding:'utf8',timeout:250000,env:{HOME:process.env.HOME,PATH:process.env.PATH,WINEPREFIX:'/tmp/wineprefix',WINEDEBUG:'-all',WINEARCH:'win64'}});
  check(run2.status!==0,'... and without SDL3.dll next to it the loader refuses to start it (so it really is dynamic)');
}
r=await build('windows-x86_64',false);
check(!r.files['SDL3.dll']&&r.files['program.exe']>1e6,'Windows (static): one big program.exe, no DLL '+JSON.stringify(r.files));
// Linux (musl): a program that finds libSDL3.so.0 and musl at run time. MUSL_LOADER is the path of
// ld-musl-x86_64.so.1 (Alpine's musl package, or Debian's `musl`); without it the program is only checked, not run.
r=await build('linux-x86_64',true);
check(r.files['libSDL3.so.0']>1e6&&r.files['program']<100000&&/musl/.test(r.hint),'Linux (dynamic): small program + libSDL3.so.0 offered, and the hint says it needs musl '+JSON.stringify(r.files));
if(process.env.MUSL_LOADER&&r.dir){
  fs.chmodSync(path.join(r.dir,'program'),0o755);
  const run=cp.spawnSync(process.env.MUSL_LOADER,['--library-path',r.dir,path.join(r.dir,'program')],{cwd:r.dir,encoding:'utf8',timeout:120000});
  check(run.status===0&&/video driver "dummy"/.test(run.stdout)&&fs.existsSync(path.join(r.dir,'sdl_frame.bmp')),'Linux (dynamic) runs on musl and draws: '+JSON.stringify(run.stdout)+run.stderr.slice(0,100));
}
r=await build('linux-x86_64',false);
check(!r.files['libSDL3.so.0']&&r.files['program']>1e6,'Linux (static): SDL3 inside one program, no library offered '+JSON.stringify(r.files));
// macOS
r=await build('macos-x86_64',true);
check(r.files['libSDL3.0.dylib']>1e6&&r.files['program']<100000,'macOS (dynamic): small program + libSDL3.0.dylib '+JSON.stringify(r.files));
check(/same folder as the program/.test(r.hint),'macOS (dynamic): the run hint says to keep the dylib next to the program');
if(process.env.DARLING&&r.dir){
  // The dylib handed out has the Cocoa window driver, which Darling has no window server for: swap in the headless one.
  const headless=cp.execSync(`xz -dc ${process.argv[2]}/sysroot-sdl3-libs.tar.xz | tar -x -O sysroots/sdl3-libs/macos-headless-universal/libSDL3.0.dylib`,{maxBuffer:1<<26});
  fs.writeFileSync(path.join(r.dir,'libSDL3.0.dylib'),headless);
  fs.chmodSync(path.join(r.dir,'program'),0o755);
  const run=cp.spawnSync('darling',['shell','/bin/sh','-c',`cd /Volumes/SystemRoot${r.dir} && ./program`],{encoding:'utf8',timeout:300000});
  check(/video driver "dummy"/.test(run.stdout)&&fs.existsSync(path.join(r.dir,'sdl_frame.bmp')),'macOS (dynamic) runs under Darling and saves a frame: '+JSON.stringify(run.stdout));
}
// Cosmopolitan: x86-64 and the fat binary, run natively on Linux with the offered libSDL3.so.0
for(const id of ['cosmo-x86_64','cosmo-fat']){
  r=await build(id);
  check(!!r.files['program.com']&&!!r.files['SDL3.dll']&&!!r.files['libSDL3.0.dylib']&&!!r.files['libSDL3.so.0'],id+': program.com + the SDL3 libraries for Windows, macOS and Linux are offered '+Object.keys(r.files).join());
  if(!r.dir)continue;
  fs.chmodSync(path.join(r.dir,'program.com'),0o755);
  const run=cp.spawnSync(path.join(r.dir,'program.com'),{cwd:r.dir,encoding:'utf8',timeout:120000});
  check(run.status===0&&/video driver "dummy"/.test(run.stdout)&&fs.existsSync(path.join(r.dir,'sdl_frame.bmp')),id+' loads libSDL3.so.0 with cosmo_dlopen and draws (headless): '+JSON.stringify(run.stdout)+run.stderr.slice(0,200));
  // No C compiler on the machine (a fresh Ubuntu or WSL): libc normally compiles its dlopen helper with `cc`;
  // the program stages a ready made one in $TMPDIR/.cosmo/ instead.
  const bin=path.join(r.dir,'nocc-bin');fs.mkdirSync(bin);
  for(const n of fs.readdirSync('/usr/bin')){if(/^(cc|c89|c99|cpp.*|gcc.*|g\+\+.*|clang.*|tcc|x86_64-linux-gnu-(gcc|g\+\+|cpp).*)$/.test(n))continue;try{fs.symlinkSync('/usr/bin/'+n,path.join(bin,n))}catch(e){}}
  const tmp=path.join(r.dir,'tmp-nocc');fs.mkdirSync(tmp);
  const nocc=cp.spawnSync(path.join(r.dir,'program.com'),{cwd:r.dir,encoding:'utf8',timeout:120000,env:{...process.env,PATH:bin,TMPDIR:tmp}});
  check(nocc.status===0&&/video driver "dummy"/.test(nocc.stdout)&&fs.existsSync(path.join(tmp,'.cosmo','dlopen-helper')),id+' loads libSDL3.so.0 on a machine with no C compiler (ready made dlopen helper): '+JSON.stringify(nocc.stdout)+nocc.stderr.slice(0,200));
  // Intel Mac: the native macOS copy attached to the end of the file, and the code that unpacks and runs it.
  const com=fs.readFileSync(path.join(r.dir,'program.com')),tr=com.subarray(com.length-48);
  const has=tr.toString('latin1',0,8)==='CSDLNAT1'&&tr.toString('latin1',40,48)==='CSDLNAT1';
  if(id==='cosmo-x86_64'||id==='cosmo-fat'){
    const [no,ns,doff,ds]=[8,16,24,32].map(o=>Number(tr.readBigUInt64LE(o)));
    check(has&&ds>1e6&&com.readUInt32LE(no)===0xfeedfacf&&com.readUInt32LE(no+4)===0x01000007,id+': a native macOS Intel (Mach-O x86-64) build of the program and the SDL3 dylib are attached ('+(has?`${ns} + ${ds} bytes`:'missing')+')');
    if(has){ // use /bin/echo in place of the Mach-O to test unpacking and running on this machine
      const echo=fs.readFileSync('/bin/echo'),fake=Buffer.concat([com.subarray(0,no),echo,com.subarray(doff,doff+ds)]);
      const t2=Buffer.alloc(48);t2.write('CSDLNAT1',0,'latin1');t2.write('CSDLNAT1',40,'latin1');t2.writeBigUInt64LE(BigInt(no),8);t2.writeBigUInt64LE(BigInt(echo.length),16);t2.writeBigUInt64LE(BigInt(no+echo.length),24);t2.writeBigUInt64LE(BigInt(ds),32);
      const f=path.join(r.dir,'fake-intel-mac.com');fs.writeFileSync(f,Buffer.concat([fake,t2]));fs.chmodSync(f,0o755);
      const tmpm=path.join(r.dir,'tmp-mac');fs.mkdirSync(tmpm);
      const run2=cp.spawnSync(f,['unpacked','and','run'],{cwd:r.dir,encoding:'utf8',timeout:60000,env:{...process.env,COSMO_SDL_FORCE_NATIVE:'1',TMPDIR:tmpm}});
      const dirs=fs.readdirSync(tmpm).filter(n=>n.startsWith('.cosmo-sdl-'));
      check(run2.status===0&&run2.stdout.trim()==='unpacked and run'&&dirs.length===1&&fs.existsSync(path.join(tmpm,dirs[0],'libSDL3.0.dylib')),id+': where it finds itself on an Intel Mac it unpacks the attached program and dylib and runs it: '+JSON.stringify(run2.stdout)+run2.stderr.slice(0,100));
    }
  }
  fs.unlinkSync(path.join(r.dir,'libSDL3.so.0'));
  const lone=cp.spawnSync(path.join(r.dir,'program.com'),{cwd:r.dir,encoding:'utf8',timeout:60000,env:{...process.env,SDL3_LIBRARY:'',LD_LIBRARY_PATH:''}});
  check(lone.status===127&&/needs the SDL3 shared library/.test(lone.stderr),id+' says what is missing when there is no SDL3 library: '+JSON.stringify(lone.stderr.slice(0,80)));
}
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
