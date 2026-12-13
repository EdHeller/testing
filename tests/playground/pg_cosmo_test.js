// Cosmopolitan x86-64 (an actually portable executable, made with apelink) and ARM64 (ELF): build a
// C++ program, run it (x86-64 natively, ARM64 under qemu-aarch64-static) and check the Windows side
// statically (there is no Windows here; see pecheck.js).
const {start,check,summary,fs}=require('./pg2_lib.js');const checkPE=require('./pecheck.js');const cp=require('child_process');
const SRC=`#include <iostream>
#include <string>
#include <vector>
int main() {
  std::vector<std::string> v{"cosmo", "polit", "an"};
  for (auto& s : v) std::cout << s;
  std::cout << " " << 42 << "\\n";
  try { throw std::runtime_error("boom"); } catch (const std::exception& e) { std::cout << "caught " << e.what() << "\\n"; }
}
`;
(async()=>{
const t=await start(process.argv[2]);const p=t.page;
await p.goto(t.url+'/index.html');await p.waitForFunction(()=>window.playgroundReady&&window.monacoReady,null,{timeout:60000});
for(const [target,name] of [['cosmo-x86_64','program.com'],['cosmo-aarch64','program.aarch64.elf']]){
  const r=await p.evaluate(async({target,src,name})=>{
    const r=await request({id:'project',target,files:[{path:'main.cpp',bytes:new TextEncoder().encode(src).buffer,build:true}],wasm3:[],warn:[],run:false});
    return {ok:r.ok,msg:r.message,bytes:(r.files||[]).filter(f=>f.name===name).map(f=>[...new Uint8Array(f.bytes)])};
  },{target,src:SRC.replace('<string>','<string>\n#include <stdexcept>'),name});
  check(r.ok&&r.bytes.length===1,target+' builds: '+(r.msg||''));if(!r.ok)continue;
  const f=`/tmp/_cosmo_${target}`;fs.writeFileSync(f,Buffer.from(r.bytes[0]));fs.chmodSync(f,0o755);
  const run=target==='cosmo-x86_64'?cp.spawnSync(f,{encoding:'utf8'}):cp.spawnSync('qemu-aarch64-static',[f],{encoding:'utf8'});
  check(run.status===0&&/cosmopolitan 42/.test(run.stdout)&&/caught boom/.test(run.stdout),target+' runs ('+(target==='cosmo-x86_64'?'natively':'qemu-aarch64')+'): '+JSON.stringify(run.stdout)+run.stderr.slice(0,100));
  if(target==='cosmo-x86_64'){const pe=checkPE(Buffer.from(r.bytes[0]));check(pe.length===0,'Windows PE headers and import table are well formed: '+pe.join('; '));}
}
check(t.errs.length===0,'no page errors '+t.errs.join('|'));
await t.close();process.exit(summary()?1:0)})();
