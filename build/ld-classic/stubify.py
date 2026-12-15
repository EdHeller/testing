#!/usr/bin/env python3
"""Rewrite i386 Mach-O assembly from clang so Apple's classic ld can link it.

The classic ld links what GCC made for Mac OS X 10.4 and 10.5, and clang's
output differs from that in a few ways this pass fixes:

 - The classic ld does not make call stubs: it expects the compiler to have
   emitted them.  Each direct call or jump to a symbol this file does not
   define becomes a call to a local stub that jumps through a non-lazy
   pointer, which dyld binds when the program loads.
 - Weak definitions (inline functions, templates, some helpers clang adds)
   must be in coalesced sections; clang puts them in the ordinary ones.
 - 16-byte literal sections came later; plain constant data does the same.
 - clang adds an unused function that calls CoreFoundation, only to make a link
   without CoreFoundation fail when __builtin_available is used.  These
   programs check the version without CoreFoundation, so it is left out.
 - Call frame information (.cfi_*) is dropped: the classic ld cannot read
   clang's __eh_frame, so programs have no unwind tables.

With --os=10.4, names 10.4 does not have ($DARWIN_EXTSN, which the headers
choose for realpath whenever _DARWIN_C_SOURCE is defined) become the plain
names 10.4 has.

usage: stubify.py [--os=10.4] in.s out.s
"""
import re
import sys

args = [a for a in sys.argv[1:] if not a.startswith('--os=')]
osver = next((a[5:] for a in sys.argv[1:] if a.startswith('--os=')), '')
text = open(args[0]).read()
if osver == '10.4':
    text = text.replace('$DARWIN_EXTSN', '')
src = text.split('\n')

label_re = re.compile(r'^\s*("[^"]+"|[A-Za-z_.$][\w.$]*):')
defined = set()
weak = set()
for line in src:
    m = label_re.match(line)
    if m:
        defined.add(m.group(1))
    m = re.match(r'^\s*\.(?:set|equ)\s+([^,\s]+)', line)
    if m:
        defined.add(m.group(1))
    m = re.match(r'^\s*\.(?:weak_definition|weak_def_can_be_hidden)\s+("[^"]+"|\S+)', line)
    if m:
        weak.add(m.group(1))

SHORT = {'.text': '__TEXT,__text,regular,pure_instructions',
         '.data': '__DATA,__data',
         '.const': '__TEXT,__const',
         '.const_data': '__DATA,__const',
         '.cstring': '__TEXT,__cstring,cstring_literals'}
COAL = {'__TEXT,__text': '__TEXT,__textcoal_nt,coalesced,pure_instructions',
        '__TEXT,__const': '__TEXT,__const_coal,coalesced',
        '__TEXT,__literal4': '__TEXT,__const_coal,coalesced',
        '__TEXT,__literal8': '__TEXT,__const_coal,coalesced',
        '__TEXT,__literal16': '__TEXT,__const_coal,coalesced',
        '__DATA,__data': '__DATA,__datacoal_nt,coalesced',
        '__DATA,__const': '__DATA,__datacoal_nt,coalesced',
        '__DATA,__bss': '__DATA,__datacoal_nt,coalesced'}

def seckey(spec):
    return ','.join(spec.split(',')[:2]).replace(' ', '')

branch_re = re.compile(
    r'^(\s*)(call[lw]?|jmp[lw]?|j(?:a|ae|b|be|c|e|g|ge|l|le|na|nae|nb|nbe|nc|ne|ng|nge|nl|nle|no|np|ns|nz|o|p|pe|po|s|z))'
    r'(\s+)("[^"]+"|_[\w.$]+)\s*(?:#.*)?$')
section_re = re.compile(r'^\s*\.section\s+(.*?)\s*(?:##.*)?$')
lit16 = re.compile(r'^(\s*\.section\s+__TEXT,)__literal16,16byte_literals\s*$')

used = []
out = []
cur = None        # the section the source is in
emitted = None    # the section the output is in
pending = 0       # where the directives before the next label start
CFTRAP = '___clang_at_available_requires_core_foundation_framework'
skipping = False
for line in src:
    s = line.strip()
    if CFTRAP in s and not skipping and not s.startswith('call'):
        skipping = True
    if skipping:
        if 'End function' in s:
            skipping = False
        continue
    if s.startswith('.cfi_'):
        continue
    line = lit16.sub(r'\1__const', line)
    m = section_re.match(line)
    if m or s.split('#')[0].strip() in SHORT:
        cur = m.group(1) if m else SHORT[s.split('#')[0].strip()]
        emitted = cur
        out.append(line)
        pending = len(out)
        continue
    m = label_re.match(line)
    if m and not m.group(1).lstrip('"').startswith(('L', 'l')) and cur is not None:
        want = COAL.get(seckey(cur), cur) if m.group(1) in weak else cur
        if want != emitted:
            out.insert(pending, f'\t.section\t{want}')
            emitted = want
    m = branch_re.match(line)
    if m and m.group(4) not in defined:
        sym = m.group(4)
        if sym not in used:
            used.append(sym)
        line = f'{m.group(1)}{m.group(2)}{m.group(3)}"L_stub${sym.strip(chr(34))}"'
    out.append(line)
    if s and not s.startswith(('.', '#')):
        pending = len(out)

if used:
    # Keep .subsections_via_symbols last.
    tail = []
    while out and (out[-1].strip() == '' or out[-1].strip() == '.subsections_via_symbols'):
        tail.insert(0, out.pop())
    for sym in used:
        name = sym.strip('"')
        out += ['\t.section\t__TEXT,__text,regular,pure_instructions',
                f'"L_stub${name}":',
                f'\tjmpl\t*"L_stubptr${name}"',
                '\t.section\t__IMPORT,__pointers,non_lazy_symbol_pointers',
                f'"L_stubptr${name}":',
                f'\t.indirect_symbol\t{sym}',
                '\t.long\t0']
    out += tail
open(args[1], 'w').write('\n'.join(out) + '\n')
