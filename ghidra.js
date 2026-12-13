// Ghidra's C++ decompiler (https://github.com/mauricelam/ghidra-decompiler, built to wasm32-wasip1 by
// build/make_ghidra_decompiler_wasm.sh) driven from JavaScript: reads an ELF, PE or Mach-O executable, builds the "binary image"
// description the decompiler takes, and returns C for a function. Works in a worker and in Node (tests/playground/ghidra_test.js).
(function(root) {
'use strict';

const u16 = (d, o, le) => d.getUint16(o, le), u32 = (d, o, le) => d.getUint32(o, le);
const u64 = (d, o, le) => Number(d.getBigUint64(o, le));
const hex = bytes => { let s = ''; for (let i = 0; i < bytes.length; ++i) s += (bytes[i] < 16 ? '0' : '') + bytes[i].toString(16); return s; };
const cstr = (b, o) => { let e = o; while (e < b.length && b[e]) ++e; return new TextDecoder().decode(b.subarray(o, e)); };

// What the decompiler needs to know about a program: where its bytes are and where its functions start.
//   {arch: 'x86:LE:64:default', compilers: ['gcc'], chunks: [{addr, bytes}], functions: [{name, addr, size}], format: 'ELF'}
function parseElf(b) {
  const d = new DataView(b.buffer, b.byteOffset, b.byteLength);
  const is64 = b[4] === 2, le = b[5] === 1;
  const machine = u16(d, 18, le);
  const rd = (o64, o32) => is64 ? u64(d, o64, le) : u32(d, o32, le);
  const shoff = rd(0x28, 0x20), shentsize = u16(d, is64 ? 0x3a : 0x2e, le), shnum = u16(d, is64 ? 0x3c : 0x30, le);
  const entry = rd(0x18, 0x18);
  const sections = [];
  for (let i = 0; i < shnum; ++i) {
    const o = shoff + i * shentsize;
    sections.push(is64 ?
        {name: u32(d, o, le), type: u32(d, o + 4, le), flags: u64(d, o + 8, le), addr: u64(d, o + 16, le), offset: u64(d, o + 24, le),
         size: u64(d, o + 32, le), link: u32(d, o + 40, le), entsize: u64(d, o + 56, le)} :
        {name: u32(d, o, le), type: u32(d, o + 4, le), flags: u32(d, o + 8, le), addr: u32(d, o + 12, le), offset: u32(d, o + 16, le),
         size: u32(d, o + 20, le), link: u32(d, o + 24, le), entsize: u32(d, o + 36, le)});
  }
  const chunks = [], functions = [];
  const isObject = u16(d, 16, le) === 1;   // a relocatable object: its sections all have address 0
  let nextAddr = 0x10000;
  for (const s of sections) {
    if (!(s.flags & 2) || s.type === 8 /* NOBITS */ || !s.size) continue;   // SHF_ALLOC with contents
    if (isObject && !s.addr) { s.addr = nextAddr; nextAddr = (nextAddr + s.size + 0xfff) & ~0xfff; }
    chunks.push({addr: s.addr, bytes: b.subarray(s.offset, s.offset + s.size)});
  }
  for (const s of sections) {
    if (s.type !== 2 /* SYMTAB */) continue;
    const strtab = sections[s.link];
    const ent = s.entsize || (is64 ? 24 : 16);
    for (let o = s.offset; o + ent <= s.offset + s.size; o += ent) {
      const nameOff = u32(d, o, le);
      let info, shndx, value, size;
      if (is64) { info = b[o + 4]; shndx = u16(d, o + 6, le); value = u64(d, o + 8, le); size = u64(d, o + 16, le); }
      else { value = u32(d, o + 4, le); size = u32(d, o + 8, le); info = b[o + 12]; shndx = u16(d, o + 14, le); }
      if ((info & 15) !== 2 || !shndx || shndx >= 0xff00) continue;   // FUNC symbols in a section
      const sec = sections[shndx];
      const name = cstr(b, strtab.offset + nameOff);
      if (name) functions.push({name, addr: isObject ? value + sec.addr : value, size});
    }
  }
  let arch, compilers = ['gcc', 'default'];
  switch (machine) {
    case 0x3e: arch = 'x86:LE:64:default'; break;
    case 0x03: arch = 'x86:LE:32:default'; break;
    case 0x28: arch = le ? 'ARM:LE:32:v8' : 'ARM:BE:32:v8'; compilers = ['default']; break;
    case 0xb7: arch = le ? 'AARCH64:LE:64:v8A' : 'AARCH64:BE:64:v8A'; compilers = ['default']; break;
    case 0xf3: arch = is64 ? 'RISCV:LE:64:default' : 'RISCV:LE:32:default'; compilers = ['gcc']; break;
    case 0x14: arch = 'PowerPC:BE:32:default'; compilers = ['default']; break;
    case 0x15: arch = le ? 'PowerPC:LE:64:default' : 'PowerPC:BE:64:default'; compilers = ['default']; break;
    default: throw new Error(`ELF machine ${machine} is not supported`);
  }
  return {format: 'ELF', arch, compilers, chunks, functions, entry};
}

function parsePe(b) {
  const d = new DataView(b.buffer, b.byteOffset, b.byteLength);
  const pe = u32(d, 0x3c, true);
  const machine = u16(d, pe + 4, true), nsec = u16(d, pe + 6, true), symOff = u32(d, pe + 12, true), nsym = u32(d, pe + 16, true);
  const optSize = u16(d, pe + 20, true), opt = pe + 24, magic = u16(d, opt, true), is64 = magic === 0x20b;
  const imageBase = is64 ? u64(d, opt + 24, true) : u32(d, opt + 28, true);
  const entry = imageBase + u32(d, opt + 16, true);
  const chunks = [], secs = [];
  for (let i = 0; i < nsec; ++i) {
    const o = opt + optSize + i * 40;
    const vsize = u32(d, o + 8, true), va = u32(d, o + 12, true), rawSize = u32(d, o + 16, true), rawOff = u32(d, o + 20, true);
    secs.push({va});
    const n = Math.min(vsize || rawSize, rawSize);
    if (n && rawOff) chunks.push({addr: imageBase + va, bytes: b.subarray(rawOff, rawOff + n)});
  }
  const functions = [];
  if (symOff && nsym) {   // COFF symbols (kept by MinGW and clang-built executables unless stripped)
    const strBase = symOff + nsym * 18;
    for (let i = 0; i < nsym; ++i) {
      const o = symOff + i * 18;
      const value = u32(d, o + 8, true), sect = u16(d, o + 12, true, true), type = u16(d, o + 14, true), cls = b[o + 16], aux = b[o + 17];
      if (sect >= 1 && sect <= nsec && (type >> 4) === 2 && cls === 2) {   // an external function
        const name = (u32(d, o, true) === 0) ? cstr(b, strBase + u32(d, o + 4, true)) : cstr(b.subarray(o, o + 8), 0);
        functions.push({name: name.replace(/^_(?=[A-Za-z])/, machine === 0x14c ? '' : '_'), addr: imageBase + secs[sect - 1].va + value, size: 0});
      }
      i += aux;
    }
  }
  const arch = machine === 0x8664 ? 'x86:LE:64:default' : machine === 0x14c ? 'x86:LE:32:default' : machine === 0xaa64 ? 'AARCH64:LE:64:v8A' : null;
  if (!arch) throw new Error(`PE machine 0x${machine.toString(16)} is not supported`);
  return {format: 'PE', arch, compilers: arch.startsWith('x86') ? ['windows', 'default'] : ['windows', 'default'], chunks, functions, entry};
}

function parseMachO(b) {
  const d = new DataView(b.buffer, b.byteOffset, b.byteLength);
  let base = 0;
  if (u32(d, 0, false) === 0xcafebabe) {   // universal: use the first slice
    base = u32(d, 16, false);
  }
  const magic = u32(d, base, true);
  if (magic !== 0xfeedfacf && magic !== 0xfeedface) throw new Error('not a Mach-O file');
  const is64 = magic === 0xfeedfacf;
  const cpu = u32(d, base + 4, true);
  const ncmds = u32(d, base + 16, true);
  let o = base + (is64 ? 32 : 28);
  const chunks = [], functions = [];
  let symoff = 0, nsyms = 0, stroff = 0;
  const sections = [];
  let entry = 0;
  for (let i = 0; i < ncmds; ++i) {
    const cmd = u32(d, o, true), size = u32(d, o + 4, true);
    if (cmd === 0x19 || cmd === 0x1) {   // LC_SEGMENT_64 / LC_SEGMENT
      const seg64 = cmd === 0x19;
      const vmaddr = seg64 ? u64(d, o + 24, true) : u32(d, o + 24, true);
      const vmsize = seg64 ? u64(d, o + 32, true) : u32(d, o + 28, true);
      const fileoff = seg64 ? u64(d, o + 40, true) : u32(d, o + 32, true);
      const filesize = seg64 ? u64(d, o + 48, true) : u32(d, o + 36, true);
      const segname = cstr(b.subarray(o + 8, o + 24), 0);
      if (filesize && segname !== '__PAGEZERO' && segname !== '__LINKEDIT') chunks.push({addr: vmaddr, bytes: b.subarray(base + fileoff, base + fileoff + Math.min(filesize, vmsize))});
      const nsects = u32(d, o + (seg64 ? 64 : 48), true);
      let so = o + (seg64 ? 72 : 56);
      for (let s = 0; s < nsects; ++s, so += seg64 ? 80 : 68) sections.push({addr: seg64 ? u64(d, so + 32, true) : u32(d, so + 32, true)});
    } else if (cmd === 0x2) {   // LC_SYMTAB
      symoff = u32(d, o + 8, true); nsyms = u32(d, o + 12, true); stroff = u32(d, o + 16, true);
    } else if (cmd === 0x80000028) {   // LC_MAIN
      entry = u64(d, o + 8, true);
    }
    o += size;
  }
  for (let i = 0; i < nsyms; ++i) {
    const so = base + symoff + i * (is64 ? 16 : 12);
    const strx = u32(d, so, true), type = b[so + 4], sect = b[so + 5];
    const value = is64 ? u64(d, so + 8, true) : u32(d, so + 8, true);
    if ((type & 0xe) === 0xe && sect && (type & 0xe0) === 0) {   // N_SECT, not a debug symbol
      const name = cstr(b, base + stroff + strx).replace(/^_/, '');
      if (name && !name.startsWith('__') ) functions.push({name, addr: value, size: 0, maybeData: true});
    }
  }
  let arch;
  if (cpu === 0x0100000c) arch = 'AARCH64:LE:64:v8A';
  else if (cpu === 0x01000007) arch = 'x86:LE:64:default';
  else throw new Error(`Mach-O CPU 0x${cpu.toString(16)} is not supported`);
  return {format: 'Mach-O', arch, compilers: arch.startsWith('x86') ? ['gcc', 'default'] : ['default'], chunks, functions, entry};
}

function parseExecutable(bytes) {
  if (bytes[0] === 0x7f && bytes[1] === 0x45 && bytes[2] === 0x4c && bytes[3] === 0x46) return parseElf(bytes);
  if (bytes[0] === 0x4d && bytes[1] === 0x5a) {
    // A Cosmopolitan .com is a PE ("MZqFpD...") that is also a shell script; if it has a COFF header read it as PE
    return parsePe(bytes);
  }
  const m = (bytes[0] << 24 | bytes[1] << 16 | bytes[2] << 8 | bytes[3]) >>> 0;
  if (m === 0xcffaedfe || m === 0xcefaedfe || m === 0xcafebabe) return parseMachO(bytes);
  throw new Error('Not an ELF, PE or Mach-O file');
}

const xmlEscape = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');

// The decompiler's own description of a program: <binaryimage> with the bytes and the function symbols.
function imageXml(info) {
  let x = `<binaryimage arch="${info.arch}">\n`;
  for (const c of info.chunks) x += `<bytechunk space="ram" offset="0x${c.addr.toString(16)}">${hex(c.bytes)}</bytechunk>\n`;
  for (const f of info.functions) x += `<symbol space="ram" offset="0x${f.addr.toString(16)}" name="${xmlEscape(f.name)}"/>\n`;
  return x + '</binaryimage>\n';
}

class Decompiler {
  // |wasm| is the module (ghidra_decompiler.wasm), |specs| fetches a processor's files: (idString) -> {sla: Uint8Array, pspec, cspec}
  constructor(instance, memfsHooks) {
    this.instance = instance;
    this.exports = instance.exports;
    if (this.exports._initialize) this.exports._initialize();
    this.exports.init_decompiler();
  }
  static async create(module, wasi = {}) {
    const imports = {wasi_snapshot_preview1: new Proxy(wasi, {get: (t, n) => n in t ? t[n] : (n === 'proc_exit' ? (c => { throw new Error('exit ' + c); }) : () => 52)})};
    const instance = await WebAssembly.instantiate(module, imports);
    return new Decompiler(instance);
  }
  _str(s) {
    const bytes = new TextEncoder().encode(s);
    const p = this.exports.malloc(bytes.length + 1);
    new Uint8Array(this.exports.memory.buffer, p, bytes.length + 1).set([...bytes, 0]);
    return p;
  }
  _readStr(p) {
    const mem = new Uint8Array(this.exports.memory.buffer);
    let e = p; while (mem[e]) ++e;
    return new TextDecoder().decode(mem.subarray(p, e));
  }
  // C for one function of the program |image| (the XML of parseExecutable's result); |spec| = {sla, pspec, cspec}.
  decompile(image, spec, funcName) {
    const ex = this.exports, sla = spec.sla;
    const slaPtr = ex.malloc(sla.length);
    new Uint8Array(ex.memory.buffer, slaPtr, sla.length).set(sla);
    const ptrs = [this._str(spec.pspec), this._str(spec.cspec), this._str(image), this._str(funcName)];
    const r = ex.decompile_pcode(slaPtr, sla.length, ptrs[0], ptrs[1], ptrs[2], ptrs[3]);
    const text = this._readStr(r);
    ex.free_string(r); ex.free(slaPtr); for (const p of ptrs) ex.free(p);
    return text;
  }
}

// The programs inside a file: the slices of a universal Mach-O ("fat" file, as lipo makes), or null for an ordinary file.
function listImages(bytes) {
  if (bytes.length < 8 || bytes[0] !== 0xca || bytes[1] !== 0xfe || bytes[2] !== 0xba || bytes[3] !== 0xbe) return null;
  const d = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const n = d.getUint32(4, false);
  if (n < 1 || n > 16 || 8 + n * 20 > bytes.length) return null;   // (a Java class file has the same magic)
  const names = {0x01000007: 'x86-64', 0x00000007: 'i386', 0x0100000c: 'ARM64', 0x0000000c: 'ARM'};
  const out = [];
  for (let i = 0; i < n; ++i) {
    const o = 8 + i * 20, cpu = d.getUint32(o, false), offset = d.getUint32(o + 8, false), size = d.getUint32(o + 12, false);
    if (offset + size > bytes.length) return null;
    out.push({label: names[cpu] || `CPU 0x${cpu.toString(16)}`, bytes: bytes.subarray(offset, offset + size)});
  }
  return out;
}

root.Ghidra = {parseExecutable, listImages, imageXml, Decompiler};
if (typeof module !== 'undefined') module.exports = root.Ghidra;
})(typeof self !== 'undefined' ? self : globalThis);
