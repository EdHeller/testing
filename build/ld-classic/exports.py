#!/usr/bin/env python3
"""List the symbols a Darling dylib and the dylibs it re-exports export, for one arch.
usage: exports.py <darling usr/lib root> <dylib path under root, e.g. libSystem.B.dylib> <arch>"""
import os, re, subprocess, sys
root, top, arch = sys.argv[1:4]
seen, syms = set(), set()
def walk(path):
    if path in seen or not os.path.exists(path): return
    seen.add(path)
    out = subprocess.run(['llvm-objdump-20', '--macho', f'--arch={arch}', '--exports-trie', path],
                         capture_output=True, text=True).stdout
    found = 0
    for line in out.splitlines()[1:]:
        m = re.match(r'^\[re-export\]\s+(\S+)', line) or re.match(r'^0x[0-9A-Fa-f]+\s+(?:\[[^\]]*\]\s+)*(\S+)', line)
        if m: syms.add(m.group(1)); found += 1
    if not found:   # no export trie (PowerPC slices): the defined external symbols of the symbol table
        nm = subprocess.run(['llvm-nm-20', f'--arch={arch}', '-gU', path], capture_output=True, text=True).stdout
        for line in nm.splitlines():
            f = line.split()
            if len(f) >= 3: syms.add(f[2])
    lc = subprocess.run(['llvm-objdump-20', '--macho', f'--arch={arch}', '--private-headers', path],
                        capture_output=True, text=True).stdout
    for m in re.finditer(r'cmd LC_REEXPORT_DYLIB\n\s+cmdsize \d+\n\s+name (\S+)', lc):
        n = m.group(1)
        walk(os.path.join(root, n[len('/usr/lib/'):]) if n.startswith('/usr/lib/') else n)
walk(os.path.join(root, top))
print('\n'.join(sorted(syms)))
