// Static checks of the Windows (PE) side of an "actually portable executable", for machines with
// no Windows to run it on. Catches the failures real Windows reports as "entry point not found":
// import tables that point outside the file, or the same DLL listed twice (which makes apelink
// relocate its import-name table twice).
module.exports = function checkPE(d) {
  const problems = [];
  const u16 = o => d.readUInt16LE(o), u32 = o => d.readUInt32LE(o), u64 = o => Number(d.readBigUInt64LE(o));
  if (d.toString('latin1', 0, 2) !== 'MZ') return ['does not start with MZ'];
  const lf = u32(0x3c);
  if (!lf || d.toString('latin1', lf, lf + 4) !== 'PE\0\0') return [`e_lfanew (0x${lf.toString(16)}) does not point at a PE header`];
  const nsec = u16(lf + 6), optsz = u16(lf + 20), o = lf + 24;
  if (u16(o) !== 0x20b) problems.push('not a PE32+ image');
  const secs = [];
  for (let i = 0; i < nsec; ++i) {
    const s = o + optsz + 40 * i;
    secs.push({va: u32(s + 12), size: Math.max(u32(s + 8), u32(s + 16)), raw: u32(s + 16), ptr: u32(s + 20)});
  }
  const off = rva => { for (const s of secs) if (rva >= s.va && rva < s.va + s.size) return rva - s.va < s.raw ? s.ptr + rva - s.va : null; return null; };
  const entry = u32(o + 16);
  if (off(entry) === null) problems.push(`entry point RVA 0x${entry.toString(16)} is not inside the file's sections`);
  const idt = u32(o + 112 + 8), idtSize = u32(o + 112 + 12);
  if (!idt) return problems.concat('no import table');
  let p = off(idt);
  if (p === null) return problems.concat('import table RVA is outside the file');
  const seen = new Set(), names = [];
  for (let n = 0; n < 1000; ++n, p += 20) {
    const oft = u32(p), nm = u32(p + 12), ft = u32(p + 16);
    if (!oft && !nm && !ft) { if ((n + 1) * 20 !== idtSize) problems.push(`import directory size ${idtSize} does not match ${n} descriptors`); break; }
    const no = off(nm);
    if (no === null) { problems.push('a DLL name is outside the file'); continue; }
    const dll = d.toString('latin1', no, d.indexOf(0, no));
    if (seen.has(dll.toLowerCase())) problems.push(`${dll} is listed twice in the import table`);
    seen.add(dll.toLowerCase());
    let t = off(oft);
    if (t === null) { problems.push(`${dll}: import lookup table is outside the file`); continue; }
    for (let c = 0; ; ++c) {
      const v = u64(t + 8 * c);
      if (!v) break;
      const ho = off(v % 0x80000000);
      if (ho === null || ho + 2 >= d.length) { problems.push(`${dll}: an import name is outside the file`); break; }
      names.push(d.toString('latin1', ho + 2, d.indexOf(0, ho + 2)));
    }
  }
  if (!names.includes('GetStdHandle') && !names.includes('GetCommandLineW')) problems.push('imports no kernel32 functions that look right');
  return problems;
};
