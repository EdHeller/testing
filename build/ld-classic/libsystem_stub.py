# libsystem_stub.py <exports.txt> <os version, e.g. 10.5> <out.s>: an assembly file that defines every libSystem export the
# given OS X version has ($ld$hide$osV$sym removes sym for that version; the $ld$ markers themselves are left out). Assembled
# and linked as a dylib, it stands in for /usr/lib/libSystem.B.dylib when linking: the classic ld reads no .tbd files.
import sys, re
names = [l.strip() for l in open(sys.argv[1]) if l.strip()]
ver = sys.argv[2]
hidden = {n.split('$', 4)[4] for n in names if n.startswith('$ld$hide$os%s$' % ver)}
# (crt1.o defines the program's own globals and dyld glue)
CRT1 = {'_NXArgc', '_NXArgv', '_environ', '___progname', '__dyld_func_lookup', 'dyld_stub_binding_helper', 'start', '__mh_execute_header'}
keep = sorted(n for n in names if not n.startswith('$ld$') and n not in hidden and n not in CRT1)
with open(sys.argv[3], 'w') as o:
    o.write('\t.text\n')
    for n in keep:
        o.write('\t.globl "%s"\n"%s":\n\tnop\n' % (n, n))
print(len(keep), 'symbols,', len(hidden), 'hidden for', ver)
