// Static validation of Windows PE files built by the site (no Windows available): pecheck.js structure
// checks (its "kernel32" rule is specific to Cosmopolitan and is skipped for the UCRT-linked mingw programs),
// plus machine type, subsystem and imports via llvm-readobj. usage: node pe_check.js file.exe [expected-machine]
const fs=require('fs'),cp=require('child_process'),checkPE=require('../playground/pecheck.js');
const [f,want]=process.argv.slice(2);
const probs=checkPE(fs.readFileSync(f)).filter(p=>!/kernel32/.test(p));
const out=cp.execFileSync('llvm-readobj',['--file-headers','--coff-imports',f],{encoding:'utf8'});
const machine=(out.match(/Machine: (\S+)/)||[])[1],sub=(out.match(/Subsystem: (\S+)/)||[])[1];
const dlls=[...out.matchAll(/Name: (\S+\.dll)/gi)].map(m=>m[1]);
console.log(f,'\n  machine',machine,'subsystem',sub,'\n  imports',dlls.join(' '),'\n  structure problems:',probs.length?probs.join('; '):'none');
const bad=probs.length||(want&&machine!==want)||!dlls.some(d=>/kernel32/i.test(d));
console.log(bad?'  FAIL':'  OK');process.exit(bad?1:0);
