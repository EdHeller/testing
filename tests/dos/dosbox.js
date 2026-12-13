// Runs 32-bit DOS programs in DOSBox-X without a window: runDos(dir, 'PROG.EXE args') returns what the program printed.
// {redir: false} runs the program itself (stdout only); by default it runs through REDIR.EXE (DJGPP's, to catch stderr too), and then
// REDIR.EXE and CWSDPMI.EXE must be in dir (REDIR needs a DPMI host of its own).
// {extraConf}: DOS commands to run first (for example 'hdpmi32 -r\n'). Needs dosbox-x (apt install dosbox-x).
const fs = require('fs'), cp = require('child_process'), path = require('path');
module.exports = function runDos(dir, cmd, {extraConf = '', timeout = 60, redir = true} = {}) {
  const conf = path.join(dir, 'dosbox.conf');
  fs.writeFileSync(conf, `[sdl]\noutput=surface\n[dosbox]\nmemsize=64\n[cpu]\ncore=normal\ncputype=pentium\n[autoexec]\nmount c ${dir}\nc:\n${extraConf}${redir ? 'redir -eo ' : ''}${cmd} > OUT.TXT\nexit\n`);
  try { fs.unlinkSync(path.join(dir, 'OUT.TXT')); } catch (e) { /* none yet */ }
  cp.spawnSync('dosbox-x', ['-conf', conf, '-nogui', '-fastlaunch', '-exit'], {env: {...process.env, SDL_VIDEODRIVER: 'dummy', SDL_AUDIODRIVER: 'dummy'}, timeout: timeout * 1000, stdio: 'ignore'});
  try { return fs.readFileSync(path.join(dir, 'OUT.TXT'), 'latin1').replace(/\r/g, ''); } catch (e) { return ''; }
};
