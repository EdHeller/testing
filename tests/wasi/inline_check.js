// How do inline functions behave: plain "inline", "static inline", "extern inline", at -O0 and -O2, in C and C++, with the default standard and C23/C++23.
// usage: WASI_KIT_SITE=<site folder> node --experimental-wasm-exnref tests/wasi/inline_check.js
'use strict';
const {Toolchain} = require('./toolchain.js');
const prog = (kw, cxx) => `#include <${cxx ? 'cstdio' : 'stdio.h'}>\n${kw} int add(int a, int b) { return a + b; }\nint main(void) { volatile int x = 40; ${cxx ? 'std::' : ''}printf("%d\\n", add(x, 2)); return 0; }\n`;
(async () => {
    const tc = await Toolchain.create();
    for (const lang of ['c', 'c++']) {
        for (const std of [undefined, lang === 'c' ? 'gnu23' : 'gnu++23']) {
            for (const kw of ['inline', 'static inline', 'extern inline']) {
                const row = [];
                for (const opt of ['0', '2']) {
                    const r = await tc.buildAndRun(prog(kw, lang === 'c++'), {lang, std, opt, run: {}}).catch(e => ({error: String(e)}));
                    const out = r.error ? 'ERROR' : (r.stdout || r.out || '').toString().trim();
                    row.push(`-O${opt}: ${out || (r.b && r.b.error) || (r.build && (r.build.error || r.build.log)) || JSON.stringify(r).slice(0, 120)}`);
                }
                console.log(`${lang.padEnd(3)} ${String(std || '(default)').padEnd(9)} ${kw.padEnd(14)} ${row.join('   ')}`);
            }
        }
    }
})();
