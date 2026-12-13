// Type info from clang: members after a dot, overloads of a call, the type of a variable on hover, auto types, the strictness select.
// usage: node pg_clanghelp_test.js <site folder>
const {start, check, summary} = require('./pg2_lib.js');
(async () => {
    const t = await start(process.argv[2]);
    const p = t.page;
    await p.goto(t.url + '/index.html');
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    await p.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout: 120000});
    await p.evaluate(() => { document.getElementById('liveCheck').click(); });   // keep the worker free of live checks
    const SRC = '#include <vector>\n#include <string>\nstruct Counter { int value = 0; int bump(int by) { value += by; return value; } };\nint add(int a, int b) { return a + b; }\nint add(int a, int b, int c) { return a + b + c; }\nint main() {\n  Counter c;\n  std::vector<int> v = {1, 2, 3};\n  auto total = v.size();\n  c.bump(1);\n  add(1, 2);\n  return 0;\n}\n';
    await p.evaluate(s => editor.setValue(s), SRC);
    const ask = (fn, ...args) => p.evaluate(`(async () => { const model = monacoEditor.getModel(); return await (${fn})(model, ...${JSON.stringify(args)}); })()`);

    // the first question waits for clang to load, which can take longer than the editor waits: ask once to warm up
    await p.evaluate(async () => { await completeWithClang(monacoApi, monacoEditor.getModel(), new monacoApi.Position(1, 1), {suggestions: []}); await askClang(monacoEditor.getModel(), {line: 1, col: 1}); await new Promise(r => setTimeout(r, 9000)); });
    // members after "c."
    await p.evaluate(() => editor.setValue(editor.getValue().replace('c.bump(1);', 'c.bump(1);\n  c.')));
    let r = await p.evaluate(async () => {
        const model = monacoEditor.getModel();
        const base = {suggestions: [{label: 'zzz_scanner', kind: 0}]};
        return await completeWithClang(monacoApi, model, new monacoApi.Position(11, 5), base);
    });
    console.log('   members:', r.suggestions.slice(0, 6).map(s => s.label + ' | ' + s.detail).join(' ; '));
    check(r.suggestions.some(s => s.label === 'value' && /int/.test(s.detail)) && r.suggestions.some(s => s.label === 'bump' && /bump\(int by\)/.test(s.detail)), 'members of c come from clang with their types');
    check(!r.suggestions.some(s => s.label === 'zzz_scanner'), 'after a dot the scanner\'s guesses give way');
    r = await p.evaluate(async () => {
        editor.setValue(editor.getValue().replace('c.bump(1);\n  c.', 'c.bump(1);\n  v.'));
        return await completeWithClang(monacoApi, monacoEditor.getModel(), new monacoApi.Position(11, 5), {suggestions: []});
    });
    check(r.suggestions.some(s => s.label === 'push_back' && /push_back/.test(s.detail)) && r.suggestions.some(s => s.label === 'size'), 'members of a std::vector<int>: ' + r.suggestions.length + ' items');
    // overloads
    await p.evaluate(s => editor.setValue(s), SRC);
    r = await p.evaluate(async () => {
        editor.setValue(editor.getValue().replace('add(1, 2);', 'add(1, '));
        return await overloadsWithClang(monacoApi, monacoEditor.getModel(), new monacoApi.Position(11, 10), null);
    });
    console.log('   overloads:', r && JSON.stringify(r.value.signatures.map(s => s.label)), r && r.value.activeSignature, r && r.value.activeParameter);
    check(r && r.value.signatures.length === 2 && r.value.signatures[0].label === 'int add(int a, int b)' && r.value.activeParameter === 1, 'both overloads of add from clang, second parameter active');
    // types
    await p.evaluate(s => editor.setValue(s), SRC);
    const types = await p.evaluate(async () => {
        const model = monacoEditor.getModel(), text = model.getValue();
        const pick = (word, nth = 0) => { let i = -1; for (let k = 0; k <= nth; k++) i = text.indexOf(word, i + 1); return {offset: i, end: i + word.length}; };
        const at = pick('total');
        const out = await typesOf(model, [{id: 'total', ...at}, {id: 'v', ...pick('v = {')}]);
        return [...out.entries()];
    });
    console.log('   types:', JSON.stringify(types));
    check(types.some(([k, v]) => k === 'total' && /unsigned long|size_t|size_type/.test(v)), 'auto total is a size type');
    // hover text
    const hover = await p.evaluate(async () => {
        const model = monacoEditor.getModel();
        const h = await hoverWithType(monacoApi, model, new monacoApi.Position(8, 20), null);
        return h && h.contents.map(c => c.value).join(' | ');
    });
    console.log('   hover:', hover);
    check(hover && /std::vector<int/.test(hover), 'hovering v shows std::vector<int ...>');
    // auto hints
    await p.evaluate(() => { document.getElementById('typeHints').click(); });
    const hints = await p.evaluate(async () => { return (await autoTypeHints(monacoApi, monacoEditor.getModel())).map(h => h.label + '@' + h.position.lineNumber); });
    console.log('   hints:', JSON.stringify(hints));
    check(hints.length === 1 && /unsigned long|size_t/.test(hints[0]), 'auto total gets a type hint');
    // strictness: strict warns about a conversion that Normal does not
    await p.evaluate(() => { document.getElementById('liveCheck').click(); editor.setValue('int main() { double a = 5.5; int b = a; return b; }\n'); });
    await p.waitForTimeout(4000);
    const normal = await p.evaluate(() => monacoApi.editor.getModelMarkers({}).length);
    await p.selectOption('#liveStrict', 'strict');
    await p.waitForFunction(() => monacoApi.editor.getModelMarkers({}).some(m => /conversion/.test(m.message)), null, {timeout: 30000}).catch(() => {});
    const strict = await p.evaluate(() => monacoApi.editor.getModelMarkers({}).map(m => m.message));
    console.log('   normal:', normal, 'strict:', JSON.stringify(strict));
    check(normal === 0 && strict.some(m => /conversion/.test(m)), 'Strict underlines an implicit conversion that Normal lets through');
    check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
    const code = summary();
    await t.close();
    process.exit(code ? 1 : 0);
})();
