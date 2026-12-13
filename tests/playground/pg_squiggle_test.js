// Red squiggles while typing: a moment after the typing stops the project is checked in the background and errors are underlined in red, warnings
// in yellow, without pressing Run; fixing the code removes them; the option can be turned off; a running program is not disturbed.
// usage: node pg_squiggle_test.js <site folder>
const {start, check, summary} = require('./pg2_lib.js');
(async () => {
    const t = await start(process.argv[2]);
    const p = t.page;
    await p.goto(t.url + '/index.html');
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    await p.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout: 120000});
    const marks = () => p.evaluate(() => ({
        markers: monacoApi.editor.getModelMarkers({}).map(m => ({line: m.startLineNumber, col: m.startColumn, end: m.endColumn, sev: m.severity, msg: m.message})),
        red: document.querySelectorAll('.squiggly-error').length, yellow: document.querySelectorAll('.squiggly-warning').length,
    }));
    const waitFor = (fn, timeout = 30000) => p.waitForFunction(fn, null, {timeout});
    check(await p.isChecked('#liveCheck'), 'the option "Underline problems as you type" is on');

    // an error: red squiggle, no Run
    await p.evaluate(() => editor.setValue('#include <iostream>\nint main() {\n  int x = undefined_name;\n  std::cout << x << "\\n";\n}\n'));
    await waitFor(() => document.querySelectorAll('.squiggly-error').length > 0);
    let m = await marks();
    check(m.red >= 1 && m.markers.some(x => x.line === 3 && x.sev === 8 && /undefined_name/.test(x.msg)), 'an undeclared name is underlined in red on its line, without running: ' + JSON.stringify(m.markers[0]));
    check(m.markers[0].end - m.markers[0].col === 'undefined_name'.length, 'the squiggle covers the whole word (' + (m.markers[0].end - m.markers[0].col) + ' characters)');
    check(await p.evaluate(() => document.getElementById('sbErrors').textContent) === '⊗ 1', 'the status bar counts it');
    // fix it: the squiggle goes
    await p.evaluate(() => editor.setValue('#include <iostream>\nint main() {\n  int x = 42;\n  std::cout << x << "\\n";\n}\n'));
    await waitFor(() => document.querySelectorAll('.squiggly-error').length === 0 && monacoApi.editor.getModelMarkers({}).length === 0);
    check((await marks()).red === 0, 'fixing the code removes the squiggle');
    // a warning: yellow
    await p.evaluate(() => editor.setValue('#include <iostream>\nint main() {\n  int unused = 5;\n  std::cout << "hi\\n";\n}\n'));
    await waitFor(() => document.querySelectorAll('.squiggly-warning').length > 0);
    m = await marks();
    check(m.yellow >= 1 && m.red === 0 && m.markers.some(x => x.sev === 4 && /unused/.test(x.msg)), 'a warning is underlined in yellow: ' + JSON.stringify(m.markers[0]));
    // typing: no squiggle while the typing goes on, the answer after it stops
    await p.evaluate(() => editor.setValue('int main() { return 0; }\n'));
    await waitFor(() => monacoApi.editor.getModelMarkers({}).length === 0);
    await p.click('#editor .monaco-editor');
    await p.keyboard.press('Control+End');
    await p.keyboard.type('int bad = ;\n', {delay: 40});
    await waitFor(() => document.querySelectorAll('.squiggly-error').length > 0);
    check(true, 'typing a mistake in the editor is underlined when the typing stops');
    // two files: an error in the second one is shown in its own file
    await p.evaluate(() => { vfs.set('util.c', {bytes: new TextEncoder().encode('int f(void) { return nope; }\n'), build: true}); renderFiles(); });
    await p.click('#editor .monaco-editor');
    await p.keyboard.type(' ');
    await waitFor(() => monacoApi.editor.getModelMarkers({}).some(x => /util\.c/.test(x.resource.path)), 30000).catch(() => {});
    const files = await p.evaluate(() => [...new Set(monacoApi.editor.getModelMarkers({}).map(x => x.resource.path))]);
    check(files.some(f => /util\.c/.test(f)), 'an error in another file is marked in that file: ' + files.join(', '));
    await p.evaluate(() => { vfs.delete('util.c'); dropModel('util.c'); renderFiles(); });
    // the option off: no squiggles until Run
    await p.evaluate(() => document.getElementById('liveCheck').click());
    console.log('   after off:', JSON.stringify((await marks()).markers));
    check((await marks()).markers.length === 0, 'turning the option off clears them');
    await p.evaluate(() => editor.setValue('int main() { int y = ; }\n'));
    await p.waitForTimeout(3000);
    check((await marks()).markers.length === 0, 'with the option off nothing is underlined while typing');
    await p.click('#run');
    await p.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout: 240000});
    await p.waitForTimeout(500);
    check((await marks()).red >= 1, 'Run still underlines the errors it finds');
    await p.evaluate(() => document.getElementById('liveCheck').click());
    // a program that is running is not disturbed: no check while it is paused at a breakpoint
    await p.evaluate(() => { editor.setValue('#include <cstdio>\nint main() {\n  std::puts("a");\n  std::puts("b");\n  return 0;\n}\n'); breakpoints.clear(); breakpoints.set('main.cpp', new Set([4])); renderBreakpoints(); });
    await waitFor(() => monacoApi.editor.getModelMarkers({}).length === 0);
    await p.waitForTimeout(500);
    await p.click('#run');
    await p.waitForFunction(() => document.getElementById('pause').classList.contains('paused'), null, {timeout: 240000});
    await p.evaluate(() => editor.setValue('#include <cstdio>\nint main() {\n  std::puts("a");\n  int broken = ;\n  std::puts("b");\n}\n'));
    await p.waitForTimeout(3500);
    check(await p.evaluate(() => document.getElementById('pause').classList.contains('paused')) && (await marks()).markers.length === 0, 'while a program is paused nothing is checked and the program is left alone');
    await p.click('#stop');
    await waitFor(() => !document.getElementById('run').disabled);
    await waitFor(() => document.querySelectorAll('.squiggly-error').length > 0, 30000);
    check(true, 'after Stop the check catches up');
    check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
    await p.screenshot({path: '/tmp/squiggle.png', clip: {x: 300, y: 60, width: 800, height: 220}});
    const code = summary();
    await t.close();
    process.exit(code ? 1 : 0);
})();
