// Ghidra decompiler (wasm) on executables built by clang: decompile a few functions and check the C that comes out.
// node ghidra_test.js <ghidra_decompiler.wasm> <Processors dir> <processors.json> <exe> [func...]
const fs=require('fs'),path=require('path');const G=require('../../ghidra.js');
(async()=>{
const [wasmPath,procDir,jsonPath,exe,...funcs]=process.argv.slice(2);
const info=G.parseExecutable(new Uint8Array(fs.readFileSync(exe)));
console.log('format',info.format,'arch',info.arch,'functions',info.functions.length,'chunks',info.chunks.length);
const procs=JSON.parse(fs.readFileSync(jsonPath));const p=procs.find(x=>x.id===info.arch);
const comp=p.compilers.find(c=>info.compilers.includes(c.id))||p.compilers[0];
const rel=f=>path.join(procDir,'..',f);
const spec={sla:new Uint8Array(fs.readFileSync(rel(p.sla))),pspec:fs.readFileSync(rel(p.pspec),'utf8'),cspec:fs.readFileSync(rel(comp.spec),'utf8')};
const dec=await G.Decompiler.create(await WebAssembly.compile(fs.readFileSync(wasmPath)));
const xml=G.imageXml(info);
for(const f of funcs){const t0=Date.now();const c=dec.decompile(xml,spec,f);console.log('=== '+f+' ('+(Date.now()-t0)+' ms)\n'+c)}
})();
