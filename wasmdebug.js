// wasmdebug.js: pause and breakpoints for the playground's WebAssembly programs.
//
// The program is built with line tables (DWARF) and an import of two functions, vibe.check and vibe.pause (see debugStubSource). This file
// rewrites the finished .wasm: it reads the line table, finds the machine code of the lines that have a breakpoint, and puts a call in front
// of it; it also puts a call at the start of every function of the project's own code and at the top of every loop, so that the page can
// pause a program that is busy in a loop. The calls change nothing else in the program:
//
//   i32.const <site>  call $vibe.check  if  i32.const <site>  call $vibe.pause  end
//
// check is a plain JavaScript function that answers 1 only when the program has to stop (a breakpoint is on, or it is time to give the page a
// chance to send "pause"); pause is the one that waits (a JavaScript Promise Integration import, see App in shared.js).
//
// Used by the playground's worker (importScripts) and by the tests in Node (require).
'use strict';
(function (root) {

class WasmDebugError extends Error {}

// What the program must import. It is compiled into the program as a C file, when the program is built to be run with these functions.
const debugStubSource = `
__attribute__((import_module("vibe"), import_name("check"))) int vibe_check(int site);
__attribute__((import_module("vibe"), import_name("pause"))) void vibe_pause(int site);
volatile int vibe_never_set;
__attribute__((used, constructor(101))) static void vibe_keep(void) { if (vibe_never_set) { vibe_check(0); vibe_pause(0); } }
`;

// ---- Reading --------------------------------------------------------------------------------------------

class Reader {
  constructor(bytes, pos = 0, end = bytes.length) { this.b = bytes; this.p = pos; this.end = end; }
  u8() { return this.b[this.p++]; }
  uleb() {
    let result = 0, shift = 0, byte;
    do { byte = this.b[this.p++]; result += (byte & 0x7f) * 2 ** shift; shift += 7; } while (byte & 0x80);
    return result;
  }
  sleb() {   // (as a number: enough for the type indexes, block types and constants that are skipped)
    let result = 0, shift = 0, byte;
    do { byte = this.b[this.p++]; result += (byte & 0x7f) * 2 ** shift; shift += 7; } while (byte & 0x80);
    if (byte & 0x40) result -= 2 ** shift;
    return result;
  }
  u16() { const v = this.b[this.p] | (this.b[this.p + 1] << 8); this.p += 2; return v; }
  u32() { const v = (this.b[this.p] | (this.b[this.p + 1] << 8) | (this.b[this.p + 2] << 16) | (this.b[this.p + 3] << 24)) >>> 0; this.p += 4; return v; }
  u64() { const lo = this.u32(), hi = this.u32(); return hi * 2 ** 32 + lo; }
  str() { const n = this.uleb(); const s = new TextDecoder().decode(this.b.subarray(this.p, this.p + n)); this.p += n; return s; }
  cstr() { let e = this.p; while (this.b[e] !== 0) e++; const s = new TextDecoder().decode(this.b.subarray(this.p, e)); this.p = e + 1; return s; }
}

function encodeULEB(value) {
  const out = [];
  do { let byte = value % 128; value = Math.floor(value / 128); if (value > 0) byte |= 0x80; out.push(byte); } while (value > 0);
  return out;
}
function encodeSLEB(value) {
  const out = [];
  for (;;) {
    const byte = value & 0x7f;
    value >>= 7;
    if ((value === 0 && !(byte & 0x40)) || (value === -1 && (byte & 0x40))) { out.push(byte); return out; }
    out.push(byte | 0x80);
  }
}

function parseModule(bytes) {
  if (bytes[0] !== 0 || bytes[1] !== 0x61 || bytes[2] !== 0x73 || bytes[3] !== 0x6d) throw new WasmDebugError('not a WebAssembly module');
  const sections = [];
  const r = new Reader(bytes, 8);
  while (r.p < bytes.length) {
    const start = r.p, id = r.u8(), size = r.uleb(), payload = r.p;
    const section = {id, start, payload, end: payload + size};
    if (id === 0) { const n = new Reader(bytes, payload); section.name = n.str(); section.dataStart = n.p; }
    sections.push(section);
    r.p = payload + size;
  }
  return sections;
}

function functionImports(bytes, section) {
  const r = new Reader(bytes, section.payload);
  const functions = [];
  const limits = () => { const flags = r.u8(); r.uleb(); if (flags & 1) r.uleb(); };
  for (let i = r.uleb(); i > 0; i--) {
    const module = r.str(), name = r.str(), kind = r.u8();
    if (kind === 0) { r.uleb(); functions.push({module, name}); }
    else if (kind === 1) { r.u8(); limits(); }
    else if (kind === 2) limits();
    else if (kind === 3) { r.u8(); r.u8(); }
    else if (kind === 4) { r.u8(); r.uleb(); }
    else throw new WasmDebugError('unknown import kind ' + kind);
  }
  return functions;
}

// The functions of the code section: where each body is, and where its first instruction is. Offsets are from the start of the section's contents,
// which is how the line table counts too.
function codeFunctions(bytes, code) {
  const r = new Reader(bytes, code.payload);
  const functions = [];
  for (let n = r.uleb(); n > 0; n--) {
    const sizeAt = r.p, size = r.uleb(), bodyStart = r.p, end = bodyStart + size;
    for (let locals = r.uleb(); locals > 0; locals--) { r.uleb(); const t = r.u8(); if (t === 0x63 || t === 0x64) r.sleb(); }
    functions.push({sizeAt, bodyStart, end, first: r.p});
    r.p = end;
  }
  return functions;
}

// The instructions of one function: {at, op} for each, and the offset after a loop's header (where its body begins).
function decodeBody(bytes, fn) {
  const r = new Reader(bytes, fn.first);
  const instructions = [], loops = [];
  const blockType = () => { const b = bytes[r.p]; if (b === 0x63 || b === 0x64) { r.p++; r.sleb(); } else r.sleb(); };
  const memarg = () => { const align = r.uleb(); if (align & 0x40) r.uleb(); r.uleb(); };
  const valtype = () => { const t = r.u8(); if (t === 0x63 || t === 0x64) r.sleb(); };
  while (r.p < fn.end) {
    const at = r.p, op = r.u8();
    instructions.push(at);
    if (op === 0x02 || op === 0x04 || op === 0x06) blockType();
    else if (op === 0x03) { blockType(); loops.push(r.p); }
    else if (op === 0x1f) { blockType(); for (let n = r.uleb(); n > 0; n--) { const kind = r.u8(); if (kind < 2) r.uleb(); r.uleb(); } }
    else if (op === 0x07 || op === 0x08 || op === 0x09 || op === 0x0c || op === 0x0d || op === 0x10 || op === 0x12 || op === 0x14 || op === 0x15 || op === 0x18 ||
             (op >= 0x20 && op <= 0x26) || op === 0xd2 || op === 0xd5 || op === 0xd6) r.uleb();
    else if (op === 0x0e) { for (let n = r.uleb(); n >= 0; n--) r.uleb(); }
    else if (op === 0x11 || op === 0x13) { r.uleb(); r.uleb(); }
    else if (op === 0x1c) { for (let n = r.uleb(); n > 0; n--) valtype(); }
    else if (op >= 0x28 && op <= 0x3e) memarg();
    else if (op === 0x3f || op === 0x40) r.uleb();
    else if (op === 0x41 || op === 0x42) r.sleb();
    else if (op === 0x43) r.p += 4;
    else if (op === 0x44) r.p += 8;
    else if (op === 0xd0) r.sleb();
    else if (op === 0xfc) {
      const sub = r.uleb();
      if (sub === 8 || sub === 12 || sub === 14 || sub === 10) { r.uleb(); r.uleb(); }
      else if (sub === 9 || sub === 11 || sub === 13 || (sub >= 15 && sub <= 17)) r.uleb();
    } else if (op === 0xfd) {
      const sub = r.uleb();
      if (sub <= 11 || sub === 92 || sub === 93) memarg();
      else if (sub === 12 || sub === 13) r.p += 16;
      else if (sub >= 21 && sub <= 34) r.p += 1;
      else if (sub >= 84 && sub <= 91) { memarg(); r.p += 1; }
    } else if (op === 0xfe) {
      const sub = r.uleb();
      if (sub === 3) r.p += 1; else memarg();
    } else if (op === 0xfb) throw new WasmDebugError('garbage collection instructions are not supported');
    else if (!(op <= 0x01 || op === 0x05 || op === 0x0a || op === 0x0b || op === 0x0f || op === 0x19 || op === 0x1a || op === 0x1b ||
               (op >= 0x45 && op <= 0xc4) || op === 0xd1 || op === 0xd3 || op === 0xd4)) {
      throw new WasmDebugError('unknown instruction 0x' + op.toString(16) + ' at ' + at);
    }
  }
  if (r.p !== fn.end) throw new WasmDebugError('a function body does not end where it should');
  return {instructions, loops};
}

// ---- DWARF line tables -------------------------------------------------------------------------------------

function readForm(r, form, sections) {
  switch (form) {
    case 0x08: return r.cstr();                                   // string
    case 0x1f: case 0x0e: {                                       // line_strp, strp
      const offset = r.u32();
      const section = sections[form === 0x1f ? 'line_str' : 'str'];
      if (!section) return '';
      return new Reader(section, offset).cstr();
    }
    case 0x0f: return r.uleb();                                   // udata
    case 0x0b: return r.u8();                                     // data1
    case 0x05: return r.u16();                                    // data2
    case 0x06: return r.u32();                                    // data4
    case 0x07: return r.u64();                                    // data8
    case 0x1e: r.p += 16; return 0;                               // data16 (an MD5)
    case 0x09: { const n = r.uleb(); r.p += n; return 0; }        // block
    default: throw new WasmDebugError('unknown DWARF form 0x' + form.toString(16));
  }
}

// All rows of all line tables: {address, path, line, stmt, end}. |sections| = {line, line_str, str} (bytes).
function parseLineTables(sections) {
  const rows = [];
  if (!sections.line) return rows;
  const r = new Reader(sections.line);
  while (r.p < sections.line.length) {
    const unitStart = r.p;
    const unitLength = r.u32();
    const unitEnd = r.p + unitLength;
    const version = r.u16();
    let addressSize = 4;
    if (version >= 5) { addressSize = r.u8(); r.u8(); }
    const headerLength = r.u32();
    const programStart = r.p + headerLength;
    const minInst = r.u8();
    if (version >= 4) r.u8();
    const defaultStmt = r.u8() !== 0;
    const lineBase = (r.u8() << 24) >> 24, lineRange = r.u8(), opcodeBase = r.u8();
    const lengths = [0];
    for (let i = 1; i < opcodeBase; i++) lengths.push(r.u8());
    const dirs = [], files = [];
    if (version >= 5) {
      const table = () => {
        const formats = [];
        for (let n = r.u8(); n > 0; n--) formats.push([r.uleb(), r.uleb()]);
        const entries = [];
        for (let n = r.uleb(); n > 0; n--) {
          const entry = {};
          for (const [type, form] of formats) { const v = readForm(r, form, sections); if (type === 1) entry.name = v; else if (type === 2) entry.dir = v; }
          entries.push(entry);
        }
        return entries;
      };
      for (const d of table()) dirs.push(d.name || '');
      for (const f of table()) files.push({name: f.name || '', dir: f.dir || 0});
    } else {
      dirs.push('');
      for (let s = r.cstr(); s !== ''; s = r.cstr()) dirs.push(s);
      files.push({name: '', dir: 0});
      for (let s = r.cstr(); s !== ''; s = r.cstr()) { const dir = r.uleb(); r.uleb(); r.uleb(); files.push({name: s, dir}); }
    }
    const pathOf = index => {
      const f = files[index];
      if (!f) return '';
      if (f.name.startsWith('/')) return f.name;
      const dir = dirs[f.dir] || '';
      return (dir ? dir.replace(/\/+$/, '') + '/' : '') + f.name;
    };
    r.p = programStart;
    let address = 0, file = 1, line = 1, stmt = defaultStmt;
    const emit = end => rows.push({address, path: pathOf(file), line, stmt, end});
    while (r.p < unitEnd) {
      const op = r.u8();
      if (op >= opcodeBase) {
        const adjusted = op - opcodeBase;
        address += Math.floor(adjusted / lineRange) * minInst;
        line += lineBase + (adjusted % lineRange);
        emit(false);
      } else if (op === 0) {
        const len = r.uleb(), next = r.p + len, sub = r.u8();
        if (sub === 1) { emit(true); address = 0; file = 1; line = 1; stmt = defaultStmt; }
        else if (sub === 2) address = addressSize === 8 ? r.u64() : r.u32();
        r.p = next;
      } else if (op === 1) emit(false);
      else if (op === 2) address += r.uleb() * minInst;
      else if (op === 3) line += r.sleb();
      else if (op === 4) file = r.uleb();
      else if (op === 5) r.uleb();
      else if (op === 6) stmt = !stmt;
      else if (op === 8) address += Math.floor((255 - opcodeBase) / lineRange) * minInst;
      else if (op === 9) address += r.u16();
      else if (op === 12) r.uleb();
      else for (let i = 0; i < lengths[op]; i++) r.uleb();
    }
    r.p = unitEnd;
  }
  return rows;
}

function readDebugSections(bytes, sections) {
  const out = {};
  for (const s of sections) {
    if (s.id !== 0) continue;
    if (s.name === '.debug_line') out.line = bytes.subarray(s.dataStart, s.end);
    else if (s.name === '.debug_line_str') out.line_str = bytes.subarray(s.dataStart, s.end);
    else if (s.name === '.debug_str') out.str = bytes.subarray(s.dataStart, s.end);
  }
  return out;
}

// Does the file |path| of the line table belong to the project file |project| ("src/main.cpp")?
function samePath(path, project) {
  const a = path.replace(/^\.?\/+/, ''), b = project.replace(/^\.?\/+/, '');
  return a === b || a.endsWith('/' + b);
}

// ---- Rewriting ---------------------------------------------------------------------------------------------

// options: projectPaths (the files of the project), breakpoints ([{path, line}]), pause (true: also a check at every function and loop of the
// project's code). Returns {bytes, sites: [null, {kind: 'breakpoint'|'check', path, line}, ...], bound: [{path, line}], unbound: [{path, line}], instrumented}.
function instrument(bytes, options) {
  const sections = parseModule(bytes);
  const importSection = sections.find(s => s.id === 2), codeSection = sections.find(s => s.id === 10);
  if (!importSection || !codeSection) throw new WasmDebugError('no imports or no code');
  const imports = functionImports(bytes, importSection);
  const checkIndex = imports.findIndex(i => i.module === 'vibe' && i.name === 'check');
  const pauseIndex = imports.findIndex(i => i.module === 'vibe' && i.name === 'pause');
  if (checkIndex < 0 || pauseIndex < 0) throw new WasmDebugError('the program does not import vibe.check and vibe.pause');
  const functions = codeFunctions(bytes, codeSection);
  const base = codeSection.payload;
  const rows = parseLineTables(readDebugSections(bytes, sections)).filter(row => row.line > 0);
  const projectPaths = options.projectPaths || [];
  const inProject = path => projectPaths.some(p => samePath(path, p));
  const projectOf = path => projectPaths.find(p => samePath(path, p));

  // The function that holds each address (the functions are in order)
  const functionAt = address => {
    const absolute = address + base;
    let lo = 0, hi = functions.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (absolute < functions[mid].bodyStart) hi = mid - 1; else if (absolute >= functions[mid].end) lo = mid + 1; else return mid;
    }
    return -1;
  };
  const sortedRows = rows.filter(r => !r.end).sort((a, b) => a.address - b.address);
  const rowBefore = address => {   // the last row at or before the address
    let lo = 0, hi = sortedRows.length - 1, found = -1;
    while (lo <= hi) { const mid = (lo + hi) >> 1; if (sortedRows[mid].address <= address) { found = mid; lo = mid + 1; } else hi = mid - 1; }
    return found < 0 ? null : sortedRows[found];
  };

  // The functions with code of the project (not the library's, nor the headers' templates)
  const own = new Set();
  for (const row of sortedRows) if (inProject(row.path)) { const f = functionAt(row.address); if (f >= 0) own.add(f); }

  const sites = [null];
  const insertions = new Map();   // function index -> [{at (absolute), id}]
  const add = (f, at, kind, path, line) => {
    const id = sites.length;
    sites.push({kind, path, line});
    if (!insertions.has(f)) insertions.set(f, []);
    insertions.get(f).push({at, id});
    return id;
  };
  const decoded = new Map();
  const decode = f => { if (!decoded.has(f)) decoded.set(f, decodeBody(bytes, functions[f])); return decoded.get(f); };

  const bound = [], unbound = [];
  // Breakpoints: the first instruction of each run of rows of the line
  for (const bp of options.breakpoints || []) {
    let count = 0;
    let previous = null;
    for (const row of sortedRows) {
      const isStart = previous === null || previous.line !== row.line || previous.path !== row.path;
      previous = row;
      if (!isStart || !row.stmt || row.line !== bp.line || !samePath(row.path, bp.path)) continue;
      const f = functionAt(row.address);
      if (f < 0) continue;
      const at = row.address + base;
      if (!decode(f).instructions.includes(at)) continue;
      add(f, at, 'breakpoint', projectOf(row.path) || bp.path, row.line);
      count++;
    }
    (count ? bound : unbound).push({path: bp.path, line: bp.line});
  }
  // Checks for "pause": the start of each function and the top of each loop
  if (options.pause !== false) {
    for (const f of own) {
      const {loops} = decode(f);
      const entry = functions[f].first;
      const where = at => { const row = rowBefore(at - base) || sortedRows[0]; const next = sortedRows.find(r => r.address >= at - base && inProject(r.path)); const use = row && inProject(row.path) ? row : next || row; return {path: projectOf(use.path) || use.path, line: use.line}; };
      let w = where(entry);
      add(f, entry, 'check', w.path, w.line);
      for (const at of loops) { w = where(at); add(f, at, 'check', w.path, w.line); }
    }
  }
  if (insertions.size === 0) return {bytes, sites, bound, unbound, instrumented: false};

  // The new code section
  const call = (id, kind) => [0x41, ...encodeSLEB(id), 0x10, ...encodeULEB(kind)];
  const hook = id => [...call(id, checkIndex), 0x04, 0x40, ...call(id, pauseIndex), 0x0b];
  const parts = [];
  const countBytes = encodeULEB(functions.length);
  parts.push(Uint8Array.from(countBytes));
  for (let f = 0; f < functions.length; f++) {
    const fn = functions[f];
    const list = insertions.get(f);
    if (!list) { parts.push(bytes.subarray(fn.sizeAt, fn.end)); continue; }
    list.sort((a, b) => a.at - b.at || a.id - b.id);
    const body = [];
    let cursor = fn.bodyStart;
    const chunks = [];
    for (const {at, id} of list) {
      chunks.push(bytes.subarray(cursor, at));
      chunks.push(Uint8Array.from(hook(id)));
      cursor = at;
    }
    chunks.push(bytes.subarray(cursor, fn.end));
    const length = chunks.reduce((n, c) => n + c.length, 0);
    parts.push(Uint8Array.from(encodeULEB(length)));
    parts.push(...chunks);
    void body;
  }
  const payloadLength = parts.reduce((n, c) => n + c.length, 0);
  const header = Uint8Array.from([10, ...encodeULEB(payloadLength)]);
  const out = new Uint8Array(codeSection.start + header.length + payloadLength + (bytes.length - codeSection.end));
  out.set(bytes.subarray(0, codeSection.start), 0);
  let p = codeSection.start;
  out.set(header, p); p += header.length;
  for (const c of parts) { out.set(c, p); p += c.length; }
  out.set(bytes.subarray(codeSection.end), p);
  return {bytes: out, sites, bound, unbound, instrumented: true};
}

// Which lines have machine code (so that a breakpoint there can work)? [{path, line}] for the project's files.
function codeLines(bytes, projectPaths) {
  const sections = parseModule(bytes);
  const rows = parseLineTables(readDebugSections(bytes, sections));
  const seen = new Set(), out = [];
  for (const row of rows) {
    if (row.end || !row.stmt) continue;
    const project = projectPaths.find(p => samePath(row.path, p));
    if (!project) continue;
    const key = project + ':' + row.line;
    if (!seen.has(key)) { seen.add(key); out.push({path: project, line: row.line}); }
  }
  return out;
}

const WasmDebug = {instrument, codeLines, debugStubSource, parseModule, parseLineTables, readDebugSections, WasmDebugError};
if (typeof module !== 'undefined' && module.exports) module.exports = WasmDebug;
root.WasmDebug = WasmDebug;
})(typeof self !== 'undefined' ? self : globalThis);
