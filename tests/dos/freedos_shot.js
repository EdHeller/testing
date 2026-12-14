// FreeDOS 1.3 in QEMU (std VGA: VESA VBE 2.0 with a linear frame buffer), PROGRAM.EXE on drive C:, screenshots through the QEMU monitor.
const fs=require('fs'),os=require('os'),path=require('path'),cp=require('child_process'),net=require('net');
// usage: node tests/dos/freedos_shot.js <dir with the program> <out.png> [seconds, default 25]   (CMD=TOUR.COM to run another file than PROGRAM.EXE)
// Writes out.png and out-2.png (a second later). Needs qemu-system-i386, mtools, ImageMagick and the FreeDOS images (FD_IMG, default kit/fd/144m/x86BOOT.img).
const [dir,out,secs]=[process.argv[2],process.argv[3],+(process.argv[4]||25)];
const env={...process.env,MTOOLS_SKIP_CHECK:'1'};const work=fs.mkdtempSync(path.join(os.tmpdir(),'fdshot-'));
const img=path.join(work,'boot.img');fs.copyFileSync(process.env.FD_IMG||'/home/user/kit/fd/144m/x86BOOT.img',img);
const crlf=a=>a.join('\r\n')+'\r\n';
fs.writeFileSync(path.join(work,'FDCONFIG.SYS'),crlf(['FILES=20','BUFFERS=10','DOS=HIGH,UMB','SHELL=\\FREEDOS\\BIN\\COMMAND.COM \\FREEDOS\\BIN /E:512 /P=\\FDAUTO.BAT']));
fs.writeFileSync(path.join(work,'FDAUTO.BAT'),crlf(['@echo off','set PATH=A:\\FREEDOS\\BIN','C:','ver',process.env.CMD||'PROGRAM.EXE']));
cp.spawnSync('mdel',['-i',img,'::FDCONFIG.SYS','::FDAUTO.BAT'],{env});
for(const f of ['FDCONFIG.SYS','FDAUTO.BAT'])cp.spawnSync('mcopy',['-i',img,path.join(work,f),'::'+f],{env});
const hd=path.join(work,'c.img');cp.spawnSync('truncate',['-s','32M',hd]);cp.spawnSync('mformat',['-i',hd,'-F','-h','64','-s','32','-t','32','::'],{env});
for(const n of fs.readdirSync(dir))if(fs.statSync(path.join(dir,n)).isFile())cp.spawnSync('mcopy',['-i',hd,path.join(dir,n),'::'+n],{env});
const sock=path.join(work,'mon');
const q=cp.spawn('qemu-system-i386',['-cpu','pentium','-m','64','-vga','std','-display','none','-fda',img,'-boot','a','-drive',`file=${hd},format=raw,if=ide,media=disk`,'-monitor',`unix:${sock},server,nowait`],{stdio:'ignore'});
const mon=cmd=>new Promise(r=>{const c=net.connect(sock,()=>{c.write(cmd+'\n');setTimeout(()=>{c.end();r()},1500)});c.on('error',()=>r())});
(async()=>{await new Promise(r=>setTimeout(r,secs*1000));
for(const [i,suf] of [[0,''],[1,'-2']]){const ppm=path.join(work,`s${i}.ppm`);await mon('screendump '+ppm);cp.spawnSync('convert',[ppm,out.replace(/\.png$/,suf+'.png')]);await new Promise(r=>setTimeout(r,1000));}
q.kill('SIGKILL');fs.rmSync(work,{recursive:true,force:true});console.log('done');})();
