// The options a GCC c-torture test asks for (its dg-options lines), as the playground's Compiler options box wants them: driver flags are passed to
// clang -cc1 as they are, so the ones whose cc1 spelling differs are written in cc1's. Used by run_c_torture_targets.js and build/make_ctorture_sample.js.
'use strict';
function dgFlags(text) {
  const map = {'-fwrapv': ['-fwrapv'], '-fno-strict-aliasing': ['-relaxed-aliasing'], '-ffast-math': ['-ffast-math'], '-fno-math-errno': [],
               '-fno-builtin': ['-fno-builtin'], '-fno-common': ['-fno-common'], '-fno-inline': ['-fno-inline'], '-funsigned-char': ['-fno-signed-char'],
               '-fsigned-char': [], '-fno-delete-null-pointer-checks': ['-fno-delete-null-pointer-checks'], '-fgnu89-inline': ['-fgnu89-inline'],
               '-fno-trapping-math': [], '-ftrapping-math': [], '-fno-strict-overflow': ['-fwrapv'], '-fsanitize=undefined': []};
  const flags = []; let std = null;
  for (const m of text.matchAll(/dg-(?:additional-)?options\s*\{?\s*\{?\s*"([^"]*)"/g)) {
    for (const f of m[1].split(/\s+/)) { if (f.startsWith('-std=')) std = f.slice(5); else if (map[f]) flags.push(...map[f]); }
  }
  return {flags: [...new Set(flags)], std};
}
module.exports = {dgFlags};
