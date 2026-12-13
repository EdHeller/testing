// The part of LLVM's lit that the libc++ tests use: the "// UNSUPPORTED:", "// REQUIRES:", "// XFAIL:", "// ADDITIONAL_COMPILE_FLAGS:",
// "// ADDITIONAL_LINK_FLAGS:" and "// FILE_DEPENDENCIES:" comments, and boolean feature expressions.
'use strict';

// Parses the directives of a test file. Returns {unsupported: [expr], requires: [expr], xfail: [expr], compileFlags: [{when, flags}], linkFlags, fileDeps}.
function parseDirectives(text) {
  const d = {unsupported: [], requires: [], xfail: [], compileFlags: [], linkFlags: [], fileDeps: [], run: []};
  for (const line of text.split('\n')) {
    const m = /^\s*\/\/\s*([A-Z_]+)(?:\(([^)]*)\))?:\s?(.*?)\s*$/.exec(line);
    if (!m) continue;
    const [, key, cond, rest] = m;
    switch (key) {
      case 'UNSUPPORTED': d.unsupported.push(...splitExprs(rest)); break;
      case 'REQUIRES': d.requires.push(...splitExprs(rest)); break;
      case 'XFAIL': d.xfail.push(...splitExprs(rest)); break;
      case 'ADDITIONAL_COMPILE_FLAGS': d.compileFlags.push({when: cond || null, flags: shellSplit(rest)}); break;
      case 'ADDITIONAL_LINK_FLAGS': d.linkFlags.push(...shellSplit(rest)); break;
      case 'FILE_DEPENDENCIES': d.fileDeps.push(...rest.split(/[\s,]+/).filter(Boolean)); break;
      case 'RUN': d.run.push(rest); break;
    }
  }
  return d;
}
// "a, b || c" -> two expressions (a comma separates alternatives at the top level, outside {{ }})
function splitExprs(s) {
  const out = []; let depth = 0, cur = '';
  for (let i = 0; i < s.length; ++i) {
    if (s.startsWith('{{', i)) { depth++; cur += '{{'; i++; }
    else if (s.startsWith('}}', i)) { depth--; cur += '}}'; i++; }
    else if (s[i] === ',' && depth === 0) { out.push(cur.trim()); cur = ''; }
    else cur += s[i];
  }
  if (cur.trim()) out.push(cur.trim());
  return out;
}
function shellSplit(s) {
  const out = []; let cur = null, q = null;
  for (const c of s) {
    if (q) { if (c === q) q = null; else cur += c; }
    else if (c === '"' || c === "'") { q = c; cur = cur ?? ''; }
    else if (/\s/.test(c)) { if (cur !== null) { out.push(cur); cur = null; } }
    else cur = (cur ?? '') + c;
  }
  if (cur !== null) out.push(cur);
  return out;
}

// Evaluates a lit boolean expression (|| && ! parentheses; names may contain {{regex}}) against the set of feature names.
function evalExpr(expr, features) {
  const toks = [];
  const re = /\s*(\|\||&&|!|\(|\)|((?:[A-Za-z0-9_.+\-=<>*?/]|\{\{.*?\}\})+))/gy;
  let m;
  re.lastIndex = 0;
  while (re.lastIndex < expr.length && (m = re.exec(expr))) toks.push(m[1]);
  let p = 0;
  const feature = name => {
    if (!name.includes('{{')) return features.has(name);
    const rx = new RegExp('^(?:' + name.split(/(\{\{.*?\}\})/).map(part => part.startsWith('{{') ? part.slice(2, -2) : part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('') + ')$');
    for (const f of features) if (rx.test(f)) return true;
    return false;
  };
  const primary = () => {
    const t = toks[p++];
    if (t === '!') return !primary();
    if (t === '(') { const v = or(); ++p; return v; }
    return feature(t);
  };
  const and = () => { let v = primary(); while (toks[p] === '&&') { ++p; const r = primary(); v = v && r; } return v; };
  const or = () => { let v = and(); while (toks[p] === '||') { ++p; const r = and(); v = v || r; } return v; };
  return or();
}

// 'unsupported' | 'xfail' | 'run' with the reason
function decide(d, features) {
  for (const e of d.requires) if (!evalExpr(e, features)) return {kind: 'unsupported', why: 'REQUIRES: ' + e};
  for (const e of d.unsupported) if (evalExpr(e, features)) return {kind: 'unsupported', why: 'UNSUPPORTED: ' + e};
  for (const e of d.xfail) if (evalExpr(e, features)) return {kind: 'xfail', why: 'XFAIL: ' + e};
  return {kind: 'run'};
}
module.exports = {parseDirectives, evalExpr, decide, shellSplit};
