// cppservice.js: what the Monaco editor gives TypeScript, JSON and CSS (suggestions, hover, signature help, go to definition, references, rename,
// outline, folding, expand selection, links, code lenses, parameter name hints, quick fixes) for C and C++ in the playground.
//
// There is no language server here (clang runs as a compiler, not as clangd), so the project is indexed with a small scanner: it reads the
// declarations of the project's files (functions, classes, structs, unions, enums, namespaces, typedefs, macros, variables) with their comments,
// ignoring comments and strings. References and renames work on whole words in the code of the project. Quick fixes come from clang itself: the
// fix-it hints of its messages. This file has the scanner and the data (pure, also used by tests in Node); playground.js registers the providers.
'use strict';
(function (root) {

const C_KEYWORDS = ['auto', 'break', 'case', 'char', 'const', 'continue', 'default', 'do', 'double', 'else', 'enum', 'extern', 'float', 'for', 'goto', 'if',
  'inline', 'int', 'long', 'register', 'restrict', 'return', 'short', 'signed', 'sizeof', 'static', 'struct', 'switch', 'typedef', 'union', 'unsigned', 'void',
  'volatile', 'while', 'bool', 'true', 'false', 'nullptr', 'constexpr', 'typeof', 'static_assert', 'alignas', 'alignof', '_Atomic', '_Generic', '_Noreturn', 'thread_local'];
const CPP_KEYWORDS = [...new Set([...C_KEYWORDS, 'alignas', 'alignof', 'and', 'asm', 'catch', 'class', 'concept', 'const_cast', 'consteval', 'constinit', 'co_await',
  'co_return', 'co_yield', 'decltype', 'delete', 'dynamic_cast', 'explicit', 'export', 'final', 'friend', 'mutable', 'namespace', 'new', 'noexcept', 'operator', 'or',
  'override', 'private', 'protected', 'public', 'reinterpret_cast', 'requires', 'static_cast', 'template', 'this', 'throw', 'try', 'typeid', 'typename', 'using', 'virtual'])];
const NOT_NAMES = new Set([...CPP_KEYWORDS, 'if', 'while', 'for', 'switch', 'catch', 'return', 'sizeof', 'defined', 'else', 'do']);

// Monaco's SymbolKind and CompletionItemKind numbers
const SYMBOL = {Namespace: 2, Class: 4, Method: 5, Field: 7, Constructor: 8, Enum: 9, Interface: 10, Function: 11, Variable: 12, Constant: 13, EnumMember: 21, Struct: 22, TypeParameter: 25, Macro: 12};
const COMPLETION = {Method: 0, Function: 1, Constructor: 2, Field: 3, Variable: 4, Class: 5, Struct: 6, Interface: 7, Module: 8, Property: 9, Enum: 15, Keyword: 17, Snippet: 27, File: 20, Constant: 14, EnumMember: 16, TypeParameter: 24, Text: 18};

// ---- Comments and strings ---------------------------------------------------------------------------------

// The text with comments, strings and character literals replaced by spaces (new lines kept), so that positions stay the same.
function blank(text) {
  const out = text.split('');
  const n = text.length;
  let i = 0;
  const wipe = (from, to) => { for (let k = from; k < to; k++) if (out[k] !== '\n') out[k] = ' '; };
  while (i < n) {
    const c = text[i], d = text[i + 1];
    if (c === '/' && d === '/') { let e = i; while (e < n && !(text[e] === '\n' && text[e - 1] !== '\\')) e++; wipe(i, e); i = e; }
    else if (c === '/' && d === '*') { let e = text.indexOf('*/', i + 2); e = e < 0 ? n : e + 2; wipe(i, e); i = e; }
    else if (c === '"') {
      const prefix = /R$/.test(text.slice(Math.max(0, i - 3), i)) && /[^\w]R$|^R$|u8R$|[LuU]R$/.test(text.slice(Math.max(0, i - 3), i));
      if (prefix) {
        const m = /^"([^()\\ ]{0,16})\(/.exec(text.slice(i));
        if (m) { const close = ')' + m[1] + '"'; let e = text.indexOf(close, i + m[0].length); e = e < 0 ? n : e + close.length; wipe(i + 1, e - 1); i = e; continue; }
      }
      let e = i + 1;
      while (e < n && text[e] !== '"' && text[e] !== '\n') e += text[e] === '\\' ? 2 : 1;
      wipe(i + 1, Math.min(e, n)); i = e + 1;
    } else if (c === "'") {
      if (/[0-9][0-9a-fA-FxX'.]*$/.test(text.slice(Math.max(0, i - 24), i)) && /[0-9a-fA-F]/.test(d || '')) { i++; continue; }   // 1'000'000
      let e = i + 1;
      while (e < n && text[e] !== "'" && text[e] !== '\n') e += text[e] === '\\' ? 2 : 1;
      wipe(i + 1, Math.min(e, n)); i = e + 1;
    } else i++;
  }
  return out.join('');
}

// ---- The scanner ---------------------------------------------------------------------------------------------

function splitTop(text, separator = ',') {
  const parts = [];
  let depth = 0, start = 0;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '(' || c === '[' || c === '{' || c === '<') depth++;
    else if (c === ')' || c === ']' || c === '}' || c === '>') depth = Math.max(0, depth - (c === '>' && text[i - 1] === '-' ? 0 : 1));
    else if (c === separator && depth === 0) { parts.push(text.slice(start, i)); start = i + 1; }
  }
  parts.push(text.slice(start));
  return parts;
}

function parseParams(inner) {
  const text = inner.trim();
  if (text === '' || text === 'void') return [];
  return splitTop(text).map(part => {
    const p = part.trim();
    const noDefault = p.replace(/=[\s\S]*$/, '').replace(/\[[^\]]*\]\s*$/, '').trim();
    const m = /([A-Za-z_]\w*)\s*(?:\)\s*\([^)]*\))?$/.exec(noDefault);
    const name = p === '...' || !m || NOT_NAMES.has(m[1]) || /^(int|char|long|short|float|double|unsigned|signed|size_t|bool|void)$/.test(m[1]) || noDefault === m[1] ? '' : m[1];
    return {text: p.replace(/\s+/g, ' '), name};
  });
}

