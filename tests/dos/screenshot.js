// Runs a DOS program in DOSBox-X on a virtual X display and takes a screenshot of its screen after `after` seconds:
//   screenshot(dir, 'PROG.EXE args', 'out.png', {after: 6, keys: [['mousemove', '320', '240']], extraConf: 'hdpmi32 -r\n'})
// keys: key names for xdotool, or whole xdotool argument lists. Needs Xvfb, dosbox-x, ImageMagick's import and xdotool.
const fs = require('fs'), cp = require('child_process'), path = require('path');
const sleep = ms => new Promise(r => setTimeout(r, ms));
module.exports = async function screenshot(dir, cmd, out, {after = 6, keys = [], display = 97, machine = 'svga_s3', extraConf = ''} = {}) {
  const conf = path.join(dir, 'shot.conf');
  fs.writeFileSync(conf, `[sdl]\nfullscreen=false\noutput=surface\nmouse_emulation=always\nautolock=false\nwindowresolution=800x600\n[dosbox]\nmachine=${machine}\nmemsize=64\n[cpu]\ncore=normal\ncputype=pentium\ncycles=max\n[autoexec]\nmount c ${dir}\nc:\n${extraConf}${cmd}\nexit\n`);
  const x = cp.spawn('Xvfb', [':' + display, '-screen', '0', '1024x768x24'], {stdio: 'ignore'});
  await sleep(800);
  const env = {...process.env, DISPLAY: ':' + display, SDL_AUDIODRIVER: 'dummy'}; delete env.SDL_VIDEODRIVER;
  const d = cp.spawn('dosbox-x', ['-conf', conf, '-nogui', '-fastlaunch', '-exit'], {env, stdio: 'ignore'});
  await sleep(after * 1000);
  for (const k of keys) { const a = Array.isArray(k) ? k : ['key', k]; cp.spawnSync('xdotool', a, {env}); await sleep(400); }
  cp.spawnSync('import', ['-display', ':' + display, '-window', 'root', out], {env});
  d.kill(); x.kill();
  await sleep(300);
  return out;
};
