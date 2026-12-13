// A small GNU make that runs in the page (and in Node, for the tests): variables with the five assignment forms, conditionals, the usual text and
// file functions, $(shell ...), explicit and pattern rules, automatic variables, .PHONY, and a shell of its own (echo, cmp, rm, cp, mkdir, touch, cat,
// uname, test, true, false; pipes, && || ;, > >> < and 2>/dev/null). C and C++ compiler commands go to the host, which builds the project.
// Make.run({files, host, args, out, err, defaultCC}) -> exit status (0 = done).
//   files: {exists(name), read(name) -> string, write(name, string|bytes), remove(name), list() -> names}
//   host.compile(argv, {stdin, files}) -> {status, stdout, stderr}      (argv[0] is the compiler as written in the Makefile)
//   host.triple(argv) -> the target triple of a compiler command (for -dumpmachine)
(function (root) {
'use strict';

class MakeError extends Error {}
const COMPILER = /^(?:[\w.+-]*-)?(?:cc|gcc|g\+\+|c\+\+|clang|clang\+\+|cosmocc|cosmoc\+\+)(?:-\d+)?$/;
const isCompiler = word => COMPILER.test(word.replace(/^.*\//, ''));

// ---- text helpers ---------------------------------------------------------------------------------------------------------------------------

const words = s => s.trim().split(/\s+/).filter(Boolean);
function splitTop(s, open, close, limit) {   // split at the commas that are not inside (), {}
  const parts = []; let depth = 0, cur = '';
  for (const ch of s) {
    if (ch === '(' || ch === '{') ++depth;
    if (ch === ')' || ch === '}') --depth;
    if (ch === ',' && depth === 0 && (!limit || parts.length < limit - 1)) { parts.push(cur); cur = ''; } else cur += ch;
  }
  parts.push(cur);
  return parts;
}
const globToRegExp = g => new RegExp('^' + g.replace(/[.+^$|\\()]/g, '\\$&').replace(/\*/g, '[^/]*').replace(/\?/g, '.').replace(/\[!/g, '[^') + '$');
function patMatch(pat, s) {   // % patterns: the stem, or null
  const i = pat.indexOf('%');
  if (i < 0) return pat === s ? '' : null;
  const pre = pat.slice(0, i), suf = pat.slice(i + 1);
  return s.length >= pre.length + suf.length && s.startsWith(pre) && s.endsWith(suf) ? s.slice(pre.length, s.length - suf.length) : null;
}
const patSubst = (pat, rep, s) => words(s).map(w => { const stem = patMatch(pat, w); return stem === null ? w : rep.replace('%', stem); }).join(' ');

// ---- the shell ------------------------------------------------------------------------------------------------------------------------------
// Words keep $NAME, ${NAME:-x}, $(cmd), `cmd` and $((n)) as markers (\u0001 kind type body \u0002) that are filled in when the command runs,
// so a for loop sees its own variable. Kind U splits into words (unquoted), Q does not.

const MARK = /\u0001([UQ])([VSA])([^\u0002]*)\u0002/g;
function shellTokens(line) {   // words (quotes removed, markers for expansions) and operators
  const out = []; let i = 0, cur = null, quoted = false;
  const push = () => { if (cur !== null) { out.push({word: cur, quoted}); cur = null; quoted = false; } };
  const dollar = (at, q) => {   // a marker for the $ at line[at], or null
    const rest = line.slice(at, at + 400);
    const k = q ? 'Q' : 'U';
    if (line.startsWith('$((', at)) { let d = 0, j = at + 1; for (; j < line.length; ++j) { if (line[j] === '(') ++d; else if (line[j] === ')' && --d === 0) break; } return {m: `\u0001${k}A${line.slice(at + 3, j - 1)}\u0002`, len: j + 1 - at}; }
    if (line[at + 1] === '(') {
      let d = 0, j = at + 1, sq = false, dq = false;
      for (; j < line.length; ++j) { const c = line[j]; if (sq) { if (c === "'") sq = false; continue; } if (dq) { if (c === '\\') ++j; else if (c === '"') dq = false; continue; } if (c === "'") sq = true; else if (c === '"') dq = true; else if (c === '\\') ++j; else if (c === '(') ++d; else if (c === ')' && --d === 0) break; }
      if (j >= line.length) throw new MakeError('unterminated $(');
      return {m: `\u0001${k}S${line.slice(at + 2, j)}\u0002`, len: j + 1 - at};
    }
    if (line[at + 1] === '{') { const j = line.indexOf('}', at); if (j < 0) throw new MakeError('unterminated ${'); return {m: `\u0001${k}V${line.slice(at + 2, j)}\u0002`, len: j + 1 - at}; }
    const m = /^\$([A-Za-z_]\w*|[?$#@*0-9!])/.exec(rest);
    return m ? {m: `\u0001${k}V${m[1]}\u0002`, len: m[0].length} : null;
  };
  while (i < line.length) {
    const ch = line[i];
    if (ch === ' ' || ch === '\t') { push(); ++i; continue; }
    if (ch === '\n') { push(); out.push({op: ';'}); ++i; continue; }
    if (ch === '\\') { if (line[i + 1] === '\n') { i += 2; continue; } cur = (cur || '') + (line[i + 1] || ''); quoted = true; i += 2; continue; }
    if (ch === "'") { const j = line.indexOf("'", i + 1); if (j < 0) throw new MakeError('unterminated quote'); cur = (cur || '') + line.slice(i + 1, j); quoted = true; i = j + 1; continue; }
    if (ch === '"') {
      let j = i + 1, s = '';
      while (j < line.length && line[j] !== '"') {
        if (line[j] === '\\' && /["\\$`\n]/.test(line[j + 1] || '')) { if (line[j + 1] !== '\n') s += line[j + 1]; j += 2; continue; }
        if (line[j] === '$') { const d = dollar(j, true); if (d) { s += d.m; j += d.len; continue; } }
        if (line[j] === '`') { const e = line.indexOf('`', j + 1); if (e > 0) { s += `\u0001QS${line.slice(j + 1, e)}\u0002`; j = e + 1; continue; } }
        s += line[j++];
      }
      if (j >= line.length) throw new MakeError('unterminated quote');
      cur = (cur || '') + s; quoted = true; i = j + 1; continue;
    }
    if (ch === '`') { const e = line.indexOf('`', i + 1); if (e < 0) throw new MakeError('unterminated `'); cur = (cur || '') + `\u0001US${line.slice(i + 1, e)}\u0002`; i = e + 1; continue; }
    if (ch === '$') { const d = dollar(i, false); if (d) { cur = (cur || '') + d.m; i += d.len; continue; } }
    if (ch === '#' && cur === null) { while (i < line.length && line[i] !== '\n') ++i; continue; }
    if (ch === '(' && cur === null) { out.push({op: '('}); ++i; continue; }
    if (ch === ')') { push(); out.push({op: ')'}); ++i; continue; }
    const op = /^(\|\||&&|>>|2>&1|>&2|2>>|2>|>|<|\||;|&)/.exec(line.slice(i, i + 4));
    if (op && !(ch === '2' && cur !== null)) { push(); out.push({op: op[1]}); i += op[1].length; continue; }
    cur = (cur || '') + ch; ++i;
  }
  push();
  return out;
}
function shellParse(tokens) {   // [{pipeline: [command], joiner}]; a command is {argv: [token], redirs} or {compound}
  let p = 0;
  const fail = m => { throw new MakeError(m); };
  const isWord = (t, w) => t && t.word === w && !t.quoted;
  const skipSeps = () => { while (p < tokens.length && tokens[p].op === ';') ++p; };
  const expectWord = w => { skipSeps(); if (!isWord(tokens[p], w)) fail(`syntax error: expected '${w}'`); ++p; };
  function parseList(stops) {
    const list = [];
    for (;;) {
      skipSeps();
      const t = tokens[p];
      if (!t) { if (stops.length && stops[0] !== ')') fail('syntax error: unexpected end of input'); if (stops[0] === ')') fail('syntax error: missing )'); break; }
      if (t.word !== undefined && !t.quoted && stops.includes(t.word)) break;
      if (t.op === ')') { if (stops.includes(')')) break; fail('syntax error near ")"'); }
      const pipeline = [parseCommand()];
      while (tokens[p] && tokens[p].op === '|') { ++p; pipeline.push(parseCommand()); }
      let joiner = ';'; const o = tokens[p];
      if (o && (o.op === '&&' || o.op === '||' || o.op === ';' || o.op === '&')) { joiner = o.op === '&' ? ';' : o.op; ++p; }
      list.push({pipeline, joiner});
    }
    return list;
  }
  function parseIf() {
    ++p; const cond = parseList(['then']); expectWord('then');
    const then = parseList(['elif', 'else', 'fi']); let els = null;
    skipSeps();
    if (isWord(tokens[p], 'elif')) els = [{pipeline: [{compound: parseIf()}], joiner: ';'}];
    else { if (isWord(tokens[p], 'else')) { ++p; els = parseList(['fi']); } expectWord('fi'); }
    return {t: 'if', cond, then, els};
  }
  function parseCommand() {
    const t = tokens[p];
    if (!t) fail('syntax error: missing command');
    if (t.op === '(') { ++p; const body = parseList([')']); ++p; return {compound: {t: 'sub', body}}; }
    if (t.word !== undefined && !t.quoted) {
      if (t.word === 'for') {
        ++p; const name = tokens[p++]; if (!name || name.word === undefined) fail('syntax error near for');
        const words = [];
        if (isWord(tokens[p], 'in')) { ++p; while (tokens[p] && tokens[p].word !== undefined && !(isWord(tokens[p], 'do') && false)) words.push(tokens[p++]); }
        expectWord('do'); const body = parseList(['done']); expectWord('done');
        return {compound: {t: 'for', name: name.word, words, body}};
      }
      if (t.word === 'while' || t.word === 'until') { ++p; const cond = parseList(['do']); expectWord('do'); const body = parseList(['done']); expectWord('done'); return {compound: {t: 'while', until: t.word === 'until', cond, body}}; }
      if (t.word === 'if') return {compound: parseIf()};
      if (t.word === '{') { ++p; const body = parseList(['}']); expectWord('}'); return {compound: {t: 'group', body}}; }
    }
    const argv = [], redirs = [];
    for (; p < tokens.length; ++p) {
      const k = tokens[p];
      if (k.word !== undefined) { argv.push(k); continue; }
      if (k.op === '|' || k.op === '&&' || k.op === '||' || k.op === ';' || k.op === '&' || k.op === ')') break;
      if (k.op === '2>&1' || k.op === '>&2') { redirs.push({op: k.op}); continue; }
      const target = tokens[++p];
      if (!target || target.word === undefined) fail(`syntax error near "${k.op}"`);
      redirs.push({op: k.op, file: target});
    }
    if (!argv.length && !redirs.length) fail(`syntax error near unexpected token '${tokens[p] ? tokens[p].op : ''}'`);
    return {argv, redirs};
  }
  const list = parseList([]);
  if (p < tokens.length) fail('syntax error near unexpected token');
  return list;
}
function breToRegExp(src, ere, flags) {   // POSIX basic or extended regular expression to a JavaScript one
  const cls = {alpha: 'a-zA-Z', digit: '0-9', alnum: 'a-zA-Z0-9', upper: 'A-Z', lower: 'a-z', space: '\\s', blank: ' \\t', punct: '!-\\/:-@\\[-`{-~', xdigit: '0-9a-fA-F'};
  let out = '', i = 0;
  while (i < src.length) {
    const c = src[i];
    if (c === '[') {
      let j = i + 1, b = '[';
      if (src[j] === '^') { b += '^'; ++j; }
      if (src[j] === ']') { b += '\\]'; ++j; }
      for (; j < src.length && src[j] !== ']'; ++j) {
        const m = /^\[:(\w+):\]/.exec(src.slice(j));
        if (m) { b += cls[m[1]] || ''; j += m[0].length - 1; } else b += src[j] === '\\' ? '\\\\' : src[j] === '[' ? '\\[' : src[j];
      }
      out += b + ']'; i = j + 1; continue;
    }
    if (c === '\\' && i + 1 < src.length) {
      const n = src[i + 1]; i += 2;
      if (!ere && '(){}|+?'.includes(n)) out += n;
      else if (n === '<' || n === '>') out += '\\b';
      else out += '\\' + n;
      continue;
    }
    if (!ere && '(){}|+?'.includes(c)) { out += '\\' + c; ++i; continue; }
    out += c; ++i;
  }
  return new RegExp(out, flags);
}
function md5hex(text) {
  const bytes = new TextEncoder().encode(text), len = bytes.length;
  const S = [7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21];
  const K = []; for (let i = 0; i < 64; ++i) K[i] = Math.floor(Math.abs(Math.sin(i + 1)) * 2 ** 32) >>> 0;
  const n = (((len + 8) >>> 6) + 1) * 16, w = new Uint32Array(n);
  for (let i = 0; i < len; ++i) w[i >> 2] |= bytes[i] << ((i % 4) * 8);
  w[len >> 2] |= 0x80 << ((len % 4) * 8); w[n - 2] = (len * 8) >>> 0; w[n - 1] = Math.floor(len * 8 / 2 ** 32);
  let a0 = 0x67452301, b0 = 0xefcdab89, c0 = 0x98badcfe, d0 = 0x10325476;
  for (let o = 0; o < n; o += 16) {
    let A = a0, B = b0, C = c0, D = d0;
    for (let i = 0; i < 64; ++i) {
      let F, g;
      if (i < 16) { F = (B & C) | (~B & D); g = i; } else if (i < 32) { F = (D & B) | (~D & C); g = (5 * i + 1) % 16; } else if (i < 48) { F = B ^ C ^ D; g = (3 * i + 5) % 16; } else { F = C ^ (B | ~D); g = (7 * i) % 16; }
      F = (F + A + K[i] + w[o + g]) >>> 0; A = D; D = C; C = B; B = (B + ((F << S[i]) | (F >>> (32 - S[i])))) >>> 0;
    }
    a0 = (a0 + A) >>> 0; b0 = (b0 + B) >>> 0; c0 = (c0 + C) >>> 0; d0 = (d0 + D) >>> 0;
  }
  return [a0, b0, c0, d0].map(x => { let s = ''; for (let i = 0; i < 4; ++i) s += ((x >>> (i * 8)) & 255).toString(16).padStart(2, '0'); return s; }).join('');
}

// ---- the make engine ------------------------------------------------------------------------------------------------------------------------

class Engine {
  constructor(opts) {
    this.fs = opts.files; this.wrapped = {exists: n => this.fs.exists(n), read: n => this.fs.read(n), bytes: n => this.fs.bytes ? this.fs.bytes(n) : null, list: () => this.fs.list(), remove: n => { this.fs.remove(n); this.mtime.delete(n); }, write: (n, c) => this.touchFile(n, c)}; this.ran = 0; this.host = opts.host; this.outFn = opts.out || (() => {}); this.errFn = opts.err || (() => {});
    this.vars = new Map(); this.rules = []; this.phony = new Set(); this.goal = null; this.silent = !!opts.silent; this.dry = !!opts.dry; this.always = !!opts.always;
    this.env = Object.assign({}, opts.env || {}); this.made = new Map(); this.clock = 0; this.mtime = new Map(); this.created = new Set();
    this.cmdVars = new Map(); this.targetVars = new Map(); this.cwd = opts.cwd || ''; this.defaultCC = opts.defaultCC; this.depth = opts.depth || 0;
    this.setVar('MAKE', 'make', 'default'); this.setVar('CURDIR', '.', 'default'); this.setVar('SHELL', '/bin/sh', 'default');
    this.setVar('CC', opts.defaultCC || 'cc', 'default'); this.setVar('CXX', (opts.defaultCC || 'c++').replace(/^(\S*?)(cc|clang|gcc)\b/, (m, a, b) => a + (b === 'cc' ? 'c++' : b === 'gcc' ? 'g++' : 'clang++')), 'default');
    this.setVar('RM', 'rm -f', 'default'); this.setVar('AR', 'ar', 'default'); this.setVar('ARFLAGS', 'rv', 'default'); this.setVar('RANLIB', 'ranlib', 'default'); this.setVar('LD', 'ld', 'default'); this.setVar('AS', 'as', 'default');
    this.file = 'Makefile'; this.line = 0;
  }
  fail(msg) { throw new MakeError(`${this.file}:${this.line}: *** ${msg}.  Stop.`); }
  setVar(name, value, origin, flavor) { this.vars.set(name, {value, origin, flavor: flavor || 'recursive'}); }

  // $(...) expansion
  async expand(s, auto) {
    if (s.indexOf('$') < 0) return s;
    let out = '', i = 0;
    while (i < s.length) {
      const ch = s[i];
      if (ch !== '$') { out += ch; ++i; continue; }
      const next = s[i + 1];
      if (next === undefined) { out += '$'; ++i; continue; }
      if (next === '$') { out += '$'; i += 2; continue; }
      if (next === '(' || next === '{') {
        const close = next === '(' ? ')' : '}';
        let depth = 1, j = i + 2;
        while (j < s.length && depth) { if (s[j] === next) ++depth; else if (s[j] === close) --depth; ++j; }
        if (depth) this.fail('unterminated variable reference');
        out += await this.reference(s.slice(i + 2, j - 1), auto);
        i = j; continue;
      }
      out += await this.lookup(next, auto); i += 2;
    }
    return out;
  }
  async lookup(name, auto) {
    if (auto && Object.prototype.hasOwnProperty.call(auto, name)) return auto[name];
    const v = this.vars.get(name);
    if (!v) return this.env[name] !== undefined ? this.env[name] : '';
    if (v.flavor === 'simple') return v.value;
    this.expanding = this.expanding || new Set();
    if (this.expanding.has(name)) this.fail(`Recursive variable '${name}' references itself (eventually)`);
    this.expanding.add(name);
    try { return await this.expand(v.value, auto); } finally { this.expanding.delete(name); }
  }
  async reference(body, auto) {
    const m = /^([A-Za-z][\w-]*)(?:\s+([\s\S]*))?$/.exec(body);
    if (m && FUNCTIONS[m[1]] && (m[2] !== undefined || /^(?:shell|wildcard)$/.test(m[1]) === false)) return FUNCTIONS[m[1]].call(this, m[2] === undefined ? '' : m[2], auto);
    const sub = /^([^:]+):([^=]+)=(.*)$/.exec(body);   // $(var:a=b)
    if (sub && !/[()$]/.test(sub[1])) {
      const [, name, a, b] = sub;
      return words(await this.lookup(name, auto)).map(w => w.endsWith(a) ? w.slice(0, w.length - a.length) + b : w).join(' ');
    }
    const name = (await this.expand(body, auto)).trim();
    const dir = /^(@|<|\^|\+|\?|\*)([DF])$/.exec(name);
    if (dir) { const v = (await this.lookup(dir[1], auto)).trim(); return words(v).map(w => dir[2] === 'D' ? (w.includes('/') ? w.replace(/\/[^/]*$/, '') : '.') : w.replace(/^.*\//, '')).join(' '); }
    return this.lookup(name, auto);
  }

  // parsing the makefile
  async load(text, name) {
    const saveFile = this.file, saveLine = this.line;
    this.file = name;
    const raw = text.replace(/\r\n/g, '\n').split('\n');
    const stack = [];   // conditionals: {active, taken, parentActive}
    const active = () => stack.every(c => c.active);
    let rule = null;    // the rule whose recipe lines are being read
    for (let n = 0; n < raw.length; ++n) {
      let line = raw[n]; this.line = n + 1;
      while (/\\$/.test(line) && n + 1 < raw.length) {
        if (line.startsWith('\t')) { line = line + '\n' + raw[++n]; } else line = line.replace(/\\$/, '') + ' ' + raw[++n].replace(/^\s+/, '');
      }
      if (line.startsWith('\t') && rule) { if (active()) rule.recipe.push({text: line.slice(1), line: n + 1}); continue; }
      { const dm = /^\s*(override\s+)?(?:export\s+)?define\s+(\S+?)\s*(:=|::=|\+=|\?=|=)?\s*$/.exec(line);
        if (dm && active()) {
          const body = []; let depth = 1;
          for (++n; n < raw.length; ++n) { if (/^\s*define\s/.test(raw[n])) ++depth; else if (/^\s*endef\b/.test(raw[n]) && --depth === 0) break; body.push(raw[n]); }
          if (n >= raw.length) this.fail('missing endef, unterminated define');
          rule = null;
          await this.assign((await this.expand(dm[2])).trim(), dm[3] || '=', body.join('\n'), !!dm[1]); continue;
        } }
      let stripped = line.replace(/(^|[^\\])#.*$/, '$1').replace(/\\#/g, '#');
      if (!stripped.trim()) continue;
      stripped = stripped.trim();
      const dir = /^(ifeq|ifneq|ifdef|ifndef|else|endif)\b\s*([\s\S]*)$/.exec(stripped);
      if (dir) {
        const [, kw, rest] = dir;
        if (kw === 'endif') { if (!stack.length) this.fail('extraneous endif'); stack.pop(); continue; }
        if (kw === 'else') {
          const c = stack[stack.length - 1]; if (!c) this.fail('extraneous else');
          const parent = stack.slice(0, -1).every(x => x.active);
          if (rest) {   // else ifeq ...
            const res = c.taken || !parent ? false : await this.condition(rest);
            c.active = res; if (res) c.taken = true;
          } else { c.active = parent && !c.taken; c.taken = true; }
          continue;
        }
        const parent = active();
        const res = parent ? await this.condition(stripped) : false;
        stack.push({active: res, taken: res});
        continue;
      }
      if (!active()) continue;
      rule = null;
      const inc = /^(-?include|sinclude)\s+([\s\S]*)$/.exec(stripped);
      if (inc) {
        for (const f of words(await this.expand(inc[2]))) {
          if (this.fs.exists(f)) await this.load(this.fs.read(f), f); else if (inc[1] === 'include') this.fail(`${f}: No such file or directory`);
        }
        continue;
      }
      const isOverride = /^override\s/.test(stripped);
      let body = stripped.replace(/^(?:override\s+)?(?:export\s+)?/, '');
      if (/^unexport\b/.test(body)) continue;
      const asg = this.splitAssignment(body);
      if (asg) { await this.assign((await this.expand(asg.name)).trim(), asg.op, asg.value, isOverride); continue; }
      if (/^\$[({]/.test(body) && this.wholeReference(body)) { await this.expand(body); continue; }   // a call such as $(error ...)
      const tsv = /^([^:=]+?)\s*:(?!:)\s*(?:(override)\s+)?(?:export\s+)?([A-Za-z_][\w.-]*)\s*(\+=|:=|::=|\?=|=)\s*([\s\S]*)$/.exec(body);
      if (tsv) { for (const t of words(await this.expand(tsv[1]))) { (this.targetVars.get(t) || this.targetVars.set(t, []).get(t)).push({name: tsv[3], op: tsv[4], value: tsv[5]}); } continue; }
      const colon = body.indexOf(':');
      if (colon < 0) { await this.expand(body); continue; }   // a call such as $(error ...)
      rule = await this.addRule(body);
    }
    if (stack.length) this.fail('missing endif');
    this.file = saveFile; this.line = saveLine;
  }
  wholeReference(body) {
    const open = body[1], close = open === '(' ? ')' : '}';
    let depth = 0;
    for (let i = 1; i < body.length; ++i) { if (body[i] === open) ++depth; else if (body[i] === close && --depth === 0) return i === body.length - 1; }
    return false;
  }
  splitAssignment(body) {   // NAME op VALUE, or null when the line is a rule or a call
    const eq = body.indexOf('=');
    if (eq < 0) return null;
    let start = eq, op = '=';
    if (eq > 0 && '?+!'.includes(body[eq - 1])) { start = eq - 1; op = body[eq - 1] + '='; }
    else if (body.slice(0, eq).endsWith('::')) { start = eq - 2; op = '::='; }
    else if (eq > 0 && body[eq - 1] === ':') { start = eq - 1; op = ':='; }
    const name = body.slice(0, start).trim();
    if (!name || /\s/.test(name.replace(/\$\([^)]*\)|\$\{[^}]*\}/g, '')) || (name.match(/\(/g) || []).length !== (name.match(/\)/g) || []).length) return null;
    if (/:/.test(name.replace(/\$\([^)]*\)|\$\{[^}]*\}/g, ''))) return null;
    return {name, op, value: body.slice(eq + 1).replace(/^\s+/, '')};
  }
  async condition(text) {
    const m = /^(ifeq|ifneq|ifdef|ifndef)\s*([\s\S]*)$/.exec(text);
    if (!m) this.fail('invalid conditional');
    const [, kw, rest] = m;
    if (kw === 'ifdef' || kw === 'ifndef') {
      const name = (await this.expand(rest)).trim(); const v = this.vars.get(name);
      const defined = !!(v && v.value !== '') || (this.env[name] || '') !== '';
      return kw === 'ifdef' ? defined : !defined;
    }
    let a, b;
    const paren = /^\(([\s\S]*)\)\s*$/.exec(rest);
    if (paren) { const p = splitTop(paren[1], '(', ')', 2); if (p.length !== 2) this.fail('invalid ifeq'); [a, b] = p; }
    else { const q = /^(["'])([\s\S]*?)\1\s*(["'])([\s\S]*?)\3\s*$/.exec(rest); if (!q) this.fail('invalid ifeq'); [a, b] = [q[2], q[4]]; }
    a = (await this.expand(a)).trim(); b = (await this.expand(b)).trim();
    return kw === 'ifeq' ? a === b : a !== b;
  }
  async assign(name, op, value, override) {
    if (!name) this.fail('empty variable name');
    const old = this.vars.get(name);
    if (old && old.origin === 'cmd' && this.cmdVars.has(name) && !override) return;   // the command line wins
    if (op === '?=') { if (!old) this.setVar(name, value, 'file'); return; }
    if (override && this.cmdVars.has(name)) this.cmdVars.delete(name);
    if (op === ':=' || op === '::=') { this.setVar(name, await this.expand(value), 'file', 'simple'); return; }
    if (op === '!=') { this.setVar(name, (await this.shell(await this.expand(value))), 'file', 'simple'); return; }
    if (op === '+=') {
      if (!old) { this.setVar(name, value, 'file'); return; }
      const add = old.flavor === 'simple' ? await this.expand(value) : value;
      this.setVar(name, old.value ? old.value + ' ' + add : add, old.origin, old.flavor); return;
    }
    this.setVar(name, value, 'file');
  }
  async addRule(text) {
    const m = /^([^:]*?)\s*:(?!=)\s*([\s\S]*)$/.exec(text);
    const targets = words(await this.expand(m[1]));
    let rest = await this.expand(m[2]);
    let order = [];
    const bar = rest.indexOf('|');
    if (bar >= 0) { order = words(rest.slice(bar + 1)); rest = rest.slice(0, bar); }
    const norm = w => w.replace(/^(\.\/)+(?=.)/, '');
    const rule = {targets: targets.map(norm), prereqs: words(rest).map(norm), order: order.map(norm), recipe: [], line: this.line, file: this.file};
    if (targets.length === 1 && targets[0] === '.PHONY') { for (const p of rule.prereqs) this.phony.add(p); return rule; }
    if (targets.length && targets.every(t => t.startsWith('.') && !t.includes('/') && t === t.toUpperCase())) return rule;   // .SUFFIXES and friends
    this.rules.push(rule);
    if (this.goal === null) { const t = targets.find(t => !t.includes('%') && !(t.startsWith('.') && !t.includes('/'))); if (t) this.goal = t; }
    return rule;
  }

  // the shell
  async shell(command) {   // $(shell ...): stdout, newlines to spaces
    const r = await this.runShell(command, {capture: true});
    return r.stdout.replace(/\n+$/, '').replace(/\n/g, ' ');
  }
  async runShell(command, opts) {
    let stdout = '', stderr = '';
    const write = (s, isErr) => { if (isErr) { stderr += s; this.errFn(s); } else if (opts.capture) stdout += s; else this.outFn(s); };
    const savedVars = this.shv, savedFlow = this.flow;
    this.shv = Object.assign({'?': '0'}, opts.vars || this.shv || this.env); this.flow = null;
    let status = 0;
    try { status = await this.execList(shellParse(shellTokens(command)), write); }
    catch (e) { if (!(e instanceof MakeError)) throw e; write(`sh: ${e.message}\n`, true); status = 2; }
    finally { this.shv = savedVars; this.flow = savedFlow; }
    if (this.exitRequested !== undefined) { status = this.exitRequested; this.exitRequested = undefined; }
    return {status, stdout, stderr};
  }
  async execList(list, write) {
    let status = 0, prev = ';';
    for (const item of list) {
      if (!((prev === '&&' && status !== 0) || (prev === '||' && status === 0))) {
        status = await this.execPipeline(item.pipeline, write);
        this.shv['?'] = String(status);
        if (this.exitRequested !== undefined) return this.exitRequested;
        if (this.flow) return status;
      }
      prev = item.joiner;
    }
    return status;
  }
  async execCompound(c, write) {
    let status = 0;
    const loopFlow = () => { if (this.flow === 'break') { this.flow = null; return true; } if (this.flow === 'continue') this.flow = null; return false; };
    switch (c.t) {
      case 'group': return this.execList(c.body, write);
      case 'sub': { const saved = this.shv; this.shv = Object.assign({}, saved); try { return await this.execList(c.body, write); } finally { this.shv = saved; } }
      case 'if': return (await this.execList(c.cond, write)) === 0 ? this.execList(c.then, write) : c.els ? this.execList(c.els, write) : 0;
      case 'for': {
        const items = []; for (const w of c.words) items.push(...await this.expandArg(w));
        for (const it of items) { this.shv[c.name] = it; status = await this.execList(c.body, write); if (this.exitRequested !== undefined || loopFlow()) break; }
        return status;
      }
      case 'while':
        for (let n = 0; n < 100000; ++n) {
          const r = await this.execList(c.cond, write);
          if ((r === 0) === !!c.until) break;
          status = await this.execList(c.body, write);
          if (this.exitRequested !== undefined || loopFlow()) break;
        }
        return status;
    }
    return 0;
  }
  async expandArg(tok) {   // one word of a command to the words it becomes
    const w = tok.word;
    if (!w.includes('\u0001')) return [w];
    let out = '', last = 0, anySplit = false, m;
    MARK.lastIndex = 0;
    const text = w;
    const marks = []; while ((m = MARK.exec(text))) marks.push({i: m.index, len: m[0].length, k: m[1], t: m[2], body: m[3]});
    for (const mk of marks) {
      out += text.slice(last, mk.i); last = mk.i + mk.len;
      let v = await this.shValue(mk.t, mk.body);
      if (mk.k === 'U') { anySplit = true; v = v.replace(/^\s+|\s+$/g, '').replace(/\s+/g, '\u0003'); }
      out += v;
    }
    out += text.slice(last);
    if (!anySplit) return [out];
    if (out === '' && !tok.quoted) return [];
    return out.split('\u0003');
  }
  async shValue(type, body) {
    const vars = this.shv || this.env;
    if (type === 'S') { const r = await this.runShell(body, {capture: true, vars}); return r.stdout.replace(/\n+$/, ''); }
    if (type === 'A') {
      const e = body.replace(/\$?([A-Za-z_]\w*)/g, (m0, n) => String(parseInt(vars[n], 10) || 0));
      if (!/^[\d\s+\-*/%()<>=!&|^~]+$/.test(e)) throw new MakeError(`bad arithmetic: ${body}`);
      return String(Math.trunc(Function(`"use strict"; return (${e})`)()));
    }
    let m;
    if ((m = /^#(\w+)$/.exec(body))) return String((vars[m[1]] || '').length);
    if ((m = /^(\w+)(%%|%|##|#)(.*)$/s.exec(body))) {   // ${v%suffix} ${v%%suffix} ${v#prefix} ${v##prefix}
      const v = vars[m[1]] || '', g = breToRegExp('^(?:' + m[3].replace(/[.+^$|\\()]/g, '\\$&').replace(/\*/g, '.*').replace(/\?/g, '.') + ')$', true);
      const long = m[2].length === 2, suffix = m[2][0] === '%';
      const idx = [...Array(v.length + 1).keys()];
      for (const k of (suffix ? (long ? idx : idx.reverse()) : (long ? idx.reverse() : idx))) { const part = suffix ? v.slice(k) : v.slice(0, k); if (g.test(part)) return suffix ? v.slice(0, k) : v.slice(k); }
      return v;
    }
    if ((m = /^(\w+)(:?[-=+?])(.*)$/s.exec(body))) {
      const v = vars[m[1]], unset = m[2][0] === ':' ? !v : v === undefined;
      const op = m[2].slice(-1);
      if (op === '+') return unset ? '' : m[3];
      if (unset) { if (op === '-') return m[3]; if (op === '=') { vars[m[1]] = m[3]; return m[3]; } throw new MakeError(`${m[1]}: ${m[3] || 'parameter null or not set'}`); }
      return v;
    }
    if (body === '$') return '4242';
    if (body === '#') return '0';
    if (body === '@' || body === '*' || /^\d$/.test(body)) return '';
    const v = vars[body];
    return v === undefined ? '' : v;
  }
  async execPipeline(pipeline, write) {
    if (pipeline.length === 1 && pipeline[0].compound) return this.execCompound(pipeline[0].compound, write);
    let input = '', status = 0;
    for (let k = 0; k < pipeline.length; ++k) {
      const cmd = pipeline[k]; const last = k === pipeline.length - 1;
      let captured = '', err = '';
      let toErr = false, outToErr = false, devnullErr = false, devnullOut = false, appendTo = null, writeTo = null, stdin = input;
      if (cmd.compound) {
        status = await this.execCompound(cmd.compound, (s, isErr) => { if (isErr) err += s; else captured += s; });
        if (err) write(err, true);
        if (last) { if (captured) write(captured, false); } else input = captured;
        continue;
      }
      let first = 0;   // leading NAME=value words: set the variable (the value is not split into words)
      while (first < cmd.argv.length && /^[A-Za-z_]\w*=/.test(cmd.argv[first].word)) {
        const w = (await this.expandArg({word: cmd.argv[first].word.replace(/\u0001U/g, '\u0001Q'), quoted: true}))[0] || '';
        const e = w.indexOf('='); this.shv[w.slice(0, e)] = w.slice(e + 1); ++first;
      }
      const argv = [];
      for (const t of cmd.argv.slice(first)) argv.push(...await this.expandArg(t));
      const redirs = [];
      for (const r of cmd.redirs) redirs.push(r.file ? {op: r.op, file: (await this.expandArg(r.file))[0] || ''} : r);
      if (!argv.length) { status = 0; continue; }
      for (const r of redirs) {
        if (r.op === '2>&1') toErr = true;
        else if (r.op === '>&2') outToErr = true;
        else if (r.op === '2>' || r.op === '2>>') { if (r.file === '/dev/null') devnullErr = true; else this.fs.write(r.file, ''); }
        else if (r.op === '>' || r.op === '>>') { if (r.file === '/dev/null') devnullOut = true; else if (r.op === '>') writeTo = r.file; else appendTo = r.file; }
        else if (r.op === '<') { if (!this.fs.exists(r.file)) { write(`sh: ${r.file}: No such file or directory\n`, true); return 1; } stdin = this.fs.read(r.file); }
      }
      const o = s => { if (outToErr) { if (!devnullErr) err += s; } else captured += s; };
      const e = s => { if (!devnullErr) { if (toErr) captured += s; else err += s; } };
      status = await this.runCommand(argv, {stdin, out: o, err: e});
      if (err) write(err, true);
      if (writeTo) { this.touchFile(writeTo, captured); captured = ''; }
      else if (appendTo) { this.touchFile(appendTo, (this.fs.exists(appendTo) ? this.fs.read(appendTo) : '') + captured); captured = ''; }
      else if (devnullOut) captured = '';
      if (last) { if (captured) write(captured, false); } else input = captured;
    }
    return status;
  }
  touchFile(name, content) { this.fs.write(name, content); this.mtime.set(name, ++this.clock); this.created.add(name); }
  async runCommand(argv, io) {
    if (!argv.length) return 0;
    const [name, ...a] = argv; const base = name.replace(/^.*\//, '');
    const readIn = f => f === '-' ? io.stdin : this.fs.exists(f) ? this.fs.read(f) : null;
    switch (base) {
      case 'true': case ':': return 0;
      case 'false': return 1;
      case 'echo': { let nl = true, esc = false; while (/^-[neE]+$/.test(a[0] || '')) { if (a[0].includes('n')) nl = false; if (a[0].includes('e')) esc = true; a.shift(); } let t = a.join(' '); if (esc) t = t.replace(/\\n/g, '\n').replace(/\\t/g, '\t'); io.out(t + (nl ? '\n' : '')); return 0; }
      case 'printf': {
        const un = x => x.replace(/\\(n|t|r|\\|"|'|a|0)/g, (m0, c) => ({n: '\n', t: '\t', r: '\r', '\\': '\\', '"': '"', "'": "'", a: '\x07', 0: '\0'}[c]));
        const fmt = a[0] || ''; const args = a.slice(1); let k = 0, out = '';
        do { out += fmt.replace(/%(-?\d*)(?:\.(\d+))?([sdicxXou%])/g, (m0, w, pr, c) => { if (c === '%') return '%'; const v = args[k++] ?? ''; let r = c === 's' ? (pr ? String(v).slice(0, +pr) : String(v)) : c === 'c' ? String(v)[0] || '' : c === 'x' ? (parseInt(v, 10) || 0).toString(16) : c === 'X' ? (parseInt(v, 10) || 0).toString(16).toUpperCase() : c === 'o' ? (parseInt(v, 10) || 0).toString(8) : String(parseInt(v, 10) || 0); const wd = Math.abs(+w || 0); return w && w[0] === '-' ? r.padEnd(wd) : r.padStart(wd); }).replace(/^|$/g, m0 => m0); } while (k < args.length && /%[^%]/.test(fmt));
        io.out(un(out)); return 0;
      }
      case 'cat': { for (const f of a.length ? a : ['-']) { const t = readIn(f); if (t === null) { io.err(`cat: ${f}: No such file or directory\n`); return 1; } io.out(typeof t === 'string' ? t : new TextDecoder().decode(t)); } return 0; }
      case 'cmp': { const files = a.filter(x => x !== '-s' && x !== '-q'); const x = readIn(files[0]), y = readIn(files[1]); if (x === null || y === null) { if (!a.includes('-s')) io.err('cmp: No such file or directory\n'); return 2; } return String(x) === String(y) ? 0 : 1; }
      case 'rm': { let rc = 0; const force = a.some(x => /^-\w*f/.test(x)); for (const f of a.filter(x => !x.startsWith('-'))) { if (/^-\w*[rR]/.test(a.find(x => x.startsWith('-')) || '') && !this.dry) for (const n of this.fs.list().filter(n => n.startsWith(f.replace(/\/+$/, '') + '/'))) { this.fs.remove(n); this.mtime.delete(n); } if (this.fs.exists(f)) { if (!this.dry) { this.fs.remove(f); this.mtime.delete(f); } } else if (!force) { io.err(`rm: cannot remove '${f}': No such file or directory\n`); rc = 1; } } return rc; }
      case 'cp': { const f = a.filter(x => !x.startsWith('-')); if (f.length < 2 || !this.fs.exists(f[0])) { io.err(`cp: cannot stat '${f[0]}': No such file or directory\n`); return 1; } this.touchFile(f[1], this.fs.read(f[0])); return 0; }
      case 'mv': { const f = a.filter(x => !x.startsWith('-')); if (f.length < 2 || !this.fs.exists(f[0])) { io.err(`mv: cannot stat '${f[0]}': No such file or directory\n`); return 1; } this.touchFile(f[1], this.fs.read(f[0])); this.fs.remove(f[0]); return 0; }
      case 'mkdir': case 'cd': case 'ranlib': case 'strip': case 'sync': return 0;
      case 'ar': {   // an archive here is a list of the object files in it (the page links the members); modifiers: r c s q u v (t lists)
        const mods = (a[0] || '').replace(/^-/, ''); const rest = a.slice(1);
        if (!/^[a-zA-Z]+$/.test(mods) || !rest.length) { io.err('ar: usage: ar rcs archive.a members...\n'); return 1; }
        const [lib, ...members] = rest; const MARK = '!<wasm-clang-ar>\n';
        let list = this.fs.exists(lib) && String(this.fs.read(lib)).startsWith(MARK) ? String(this.fs.read(lib)).slice(MARK.length).split('\n').filter(Boolean) : [];
        if (mods.includes('t')) { io.out(list.join('\n') + (list.length ? '\n' : '')); return 0; }
        if (mods.includes('d')) list = list.filter(m => !members.includes(m));
        else for (const m of members) { if (!this.fs.exists(m)) { io.err(`ar: ${m}: No such file or directory\n`); return 1; } if (!list.includes(m)) list.push(m); }
        this.touchFile(lib, MARK + list.join('\n') + '\n'); return 0;
      }
      case 'touch': { for (const f of a.filter(x => !x.startsWith('-'))) this.touchFile(f, this.fs.exists(f) ? this.fs.read(f) : ''); return 0; }
      case 'uname': { io.out((a.includes('-m') ? 'x86_64' : 'Linux') + '\n'); return 0; }
      case 'sh': case 'bash': { const i = a.indexOf('-c'); if (i < 0 || a[i + 1] === undefined) return 0; const r = await this.runShell(a[i + 1], {capture: true, vars: this.shv}); io.out(r.stdout); if (r.stderr) io.err(r.stderr); return r.status; }
      case 'expr': {   // expr A OP B for the comparisons and arithmetic Makefiles use
        const [x, op, y] = a; const n = v => /^-?\d+$/.test(v) ? +v : v; const num = /^-?\d+$/.test(x) && /^-?\d+$/.test(y);
        const vcmp = (p, q) => { const A = String(p).split('.').map(Number), B = String(q).split('.').map(Number); for (let k = 0; k < Math.max(A.length, B.length); ++k) { const d = (A[k] || 0) - (B[k] || 0); if (d) return d; } return 0; };
        const c = num ? n(x) - n(y) : String(x) < String(y) ? -1 : String(x) > String(y) ? 1 : 0;
        const v = {'+': () => n(x) + n(y), '-': () => n(x) - n(y), '*': () => n(x) * n(y), '/': () => Math.trunc(n(x) / n(y)), '%': () => n(x) % n(y),
          '=': () => +(c === 0), '==': () => +(c === 0), '!=': () => +(c !== 0), '<': () => +(c < 0), '>': () => +(c > 0), '<=': () => +(c <= 0),
          '>=': () => +(num ? c >= 0 : vcmp(x, y) >= 0)}[op];
        if (!v) { io.err('expr: syntax error\n'); return 2; }
        const r = v(); io.out(r + '\n'); return r === 0 || r === '' ? 1 : 0;
      }
      case 'make': case 'gmake': {   // a recursive make: $(MAKE) -C dir target
        if (this.depth > 20) { io.err('make: recursion too deep\n'); return 2; }
        return run({args: a, files: this.fs, host: this.host, out: io.out, err: io.err, defaultCC: this.defaultCC, env: this.env, baseCwd: this.cwd, depth: (this.depth || 0) + 1, nested: true});
      }
      case 'exit': this.exitRequested = +a[0] || 0; return this.exitRequested;
      case 'test': case '[': {
        let t = base === '[' ? a.slice(0, -1) : a;
        const evalT = t => {
          if (t[0] === '!') return !evalT(t.slice(1));
          const ao = t.findIndex((x, i) => i > 0 && (x === '-a' || x === '-o') && t.length > 3);
          if (ao > 0) { const l = evalT(t.slice(0, ao)), r = evalT(t.slice(ao + 1)); return t[ao] === '-a' ? l && r : l || r; }
          if (t.length === 2) {
            const [o, v] = t;
            if (o === '-f' || o === '-e' || o === '-r' || o === '-w' || o === '-s' || o === '-x' || o === '-h' || o === '-L') return this.fs.exists(v);
            if (o === '-d') return v === '.' || v === '/' || this.fs.list().some(n => n.startsWith(v.replace(/\/+$/, '') + '/'));
            if (o === '-z') return v === '';
            if (o === '-n') return v !== '';
          }
          if (t.length === 3) {
            const [x, o, y] = t, nx = +x, ny = +y;
            if (o === '=' || o === '==') return x === y;
            if (o === '!=') return x !== y;
            if (o === '-eq') return nx === ny; if (o === '-ne') return nx !== ny; if (o === '-lt') return nx < ny; if (o === '-le') return nx <= ny; if (o === '-gt') return nx > ny; if (o === '-ge') return nx >= ny;
          }
          return t.length === 1 ? t[0] !== '' : t.length > 0;
        };
        return evalT(t) ? 0 : 1;
      }
      case 'break': case 'continue': this.flow = base; return 0;
      case 'export': case 'readonly': case 'local': { for (const x of a) { const e = x.indexOf('='); if (e > 0) this.shv[x.slice(0, e)] = x.slice(e + 1); } return 0; }
      case 'unset': { for (const x of a) delete this.shv[x]; return 0; }
      case 'set': case 'shift': case 'wait': case 'trap': case 'umask': case 'ulimit': case 'hash': return 0;
      case 'pwd': io.out((this.cwd || '.') + '\n'); return 0;
      case 'basename': { let p = (a[0] || '').replace(/\/+$/, '').replace(/^.*\//, ''); if (a[1] && p.endsWith(a[1])) p = p.slice(0, -a[1].length); io.out(p + '\n'); return 0; }
      case 'dirname': { const p = (a[0] || '').replace(/\/+$/, ''); io.out((p.includes('/') ? p.replace(/\/[^/]*$/, '') || '/' : '.') + '\n'); return 0; }
      case 'mktemp': { const d = a.includes('-d'); const name = `.make-tmp/tmp.${Math.random().toString(36).slice(2, 8)}`; if (!d) this.touchFile(name, ''); else this.touchFile(`${name}/.keep`, ''); io.out(name + '\n'); return 0; }
      case 'command': case 'which': case 'type': {
        const names = a.filter(x => !x.startsWith('-')); if (!names.length) return 0;
        const known = x => isCompiler(x) || /^(ar|ranlib|strip|make|echo|printf|cat|cmp|rm|cp|mv|mkdir|touch|uname|sh|bash|test|sed|grep|tr|head|tail|sort|uniq|wc|expr|true|false|basename|dirname|mktemp|md5sum|sha1sum|sha256sum|cut)$/.test(x.replace(/^.*\//, ''));
        return names.every(known) ? 0 : 1;
      }
      case 'md5sum': case 'sha1sum': case 'sha256sum': {
        const files = a.filter(x => !x.startsWith('-')); const one = async (label, text) => {
          let h; if (base === 'md5sum') h = md5hex(text); else { const d = await globalThis.crypto.subtle.digest(base === 'sha1sum' ? 'SHA-1' : 'SHA-256', new TextEncoder().encode(text)); h = [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, '0')).join(''); }
          io.out(`${h}  ${label}\n`);
        };
        if (!files.length) await one('-', io.stdin || ''); else for (const f of files) { const t = readIn(f); if (t === null) { io.err(`${base}: ${f}: No such file or directory\n`); return 1; } await one(f, String(t)); }
        return 0;
      }
      case 'tr': {
        const del = a.includes('-d'), sq = a.includes('-s'); const sets = a.filter(x => !x.startsWith('-'));
        const expand = x => x.replace(/\[:(\w+):\]/g, (m0, c) => ({upper: 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', lower: 'abcdefghijklmnopqrstuvwxyz', digit: '0123456789', space: ' \t\n', alpha: 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'}[c] || '')).replace(/\\n/g, '\n').replace(/\\t/g, '\t').replace(/(.)-(.)/gs, (m0, p, q) => { let r = ''; for (let c = p.charCodeAt(0); c <= q.charCodeAt(0); ++c) r += String.fromCharCode(c); return r; });
        const from = expand(sets[0] || ''), to = expand(sets[1] || ''); let r = '';
        for (const ch of io.stdin || '') { const k = from.indexOf(ch); if (k < 0) r += ch; else if (!del && to) r += to[Math.min(k, to.length - 1)]; }
        if (sq && to) r = r.replace(new RegExp(`([${to.replace(/[\]\\^-]/g, '\\$&')}])\\1+`, 'g'), '$1');
        io.out(r); return 0;
      }
      case 'head': case 'tail': {
        let n = 10; const files = []; for (let i = 0; i < a.length; ++i) { if (a[i] === '-n') n = +a[++i]; else if (/^-n\d+$/.test(a[i])) n = +a[i].slice(2); else if (/^-\d+$/.test(a[i])) n = -a[i]; else files.push(a[i]); }
        const text = files.length ? String(readIn(files[0]) ?? '') : io.stdin || ''; const lines = text.split('\n'); if (lines[lines.length - 1] === '') lines.pop();
        io.out((base === 'head' ? lines.slice(0, n) : lines.slice(-n)).map(l => l + '\n').join('')); return 0;
      }
      case 'wc': {
        const files = a.filter(x => !x.startsWith('-')); const text = files.length ? String(readIn(files[0]) ?? '') : io.stdin || '';
        const l = text.split('\n').length - (text.endsWith('\n') || !text ? 1 : 0), w = text.split(/\s+/).filter(Boolean).length;
        io.out((a.includes('-l') ? l : a.includes('-w') ? w : a.includes('-c') ? text.length : `${l} ${w} ${text.length}`) + (files.length ? ' ' + files[0] : '') + '\n'); return 0;
      }
      case 'sort': case 'uniq': {
        const files = a.filter(x => !x.startsWith('-')); const text = files.length ? String(readIn(files[0]) ?? '') : io.stdin || ''; let lines = text.split('\n'); if (lines[lines.length - 1] === '') lines.pop();
        if (base === 'sort') { lines.sort((x, y) => a.includes('-n') ? (parseFloat(x) || 0) - (parseFloat(y) || 0) : x < y ? -1 : x > y ? 1 : 0); if (a.includes('-r')) lines.reverse(); if (a.includes('-u')) lines = lines.filter((l, i) => i === 0 || l !== lines[i - 1]); }
        else lines = lines.filter((l, i) => i === 0 || l !== lines[i - 1]);
        io.out(lines.map(l => l + '\n').join('')); return 0;
      }
      case 'cut': {
        let d = '\t', f = ''; for (let i = 0; i < a.length; ++i) { if (a[i] === '-d') d = a[++i]; else if (/^-d./.test(a[i])) d = a[i].slice(2); else if (a[i] === '-f') f = a[++i]; else if (/^-f./.test(a[i])) f = a[i].slice(2); }
        const idx = new Set(); for (const part of f.split(',')) { const [lo, hi] = part.split('-'); for (let k = +lo; k <= (hi === undefined ? +lo : hi === '' ? 99 : +hi); ++k) idx.add(k); }
        io.out((io.stdin || '').split('\n').filter((l, i, arr) => i < arr.length - 1 || l).map(l => l.split(d).filter((x, i) => idx.has(i + 1)).join(d) + '\n').join('')); return 0;
      }
      case 'grep': case 'egrep': {
        const pats = [], files = []; let ere = base === 'egrep', q = false, inv = false, icase = false, count = false, fixed = false, onlyM = false;
        for (let i = 0; i < a.length; ++i) { const x = a[i]; if (x === '-e') pats.push(a[++i]); else if (x === '-E') ere = true; else if (x === '-F') fixed = true; else if (x === '-q' || x === '-s') q = true; else if (x === '-v') inv = true; else if (x === '-i') icase = true; else if (x === '-c') count = true; else if (x === '-o') onlyM = true; else if (x.startsWith('-') && x.length > 1) { /* -n -H etc. */ } else if (!pats.length && !(x.startsWith('-'))) pats.push(x); else files.push(x); }
        const re = pats.map(p => fixed ? new RegExp(p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), icase ? 'i' : '') : breToRegExp(p, ere, icase ? 'i' : ''));
        const text = files.length ? files.map(f => String(readIn(f) ?? '')).join('') : io.stdin || ''; let lines = text.split('\n'); if (lines[lines.length - 1] === '') lines.pop();
        const hit = lines.filter(l => re.some(r => r.test(l)) !== inv);
        if (!q) io.out(count ? hit.length + '\n' : hit.map(l => { if (onlyM) { const m = re.map(r => r.exec(l)).find(Boolean); return (m ? m[0] : '') + '\n'; } return l + '\n'; }).join(''));
        return hit.length ? 0 : 1;
      }
      case 'sed': {
        let quiet = false, ere = false; const scripts = []; const files = [];
        for (let i = 0; i < a.length; ++i) { const x = a[i]; if (x === '-n') quiet = true; else if (x === '-E' || x === '-r') ere = true; else if (x === '-e') scripts.push(a[++i]); else if (x === '-i' || x.startsWith('-i')) { /* in place: not supported */ } else if (!scripts.length && !x.startsWith('-')) scripts.push(x); else files.push(x); }
        const cmds = []; // {addr, cmd, re, rep, flags}
        for (const sc of scripts) for (const part of sc.split(/;|\n/)) {
          let t = part.trim(); if (!t) continue;
          let addr = null; let m;
          if ((m = /^\/((?:[^/\\]|\\.)*)\/\s*/.exec(t))) { addr = {re: breToRegExp(m[1], ere)}; t = t.slice(m[0].length); }
          else if ((m = /^(\d+|\$)\s*/.exec(t))) { addr = {line: m[1]}; t = t.slice(m[0].length); }
          if (t[0] === 's') { const dl = t[1]; const parts = []; let cur = '', k = 2; for (; k < t.length && parts.length < 2; ++k) { if (t[k] === '\\' && t[k + 1] === dl) { cur += dl; ++k; } else if (t[k] === '\\') { cur += t[k] + (t[k + 1] || ''); ++k; } else if (t[k] === dl) { parts.push(cur); cur = ''; } else cur += t[k]; } const flags = t.slice(k);
            cmds.push({addr, cmd: 's', re: breToRegExp(parts[0] || '', ere, (flags.includes('g') ? 'g' : '') + (flags.includes('i') || flags.includes('I') ? 'i' : '')), rep: parts[1] || '', p: flags.includes('p')}); }
          else if (t === 'p' || t === 'd' || t === 'q') cmds.push({addr, cmd: t});
          else { io.err(`sed: unsupported command: ${t}\n`); return 1; }
        }
        const text = files.length ? files.map(f => String(readIn(f) ?? '')).join('') : io.stdin || ''; const lines = text.split('\n'); if (lines[lines.length - 1] === '') lines.pop();
        let out = '';
        lines: for (let n = 0; n < lines.length; ++n) {
          let line = lines[n], deleted = false;
          for (const c of cmds) {
            if (c.addr && !(c.addr.re ? c.addr.re.test(line) : c.addr.line === '$' ? n === lines.length - 1 : +c.addr.line === n + 1)) continue;
            if (c.cmd === 's') { const r = line.replace(c.re, (...m) => c.rep.replace(/\\(\d)|&|\\(.)/g, (x, d, ch) => d ? (m[+d] ?? '') : ch !== undefined ? (ch === 'n' ? '\n' : ch) : m[0])); if (r !== line && c.p) out += r + '\n'; line = r; }
            else if (c.cmd === 'p') out += line + '\n';
            else if (c.cmd === 'd') { deleted = true; break; }
            else if (c.cmd === 'q') { if (!quiet) out += line + '\n'; break lines; }
          }
          if (!deleted && !quiet) out += line + '\n';
        }
        io.out(out); return 0;
      }
    }
    if (isCompiler(name)) {
      if (a.includes('-dumpmachine')) { io.out(this.host.triple(argv) + '\n'); return 0; }
      if (a.includes('-dumpversion')) { io.out('23.1.7\n'); return 0; }
      if (a.includes('--version')) { io.out('wasm-clang\n'); return 0; }
      if (this.dry) return 0;
      const r = await this.host.compile(argv, {stdin: io.stdin, files: this.wrapped, cwd: this.cwd});
      if (r.stdout) io.out(r.stdout);
      if (r.stderr) io.err(r.stderr);
      return r.status;
    }
    if (this.host.exec && this.fs.exists(name.replace(/^\.\//, ''))) {   // a program an earlier step made: run it when it is a WebAssembly (WASI) one
      const bytes = this.fs.bytes ? this.fs.bytes(name.replace(/^\.\//, '')) : null;
      if (bytes && typeof bytes !== 'string' && bytes[0] === 0 && bytes[1] === 0x61 && bytes[2] === 0x73 && bytes[3] === 0x6d) {
        if (this.dry) return 0;
        const wanted = [...a.filter(x => !x.startsWith('-')), this.currentTarget].filter(Boolean);
        const r = await this.host.exec(argv, {files: this.wrapped, cwd: this.cwd, stdin: io.stdin, wanted});
        if (r.stdout) io.out(r.stdout);
        if (r.stderr) io.err(r.stderr);
        return r.status;
      }
      if (bytes && typeof bytes !== 'string' && bytes[0] === 0x7f && bytes[1] === 0x45) { io.err(`sh: ${name}: cannot run a ${bytes[4] === 2 ? '64' : '32'}-bit ELF program here (build for WebAssembly (WASI) to run programs the Makefile makes)\n`); return 126; }
    }
    io.err(`sh: ${name}: command not found\n`);
    return 127;
  }

  // running the rules
  findRules(target) { return this.rules.filter(r => r.targets.includes(target)); }
  findPattern(target) {
    for (const r of [...this.rules, ...BUILTIN_RULES]) for (const t of r.targets) {
      if (!t.includes('%')) continue;
      const stem = patMatch(t, target);
      if (stem === null || stem === '') continue;
      const prereqs = r.prereqs.map(p => p.replace('%', stem));
      if (prereqs.every(p => this.fs.exists(p) || this.findRules(p).length || this.phony.has(p))) return {rule: r, stem, prereqs};
    }
    return null;
  }
  exists(t) { return this.fs.exists(t); }
  async update(target, chain = []) {
    target = target.replace(/^(\.\/)+/, '') || target;
    if (this.made.has(target)) return this.made.get(target);
    if (chain.includes(target)) { this.errFn(`make: Circular ${chain[chain.length - 1]} <- ${target} dependency dropped.\n`); return false; }
    const overlays = [];
    for (const [pat, list] of this.targetVars) if (pat === target || (pat.includes('%') && patMatch(pat, target) !== null)) overlays.push(...list);
    if (overlays.length) {
      const saved = new Map(overlays.map(o => [o.name, this.vars.get(o.name)]));
      for (const o of overlays) await this.assign(o.name, o.op, o.value);
      try { return await this.updateInner(target, chain); }
      finally { for (const [k, v] of saved) { if (v === undefined) this.vars.delete(k); else this.vars.set(k, v); } }
    }
    return this.updateInner(target, chain);
  }
  async updateInner(target, chain) {
    let explicit = this.findRules(target);
    let recipeRule = explicit.find(r => r.recipe.length) || null, prereqs = [], order = [], stem = '';
    for (const r of explicit) { prereqs.push(...r.prereqs); order.push(...r.order); }
    if (!recipeRule) {
      const p = this.findPattern(target);
      if (p) { recipeRule = p.rule; stem = p.stem; prereqs = [...p.prereqs, ...prereqs]; order.push(...p.rule.order); }
    }
    let remade = false;
    const phony = this.phony.has(target);
    if (!explicit.length && !recipeRule) {
      if (this.exists(target)) { this.made.set(target, false); return false; }
      throw new MakeError(`make: *** No rule to make target '${target}'${chain.length ? `, needed by '${chain[chain.length - 1]}'` : ''}.  Stop.`);
    }
    let newest = 0;
    for (const p of prereqs) { if (await this.update(p, [...chain, target])) remade = true; newest = Math.max(newest, this.mtime.get(p) || 0); }
    for (const p of order) await this.update(p, [...chain, target]);
    const missing = !this.exists(target);
    const needs = this.always || phony || missing || remade || newest > (this.mtime.get(target) || 0);
    if (!needs) { this.made.set(target, false); return false; }
    if (!recipeRule || !recipeRule.recipe.length) {
      // nothing to run: a target without a file that is only a dependency (FORCE) counts as remade
      const changed = missing || phony || remade;
      this.made.set(target, changed);
      return changed;
    }
    const auto = {'@': target, '<': prereqs[0] || '', '^': [...new Set(prereqs)].join(' '), '+': prereqs.join(' '), '*': stem,
                  '?': prereqs.filter(p => (this.mtime.get(p) || 0) > (this.mtime.get(target) || 0)).join(' ')};
    const before = this.mtime.get(target) || 0, existed = this.exists(target);
    for (const step of recipeRule.recipe) {
      this.line = step.line; this.file = recipeRule.file;
      let text = await this.expand(step.text, auto);
      let quiet = this.silent, ignore = false, always = false;
      for (;;) { const c = text[0]; if (c === '@') quiet = true; else if (c === '-') ignore = true; else if (c === '+') always = true; else if (c !== ' ' && c !== '\t') break; text = text.slice(1); }
      if (!text.trim()) continue;
      if (!quiet || this.dry) this.outFn(text + '\n');
      if (this.dry && !always) continue;
      ++this.ran;
      this.currentTarget = target;
      const r = await this.runShell(text, {});
      if (r.status !== 0 && !ignore) throw new MakeError(`make: *** [${this.file}:${step.line}: ${target}] Error ${r.status}`);
    }
    // like GNU make: a file the recipe left alone counts as not remade (the cmp idiom for FORCE targets)
    let changed = true;
    if (!phony && !this.dry) { if (this.exists(target)) { if (existed && (this.mtime.get(target) || 0) === before) changed = false; if (!this.mtime.has(target)) this.mtime.set(target, ++this.clock); } }
    this.made.set(target, changed);
    return changed;
  }
}

// The implicit rules GNU make has built in (the ones for C and C++, and linking one object into a program).
const builtin = (target, prereq, command) => ({targets: [target], prereqs: [prereq], order: [], recipe: [{text: command, line: 0}], line: 0, file: '<builtin>'});
const BUILTIN_RULES = [
  builtin('%.o', '%.c', '$(CC) $(CFLAGS) $(CPPFLAGS) $(TARGET_ARCH) -c -o $@ $<'),
  builtin('%.o', '%.cc', '$(CXX) $(CXXFLAGS) $(CPPFLAGS) $(TARGET_ARCH) -c -o $@ $<'),
  builtin('%.o', '%.cpp', '$(CXX) $(CXXFLAGS) $(CPPFLAGS) $(TARGET_ARCH) -c -o $@ $<'),
  builtin('%.o', '%.cxx', '$(CXX) $(CXXFLAGS) $(CPPFLAGS) $(TARGET_ARCH) -c -o $@ $<'),
  builtin('%', '%.o', '$(CC) $(LDFLAGS) $(TARGET_ARCH) $^ $(LOADLIBES) $(LDLIBS) -o $@'),
  builtin('%', '%.c', '$(CC) $(CFLAGS) $(CPPFLAGS) $(LDFLAGS) $(TARGET_ARCH) $^ $(LOADLIBES) $(LDLIBS) -o $@'),
];

// ---- functions ------------------------------------------------------------------------------------------------------------------------------

const args = async (eng, s, auto, n) => Promise.all(splitTop(s, '(', ')', n).map(a => eng.expand(a, auto)));
const FUNCTIONS = {
  async shell(s, auto) { return this.shell(await this.expand(s, auto)); },
  async wildcard(s, auto) {
    const out = [];
    for (const pat of words(await this.expand(s, auto))) {
      if (!/[*?[]/.test(pat)) { if (this.fs.exists(pat)) out.push(pat); continue; }
      const dir = pat.includes('/') ? pat.replace(/\/[^/]*$/, '/') : '';
      const re = globToRegExp(pat);
      out.push(...this.fs.list().filter(n => re.test(n)).sort());
    }
    return out.join(' ');
  },
  async findstring(s, auto) { const [a, b] = await args(this, s, auto, 2); return b.includes(a) ? a : ''; },
  async subst(s, auto) { const [a, b, t] = await args(this, s, auto, 3); return a ? t.split(a).join(b) : t; },
  async patsubst(s, auto) { const [a, b, t] = await args(this, s, auto, 3); return patSubst(a.trim(), b.trim(), t); },
  async filter(s, auto) { const [p, t] = await args(this, s, auto, 2); const pats = words(p); return words(t).filter(w => pats.some(x => patMatch(x, w) !== null)).join(' '); },
  async 'filter-out'(s, auto) { const [p, t] = await args(this, s, auto, 2); const pats = words(p); return words(t).filter(w => !pats.some(x => patMatch(x, w) !== null)).join(' '); },
  async sort(s, auto) { return [...new Set(words(await this.expand(s, auto)))].sort().join(' '); },
  async strip(s, auto) { return words(await this.expand(s, auto)).join(' '); },
  async words(s, auto) { return String(words(await this.expand(s, auto)).length); },
  async word(s, auto) { const [n, t] = await args(this, s, auto, 2); return words(t)[+n - 1] || ''; },
  async firstword(s, auto) { return words(await this.expand(s, auto))[0] || ''; },
  async lastword(s, auto) { const w = words(await this.expand(s, auto)); return w[w.length - 1] || ''; },
  async notdir(s, auto) { return words(await this.expand(s, auto)).map(w => w.replace(/^.*\//, '')).join(' '); },
  async dir(s, auto) { return words(await this.expand(s, auto)).map(w => w.includes('/') ? w.replace(/[^/]*$/, '') : './').join(' '); },
  async basename(s, auto) { return words(await this.expand(s, auto)).map(w => w.replace(/\.[^./]*$/, '')).join(' '); },
  async suffix(s, auto) { return words(await this.expand(s, auto)).map(w => (/\.[^./]*$/.exec(w) || [''])[0]).join(' '); },
  async addprefix(s, auto) { const [p, t] = await args(this, s, auto, 2); return words(t).map(w => p + w).join(' '); },
  async addsuffix(s, auto) { const [p, t] = await args(this, s, auto, 2); return words(t).map(w => w + p).join(' '); },
  async abspath(s, auto) { return words(await this.expand(s, auto)).map(w => '/' + w.replace(/^\.?\//, '')).join(' '); },
  async realpath(s, auto) { return FUNCTIONS.abspath.call(this, s, auto); },
  async join(s, auto) { const [a, b] = await args(this, s, auto, 2); const x = words(a), y = words(b); return Array.from({length: Math.max(x.length, y.length)}, (_, i) => (x[i] || '') + (y[i] || '')).join(' '); },
  async wordlist(s, auto) { const p = await args(this, s, auto, 3); const l = words(p[2] || ''); return l.slice(Math.max(+p[0] - 1, 0), +p[1]).join(' '); },
  async flavor(s, auto) { const name = (await this.expand(s, auto)).trim(); const v = this.vars.get(name); return !v ? 'undefined' : v.flavor === 'simple' ? 'simple' : 'recursive'; },
  async eval(s, auto) { const text = await this.expand(s, auto); const f = this.file, l = this.line; await this.load(text, f); this.file = f; this.line = l; return ''; },
  async 'if'(s, auto) { const p = splitTop(s, '(', ')', 3); const c = (await this.expand(p[0], auto)).trim(); return c ? this.expand(p[1] || '', auto) : this.expand(p[2] || '', auto); },
  async or(s, auto) { for (const a of splitTop(s, '(', ')')) { const v = (await this.expand(a, auto)).trim(); if (v) return v; } return ''; },
  async and(s, auto) { let v = ''; for (const a of splitTop(s, '(', ')')) { v = (await this.expand(a, auto)).trim(); if (!v) return ''; } return v; },
  async foreach(s, auto) { const p = splitTop(s, '(', ')', 3); const name = (await this.expand(p[0], auto)).trim(); const list = words(await this.expand(p[1], auto)); const out = []; for (const w of list) out.push(await this.expand(p[2] || '', Object.assign({}, auto, {[name]: w}))); return out.join(' '); },
  async call(s, auto) { const p = await args(this, s, auto); const v = this.vars.get(p[0].trim()); if (!v) return ''; const a = {}; p.forEach((x, i) => { a[String(i)] = x; }); return this.expand(v.value, Object.assign({}, auto, a)); },
  async value(s, auto) { const v = this.vars.get((await this.expand(s, auto)).trim()); return v ? v.value : ''; },
  async origin(s, auto) { const v = this.vars.get((await this.expand(s, auto)).trim()); return v ? (v.origin === 'cmd' ? 'command line' : v.origin === 'default' ? 'default' : 'file') : 'undefined'; },
  async error(s, auto) { this.fail(await this.expand(s, auto)); },
  async warning(s, auto) { this.errFn(`${this.file}:${this.line}: ${await this.expand(s, auto)}\n`); return ''; },
  async info(s, auto) { this.outFn(await this.expand(s, auto) + '\n'); return ''; },
};

// ---- the command line -----------------------------------------------------------------------------------------------------------------------

async function run(opts) {
  const args = opts.args || [];
  const o = {files: opts.files, host: opts.host, out: opts.out, err: opts.err, defaultCC: opts.defaultCC, env: opts.env};
  const goals = [], assigns = []; let makefile = null;
  for (let i = 0; i < args.length; ++i) {
    const a = args[i];
    if (a === '-s' || a === '--silent' || a === '--quiet') o.silent = true;
    else if (a === '-n' || a === '--dry-run' || a === '--just-print') o.dry = true;
    else if (a === '-B' || a === '--always-make') o.always = true;
    else if (a === '-f' || a === '--file') makefile = args[++i];
    else if (/^-f./.test(a)) makefile = a.slice(2);
    else if (/^-[kiejC]/.test(a) || /^-[a-zA-Z]+$/.test(a) && 'kiej'.includes(a[1])) { if (a === '-C' || a === '-j') ++i; }
    else if (a.startsWith('-')) continue;
    else if (/^[A-Za-z_][\w.-]*=/.test(a)) assigns.push(a);
    else goals.push(a);
  }
  let dir = '';
  for (let i = 0; i < args.length; ++i) {
    if (args[i] === '-C' || args[i] === '--directory') dir = args[i + 1] || '';
    else if (/^--directory=/.test(args[i])) dir = args[i].slice(12);
    else if (/^-C./.test(args[i])) dir = args[i].slice(2);
  }
  dir = dir.replace(/\/+$/, '');
  const outer = opts.files;
  const say = opts.out || (() => {});
  const pj = n => { const out = []; for (const p of `${dir}/${n}`.split('/')) { if (p === '..') out.pop(); else if (p && p !== '.') out.push(p); } return out.join('/'); };
  const files = dir ? {exists: n => outer.exists(pj(n)), read: n => outer.read(pj(n)), bytes: n => outer.bytes ? outer.bytes(pj(n)) : null, write: (n, c) => outer.write(pj(n), c), remove: n => outer.remove(pj(n)),
                       list: () => outer.list().filter(n => n.startsWith(dir + '/')).map(n => n.slice(dir.length + 1))} : outer;
  if (dir && !outer.exists(dir)) { (opts.err || (() => {}))(`make: *** ${dir}: No such file or directory.  Stop.\n`); return 2; }
  o.files = files; o.cwd = [opts.baseCwd, dir].filter(Boolean).join('/'); o.depth = opts.depth || 0;
  if (dir && !o.silent) say(`make: Entering directory '${dir}'\n`);
  const eng = new Engine(o);
  try {
    const status = await runIn(eng, opts, args, assigns, goals, makefile, files);
    if (dir && !o.silent) say(`make: Leaving directory '${dir}'\n`);
    return status;
  } catch (e) {
    if (e instanceof MakeError) { (opts.err || (() => {}))(e.message + '\n'); return 2; }
    throw e;
  }
}
async function runIn(eng, opts, args, assigns, goals, makefile, files) {
  {
    for (const a of assigns) { const k = a.indexOf('='); const name = a.slice(0, k); eng.setVar(name, a.slice(k + 1), 'cmd'); eng.cmdVars.set(name, true); }
    if (makefile && !files.exists(makefile)) throw new MakeError(`make: ${makefile}: No such file or directory\nmake: *** No rule to make target '${makefile}'.  Stop.`);
    makefile = makefile || ['GNUmakefile', 'makefile', 'Makefile'].find(f => files.exists(f));
    if (!makefile) throw new MakeError('make: *** No targets specified and no makefile found.  Stop.');
    eng.setVar('MAKECMDGOALS', goals.join(' '), 'default', 'simple'); eng.setVar('MAKEFILE_LIST', ' ' + makefile, 'file', 'simple');
    await eng.load(files.read(makefile), makefile);
    const list = goals.length ? goals : eng.goal ? [eng.goal] : [];
    if (!list.length) throw new MakeError('make: *** No targets.  Stop.');
    for (const g of list) {
      const ran = eng.ran;
      await eng.update(g);
      if (eng.ran === ran && !eng.dry) {
        const hasRecipe = eng.findRules(g).some(r => r.recipe.length);
        (opts.out || (() => {}))(hasRecipe || eng.fs.exists(g) && !eng.phony.has(g) ? `make: '${g}' is up to date.\n` : `make: Nothing to be done for '${g}'.\n`);
      }
    }
    return 0;
  }
}

root.Make = {run, isCompiler};
if (typeof module !== 'undefined') module.exports = root.Make;
})(typeof self !== 'undefined' ? self : typeof globalThis !== 'undefined' ? globalThis : this);
