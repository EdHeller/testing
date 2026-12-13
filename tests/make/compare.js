// node compare.js file.mk [target]: runs a makefile with make.js and with GNU make in a temporary copy, and shows both outputs.
const fs = require('fs'), path = require('path'), cp = require('child_process'), os = require('os');
const Make = require('../../make.js');
const file = process.argv[2], target = process.argv.slice(3);
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cmp-'));
fs.copyFileSync(file, path.join(dir, path.basename(file)));
const files = {exists: n => fs.existsSync(path.join(dir, n)), read: n => fs.readFileSync(path.join(dir, n), 'utf8'), bytes: n => fs.readFileSync(path.join(dir, n)),
  write: (n, c) => { fs.mkdirSync(path.dirname(path.join(dir, n)), {recursive: true}); fs.writeFileSync(path.join(dir, n), c); }, remove: n => fs.rmSync(path.join(dir, n), {force: true, recursive: true}), list: () => fs.readdirSync(dir, {recursive: true}).filter(n => fs.statSync(path.join(dir, n)).isFile())};
let o = '', e = '';
Make.run({args: ['-s', '-f', path.basename(file), ...target], files, host: {}, out: s => o += s, err: s => e += s, defaultCC: 'cc', env: {HOME: process.env.HOME}}).then(code => {
  const g = cp.spawnSync('make', ['-s', '-f', path.basename(file), ...target], {cwd: dir, encoding: 'utf8'});
  console.log(`mine ${code}, gnu ${g.status}`);
  if (o === g.stdout && e === g.stderr) console.log('IDENTICAL'); else console.log('--- mine\n' + o + e + '--- gnu\n' + g.stdout + g.stderr);
});
