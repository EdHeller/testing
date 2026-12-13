// Pause and breakpoints in the playground: a breakpoint set in the gutter stops the program at its line (and again each time round a loop), the
// current line is shown, Continue goes on, a breakpoint removed while paused does not stop it again, a line without code is marked, the Pause
// button stops a program that never ends, Stop works while paused, the breakpoints survive a reload and move with the text.
// usage: node pg_debug_test.js <site folder>   (a folder with sysroot-wasi-eh.tar.xz: the page builds C++ with exceptions by default)
const {start, check, summary} = require('./pg2_lib.js');
const PROGRAM = `#include <cstdio>
int work(int n) {
  int total = 0;
  for (int i = 0; i < n; i++) {
    total += i;
  }
  return total;
}
int main() {
  std::puts("start");
  int t = work(5);
  std::printf("total %d\\n", t);
  return 0;
}
`;
(async () => {
    const t = await start(process.argv[2]);
    const p = t.page;
    await p.goto(t.url + '/index.html');
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    await p.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout: 120000});
    const load = src => p.evaluate(src => { editor.setValue(src); }, src);
    const status = () => p.textContent('#statusText').catch(() => '');
    const state = async () => { await p.waitForTimeout(150); return p.evaluate(() => ({paused: document.getElementById('pause').classList.contains('paused'), pauseHidden: document.getElementById('pause').hidden,
        runDisabled: document.getElementById('run').disabled, stopHidden: document.getElementById('stop').hidden, output: document.getElementById('output').textContent,
        arrow: document.querySelectorAll('.bp-arrow').length, currentLine: document.querySelectorAll('.bp-current-line').length, dots: document.querySelectorAll('.bp-glyph:not(.bp-hover):not(.bp-unbound)').length,
        unbound: document.querySelectorAll('.bp-unbound').length, bar: document.getElementById('statusbar').textContent})); };
    const waitPaused = (timeout = 240000) => p.waitForFunction(() => document.getElementById('pause').classList.contains('paused'), null, {timeout});
    const waitDone = (timeout = 120000) => p.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout});
    const clickGutter = async line => {
        // a real click in the glyph margin of the line
        const at = await p.evaluate(line => { const r = monacoEditor.getDomNode().getBoundingClientRect(); const pos = monacoEditor.getScrolledVisiblePosition({lineNumber: line, column: 1}); return {x: r.left + 8, y: r.top + pos.top + pos.height / 2}; }, line);
        await p.mouse.click(at.x, at.y);
    };
    const lines = () => p.evaluate(() => [...(breakpoints.get(active) || [])].sort((a, b) => a - b));

    await load(PROGRAM);
    await p.evaluate(() => { breakpoints.clear(); });
    // 1. breakpoints
    check(await p.isVisible('#debugLabel') && await p.isChecked('#debugging'), 'the option "Pause and breakpoints" is on');
    await clickGutter(5);
    await clickGutter(11);
    await clickGutter(1);
    check((await lines()).join() === '1,5,11', 'clicks in the gutter set breakpoints: ' + (await lines()));
    check((await state()).dots === 3, 'they show as red dots');
    const nextStop = async press => {
        const before = await p.evaluate(() => pauseCount);
        await press();
        await p.waitForFunction(before => pauseCount > before && document.getElementById('pause').classList.contains('paused'), before, {timeout: 60000});
    };
    const where = s => (s.bar.match(/Paused at \S+/) || [''])[0];
    await p.click('#run');
    await waitPaused();
    let s = await state();
    check(/Paused at main\.cpp:11 \(breakpoint\)/.test(s.bar), 'the program stops at the first breakpoint it reaches (line 11, the call): ' + where(s));
    check(s.arrow === 1 && s.currentLine === 1 && s.runDisabled && !s.pauseHidden && !s.stopHidden, 'the line is marked, Pause has become Continue, Stop is there');
    check(/start\n/.test(s.output) && !/total/.test(s.output), 'what the program printed so far is shown: ' + JSON.stringify(s.output));
    check(await p.evaluate(() => unboundBreakpoints.has('main.cpp:1')) && s.unbound === 1, 'a line without code (1) is marked as one that cannot stop');
    await p.screenshot({path: '/tmp/debug_paused.png'});
    await nextStop(() => p.keyboard.press('F5'));
    s = await state();
    check(/Paused at main\.cpp:5 \(breakpoint\)/.test(s.bar), 'Continue (F5) goes on to the breakpoint in the loop: ' + where(s));
    // remove the breakpoint in the loop while paused: it does not stop again
    await clickGutter(5);
    check((await lines()).join() === '1,11', 'a breakpoint is removed with a click: ' + (await lines()));
    await p.click('#pause');   // Continue
    await waitDone();
    s = await state();
    check(/total 10/.test(s.output) && s.pauseHidden && s.arrow === 0 && s.currentLine === 0, 'the removed breakpoint does not stop it again; the program finishes: ' + JSON.stringify({output: s.output, pauseHidden: s.pauseHidden, arrow: s.arrow, line: s.currentLine}));
    // a breakpoint in a loop stops every time round
    await p.evaluate(() => { breakpoints.clear(); breakpoints.set('main.cpp', new Set([5])); renderBreakpoints(); });
    await p.click('#run');
    await waitPaused();
    let stops = 1;
    for (let i = 0; i < 4; i++) { await nextStop(() => p.keyboard.press('F5')); stops++; }
    s = await state();
    check(stops === 5 && /Paused at main\.cpp:5/.test(s.bar), 'a breakpoint in a loop stops it each time round (5 times)');
    await p.click('#pause');
    await waitDone();
    check(/total 10/.test((await state()).output), 'and then the program finishes');
    await p.evaluate(() => { breakpoints.clear(); breakpoints.set('main.cpp', new Set([5, 11])); });

    // 2. the breakpoints survive a reload and move with the text
    await p.evaluate(() => { monacoEditor.executeEdits('test', [{range: new monacoApi.Range(1, 1, 1, 1), text: '// a new first line\n'}]); });
    check((await lines()).join() === '6,12', 'a new line above moves the breakpoints with their lines: ' + (await lines()));
    await p.waitForTimeout(500);
    await p.reload();
    await p.waitForFunction(() => window.playgroundReady && window.monacoReady, null, {timeout: 60000});
    check((await lines()).join() === '6,12', 'and they are there after a reload');
    await p.evaluate(() => breakpoints.clear());

    // 3. Pause stops a program that never ends
    await load(`#include <cstdio>
int main() {
  std::puts("spinning");
  std::fflush(stdout);
  volatile unsigned long n = 0;
  while (true) {
    n = n + 1;
  }
}
`);
    await p.waitForFunction(() => !document.getElementById('run').disabled, null, {timeout: 120000});
    await p.click('#run');
    await p.waitForFunction(() => /spinning/.test(document.getElementById('output').textContent) && !document.getElementById('pause').hidden, null, {timeout: 240000});
    await p.waitForTimeout(500);
    check(!(await state()).paused, 'the program is running in its loop (the Pause button is a pause button)');
    await p.click('#pause');
    await waitPaused(30000);
    s = await state();
    const m = /Paused at main\.cpp:(\d+)/.exec(s.bar);
    check(m && +m[1] >= 3 && +m[1] <= 8 && s.arrow === 1, 'Pause stops it inside the loop: ' + (s.bar.match(/Paused at \S+/) || [''])[0]);
    await p.click('#pause');   // Continue
    await p.waitForFunction(() => !document.getElementById('pause').classList.contains('paused'), null, {timeout: 20000});
    await p.waitForTimeout(300);
    await nextStop(() => p.keyboard.press('F6'));
    check(true, 'it can be paused again (F6) after Continue');
    await p.click('#stop');
    await waitDone(20000);
    s = await state();
    check(!s.runDisabled && s.pauseHidden && s.stopHidden && s.arrow === 0 && /Stopped/.test(s.output + s.bar), 'Stop works while paused: the program ends, the markers go ' + JSON.stringify({runDisabled: s.runDisabled, pauseHidden: s.pauseHidden, stopHidden: s.stopHidden, arrow: s.arrow, tail: (s.output + s.bar).slice(-60)}));

    // 4. with the option off the program runs as before, without the Pause button
    await p.evaluate(() => { document.getElementById('debugging').click(); });
    await load(PROGRAM);
    await p.evaluate(() => breakpoints.set('main.cpp', new Set([5])));
    await p.click('#run');
    await p.waitForTimeout(200);
    check((await state()).pauseHidden, 'with "Pause and breakpoints" off there is no Pause button');
    await waitDone(240000);
    check(/total 10/.test((await state()).output), 'and breakpoints are ignored: ' + JSON.stringify((await state()).output));
    await p.evaluate(() => { document.getElementById('debugging').click(); breakpoints.clear(); });

    // 5. a normal run with the option on (no breakpoints): same output, ends by itself
    await p.click('#run');
    await waitDone(240000);
    s = await state();
    check(/start\ntotal 10/.test(s.output) && s.pauseHidden, 'a plain run with the option on gives the same output and the Pause button goes away: ' + JSON.stringify(s.output));
    check(t.errs.length === 0, 'no page errors ' + t.errs.join(' | '));
    await p.screenshot({path: '/tmp/debug.png'});
    const code = summary();
    await t.close();
    process.exit(code ? 1 : 0);
})();