// What the scanner returns: {symbols (flat, with .children for the tree), includes, lineStarts, clean}
function scan(text, lang = 'cpp') {
  const clean = blank(text);
  const lineStarts = [0];
  for (let i = 0; i < text.length; i++) if (text[i] === '\n') lineStarts.push(i + 1);
  const where = offset => {
    let lo = 0, hi = lineStarts.length - 1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (lineStarts[mid] <= offset) lo = mid; else hi = mid - 1; }
    return {line: lo + 1, col: offset - lineStarts[lo] + 1};
  };
  const symbols = [], includes = [], roots = [];
  const scopes = [{kind: 'global', name: '', symbol: null}];
  const docAbove = line => {   // the comment right above a line
    const lines = text.split('\n');
    let l = line - 2;
    const found = [];
    if (l >= 0 && /\*\/\s*$/.test(lines[l])) {
      let s = l;
      while (s >= 0 && !/\/\*/.test(lines[s])) s--;
      for (let k = Math.max(s, 0); k <= l; k++) found.push(lines[k].replace(/^\s*\/\*+!?\s?|\s*\*+\/\s*$|^\s*\*\s?/g, '').trim());
      return found.filter(x => x !== '').join('\n');
    }
    while (l >= 0 && /^\s*\/\/\/?!?\s?/.test(lines[l])) { found.unshift(lines[l].replace(/^\s*\/\/\/?!?\s?/, '').trimEnd()); l--; }
    return found.join('\n');
  };
  const add = (kind, name, startOff, nameOff, extra = {}) => {
    const scope = scopes[scopes.length - 1];
    const start = where(startOff), nameAt = where(nameOff);
    const sym = {name, kind, line: start.line, col: start.col, nameLine: nameAt.line, nameCol: nameAt.col, endLine: start.line, endCol: start.col,
                 container: scope.symbol ? scope.symbol.qualified || scope.symbol.name : '', qualified: (scope.symbol ? (scope.symbol.qualified || scope.symbol.name) + '::' : '') + name,
                 children: [], doc: docAbove(start.line), ...extra};
    symbols.push(sym);
    (scope.symbol ? scope.symbol.children : roots).push(sym);
    return sym;
  };

  const declaration = (stmt, startOff, kindOfScope) => {
    let s = stmt;
    let off = startOff;
    const lead = s.length - s.trimStart().length;
    off += lead; s = s.trim();
    if (!s) return;
    s = s.replace(/^(?:template\s*<[^;{}]*>\s*)/, m => { off += m.length; return ''; });
    if (/^(using\s+namespace|using\s+[\w:]+\s*;?$|friend\b|static_assert\b|extern\s*$|asm\b|public\b|private\b|protected\b)/.test(s)) return;
    let m = /^using\s+([A-Za-z_]\w*)\s*=/.exec(s);
    if (m) { add(SYMBOL.Interface, m[1], off, off + s.indexOf(m[1], 5), {detail: s, decl: false, aliasOf: s.slice(s.indexOf('=') + 1).trim()}); return; }
    if (/^typedef\b/.test(s)) {
      const fp = /\(\s*\*\s*([A-Za-z_]\w*)\s*\)/.exec(s);
      const nm = fp ? fp[1] : /([A-Za-z_]\w*)\s*(?:\[[^\]]*\])*\s*$/.exec(s);
      if (nm) { const name = fp ? fp[1] : nm[1]; add(SYMBOL.Interface, name, off, off + s.lastIndexOf(name), {detail: s, decl: false}); }
      return;
    }
    // function or method declaration: ... name ( params ) qualifiers
    const fn = /^([\s\S]*?)((?:[A-Za-z_~]\w*\s*::\s*)*(?:~?[A-Za-z_]\w*|operator\s*(?:\(\s*\)|\[\s*\]|->\*?|[^\s\w(]+|\w+(?:\s*\*+)?)))\s*\(/.exec(s);
    if (fn && !NOT_NAMES.has(fn[2].replace(/\s+/g, '')) && !/=/.test(fn[1].replace(/\(.*$/, '')) ) {
      // find the matching close paren of the first "("
      const open = fn[0].length - 1;
      let depth = 0, close = -1;
      for (let i = open; i < s.length; i++) { if (s[i] === '(') depth++; else if (s[i] === ')') { depth--; if (depth === 0) { close = i; break; } } }
      const rest = close >= 0 ? s.slice(close + 1).trim() : '';
      if (close > 0 && /^(?:const\b|noexcept\b(?:\s*\([^)]*\))?|override\b|final\b|volatile\b|&&?|->[\s\S]*|=\s*(?:0|default|delete)\b|\s)*$/.test(rest) && !/^\s*\(/.test(rest)) {
        const qualified = fn[2].replace(/\s+/g, '');
        const name = qualified.split('::').pop();
        const container = qualified.includes('::') ? qualified.slice(0, qualified.lastIndexOf('::')) : '';
        const cls = scopes[scopes.length - 1];
        const inClass = cls.kind === 'class';
        const isCtor = (inClass && (name === cls.name || name === '~' + cls.name)) || (container && (name === container.split('::').pop() || name === '~' + container.split('::').pop()));
        const kind = isCtor ? SYMBOL.Constructor : (inClass || container ? SYMBOL.Method : SYMBOL.Function);
        const params = parseParams(s.slice(open + 1, close));
        const nameIndex = s.lastIndexOf(name, open);
        const sym = add(kind, name, off, off + (nameIndex >= 0 ? nameIndex : 0), {detail: s.replace(/\s+/g, ' ').replace(/\s*=\s*(0|default|delete)$/, ''), params, decl: true, returns: fn[1].replace(/\s+/g, ' ').trim()});
        if (container) { sym.container = container; sym.qualified = qualified; }
        return sym;
      }
    }
    // variable, field or constant
    if (kindOfScope === 'global' || kindOfScope === 'namespace' || kindOfScope === 'class') {
      const first = splitTop(s)[0].replace(/\{[\s\S]*$/, '').replace(/=[\s\S]*$/, '').replace(/\([\s\S]*$/, '').trim();
      const v = /^([\s\S]*?[\s*&>\]])([A-Za-z_]\w*)\s*(?:\[[^\]]*\]\s*)*$/.exec(first);
      if (v && v[1].trim() && !/^(return|goto|break|continue|case|delete|throw|new)\b/.test(v[1].trim())) {
        const afterStar = v[1].includes('*') ? v[1].slice(v[1].lastIndexOf('*')) : v[1];   // (const char* p is a pointer to a constant, not a constant)
        const isConst = /\bconst(expr)?\b/.test(afterStar) && /[=({]/.test(s);
        const kind = kindOfScope === 'class' ? SYMBOL.Field : isConst ? SYMBOL.Constant : SYMBOL.Variable;
        add(kind, v[2], off, off + first.lastIndexOf(v[2]), {detail: s.replace(/\s+/g, ' '), decl: !/\bextern\b/.test(s) ? false : true, typeText: v[1].replace(/\s+/g, ' ').trim()});
      }
    }
  };

  const n = clean.length;
  let stmtStart = 0, paren = 0;
  for (let i = 0; i < n; i++) {
    const c = clean[i];
    if (c === '#' && /^[ \t]*$/.test(clean.slice(lineStarts[where(i).line - 1], i))) {
      let e = i;
      while (e < n && !(clean[e] === '\n' && clean[e - 1] !== '\\')) e++;
      const directive = text.slice(i, e);
      const cleanDirective = clean.slice(i, e);
      let m = /^#\s*include\s*(["<])([^">]+)[">]/.exec(directive);
      if (m) {
        const at = where(i + directive.indexOf(m[2]));
        includes.push({name: m[2], quoted: m[1] === '"', line: at.line, col: at.col, endCol: at.col + m[2].length});
      }
      m = /^#\s*define\s+([A-Za-z_]\w*)(\([^)]*\))?\s*([\s\S]*)$/.exec(cleanDirective);
      if (m) {
        const sym = add(SYMBOL.Constant, m[1], i, i + cleanDirective.indexOf(m[1], 7), {detail: '#define ' + m[1] + (m[2] || '') + (text.slice(i, e).replace(/^#\s*define\s+[A-Za-z_]\w*(\([^)]*\))?\s*/, '') ? ' ' + text.slice(i, e).replace(/^#\s*define\s+[A-Za-z_]\w*(\([^)]*\))?\s*/, '').replace(/\\\n\s*/g, ' ').trim() : ''), macro: true, decl: false, params: m[2] ? parseParams(m[2].slice(1, -1)) : undefined});
        const end = where(e);
        sym.endLine = end.line; sym.endCol = end.col;
      }
      i = e;
      stmtStart = e + 1;
      continue;
    }
    if (c === '(') { paren++; continue; }
    if (c === ')') { paren = Math.max(0, paren - 1); continue; }
    if (paren > 0) continue;
    const scope = scopes[scopes.length - 1];
    const inCode = scope.kind === 'function' || scope.kind === 'block';
    if (c === '{') {
      const headerRaw = clean.slice(stmtStart, i);
      const header = headerRaw.trim();
      if (inCode || scope.kind === 'init') { scopes.push({kind: scope.kind === 'init' ? 'init' : 'block', name: '', symbol: null}); stmtStart = i + 1; continue; }
      let m;
      if (/^extern\s*(?:"[^"]*")?\s*$/.test(header)) scopes.push({kind: scope.kind, name: scope.name, symbol: scope.symbol, transparent: true});
      else if ((m = /^(?:inline\s+)?namespace\s*((?:[A-Za-z_]\w*\s*::\s*)*[A-Za-z_]\w*)?\s*$/.exec(header.replace(/\[\[[^\]]*\]\]/g, '')))) {
        const name = (m[1] || '(anonymous)').replace(/\s+/g, '');
        const sym = add(SYMBOL.Namespace, name, stmtStart + headerRaw.indexOf(header), i - header.length + header.lastIndexOf(name) >= 0 ? stmtStart + headerRaw.indexOf(header) + header.lastIndexOf(name) : stmtStart, {detail: 'namespace ' + name, decl: false});
        scopes.push({kind: 'namespace', name, symbol: sym});
      } else if ((m = /^(?:template\s*<[\s\S]*?>\s*)?(?:typedef\s+)?(class|struct|union)\s+(?:alignas\s*\([^)]*\)\s*)?(?:\[\[[^\]]*\]\]\s*)?([A-Za-z_]\w*)?\s*(?:final\s*)?(?::[^{]*)?$/.exec(header))) {
        const name = m[2] || '(anonymous)';
        const nameIndex = m[2] ? headerRaw.search(new RegExp('\\b' + m[2] + '\\b')) : headerRaw.indexOf(header);
        const sym = add(m[1] === 'union' ? SYMBOL.Struct : m[1] === 'struct' ? SYMBOL.Struct : SYMBOL.Class, name, stmtStart + headerRaw.indexOf(header), stmtStart + Math.max(0, nameIndex),
                        {detail: m[1] + ' ' + name, decl: false, typeKind: m[1]});
        scopes.push({kind: 'class', name, symbol: sym, defaultPublic: m[1] !== 'class'});
      } else if ((m = /^(?:typedef\s+)?enum\s*(?:class|struct)?\s*([A-Za-z_]\w*)?\s*(?::[^{]*)?$/.exec(header))) {
        const name = m[1] || '(anonymous)';
        const nameIndex = m[1] ? headerRaw.search(new RegExp('\\b' + m[1] + '\\b')) : headerRaw.indexOf(header);
        const sym = add(SYMBOL.Enum, name, stmtStart + headerRaw.indexOf(header), stmtStart + Math.max(0, nameIndex), {detail: header.replace(/\s+/g, ' '), decl: false});
        scopes.push({kind: 'enum', name, symbol: sym, enumStart: i + 1});
      } else if (/=\s*$/.test(header) || /^[\s\S]*[\]\w>]\s*$/.test(header) && /=/.test(header)) {
        scopes.push({kind: 'init', name: '', symbol: null, resume: stmtStart});
      } else {
        // a function definition
        let h = header.replace(/\)\s*(?:const\s*)?(?:noexcept\s*)?(?:override\s*)?(?:final\s*)?:(?!:)[\s\S]*$/, ')');   // constructor initialisers
        const sym = declaration(h, stmtStart + (headerRaw.length - headerRaw.trimStart().length), scope.kind);
        if (sym && sym.kind !== SYMBOL.Variable && sym.kind !== SYMBOL.Constant && sym.kind !== SYMBOL.Field) { sym.decl = false; scopes.push({kind: 'function', name: sym.name, symbol: sym}); }
        else scopes.push({kind: 'block', name: '', symbol: null});
      }
      stmtStart = i + 1;
      continue;
    }
    if (c === '}') {
      const popped = scopes.length > 1 ? scopes.pop() : null;
      if (popped && popped.symbol && !popped.transparent) { const end = where(i + 1); popped.symbol.endLine = end.line; popped.symbol.endCol = end.col; }
      if (popped && popped.kind === 'enum') {
        for (const item of splitTop(clean.slice(popped.enumStart, i))) {
          const m = /^\s*([A-Za-z_]\w*)/.exec(item);
          if (m) {
            const at = popped.enumStart + clean.slice(popped.enumStart, i).indexOf(item) + item.indexOf(m[1]);
            const savedScopes = scopes.length;
            scopes.push(popped);
            add(SYMBOL.EnumMember, m[1], at, at, {detail: item.replace(/\s+/g, ' ').trim(), decl: false, enumerator: true});
            scopes.length = savedScopes;
          }
        }
      }
      stmtStart = popped && popped.kind === 'init' ? popped.resume : i + 1;
      continue;
    }
    if (c === ';') {
      if (!inCode && scope.kind !== 'init' && scope.kind !== 'enum') declaration(clean.slice(stmtStart, i), stmtStart, scope.kind);
      stmtStart = i + 1;
      continue;
    }
    if (c === ':' && clean[i + 1] !== ':' && clean[i - 1] !== ':' && scope.kind === 'class' && /^\s*(public|private|protected)\s*$/.test(clean.slice(stmtStart, i))) stmtStart = i + 1;
  }
  return {symbols, roots, includes, lineStarts, clean, text, where};
}

// ---- Looking things up --------------------------------------------------------------------------------------

// The identifier at (line, col): {word, startCol, endCol} or null
function wordAt(lineText, col) {
  const re = /[A-Za-z_]\w*/g;
  let m;
  while ((m = re.exec(lineText))) if (col >= m.index + 1 && col <= m.index + 1 + m[0].length) return {word: m[0], startCol: m.index + 1, endCol: m.index + 1 + m[0].length};
  return null;
}

// Every use of the word in the code (not in comments or strings): [{line, col}]
function occurrences(index, word) {
  const out = [];
  const re = new RegExp('(?<![\\w])' + word.replace(/[$]/g, '\\$') + '(?![\\w])', 'g');
  let m;
  while ((m = re.exec(index.clean))) { const at = index.where(m.index); out.push({line: at.line, col: at.col, length: word.length}); }
  return out;
}

function findSymbols(indexes, name) {   // indexes: Map path -> scan result
  const out = [];
  for (const [path, index] of indexes) for (const s of index.symbols) if (s.name === name && !s.enumerator || (s.enumerator && s.name === name)) out.push({path, symbol: s});
  return out;
}

// Where in a call is the cursor? {name, active} for "foo(a, b|" or null. |before| is the code (comments and strings blanked) before the cursor.
function callAt(before) {
  let depth = 0, commas = 0;
  for (let i = before.length - 1; i >= 0; i--) {
    const c = before[i];
    if (c === ')' || c === ']' || c === '}') depth++;
    else if (c === '(' || c === '[' || c === '{') {
      if (depth === 0) {
        if (c !== '(') return null;
        const m = /([A-Za-z_]\w*)\s*$/.exec(before.slice(0, i));
        return m && !NOT_NAMES.has(m[1]) ? {name: m[1], active: commas, open: i} : null;
      }
      depth--;
    } else if (c === ',' && depth === 0) commas++;
    else if (c === ';' && depth === 0) return null;
  }
  return null;
}

// The calls of project functions in a range of lines, with the offsets of their arguments: [{name, args: [{start, end, text}]}]
function callsIn(index, fromLine, toLine) {
  const calls = [];
  const from = index.lineStarts[Math.max(0, fromLine - 1)] || 0;
  const to = toLine < index.lineStarts.length ? index.lineStarts[toLine] : index.clean.length;
  const re = /([A-Za-z_]\w*)\s*\(/g;
  re.lastIndex = from;
  let m;
  while ((m = re.exec(index.clean)) && m.index < to) {
    if (NOT_NAMES.has(m[1])) continue;
    const open = m.index + m[0].length - 1;
    let depth = 0, close = -1;
    for (let k = open; k < index.clean.length; k++) { const ch = index.clean[k]; if (ch === '(') depth++; else if (ch === ')') { depth--; if (depth === 0) { close = k; break; } } }
    if (close < 0) continue;
    const args = [];
    let start = open + 1;
    for (const part of splitTop(index.clean.slice(open + 1, close))) {
      const lead = part.length - part.trimStart().length;
      args.push({start: start + lead, end: start + part.length, text: part.trim()});
      start += part.length + 1;
    }
    if (args.length === 1 && args[0].text === '') args.length = 0;
    calls.push({name: m[1], nameOffset: m.index, args});
  }
  return calls;
}

// ---- Data: snippets, headers, library names ------------------------------------------------------------------

const SNIPPETS = [
  ['main', 'int main(int argc, char** argv) {\n\t${0}\n\treturn 0;\n}', 'main function'],
  ['for', 'for (int ${1:i} = 0; ${1:i} < ${2:n}; ${1:i}++) {\n\t${0}\n}', 'for loop'],
  ['forr', 'for (${1:auto&} ${2:item} : ${3:items}) {\n\t${0}\n}', 'range-based for loop (C++)', 'cpp'],
  ['while', 'while (${1:condition}) {\n\t${0}\n}', 'while loop'],
  ['do', 'do {\n\t${0}\n} while (${1:condition});', 'do while loop'],
  ['if', 'if (${1:condition}) {\n\t${0}\n}', 'if statement'],
  ['ife', 'if (${1:condition}) {\n\t${2}\n} else {\n\t${0}\n}', 'if else statement'],
  ['switch', 'switch (${1:value}) {\n\tcase ${2:0}:\n\t\t${0}\n\t\tbreak;\n\tdefault:\n\t\tbreak;\n}', 'switch statement'],
  ['struct', 'struct ${1:Name} {\n\t${0}\n};', 'struct'],
  ['class', 'class ${1:Name} {\npublic:\n\t${1:Name}();\n\t~${1:Name}();\n\n${0}\n};', 'class (C++)', 'cpp'],
  ['enum', 'enum ${1:Name} {\n\t${0}\n};', 'enum'],
  ['typedef', 'typedef ${1:int} ${2:Name};', 'typedef'],
  ['ifndef', '#ifndef ${1:HEADER_H}\n#define ${1:HEADER_H}\n\n${0}\n\n#endif', 'include guard'],
  ['inline', 'static inline ${1:int} ${2:name}(${3}) {\n\t${0}\n}', 'static inline function'],
  ['try', 'try {\n\t${1}\n} catch (const std::exception& ${2:e}) {\n\t${0}\n}', 'try catch (C++)', 'cpp'],
  ['lambda', '[${1}](${2}) {\n\t${0}\n}', 'lambda (C++)', 'cpp'],
  ['printf', 'printf("${1:%d}\\n"${2});', 'printf'],
  ['cout', 'std::cout << ${1} << "\\n";', 'std::cout (C++)', 'cpp'],
  ['#inc', '#include <${1:stdio.h}>', 'include a system header'],
  ['#incl', '#include "${1:file.h}"', 'include a project header'],
];

const C_HEADERS = ['assert.h', 'complex.h', 'ctype.h', 'errno.h', 'fenv.h', 'float.h', 'inttypes.h', 'iso646.h', 'limits.h', 'locale.h', 'math.h', 'setjmp.h', 'signal.h',
  'stdalign.h', 'stdarg.h', 'stdatomic.h', 'stdbool.h', 'stddef.h', 'stdint.h', 'stdio.h', 'stdlib.h', 'stdnoreturn.h', 'string.h', 'tgmath.h', 'time.h', 'uchar.h', 'wchar.h',
  'wctype.h', 'unistd.h', 'fcntl.h', 'dirent.h', 'sys/stat.h', 'sys/types.h', 'sys/time.h', 'SDL3/SDL.h', 'SDL3/SDL_main.h'];
const CPP_HEADERS = ['algorithm', 'any', 'array', 'atomic', 'bit', 'bitset', 'cassert', 'cctype', 'cerrno', 'chrono', 'cmath', 'complex', 'concepts', 'cstddef', 'cstdint',
  'cstdio', 'cstdlib', 'cstring', 'ctime', 'deque', 'exception', 'expected', 'filesystem', 'format', 'forward_list', 'fstream', 'functional', 'future', 'initializer_list',
  'iomanip', 'ios', 'iostream', 'istream', 'iterator', 'limits', 'list', 'locale', 'map', 'memory', 'mutex', 'new', 'numeric', 'optional', 'ostream', 'queue', 'random', 'ranges',
  'regex', 'set', 'span', 'sstream', 'stack', 'stdexcept', 'streambuf', 'string', 'string_view', 'system_error', 'thread', 'tuple', 'type_traits', 'typeindex', 'typeinfo',
  'unordered_map', 'unordered_set', 'utility', 'valarray', 'variant', 'vector', 'version'];

// [name, signature, description, header]
const LIBRARY = [
  ['printf', 'int printf(const char* format, ...)', 'Writes formatted text to standard output.', 'stdio.h'],
  ['fprintf', 'int fprintf(FILE* stream, const char* format, ...)', 'Writes formatted text to a stream.', 'stdio.h'],
  ['sprintf', 'int sprintf(char* buffer, const char* format, ...)', 'Writes formatted text into a buffer (no size check).', 'stdio.h'],
  ['snprintf', 'int snprintf(char* buffer, size_t size, const char* format, ...)', 'Writes formatted text into a buffer of the given size.', 'stdio.h'],
  ['scanf', 'int scanf(const char* format, ...)', 'Reads formatted input from standard input.', 'stdio.h'],
  ['puts', 'int puts(const char* text)', 'Writes a string and a new line to standard output.', 'stdio.h'],
  ['putchar', 'int putchar(int c)', 'Writes one character to standard output.', 'stdio.h'],
  ['getchar', 'int getchar(void)', 'Reads one character from standard input.', 'stdio.h'],
  ['fgets', 'char* fgets(char* buffer, int size, FILE* stream)', 'Reads a line from a stream.', 'stdio.h'],
  ['fopen', 'FILE* fopen(const char* path, const char* mode)', 'Opens a file.', 'stdio.h'],
  ['fclose', 'int fclose(FILE* stream)', 'Closes a file.', 'stdio.h'],
  ['fread', 'size_t fread(void* buffer, size_t size, size_t count, FILE* stream)', 'Reads blocks from a file.', 'stdio.h'],
  ['fwrite', 'size_t fwrite(const void* buffer, size_t size, size_t count, FILE* stream)', 'Writes blocks to a file.', 'stdio.h'],
  ['fflush', 'int fflush(FILE* stream)', 'Writes out what is buffered.', 'stdio.h'],
  ['malloc', 'void* malloc(size_t size)', 'Allocates memory.', 'stdlib.h'],
  ['calloc', 'void* calloc(size_t count, size_t size)', 'Allocates zeroed memory.', 'stdlib.h'],
  ['realloc', 'void* realloc(void* pointer, size_t size)', 'Changes the size of allocated memory.', 'stdlib.h'],
  ['free', 'void free(void* pointer)', 'Frees allocated memory.', 'stdlib.h'],
  ['exit', 'void exit(int status)', 'Ends the program.', 'stdlib.h'],
  ['abort', 'void abort(void)', 'Ends the program abnormally.', 'stdlib.h'],
  ['atoi', 'int atoi(const char* text)', 'Converts a string to an int.', 'stdlib.h'],
  ['strtol', 'long strtol(const char* text, char** end, int base)', 'Converts a string to a long.', 'stdlib.h'],
  ['rand', 'int rand(void)', 'A pseudo-random number.', 'stdlib.h'],
  ['srand', 'void srand(unsigned int seed)', 'Seeds rand().', 'stdlib.h'],
  ['qsort', 'void qsort(void* base, size_t count, size_t size, int (*compare)(const void*, const void*))', 'Sorts an array.', 'stdlib.h'],
  ['getenv', 'char* getenv(const char* name)', 'Reads an environment variable.', 'stdlib.h'],
  ['strlen', 'size_t strlen(const char* text)', 'The length of a string.', 'string.h'],
  ['strcpy', 'char* strcpy(char* to, const char* from)', 'Copies a string (no size check).', 'string.h'],
  ['strncpy', 'char* strncpy(char* to, const char* from, size_t count)', 'Copies at most count characters.', 'string.h'],
  ['strcat', 'char* strcat(char* to, const char* from)', 'Appends a string.', 'string.h'],
  ['strcmp', 'int strcmp(const char* a, const char* b)', 'Compares two strings.', 'string.h'],
  ['strncmp', 'int strncmp(const char* a, const char* b, size_t count)', 'Compares at most count characters.', 'string.h'],
  ['strchr', 'char* strchr(const char* text, int c)', 'Finds a character in a string.', 'string.h'],
  ['strstr', 'char* strstr(const char* text, const char* part)', 'Finds a string in a string.', 'string.h'],
  ['memcpy', 'void* memcpy(void* to, const void* from, size_t count)', 'Copies memory.', 'string.h'],
  ['memmove', 'void* memmove(void* to, const void* from, size_t count)', 'Copies memory that may overlap.', 'string.h'],
  ['memset', 'void* memset(void* pointer, int value, size_t count)', 'Fills memory.', 'string.h'],
  ['memcmp', 'int memcmp(const void* a, const void* b, size_t count)', 'Compares memory.', 'string.h'],
  ['sqrt', 'double sqrt(double x)', 'Square root.', 'math.h'],
  ['pow', 'double pow(double base, double exponent)', 'Power.', 'math.h'],
  ['sin', 'double sin(double x)', 'Sine (radians).', 'math.h'],
  ['cos', 'double cos(double x)', 'Cosine (radians).', 'math.h'],
  ['fabs', 'double fabs(double x)', 'Absolute value.', 'math.h'],
  ['floor', 'double floor(double x)', 'Rounds down.', 'math.h'],
  ['ceil', 'double ceil(double x)', 'Rounds up.', 'math.h'],
  ['time', 'time_t time(time_t* out)', 'The current time.', 'time.h'],
  ['clock', 'clock_t clock(void)', 'Processor time used.', 'time.h'],
  ['assert', 'void assert(scalar expression)', 'Ends the program with a message when the expression is false.', 'assert.h'],
  ['isalpha', 'int isalpha(int c)', 'Is it a letter?', 'ctype.h'],
  ['isdigit', 'int isdigit(int c)', 'Is it a digit?', 'ctype.h'],
  ['toupper', 'int toupper(int c)', 'To upper case.', 'ctype.h'],
  ['tolower', 'int tolower(int c)', 'To lower case.', 'ctype.h'],
];
const STD_NAMES = [
  ['std::vector', 'template<class T> class vector', 'A resizable array.', 'vector'], ['std::string', 'class string', 'A string of characters.', 'string'],
  ['std::string_view', 'class string_view', 'A view of a string.', 'string_view'], ['std::map', 'template<class K, class V> class map', 'A sorted map.', 'map'],
  ['std::unordered_map', 'template<class K, class V> class unordered_map', 'A hash map.', 'unordered_map'], ['std::set', 'template<class T> class set', 'A sorted set.', 'set'],
  ['std::unordered_set', 'template<class T> class unordered_set', 'A hash set.', 'unordered_set'], ['std::array', 'template<class T, size_t N> struct array', 'A fixed-size array.', 'array'],
  ['std::pair', 'template<class A, class B> struct pair', 'Two values.', 'utility'], ['std::tuple', 'template<class... T> class tuple', 'Several values.', 'tuple'],
  ['std::optional', 'template<class T> class optional', 'A value that may be missing.', 'optional'], ['std::variant', 'template<class... T> class variant', 'One of several types.', 'variant'],
  ['std::expected', 'template<class T, class E> class expected', 'A value or an error.', 'expected'], ['std::unique_ptr', 'template<class T> class unique_ptr', 'An owning pointer.', 'memory'],
  ['std::shared_ptr', 'template<class T> class shared_ptr', 'A shared owning pointer.', 'memory'], ['std::make_unique', 'unique_ptr<T> make_unique<T>(args...)', 'Makes a unique_ptr.', 'memory'],
  ['std::make_shared', 'shared_ptr<T> make_shared<T>(args...)', 'Makes a shared_ptr.', 'memory'], ['std::cout', 'ostream cout', 'Standard output stream.', 'iostream'],
  ['std::cin', 'istream cin', 'Standard input stream.', 'iostream'], ['std::cerr', 'ostream cerr', 'Standard error stream.', 'iostream'], ['std::endl', 'ostream& endl(ostream&)', 'New line and flush.', 'ostream'],
  ['std::sort', 'void sort(first, last [, compare])', 'Sorts a range.', 'algorithm'], ['std::find', 'iterator find(first, last, value)', 'Finds a value in a range.', 'algorithm'],
  ['std::min', 'const T& min(const T& a, const T& b)', 'The smaller.', 'algorithm'], ['std::max', 'const T& max(const T& a, const T& b)', 'The larger.', 'algorithm'],
  ['std::move', 'T&& move(T& value)', 'Casts to an rvalue.', 'utility'], ['std::swap', 'void swap(T& a, T& b)', 'Swaps two values.', 'utility'],
  ['std::to_string', 'string to_string(value)', 'A number as a string.', 'string'], ['std::format', 'string format(format_string, args...)', 'Formats text.', 'format'],
  ['std::thread', 'class thread', 'A thread (not available in the playground).', 'thread'], ['std::runtime_error', 'class runtime_error', 'An exception with a message.', 'stdexcept'],
  ['std::exception', 'class exception', 'The base of the standard exceptions.', 'exception'], ['std::function', 'template<class F> class function', 'A callable.', 'functional'],
  ['std::views', 'namespace views', 'Range views.', 'ranges'], ['std::ranges', 'namespace ranges', 'Ranges.', 'ranges'],
];

// ---- What clang says -----------------------------------------------------------------------------------------
// clang -cc1 -code-completion-at=file:line:col prints the completions at a position ("COMPLETION: name : [#int#]name(<#int a#>)") and, after an
// open parenthesis or a comma, the overloads of the function being called ("OVERLOAD: [#int#]add(<#int a#>, int b)"). The markup: [#x#] is the
// result type, <#x#> a parameter to fill in (the one being typed, in OVERLOAD), {#x#} optional text, [# x#] more information (const).

function chunkTokens(text) {
  const out = [];
  const re = /\[#([\s\S]*?)#\]|<#([\s\S]*?)#>|\{#([\s\S]*?)#\}|([^\[<{]+|[\[<{])/g;
  let m;
  while ((m = re.exec(text))) {
    if (m[1] !== undefined) out.push({kind: m[1].startsWith(' ') ? 'info' : 'result', text: m[1]});
    else if (m[2] !== undefined) out.push({kind: 'placeholder', text: m[2]});
    else if (m[3] !== undefined) out.push({kind: 'optional', text: m[3]});
    else out.push({kind: 'text', text: m[4]});
  }
  return out;
}

// The default text of a parameter placeholder: its name when it has one ("const int &x" -> x), else the type.
function placeholderName(text) {
  const m = /^(.*[\s*&])([A-Za-z_]\w*)(?:\[\d*\])?$/.exec(text.trim());
  return m && !/^(?:int|char|long|short|double|float|unsigned|signed|bool|void|auto|size_t)$/.test(m[2]) && /\w/.test(m[1]) ? m[2] : text.trim();
}
// One COMPLETION line: {label, resultType, signature, snippet, kind: 'function'|'variable'|'type'|'scope', brief}
function parseCompletionLine(line) {
  const m = /^COMPLETION: (.+?) : ([\s\S]*)$/.exec(line);
  if (!m) return null;
  let rest = m[2], brief = '';
  const cut = (() => { let depth = 0; for (let i = 0; i < rest.length - 2; i++) { if (rest.startsWith('<#', i) || rest.startsWith('[#', i) || rest.startsWith('{#', i)) depth++; else if (rest.startsWith('#>', i) || rest.startsWith('#]', i) || rest.startsWith('#}', i)) depth--; else if (depth === 0 && rest.startsWith(' : ', i)) return i; } return -1; })();
  if (cut >= 0) { brief = rest.slice(cut + 3).trim(); rest = rest.slice(0, cut); }
  const tokens = chunkTokens(rest);
  const result = tokens.find(t => t.kind === 'result');
  let signature = '', snippet = '', n = 0;
  for (const t of tokens) {
    if (t.kind === 'result') continue;
    signature += t.text;
    if (t.kind === 'placeholder') snippet += `\${${++n}:${placeholderName(t.text).replace(/[$}\\]/g, '\\$&')}}`;
    else if (t.kind === 'optional') continue;
    else snippet += t.text.replace(/[$}\\]/g, '\\$&');
  }
  const plain = tokens.filter(t => t.kind === 'text' || t.kind === 'placeholder').map(t => t.text).join('');
  const kind = /::$/.test(plain.trim()) ? 'scope' : /\(/.test(plain) ? 'function' : result ? 'variable' : 'type';
  return {label: m[1], resultType: result ? result.text : '', signature: signature.trim(), snippet, kind, brief};
}
function parseCompletions(log) {
  const out = [], seen = new Set();
  for (const line of log.split('\n')) {
    if (!line.startsWith('COMPLETION: ')) continue;
    const item = parseCompletionLine(line);
    if (!item || item.kind === 'scope') continue;
    const key = item.label + '|' + item.signature;
    if (!seen.has(key)) { seen.add(key); out.push(item); }
  }
  return out;
}
// The overloads at a call: [{resultType, name, params: [text], label}]
function parseOverloads(log) {
  const out = [], seen = new Set();
  for (const line of log.split('\n')) {
    const m = /^OVERLOAD: ([\s\S]*)$/.exec(line);
    if (!m) continue;
    const tokens = chunkTokens(m[1]);
    const result = tokens.find(t => t.kind === 'result');
    const flat = tokens.filter(t => t.kind !== 'result' && t.kind !== 'info').map(t => t.text).join('');
    const open = flat.indexOf('(');
    const close = flat.lastIndexOf(')');
    if (open < 0 || close < open) continue;
    const params = splitTop(flat.slice(open + 1, close)).map(p => p.trim()).filter(p => p !== '');
    const name = flat.slice(0, open).trim();
    const tail = tokens.filter(t => t.kind === 'info').map(t => t.text).join('');
    const label = `${result ? result.text + ' ' : ''}${name}(${params.join(', ')})${tail}`;
    if (!seen.has(label)) { seen.add(label); out.push({resultType: result ? result.text : '', name, params, label}); }
  }
  return out;
}

// Types through error messages. For each question, a statement of its own is put into the code where the expression is in scope:
//   { __typeof__(EXPR) *__vibe_pN = 0; (void)(*__vibe_pN).__vibe; }
// and the message about it ("no member named '__vibe' in 'std::vector<int>'", "member reference base type 'typeof (n)' (aka 'unsigned long')") has the type.
function probeSite(clean, start) {
  let depth = 0, open = -1;
  for (let i = start - 1; i >= 0; i--) {
    const c = clean[i];
    if (c === ')') depth++;
    else if (c === '(') { if (depth === 0) { open = i; break; } depth--; }
    else if ((c === ';' || c === '{' || c === '}') && depth === 0) break;
  }
  // inside the parentheses of for, if, while, switch: the body sees what the header declares
  const control = open >= 0 && /\b(?:for|if|while|switch|catch)\s*$/.test(clean.slice(Math.max(0, open - 12), open));
  if (open >= 0 && !control) {   // a call: look further out for the statement
    let d = 0;
    for (let i = open - 1; i >= 0; i--) { const c = clean[i]; if (c === ')') d++; else if (c === '(') { if (d === 0) { open = i; } else d--; } else if ((c === ';' || c === '{' || c === '}') && d === 0) break; }
    if (open >= 0 && !/\b(?:for|if|while|switch|catch)\s*$/.test(clean.slice(Math.max(0, open - 12), open))) open = -1;
  }
  if (open >= 0) {
    let d = 0, close = -1;
    for (let i = open; i < clean.length; i++) { if (clean[i] === '(') d++; else if (clean[i] === ')') { d--; if (d === 0) { close = i; break; } } }
    const m = close >= 0 ? /^\s*\{/.exec(clean.slice(close + 1)) : null;
    return m ? close + 1 + m[0].length : -1;
  }
  let d = 0;
  for (let i = start; i < clean.length; i++) {
    const c = clean[i];
    if (c === '(' || c === '[') d++;
    else if (c === ')' || c === ']') d--;
    else if (c === '{') {   // a brace initialiser (v = {1, 2}) is part of the statement; a body is not
      if (d <= 0 && (/(?:\)|\b(?:const|noexcept|override|final|else|do|try)|=\s*)\s*$/.test(clean.slice(Math.max(0, start), i)) && !/=\s*$/.test(clean.slice(Math.max(0, start), i)) || /^\s*\{/.test(clean.slice(i)) && d <= 0 && /(?:\)|\bconst|\bnoexcept|\belse|\bdo)\s*$/.test(clean.slice(Math.max(0, start), i)))) return -1;
      d++;
    }
    else if (c === '}') { d--; if (d < 0) return -1; }
    else if (c === ';' && d <= 0) return i + 1;
  }
  return -1;
}
// The expression the identifier at [start, end) is the end of: v.size, c.value, std::cout, add(1, 2) ...
function expressionAt(clean, start, end) {
  let s = start;
  for (;;) {
    const m = /(?:\.|->|::)\s*$/.exec(clean.slice(Math.max(0, s - 6), s));
    if (!m) break;
    let k = s - m[0].length;
    while (k > 0 && /\s/.test(clean[k - 1])) k--;
    let b = k;
    if (clean[b - 1] === ')') { let d = 0; for (let i = b - 1; i >= 0; i--) { if (clean[i] === ')') d++; else if (clean[i] === '(') { d--; if (d === 0) { b = i; break; } } } }
    else if (clean[b - 1] === ']') { let d = 0; for (let i = b - 1; i >= 0; i--) { if (clean[i] === ']') d++; else if (clean[i] === '[') { d--; if (d === 0) { b = i; break; } } } }
    while (b > 0 && /[\w]/.test(clean[b - 1])) b--;
    if (b === k && !/[\w)\]]/.test(clean[k - 1] || '')) break;
    s = b;
  }
  let e = end;
  const after = /^\s*\(/.exec(clean.slice(e));
  if (after) {
    let d = 0, close = -1;
    for (let i = e + after[0].length - 1; i < clean.length; i++) { if (clean[i] === '(') d++; else if (clean[i] === ')') { d--; if (d === 0) { close = i; break; } } }
    if (close >= 0) e = close + 1;
  }
  return {start: s, end: e, expr: clean.slice(s, e).replace(/\s+/g, ' ').trim(), call: !!after};
}

// text, wants [{id, at (offset to insert at), expr}] -> {text, probes: [{id, line}]}
function buildProbes(text, wants) {
  const lineOf = off => { let n = 1; for (let i = 0; i < off && i < text.length; i++) if (text[i] === '\n') n++; return n; };
  const sorted = [...wants].sort((a, b) => a.at - b.at);
  let out = '', last = 0, added = 0;
  const probes = [];
  for (const w of sorted) {
    out += text.slice(last, w.at);
    const n = probes.length;
    out += `\n{ __typeof__(${w.expr}) *__vibe_p${n} = 0; (void)(*__vibe_p${n}).__vibe; }\n`;
    probes.push({id: w.id, line: lineOf(w.at) + added + 1});
    added += 2;
    last = w.at;
  }
  out += text.slice(last);
  return {text: out, probes};
}
function cleanType(t) {
  return t.replace(/std::__1::/g, 'std::').replace(/\btypeof \(([\s\S]*)\)$/, '$1').replace(/\s+/g, ' ').trim();
}
// log -> Map id -> type (only the questions that were answered)
function parseProbeResults(log, probes) {
  const byLine = new Map(probes.map(p => [p.line, p.id]));
  const out = new Map();
  for (const line of log.split('\n')) {
    const m = /^[^\s:][^:\n]*:(\d+):\d+: error: ([\s\S]*)$/.exec(line);
    if (!m || !byLine.has(+m[1])) continue;
    const msg = m[2];
    let t = null, x;
    if ((x = /no member named '__vibe' in '([\s\S]+?)'$/.exec(msg))) t = x[1];
    else if ((x = /member reference base type '([\s\S]+?)'(?: \(aka '([\s\S]+?)'\))? is not a structure or union/.exec(msg))) t = x[2] || x[1];
    else if ((x = /member access into incomplete type '([\s\S]+?)'/.exec(msg))) t = x[1];
    if (t && !out.has(byLine.get(+m[1]))) out.set(byLine.get(+m[1]), cleanType(t));
  }
  return out;
}
// The `auto` variables: [{name, nameOffset, nameEnd, at (where the probe goes), expr}]
function autoDeclarations(clean) {
  const out = [];
  const re = /\bauto\b(?:\s*(?:const|volatile|&&?|\*))*\s*([A-Za-z_]\w*)\s*(?=[=:{(;])/g;
  let m;
  while ((m = re.exec(clean))) {
    const name = m[1];
    const nameOffset = m.index + m[0].lastIndexOf(name);
    if (/\bauto\b\s*(?:&|&&)?\s*\[/.test(clean.slice(m.index, m.index + 12))) continue;   // structured bindings
    const at = probeSite(clean, nameOffset + name.length);
    if (at >= 0) out.push({name, nameOffset, nameEnd: nameOffset + name.length, at, expr: name});
  }
  return out;
}

const CppService = {scan, blank, splitTop, parseParams, wordAt, occurrences, findSymbols, callAt, callsIn, parseCompletions, parseCompletionLine, parseOverloads, probeSite, expressionAt, buildProbes, parseProbeResults, autoDeclarations, cleanType, SNIPPETS, C_HEADERS, CPP_HEADERS, LIBRARY, STD_NAMES,
                    C_KEYWORDS, CPP_KEYWORDS, NOT_NAMES, SYMBOL, COMPLETION};
if (typeof module !== 'undefined' && module.exports) module.exports = CppService;
root.CppService = CppService;
})(typeof self !== 'undefined' ? self : globalThis);
