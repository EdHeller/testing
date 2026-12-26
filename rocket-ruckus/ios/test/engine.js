// Replays the recorded win of every level in the iPhone version's engine. They were recorded on Android's,
// so this shows that both calculate exactly alike. Usage: node test/engine.js [part of parts]
const fs = require('fs'), path = require('path');
const html = fs.readFileSync(path.join(__dirname, '../RocketRuckus/game.html'), 'utf8');
const js = html.split('<script id="engine">')[1].split('</script>')[0];
const wins = fs.readFileSync(path.join(__dirname, '../../app/src/test/resources/solutions.txt'), 'utf8').trim().split('\n');
const lines = [], log = console.log;
console.log = line => { lines.push(line); log(line); };
const engine = {};
new Function('exports', 'module', js)(engine, { exports: engine });
let crash = '';
try { engine.main(wins); } catch (e) { crash = String(e.stack || e).slice(0, 600); }
// A fingerprint of the basic functions, which may differ in the last digit between processors.
const view = new DataView(new ArrayBuffer(8));
const print = f => { let h = 0; for (let i = 1; i < 200000; i++) { view.setFloat64(0, f(i * 0.00037)); h = (h * 31 + view.getInt32(4)) | 0; } return h; };
const prints = ['sin', 'cos', 'sqrt', 'exp', 'atan'].map(n => n + ' ' + print(Math[n])).join(', ') + ', hypot ' + print(x => Math.hypot(x, 1.7)) + ', atan2 ' + print(x => Math.atan2(x, 1.7));
log(process.version, process.arch, prints);
if (process.env.GITHUB_ACTIONS) log('::notice::' + [process.version, process.arch, prints, crash, ...lines].join(' / ').replace(/\n/g, ' '));
if (crash) log(crash);
if (lines.some(l => l.includes('FAILED')) || !lines.some(l => l.includes('replayed ' + wins.length))) process.exit(1);
