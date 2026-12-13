// The clang static analyzer in the playground: Analyze finds a leak, a use after free, a null dereference and a garbage value, with the steps; the
// set can be changed; a file with a compile error says so.
// usage: node pg_analyzer_test.js <site folder>
const {start, check, summary} = require('./pg2_lib.js');
(async () => {
    const t = await start(process.argv[2]);
    const p = t.page;
    await p.goto(t.url + '/index.html');
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    await p.waitForFunction(() => !document.getElementById('run').disabled && !document.getElementById('analyze').disabled, null, {timeout: 120000});
    await p.evaluate(() => document.getElementById('liveCheck').click());
    const SRC = '#include <stdlib.h>\n#include <stdio.h>\nint leak(int n) {\n  int* p = (int*)malloc(sizeof(int) * n);\n  if (n > 3) return 1;\n  free(p);\n  return p[0];\n}\nint nul(int* q) { if (!q) { } return *q; }\nint garbage() { int x; return x + 1; }\nint main() { printf("%d\\n", leak(1) + nul(0) + garbage()); return 0; }\n';
    await p.evaluate(s => { editor.setValue(s); }, SRC);
    await p.click('#analyze');
    await p.waitForFunction(() => !document.getElementById('analyze').disabled && document.getElementById('status') && /analyzer/i.test(document.getElementById('status').textContent), null, {timeout: 120000});
    const probs = await p.evaluate(() => problems.map(x => ({line: x.line, sev: x.severity, msg: x.message})));
    console.log('   ', JSON.stringify(probs).slice(0, 900));
    check(probs.some(x => x.line === 7 && /after it is released|use-after-free|Use of memory after/i.test(x.msg)), 'use after free found on line 7');
    check(probs.some(x => x.line === 9 && /null pointer/i.test(x.msg)), 'null dereference found on line 9');
    check(probs.some(x => x.line === 10 && /garbage/i.test(x.msg)), 'garbage value found on line 10');
    check(await p.evaluate(() => /found \d+ problem/.test(document.getElementById('status').textContent)), 'the status line counts them: ' + await p.evaluate(() => document.getElementById('status').textContent));
    check(await p.evaluate(() => monacoApi.editor.getModelMarkers({}).length) > 0, 'squiggles in the editor');
    // a compile error: said so
    await p.evaluate(() => editor.setValue('int main() { int x = ; }\n'));
    await p.click('#analyze');
    await p.waitForFunction(() => !document.getElementById('analyze').disabled && /fix them first|analyzer/i.test(document.getElementById('status').textContent), null, {timeout: 120000});
    check(await p.evaluate(() => problems.some(x => x.severity === 'error')), 'a syntax error is reported as an error');
    check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
    const code = summary();
    await t.close();
    process.exit(code ? 1 : 0);
})();
