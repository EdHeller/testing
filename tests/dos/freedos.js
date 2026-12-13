// Runs DOS commands under FreeDOS (QEMU) with a copy of a host directory as drive C: (a real FAT16 image made with mtools: QEMU's "fat:" directory
// driver corrupts files when a program creates and deletes files). Files that exist afterwards are copied back to the directory.
//   const { runFreeDos } = require('./freedos.js');
//   runFreeDos('/some/dir', ['ver > VER.TXT', 'APE.EXE > OUT.TXT'], {config: ['FILES=20', 'DOS=HIGH,UMB']});   // opts.config: lines of CONFIG.SYS before SHELL   // output files appear in that directory
// Default CONFIG.SYS is lean (about 513 KB free): an APE that DOS loads by itself with the original magic needs 508 KB.
// Needs qemu-system-i386, mtools and the FreeDOS floppy images (FD_IMG, default kit/fd/144m/x86BOOT.img).
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

function runFreeDos(dir, commands, opts = {}) {
  const img0 = opts.image || process.env.FD_IMG || '/home/user/kit/fd/144m/x86BOOT.img';
  const work = fs.mkdtempSync(path.join(os.tmpdir(), 'fdos-'));
  const img = path.join(work, 'boot.img');
  fs.copyFileSync(img0, img);
  const crlf = (a) => a.join('\r\n') + '\r\n';
  fs.writeFileSync(path.join(work, 'FDCONFIG.SYS'), crlf([
    ...(opts.config || ['FILES=10', 'BUFFERS=5', 'DOS=HIGH,UMB']),
    'SHELL=\\FREEDOS\\BIN\\COMMAND.COM \\FREEDOS\\BIN /E:' + (opts.env || 256) + ' /P=\\FDAUTO.BAT']));
  fs.writeFileSync(path.join(work, 'FDAUTO.BAT'), crlf([
    '@echo off', 'set PATH=A:\\FREEDOS\\BIN', 'C:', ...commands, 'fdapm poweroff']));
  const env = { ...process.env, MTOOLS_SKIP_CHECK: '1' };
  spawnSync('mdel', ['-i', img, '::FDCONFIG.SYS', '::FDAUTO.BAT'], { env });
  for (const f of ['FDCONFIG.SYS', 'FDAUTO.BAT']) {
    const r = spawnSync('mcopy', ['-i', img, path.join(work, f), '::' + f], { env });
    if (r.status) throw new Error('mcopy failed: ' + r.stderr);
  }
  const hd = path.join(work, 'c.img');
  spawnSync('truncate', ['-s', '32M', hd]);
  const f = spawnSync('mformat', ['-i', hd, '-F', '-h', '64', '-s', '32', '-t', '32', '::'], { env });
  if (f.status) throw new Error('mformat failed: ' + f.stderr);
  for (const n of fs.readdirSync(dir)) {
    const full = path.join(dir, n);
    if (fs.statSync(full).isFile()) spawnSync('mcopy', ['-i', hd, full, '::' + n], { env });
  }
  const r = spawnSync('qemu-system-i386', ['-cpu', 'pentium', '-m', '64', '-display', 'none', '-fda', img, '-boot', 'a',
    '-drive', `file=${hd},format=raw,if=ide,media=disk`, '-no-reboot'], { timeout: opts.timeout || 120000 });
  // copy back: every file now on the disk (names as DOS spells them, upper case)
  const back = path.join(work, 'back');
  fs.mkdirSync(back);
  spawnSync('mcopy', ['-i', hd, '-n', '-m', '::*', back], { env });
  for (const n of fs.readdirSync(back)) fs.copyFileSync(path.join(back, n), path.join(dir, opts.keepCase ? n : n));
  const listing = fs.readdirSync(back);
  fs.rmSync(work, { recursive: true, force: true });
  return { status: r.status, signal: r.signal, files: listing };
}
module.exports = { runFreeDos };
