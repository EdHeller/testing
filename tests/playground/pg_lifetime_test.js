// The "Lifetime checks" option (Check the code): clang's lifetime safety analysis (-Wlifetime-safety).
// Check Code, Run and the checks while typing report a string_view and a pointer used after what they point to is gone, and a
// reference into a vector that push_back may have moved; with the option off they do not. A C file builds and runs with it on.
//   node pg_lifetime_test.js [site folder]
const {start, check, summary} = require('./pg2_lib.js');
const SRC = `#include <iostream>
#include <string>
#include <string_view>
#include <vector>
int main() {
  std::string_view sv;
  { std::string s = "gone"; sv = s; }
  int *p;
  { int x = 5; p = &x; }
  std::vector<int> v{1, 2, 3};
  int &r = v[0];
  v.push_back(4);
  std::cout << sv << *p << r << "\\n";
}
`;
(async () => {
  const t = await start(process.argv[2]), p = t.page;
  await p.goto(t.url + '/index.html'); await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
  check(await p.evaluate(() => document.getElementById('lifetime').checked), 'the option is shown and on by default');
  const load = src => p.evaluate(([src, name]) => { for (const k of [...vfs.keys()]) { dropModel(k); vfs.delete(k); } vfs.set(name, {bytes: new TextEncoder().encode(src), build: true}); renderFiles(); openFile(name); }, src);
  const lint = async () => {
    await p.waitForFunction(() => !document.getElementById('lint').disabled, null, {timeout: 120000});
    await p.evaluate(() => { problems.length = 0; });
    await p.click('#lint');
    await p.waitForFunction(() => /Check (found|failed)/.test(document.getElementById('status')?.textContent || document.body.textContent), null, {timeout: 300000});
    await p.waitForFunction(() => !document.getElementById('lint').disabled, null, {timeout: 120000});
    return p.evaluate(() => problems.map(q => `${q.line}: ${q.message}`));
  };
  await load([SRC, 'main.cpp']);
  let got = await lint();
  const life = got.filter(m => /lifetime-safety|does not live long enough|later invalidated/.test(m));
  check(life.some(m => /^7:.*'s' does not live long enough/.test(m)) && life.some(m => /^9:.*'x' does not live long enough/.test(m)) && life.some(m => /^11:.*'v' is later invalidated/.test(m)),
        'Check Code reports the three lifetime bugs: ' + JSON.stringify(life));
  const run = await p.evaluate(async src => { const r = await request({id: 'project', target: 'wasi', files: [{path: 'main.cpp', bytes: new TextEncoder().encode(src).buffer, build: true}], wasm3: wasm3List(), warn: warnFlags(), compilerFlags: '', linkFlags: '', run: false}); return r.log || ''; }, SRC);
  check(/does not live long enough/.test(run), 'Run and Build pass it too (their warnings show it)');
  await p.uncheck('#lifetime');
  got = await lint();
  check(!got.some(m => /does not live long enough|later invalidated/.test(m)), 'with the option off they are not reported: ' + JSON.stringify(got));
  check(await p.evaluate(() => localStorage.getItem('playground-lifetime')) === '0', 'the choice is remembered');
  await p.check('#lifetime');
  await load(['#include <stdio.h>\nint main(void) { int a[3] = {1, 2, 3}; printf("c ok %d\\n", a[2]); return 0; }\n', 'main.c']);
  got = await lint();
  check(!got.some(m => /unknown warning|error/i.test(m)), 'a C file checks cleanly with it on: ' + JSON.stringify(got));
  t.errs.length === 0 ? check(true, 'no page errors') : check(false, 'page errors: ' + t.errs.join('; '));
  await t.close(); summary();
})();
