// An out-of-range std::vector index stops with libc++'s message (not a bare "unreachable executed"); a bare trap gets a hint; the option can be changed.
// usage: node pg_trap_test.js <site folder>
const {start, check, summary} = require('./pg2_lib.js');
(async () => {
    const t = await start(process.argv[2]);
    const p = t.page;
    await p.goto(t.url + '/index.html');
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    await p.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout: 120000});
    await p.evaluate(() => document.getElementById('liveCheck').click());
    const SRC = '#include <vector>\n#include <cstdio>\nint main() {\n  std::vector<unsigned> ids = {1, 2, 3};\n  std::vector<std::vector<unsigned int>> computed;\n  for (unsigned i = 0; i < 3; i++) computed[i][i] = ids[i];\n  std::printf("done\\n");\n}\n';
    const run = async () => {
        await p.click('#run');
        await p.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout: 240000});
        await p.waitForTimeout(300);
        return p.evaluate(() => ({out: document.getElementById('output').textContent, status: document.getElementById('status').textContent}));
    };
    await p.evaluate(s => editor.setValue(s), SRC);
    let r = await run();
    console.log(r.out.slice(0, 500));
    check(/out of bounds/.test(r.out) && /vector/.test(r.out), 'the library says which check failed: vector[] index out of bounds');
    check(/Hint: /.test(r.out), 'and the trap carries a hint');
    check(/failed/i.test(r.status), 'status: ' + r.status);
    // at -O2 as well
    await p.evaluate(() => { const f = document.getElementById('compileFlags'); f.value = '-O2'; f.dispatchEvent(new Event('change')); f.dispatchEvent(new Event('input')); });
    r = await run();
    check(/out of bounds/.test(r.out), 'also with -O2: ' + r.out.split('\n').slice(0, 2).join(' | '));
    // fast: a bare trap, but with the hint
    await p.evaluate(() => { const s = document.getElementById('hardening'); s.value = 'fast'; s.dispatchEvent(new Event('change')); });
    r = await run();
    check(!/out of bounds/.test(r.out) && /unreachable/.test(r.out) && /Hint: /.test(r.out), 'Fast: a bare trap with the hint: ' + r.out.split('\n').slice(0, 2).join(' | '));
    check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
    const code = summary();
    await t.close();
    process.exit(code ? 1 : 0);
})();
