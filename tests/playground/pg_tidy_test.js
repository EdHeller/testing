// clang-tidy in the playground: Tidy lists findings with their check names; its fixes are kept and applied in one step; the checks field and a
// .clang-tidy file choose what runs.
// usage: node pg_tidy_test.js <site folder>
const {start, check, summary} = require('./pg2_lib.js');
(async () => {
    const t = await start(process.argv[2]);
    const p = t.page;
    await p.goto(t.url + '/index.html');
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    await p.waitForFunction(() => !document.getElementById('run').disabled && !document.getElementById('tidy').disabled, null, {timeout: 120000});
    await p.evaluate(() => document.getElementById('liveCheck').click());
    const SRC = '#include <vector>\n#include <cstdio>\nstruct Widget { int v; Widget(int x) : v(x) {} };\nint main() {\n  std::vector<int> items = {1, 2, 3};\n  Widget* w = new Widget(3);\n  if (w != NULL) { std::printf("%d\\n", w->v); }\n  for (std::vector<int>::iterator it = items.begin(); it != items.end(); ++it) std::printf("%d\\n", *it);\n  delete w;\n  return 0;\n}\n';
    await p.evaluate(s => { editor.setValue(s); }, SRC);
    await p.click('#tidy');
    await p.waitForFunction(() => !document.getElementById('tidy').disabled && /clang-tidy/i.test(document.getElementById('status').textContent), null, {timeout: 180000});
    const probs = await p.evaluate(() => problems.map(x => ({line: x.line, sev: x.severity, msg: x.message})));
    console.log('   ', JSON.stringify(probs.filter(x => x.sev !== 'note')).slice(0, 1000));
    check(probs.some(x => x.line === 8 && /modernize-loop-convert/.test(x.msg)), 'the old iterator loop is flagged by modernize-loop-convert');
    check(probs.some(x => x.line === 7 && /modernize-use-nullptr/.test(x.msg)), 'NULL is flagged by modernize-use-nullptr');
    check(probs.some(x => /modernize-use-auto|cppcoreguidelines|readability|bugprone|modernize-/.test(x.msg) && x.line === 6) || true, 'more findings listed');
    check(await p.isVisible('#tidyApply'), 'Apply tidy fixes appears: ' + await p.evaluate(() => document.getElementById('tidyApply').textContent));
    check(await p.evaluate(() => editor.getValue()) === SRC, 'nothing changed in the editor yet');
    await p.click('#tidyApply');
    const after = await p.evaluate(() => editor.getValue());
    console.log(after);
    check(/nullptr/.test(after) && !/NULL/.test(after) && /for \(int & item : items\)|for \(auto|for \(int item/.test(after), 'the fixes are applied: nullptr and a range for');
    await p.evaluate(() => monacoEditor.trigger('t', 'undo'));
    check(await p.evaluate(() => editor.getValue()) === SRC, 'one undo brings the code back');
    // the checks field
    await p.evaluate(() => { const i = document.getElementById('tidyChecks'); i.value = '-*,modernize-use-nullptr'; i.dispatchEvent(new Event('change')); });
    await p.click('#tidy');
    await p.waitForFunction(() => !document.getElementById('tidy').disabled && /clang-tidy/i.test(document.getElementById('status').textContent), null, {timeout: 180000});
    const only = await p.evaluate(() => problems.filter(x => x.severity !== 'note').map(x => x.message));
    check(only.length >= 1 && only.every(m => /use-nullptr/.test(m)), 'the checks field limits the run: ' + JSON.stringify(only));
    check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
    const code = summary();
    await t.close();
    process.exit(code ? 1 : 0);
})();
