// Turns a 64-bit Intel Mach-O program that lld wrote with LC_MAIN (the entry point command dyld reads from OS X 10.8 on) into
// one with LC_UNIXTHREAD (the older one, which every OS X reads, 10.6 and 10.7 included): the thread state's rip is the
// entry point. With LC_UNIXTHREAD the entry is a crt1-style `start` (the kernel's stack: argc, argv, envp, apple strings),
// not main, so the program must be linked with `-e start` and a start object (crt1.o in the 10.6 sysroot), and with
// `-headerpad` room for the larger command (LC_MAIN is 24 bytes, LC_UNIXTHREAD 184).
// Returns a new array; throws when the file is not such a program or there is no room. Works in node and in the browser.
function machoUnixThread(input) {
  const b = new Uint8Array(input), dv = new DataView(b.buffer, b.byteOffset, b.byteLength);
  const MH_MAGIC_64 = 0xfeedfacf, CPU_TYPE_X86_64 = 0x01000007, LC_SEGMENT_64 = 0x19, LC_MAIN = 0x80000028, LC_UNIXTHREAD = 0x5;
  const x86_THREAD_STATE64 = 4, x86_THREAD_STATE64_COUNT = 42;   // 21 64-bit registers
  if (dv.getUint32(0, true) !== MH_MAGIC_64 || dv.getUint32(4, true) !== CPU_TYPE_X86_64) throw new Error('not a 64-bit Intel Mach-O file');
  const ncmds = dv.getUint32(16, true), sizeofcmds = dv.getUint32(20, true), start = 32;
  let at = start, main = -1, textVmaddr = null, firstSectionOffset = Infinity;
  for (let i = 0; i < ncmds; i++) {
    const cmd = dv.getUint32(at, true), size = dv.getUint32(at + 4, true);
    if (cmd === LC_MAIN) main = at;
    if (cmd === LC_SEGMENT_64) {
      const name = new TextDecoder().decode(b.subarray(at + 8, at + 24)).replace(/\0.*$/s, '');
      if (name === '__TEXT') textVmaddr = dv.getBigUint64(at + 24, true) - dv.getBigUint64(at + 40, true);   // vmaddr - fileoff
      const nsects = dv.getUint32(at + 64, true);
      for (let s = 0; s < nsects; s++) {
        const sect = at + 72 + s * 80, offset = dv.getUint32(sect + 48, true), flags = dv.getUint32(sect + 64, true);
        if (offset && (flags & 0xff) !== 0x1 && (flags & 0xff) !== 0xc) firstSectionOffset = Math.min(firstSectionOffset, offset);   // not zerofill
      }
    }
    at += size;
  }
  if (main < 0) throw new Error('the program has no LC_MAIN command');
  if (textVmaddr === null) throw new Error('the program has no __TEXT segment');
  const entry = textVmaddr + dv.getBigUint64(main + 8, true);
  const mainSize = dv.getUint32(main + 4, true), threadSize = 16 + x86_THREAD_STATE64_COUNT * 4;
  const newSizeofcmds = sizeofcmds - mainSize + threadSize;
  if (start + newSizeofcmds > firstSectionOffset) throw new Error('no room for LC_UNIXTHREAD after the load commands (link with -headerpad 0x200)');
  const out = new Uint8Array(b), odv = new DataView(out.buffer);
  // The commands without LC_MAIN, then LC_UNIXTHREAD at the end; the rest of the header padding stays zero.
  const before = b.subarray(start, main), after = b.subarray(main + mainSize, start + sizeofcmds);
  out.fill(0, start, Math.max(start + sizeofcmds, start + newSizeofcmds));
  out.set(before, start);
  out.set(after, start + before.length);
  const t = start + before.length + after.length;
  odv.setUint32(t, LC_UNIXTHREAD, true);
  odv.setUint32(t + 4, threadSize, true);
  odv.setUint32(t + 8, x86_THREAD_STATE64, true);
  odv.setUint32(t + 12, x86_THREAD_STATE64_COUNT, true);
  // rax rbx rcx rdx rdi rsi rbp rsp r8-r15 rip rflags cs fs gs: all zero but rip.
  odv.setBigUint64(t + 16 + 16 * 8, entry, true);
  odv.setUint32(20, newSizeofcmds, true);
  return out;
}
if (typeof module !== 'undefined') module.exports = machoUnixThread; else globalThis.machoUnixThread = machoUnixThread;
