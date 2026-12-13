// A long compiler message is shown whole (not cut at the line width clang wraps at), as a squiggle and in the Problems panel and the log.
// usage: node pg_longmsg_test.js <site folder>
const {start, check, summary} = require('./pg2_lib.js');
(async () => {
    const t = await start(process.argv[2]);
    const p = t.page;
    await p.goto(t.url + '/index.html');
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    await p.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout: 120000});
    await p.evaluate(() => editor.setValue('#include <vector>\n#include <cstdio>\nint main() {\n  std::vector<std::pair<unsigned int, unsigned int>> computed = {{1, 2}};\n  std::printf("num: %U", computed[0][0]);\n}\n'));
    await p.waitForFunction(() => monacoApi.editor.getModelMarkers({}).some(m => /subscript/.test(m.message)), null, {timeout: 60000});
    const msgs = await p.evaluate(() => monacoApi.editor.getModelMarkers({}).map(m => m.message));
    console.log('   ', JSON.stringify(msgs));
    check(msgs.some(m => /std::pair<unsigned int, unsigned int>' does not provide a subscript operator/.test(m)), 'the squiggle message is whole');
    check(await p.evaluate(() => [...document.querySelectorAll('#problems .msg')].some(e => /does not provide a subscript operator/.test(e.textContent))), 'and so is the Problems panel');
    check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
    const code = summary();
    await t.close();
    process.exit(code ? 1 : 0);
})();
