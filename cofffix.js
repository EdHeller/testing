// Turns the i386 COFF object that clang writes for i386-pc-windows-gnu into one that DJGPP's GNU linker (coff-go32) treats the same way.
// The two flavours of COFF differ in:
//  - what a relocation's in-place value holds. PE: only the addend. Classic COFF: for a symbol defined in the object (section number > 0) the
//    linker takes away the symbol's section offset again, so the in-place value must contain it (value + addend), and for a PC-relative
//    (REL32) relocation it is also made relative to the field itself: -(offset + 4).
//  - section names. The PE way puts a function or variable of its own in ".text$name" (sections with "$" are merged by the linker, in
//    order of the suffix): DJGPP's linker script knows ".text", ".text.*", ".const*", ".ro*" and ".data*" only, so that ".text$name"
//    becomes ".text", ".data$name" ".data", ".bss$name" ".bss", ".rdata..." ".rodat" (".ro*" lands in the code segment), and the
//    COMDAT ones (inline functions, templates) ".gnu.linkonce.t.name" etc., which the linker knows to keep once.
//  - the number of relocations of a section. The count is 16 bits: a section with 65535 or more has the flag IMAGE_SCN_LNK_NRELOC_OVFL and the real
//    count in its first record, which DJGPP's linker (binutils 2.30, coff-go32) does not know: it reads 65535 records and leaves the rest
//    unrelocated, so the program crashes where the 65535th relocation should have been. cofffix.relocOverflow(b) says whether an object has such a
//    section (the caller can compile again with -ffunction-sections -fdata-sections, one section for each function and variable), and cofffix throws for
//    one that is left, instead of producing a program that is wrong.
//  - CodeView debug information (".debug$S", ".debug$T") and clang's ".llvm_addrsig" are named "gnu.lto_..." so that the linker script drops them.
//  - clang reaches external data through a COMDAT pointer cell ".rdata$.refptr.X" with a global symbol ".refptr.X" (for MinGW's automatic DLL
//    imports); DOS has no DLLs, so the cell is private to the object (a static symbol).
// Returns the fixed object (a new array when names had to be added to the string table). Works in node and in the browser.
function cofffix(b) {
  const u32 = (d, at) => d.getUint32(at, true);
  let dv = new DataView(b.buffer, b.byteOffset, b.byteLength);
  if (dv.getUint16(0, true) !== 0x14c) return b;
  const nsec = dv.getUint16(2, true), opt = dv.getUint16(16, true);
  const symptr = u32(dv, 8), nsym = u32(dv, 12), strtab = symptr + nsym * 18;
  const str = at => { let s = ''; while (b[at]) s += String.fromCharCode(b[at++]); return s; };
  const inline = at => { let s = ''; for (let k = 0; k < 8 && b[at + k]; k++) s += String.fromCharCode(b[at + k]); return s; };
  const symName = at => u32(dv, at) !== 0 ? inline(at) : str(strtab + u32(dv, at + 4));

  // the sections that hold a global symbol: -ffunction-sections / -fdata-sections put every function and variable in a COMDAT section of its own, also a
  // static one, and only a global one may be merged by name (".gnu.linkonce.*"): two files each with a static function of the same name keep both
  const hasGlobal = new Set();
  for (let i = 0; i < nsym; i++) { const at = symptr + i * 18; const sec = dv.getInt16(at + 12, true); if (sec > 0 && b[at + 16] === 2) hasGlobal.add(sec); i += b[at + 17]; }

  // 1. section names (these may add to the string table, which is at the end of the file)
  const add = [];
  let strSize = strtab + 4 <= b.length ? u32(dv, strtab) : 4;
  const secs = [];
  for (let i = 0, sh = 20 + opt; i < nsec; i++, sh += 40) {
    let n = inline(sh);
    if (n[0] === '/') n = str(strtab + parseInt(n.slice(1), 10));
    const flags = u32(dv, sh + 36), comdat = (flags & 0x1000) !== 0;
    let name = n;
    const dollar = n.indexOf('$');
    const base = dollar < 0 ? n : n.slice(0, dollar), rest = dollar < 0 ? '' : n.slice(dollar + 1);
    if (n === '.debug$S' || n === '.debug$T' || n === '.debug$F' || n === '.llvm_addrsig' || n === '.drectve') name = 'gnu.lto_';
    else if (base === '.rdata') name = '.rodat';   // (a jump table or vtable section is tied to its function by COMDAT rules the linker does not have)
    else if (dollar >= 0 && (base === '.text' || base === '.data' || base === '.bss')) {
      name = comdat && !rest.startsWith('.refptr.') && hasGlobal.has(i + 1) ? `.gnu.linkonce.${base === '.text' ? 't' : base === '.data' ? 'd' : 'b'}.${rest}` : base;
    }
    secs.push({sh, name, orig: n, comdatKept: name.startsWith('.gnu.linkonce.')});
  }
  const strAdds = [];
  for (const s of secs) {
    const cur = (() => { let n = inline(s.sh); return n[0] === '/' ? str(strtab + parseInt(n.slice(1), 10)) : n; })();
    if (s.name === cur) continue;
    if (s.name.length <= 8) { s.field = s.name; }
    else { s.field = '/' + strSize; strAdds.push(s.name); strSize += s.name.length + 1; }
  }
  if (strAdds.length) {
    const nb = new Uint8Array(b.length + (strSize - (u32(dv, strtab) || 4)));
    nb.set(b);
    if (strtab + 4 > b.length) new DataView(nb.buffer).setUint32(strtab, 4, true);
    let at = b.length;
    for (const a of strAdds) { for (let k = 0; k < a.length; k++) nb[at++] = a.charCodeAt(k); nb[at++] = 0; }
    new DataView(nb.buffer).setUint32(strtab, strSize, true);
    b = nb; dv = new DataView(b.buffer, b.byteOffset, b.byteLength);
  }
  for (const s of secs) {
    if (s.field !== undefined) { for (let k = 0; k < 8; k++) b[s.sh + k] = k < s.field.length ? s.field.charCodeAt(k) : 0; }
    // COMDAT sections that are not kept once by name are ordinary sections
    if (!s.comdatKept) dv.setUint32(s.sh + 36, u32(dv, s.sh + 36) & ~0x1000, true);
  }
  // the ".refptr.X" symbols
  for (let i = 0; i < nsym; i++) { const at = symptr + i * 18; if (b[at + 16] === 2 && symName(at).startsWith('.refptr.')) b[at + 16] = 3; i += b[at + 17]; }

  // 2. relocations
  for (let i = 0, sh = 20 + opt; i < nsec; i++, sh += 40) {
    const scnptr = u32(dv, sh + 20), relptr = u32(dv, sh + 24), nrel = dv.getUint16(sh + 32, true);
    if (nrel === 0xffff && (u32(dv, sh + 36) & 0x01000000)) {
      throw new Error(`section ${secs[i].orig} has ${u32(dv, relptr) - 1} relocations: the DOS linker reads at most 65534 for a section. Split the file, or compile it with -ffunction-sections -fdata-sections.`);
    }
    for (let r = 0; r < nrel; r++) {
      const ro = relptr + r * 10, off = u32(dv, ro), sym = u32(dv, ro + 4), type = dv.getUint16(ro + 8, true);
      if (type !== 0x14 && type !== 6) continue;
      let delta = 0;
      const sat = symptr + sym * 18;
      if (sym < nsym && dv.getInt16(sat + 12, true) > 0) delta = dv.getInt32(sat + 8, true);
      if (type === 0x14) delta -= off + 4;
      if (delta) dv.setInt32(scnptr + off, dv.getInt32(scnptr + off, true) + delta, true);
    }
  }
  return b;
}
// Does the object have a section with more relocations than the 16 bit count can hold (see above)?
cofffix.relocOverflow = function(b) {
  const dv = new DataView(b.buffer, b.byteOffset, b.byteLength);
  if (dv.getUint16(0, true) !== 0x14c) return false;
  const nsec = dv.getUint16(2, true), opt = dv.getUint16(16, true);
  for (let i = 0, sh = 20 + opt; i < nsec; i++, sh += 40) {
    if (dv.getUint16(sh + 32, true) === 0xffff && (dv.getUint32(sh + 36, true) & 0x01000000)) return true;
  }
  return false;
};
if (typeof module !== 'undefined') module.exports = cofffix; else globalThis.cofffix = cofffix;
