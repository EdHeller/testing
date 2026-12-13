// Which language standard does the playground's toolchain compile against by default, and with each -std= it is given?
// usage: WASI_KIT_SITE=<site folder> node --experimental-wasm-exnref tests/wasi/std_check.js
'use strict';
const {Toolchain} = require('./toolchain.js');
const C = '#include <stdio.h>\nint main(void){\n#ifdef __STDC_VERSION__\n printf("STDC %ld", (long)__STDC_VERSION__);\n#else\n printf("STDC none");\n#endif\n printf(" gnu=%d\\n",\n#ifdef __STRICT_ANSI__\n 0\n#else\n 1\n#endif\n );return 0;}\n';
const CXX = '#include <cstdio>\nint main(){ std::printf("__cplusplus %ld gnu=%d\\n", (long)__cplusplus,\n#ifdef __STRICT_ANSI__\n 0\n#else\n 1\n#endif\n ); return 0; }\n';
(async () => {
    const tc = await Toolchain.create();
    for (const [lang, source, stds] of [['c', C, [undefined, 'c11', 'c17', 'c23', 'gnu23']], ['c++', CXX, [undefined, 'c++17', 'c++20', 'c++23', 'gnu++23']]]) {
        for (const std of stds) {
            const r = await tc.buildAndRun(source, {lang, std, opt: '2', run: {}}).catch(e => ({error: String(e)}));
            console.log(`${lang.padEnd(3)} ${String(std || '(default)').padEnd(10)} ${r.error ? 'ERROR ' + r.error : (r.stdout || r.out || JSON.stringify(r)).toString().trim()}`);
        }
    }
})();
