// A real mdBook book (mdbook build) with runnable C/C++ blocks, opened in a browser: Run, hidden lines and their eye button, Edit/Reset, the
// run settings (//@ args, stdin, env, file), exit codes, C++ exceptions, UTF-8, timeouts, and the book test that "mdbook build" runs as a renderer.
// usage: node pg_mdbook_test.js <book folder prepared with src/wasm-clang/> [mdbook binary]
const {start, check, summary} = require('./pg2_lib.js');
const cp = require('child_process'), path = require('path');
(async () => {
  const book = process.argv[2];
  const mdbook = process.argv[3] || 'mdbook';
  const r = cp.spawnSync(mdbook, ['build'], {cwd: book, encoding: 'utf8'});
  check(r.status === 0 && /9 passed, 0 failed/.test(r.stdout + r.stderr), 'mdbook build runs the c-test renderer: ' + ((r.stdout + r.stderr).match(/\d+ passed.*/) || ['?'])[0]);
  const t = await start(path.join(book, 'book', 'html'));
  const p = t.page;
  await p.goto(t.url + '/features.html');
  await p.waitForSelector('.wc-block');
  const blocks = await p.$$('.wc-block');
  check(blocks.length === 6, 'the six C/C++ blocks of the chapter get buttons: ' + blocks.length);
  const button = async (i, label) => {
    const b = (await p.$$('.wc-block'))[i];
    await b.hover();
    await b.$$eval('.wc-bar button', (bs, l) => bs.find(x => x.textContent.includes(l)).click(), label);
  };
  const run = async (i, wait) => {
    await button(i, 'Run');
    await p.waitForFunction(([i, src]) => {
      const blk = document.querySelectorAll('.wc-block')[i];
      const o = blk.querySelector('.wc-out');
      return o && !o.hidden && new RegExp(src).test(o.textContent) && !/Compiling|Loading/.test(o.textContent) && blk.querySelector('.wc-stop').hidden;
    }, [i, wait.source], {timeout: 240000});
    return (await p.$$('.wc-block'))[i].$eval('.wc-out', x => x.textContent);
  };
  const shown = await blocks[0].$eval('code', c => c.textContent);
  check(shown.trim() === 'puts("only this line shows");', 'hidden lines (//~ ) are not shown: ' + JSON.stringify(shown));
  let out = await run(0, /only this line shows/);
  check(out === 'only this line shows\n', 'the hidden lines are part of the program, no extra blank line: ' + JSON.stringify(out));
  await button(0, 'Hidden');
  const all = await (await p.$$('.wc-block'))[0].$eval('code', c => c.textContent);
  check(/#include <stdio.h>/.test(all) && /return 0;/.test(all), 'the eye button shows the hidden lines');
  const shown1 = await blocks[1].$eval('code', c => c.textContent);
  check(!/\/\/@/.test(shown1) && !/\/\/~/.test(shown1), '//@ settings are hidden too');
  out = await run(1, /notes\.txt: \d lines/);
  check(out.includes('3 args: one|two words') && out.includes('hello Ada, Grace! héllo') && out.includes('notes.txt: 2 lines'), 'args, stdin, env (UTF-8) and a file in the working directory reach the program: ' + JSON.stringify(out));
  check(!/> program\.wasm/.test(out), 'the run line of the runtime is not shown');
  out = await run(2, /the program failed/);
  check(/the program failed: unreachable/.test(out) && !/at program\.wasm/.test(out), 'should_panic block: the trap is reported without a JavaScript stack: ' + JSON.stringify(out));
  out = await run(4, /exit code 3/);
  check(/exit code 3/.test(out), 'a non-zero exit code is shown: ' + JSON.stringify(out));
  out = await run(5, /caught/);
  check(out.trim().startsWith('caught'), 'C++ with exceptions: ' + JSON.stringify(out));
  // edit, run, reset
  await button(0, 'Edit');
  const b0 = (await p.$$('.wc-block'))[0];
  await b0.$eval('textarea', ta => { ta.value = ta.value.replace('only this line shows', 'geändert 日本語 😀'); ta.dispatchEvent(new Event('input')); });
  out = await run(0, /geändert/);
  check(out.trim() === 'geändert 日本語 😀', 'an edited block runs, UTF-8 output: ' + JSON.stringify(out));
  await button(0, 'Reset');
  check((await b0.$eval('textarea', x => x.value)).includes('only this line shows'), 'Reset restores the original');
  // a block that never ends is stopped by data-timeout; a compile error is shown
  const add = (src, timeout) => p.evaluate(([src, timeout]) => {
    const pre = document.createElement('pre'); const code = document.createElement('code');
    code.className = 'language-c'; if (timeout) code.dataset.timeout = timeout; code.textContent = src;
    pre.append(code); document.body.append(pre); WasmClangEmbed.init();
  }, [src, timeout]);
  await add('int main(void){for(;;);}', '3');
  out = await run((await p.$$('.wc-block')).length - 1, /stopped after 3 seconds/);
  check(/stopped after 3 seconds/.test(out), 'data-timeout stops a program that never ends: ' + JSON.stringify(out));
  await add('int main(void){return ünbekannt;}');
  out = await run((await p.$$('.wc-block')).length - 1, /error/);
  check(/ünbekannt/.test(out) && /error/.test(out), 'a compiler error is shown: ' + out.trim().split('\n')[0]);
  check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
  const code = summary();
  await t.close();
  process.exit(code ? 1 : 0);
})();
