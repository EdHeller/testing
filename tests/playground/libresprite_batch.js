// Runs LibreSprite (libresprite.wasm, from build/make_libresprite_wasi.sh) in batch mode under Node's WASI, outside a browser.
// env: WASM=<libresprite.wasm> DATA=<its data folder's parent, i.e. the dir that has data/> WORK=<dir mounted as /work> ARGS=<JSON array>
// Needs: node --experimental-wasm-exnref
const {WASI}=require('node:wasi');const fs=require('fs');
const wasi=new WASI({version:'preview1',args:JSON.parse(process.env.ARGS),env:{HOME:'/home',SDL_VIDEODRIVER:'canvas'},
  preopens:{'/':process.env.DATA,'/work':process.env.WORK,...(process.env.HOMEDIR?{'/home':process.env.HOMEDIR}:{})}});
const env=new Proxy({},{get:(t,name)=>()=>name==='canvas_pollEvent'?0:1});   // the canvas calls do nothing
(async()=>{const m=await WebAssembly.compile(fs.readFileSync(process.env.WASM));
const inst=await WebAssembly.instantiate(m,{wasi_snapshot_preview1:wasi.wasiImport,env});
try{wasi.start(inst)}catch(e){console.log('EXC',e&&e.message||e);if(process.env.DEBUG)console.log(e.stack)}})();
