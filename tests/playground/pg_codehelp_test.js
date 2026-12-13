// Code help for C and C++ in the playground: suggestions, hover, signature help, definitions, references, rename, outline, folding, expand selection, links,
// Run above main, reference counts, parameter name hints and quick fixes from clang's fix-it hints.
// usage: node pg_codehelp_test.js <site folder>
const {start, check, summary} = require('./pg2_lib.js');
const MAIN = `#include <iostream>
#include "util.h"

/// Adds two numbers.
int add(int a, int b) {
  return a + b;
}

struct Counter {
  int value = 0;
  int bump(int by) { value += by; return value; }
};

int main() {
  Counter c;
  int total = add(1, 2);
  helper(total);
  std::cout << c.bump(2) << total << "\\n";
  return 0;
}
`;
(async () => {
    const t = await start(process.argv[2]);
    const p = t.page;
    await p.goto(t.url + '/index.html');
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    await p.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout: 120000});
    const sleep = ms => p.waitForTimeout(ms);
    const setProject = () => p.evaluate(main => {
        document.getElementById('liveCheck').checked = false;
        const enc = new TextEncoder();
        openFile('main.cpp');
        dropModel('util.h'); dropModel('util.cpp');   // (fresh text for the files of the project)
        vfs.set('util.h', {bytes: enc.encode('#pragma once\n/// Does a helpful thing.\nvoid helper(int amount);\n'), build: false});
        vfs.set('util.cpp', {bytes: enc.encode('#include "util.h"\nvoid helper(int amount) {\n  (void)amount;\n}\n'), build: true});
        renderFiles();
        openFile('main.cpp');
        editor.setValue(main);
        monacoEditor.focus();
    }, MAIN);
    const at = (line, column) => p.evaluate(([l, c]) => { monacoEditor.setPosition({lineNumber: l, column: c}); monacoEditor.revealPositionInCenter({lineNumber: l, column: c}); monacoEditor.focus(); }, [line, column]);
    const run = async id => { await p.evaluate(id => { const a = monacoEditor.getAction(id); if (a) a.run(); else monacoEditor.trigger('test', id, null); }, id); await sleep(250); };   // (not awaited in the page: rename and the outline wait for the person)
    const text = () => p.evaluate(() => monacoEditor.getValue());
    const lineOf = (src, needle, nth = 0) => { const lines = src.split('\n'); let seen = -1; for (let i = 0; i < lines.length; i++) if (lines[i].includes(needle) && ++seen === nth) return {line: i + 1, col: lines[i].indexOf(needle) + 1}; return null; };
    await setProject();
    await sleep(500);

    const typeLine = async (src) => {   // a new line before the std::cout line (line 18), cursor at its end
        await p.evaluate(src => { monacoEditor.executeEdits('t', [{range: new monaco.Range(18, 1, 18, 1), text: src + '\n'}]); }, src);
        await at(18, src.length + 1);
    };
    // 1. suggestions
    await typeLine('  ad');
    await run('editor.action.triggerSuggest');
    await p.waitForSelector('.suggest-widget.visible .monaco-list-row', {timeout: 10000});
    let rows = await p.$$eval('.suggest-widget .monaco-list-row', r => r.map(x => x.textContent));
    check(rows.some(r => /^add/.test(r)), 'typing "ad": the project\'s function add is suggested: ' + rows.slice(0, 3).join(' | '));
    await p.keyboard.press('Enter');
    check((await text()).split('\n')[17].trim() === 'add(a, b)', 'accepting it writes the call with its parameters as placeholders: ' + JSON.stringify((await text()).split('\n')[17]));
    await p.keyboard.press('Escape');
    await setProject();
    await typeLine('  std::vec');
    await run('editor.action.triggerSuggest');
    await p.waitForSelector('.suggest-widget.visible .monaco-list-row', {timeout: 10000});
    rows = await p.$$eval('.suggest-widget .monaco-list-row', r => r.map(x => x.textContent));
    check(rows.some(r => /^vector/.test(r)), 'after "std::vec" the library name vector is suggested: ' + rows.slice(0, 4).join(' | '));
    await p.keyboard.press('Escape');
    await setProject();
    await typeLine('  c.');
    await run('editor.action.triggerSuggest');
    await p.waitForSelector('.suggest-widget.visible .monaco-list-row', {timeout: 10000});
    rows = await p.$$eval('.suggest-widget .monaco-list-row', r => r.map(x => x.textContent));
    check(rows.some(r => /^value/.test(r)) && rows.some(r => /^bump/.test(r)) && !rows.some(r => /^add/.test(r)), 'after "c." the members are suggested: ' + rows.slice(0, 4).join(' | '));
    await p.keyboard.press('Escape');
    await setProject();
    await p.evaluate(() => { monacoEditor.executeEdits('t', [{range: new monaco.Range(3, 1, 3, 1), text: '#include "'}]); });
    await at(3, 11);
    await run('editor.action.triggerSuggest');
    await p.waitForSelector('.suggest-widget.visible .monaco-list-row', {timeout: 10000});
    rows = await p.$$eval('.suggest-widget .monaco-list-row', r => r.map(x => x.textContent));
    check(rows.some(r => /util\.h/.test(r)), 'in #include "...": the project\'s headers are suggested: ' + rows.slice(0, 3).join(' | '));
    await p.keyboard.press('Escape');
    await setProject();

    // 2. hover
    let w = lineOf(MAIN, 'add(1, 2)');
    await at(w.line, w.col + 1);
    await run('editor.action.showHover');
    await p.waitForSelector('.monaco-hover-content', {timeout: 10000});
    const hover = await p.$eval('.monaco-hover-content', e => e.textContent);
    check(/int add\(int a, int b\)/.test(hover) && /Adds two numbers\./.test(hover), 'hover on add shows its declaration and its comment: ' + JSON.stringify(hover.slice(0, 80)));
    await p.keyboard.press('Escape');
    w = lineOf(MAIN, 'amount');
    await sleep(300);

    // 3. signature help
    await typeLine('  add(1, ');
    await run('editor.action.triggerParameterHints');
    await p.waitForSelector('.parameter-hints-widget.visible', {timeout: 10000});
    const sig = await p.$eval('.parameter-hints-widget', e => ({text: e.textContent, active: (e.querySelector('.parameter.active') || {}).textContent}));
    check(/int add\(int a, int b\)/.test(sig.text) && sig.active === 'int b', 'signature help shows add(int a, int b) with the second parameter active: ' + JSON.stringify(sig.active));
    await p.keyboard.press('Escape');
    await setProject();

    // 4. definition and declaration, also in another file
    w = lineOf(MAIN, 'add(1, 2)');
    await at(w.line, w.col + 1);
    await run('editor.action.revealDefinition');
    await sleep(500);
    check((await p.evaluate(() => monacoEditor.getPosition().lineNumber)) === 5, 'Go to Definition on add goes to its function (line 5)');
    await setProject();
    w = lineOf(MAIN, 'helper(total)');
    await at(w.line, w.col + 1);
    await run('editor.action.revealDefinition');
    await p.waitForFunction(() => active === 'util.cpp', null, {timeout: 10000});
    check(await p.evaluate(() => active === 'util.cpp' && monacoEditor.getPosition().lineNumber === 2), 'Go to Definition on helper opens util.cpp at its definition');
    await setProject();
    await at(w.line, w.col + 1);
    await run('editor.action.revealDeclaration');
    await p.waitForFunction(() => active === 'util.h', null, {timeout: 10000});
    check(await p.evaluate(() => active === 'util.h' && monacoEditor.getPosition().lineNumber === 3), 'Go to Declaration opens util.h at the prototype');
    await setProject();

    // 5. references
    w = lineOf(MAIN, 'total = add');
    await at(w.line, w.col + 1);
    await run('editor.action.referenceSearch.trigger');
    await p.waitForSelector('.reference-zone-widget', {timeout: 10000});
    await sleep(500);
    const refs = await p.$eval('.reference-zone-widget', e => e.textContent);
    check(/3 (references|results)|\(3\)|3 /.test(refs) && /main\.cpp/.test(refs), 'Find All References on total: ' + JSON.stringify(refs.replace(/\s+/g, ' ').slice(0, 90)));
    await p.keyboard.press('Escape');
    await setProject();

    // 6. rename
    w = lineOf(MAIN, 'helper(total)');
    await at(w.line, w.col + 1);
    await run('editor.action.rename');
    await p.waitForSelector('.rename-box input', {timeout: 10000});
    await p.keyboard.press('Control+A');
    await p.keyboard.type('assist');
    await p.keyboard.press('Enter');
    await sleep(800);
    const after = await p.evaluate(() => ({main: monacoEditor.getModel().getValue(), h: models.get('util.h').getValue(), cpp: models.get('util.cpp').getValue()}));
    check(/assist\(total\)/.test(after.main) && !/helper/.test(after.main + after.h + after.cpp) && /void assist\(int amount\);/.test(after.h) && /void assist\(int amount\) \{/.test(after.cpp), 'Rename helper to assist changes the call, the prototype and the definition in all three files');
    await setProject();

    // 7. outline
    await run('editor.action.quickOutline');
    await p.waitForSelector('.quick-input-widget .monaco-list-row', {timeout: 10000});
    rows = await p.$$eval('.quick-input-widget .monaco-list-row', r => r.map(x => x.textContent));
    check(['add', 'Counter', 'main'].every(n => rows.some(r => r.includes(n))), 'the outline lists the functions and types: ' + rows.slice(0, 6).join(' | '));
    await p.keyboard.press('Escape');

    // 8. folding
    await run('editor.foldAll');
    await sleep(500);
    check(await p.evaluate(() => document.querySelectorAll('.codicon-folding-collapsed').length) >= 3, 'Fold All folds the functions and the struct');
    await run('editor.unfoldAll');

    // 9. expand selection
    w = lineOf(MAIN, 'a + b');
    await at(w.line, w.col + 1);
    const sel = [];
    for (let i = 0; i < 4; i++) { await run('editor.action.smartSelect.expand'); sel.push(await p.evaluate(() => monacoEditor.getModel().getValueInRange(monacoEditor.getSelection()).length)); }
    check(sel.every((n, i) => i === 0 || n >= sel[i - 1]) && sel[3] > sel[0] && sel[0] > 0, 'expand selection grows from the name to the block: ' + sel.join(' < '));

    // 10. link on #include "util.h"
    await setProject();
    w = lineOf(MAIN, 'util.h');
    await at(w.line, w.col + 2);
    await p.waitForFunction(() => document.querySelectorAll('.detected-link, .detected-link-active').length > 0 || true, null, {timeout: 1000}).catch(() => {});
    await sleep(3000);
    await run('editor.action.openLink');
    await p.waitForFunction(() => active === 'util.h', null, {timeout: 10000}).catch(() => {});
    check(await p.evaluate(() => active) === 'util.h', 'the link on #include "util.h" opens the file');
    await setProject();

    // 11. Run above main
    await sleep(800);
    const lens = await p.$$eval('.codelens-decoration a', a => a.map(x => x.textContent));
    check(lens.some(l => /Run/.test(l)) && lens.some(l => /Check/.test(l)), 'above main: ' + lens.join(' | '));
    await p.click('.codelens-decoration a:has-text("Run")');
    await p.waitForFunction(() => /./.test(document.getElementById('output').textContent) && !document.getElementById('run').disabled, null, {timeout: 240000});
    check(/2/.test(await p.$eval('#output', e => e.textContent)), 'the Run above main runs the program: ' + JSON.stringify((await p.$eval('#output', e => e.textContent)).slice(0, 40)));
    await setProject();

    // 12. reference counts and parameter name hints (options)
    await p.evaluate(() => document.getElementById('refLens').click());
    await sleep(1200);
    const lens2 = await p.$$eval('.codelens-decoration a', a => a.map(x => x.textContent));
    check(lens2.some(l => /reference/.test(l)), 'with the option on, reference counts are shown: ' + lens2.join(' | '));
    await p.evaluate(() => document.getElementById('refLens').click());
    await p.evaluate(() => document.getElementById('paramHints').click());
    await sleep(1500);
    const viewText = await p.$eval('.view-lines', e => e.innerText);
    const hints = await p.evaluate(() => [...document.querySelectorAll('.view-lines [class*="inlay"], .view-lines .dyn-rule')].length);
    check(/a:\s*1/.test(viewText) || hints > 0, 'with the option on, add(1, 2) shows the parameter names: ' + JSON.stringify((viewText.match(/add\([^)]*\)/g) || []).slice(0, 2)) + ' ' + hints);
    await p.evaluate(() => document.getElementById('paramHints').click());

    // 13. quick fix: clang's fix-it
    await p.evaluate(() => { document.getElementById('liveCheck').click(); editor.setValue('#include <cstdio>\nint main() {\n  std::puts("hi")\n  return 0;\n}\n'); });
    await p.waitForFunction(() => monacoApi.editor.getModelMarkers({}).some(m => /expected ';'/.test(m.message)), null, {timeout: 60000});
    await sleep(500);
    await at(3, 18);
    await run('editor.action.quickFix');
    await p.waitForSelector('.action-widget .action', {timeout: 10000});
    const actions = await p.$$eval('.action-widget .action', a => a.map(x => x.textContent));
    check(actions.some(a => /Insert ';'/.test(a)), 'the light bulb offers clang\'s fix: ' + actions.join(' | '));
    await p.keyboard.press('Enter');
    await sleep(500);
    check((await text()).includes('std::puts("hi");'), 'applying it inserts the semicolon: ' + JSON.stringify((await text()).split('\n')[2]));
    await p.waitForFunction(() => monacoApi.editor.getModelMarkers({}).length === 0, null, {timeout: 60000});
    check(true, 'and the error is gone after the next check');

    // 14. off
    await setProject();
    await p.evaluate(() => document.getElementById('codeHelp').click());
    w = lineOf(MAIN, 'add(1, 2)');
    await at(w.line, w.col + 1);
    await run('editor.action.showHover');
    await sleep(800);
    check(!(await p.evaluate(() => [...document.querySelectorAll('.monaco-hover-content')].some(e => e.checkVisibility() && /Adds two numbers/.test(e.textContent)))), 'with "Code help" off there is no hover from it');   // (a hidden hover widget may keep its last text)
    check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
    const code = summary();
    await t.close();
    process.exit(code ? 1 : 0);
})();
