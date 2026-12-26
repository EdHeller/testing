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
engine.main(wins);
if (lines.some(l => l.includes('FAILED')) || !lines.some(l => l.includes('replayed ' + wins.length))) process.exit(1);
