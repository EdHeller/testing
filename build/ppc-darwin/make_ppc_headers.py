#!/usr/bin/env python3
"""Adds 32-bit PowerPC to a copy of this project's macOS C headers (sysroot-macos-headers).

Current macOS headers choose their machine headers between i386 and arm only; PowerPC was removed after 10.6. This
puts a PowerPC case into every such choice and supplies the PowerPC files:

  - from Apple's open-source xnu-1228.15.4 (Mac OS X 10.5.8), the last kernel with PowerPC: bsd/ppc (as ppc/),
    osfmk/mach/ppc (as mach/ppc/) and libkern/ppc (as libkern/ppc/);
  - for files that current headers have and 10.5 did not (ppc/_endian.h, _limits.h, _mcontext.h and a few
    others), PowerPC versions written here or adapted from the i386 ones (PowerPC Macs are ILP32 like i386 but
    big-endian).

usage: make_ppc_headers.py <xnu-1228 source> <usr/include to change in place>
"""
import os
import re
import shutil
import sys

xnu, inc = sys.argv[1], sys.argv[2]

def copy_dir(src, dst):
    os.makedirs(dst, exist_ok=True)
    for f in sorted(os.listdir(src)):
        if f.endswith('.h'):
            shutil.copy(os.path.join(src, f), os.path.join(dst, f))

copy_dir(os.path.join(xnu, 'bsd/ppc'), os.path.join(inc, 'ppc'))
copy_dir(os.path.join(xnu, 'osfmk/mach/ppc'), os.path.join(inc, 'mach/ppc'))
copy_dir(os.path.join(xnu, 'libkern/libkern/ppc'), os.path.join(inc, 'libkern/ppc'))
for f in ('decodePPC.h', 'exec.h', 'reboot.h'):   # kernel internals
    p = os.path.join(inc, 'ppc', f)
    if os.path.exists(p):
        os.remove(p)

def write(rel, text):
    with open(os.path.join(inc, rel), 'w') as o:
        o.write(text)

# Files current headers include that 10.5's PowerPC headers did not have.
write('ppc/_endian.h', '''/* PowerPC: big-endian (written for this project; the i386 file says little-endian) */
#ifndef _PPC___ENDIAN_H_
#define _PPC___ENDIAN_H_
#include <sys/__endian.h>
#define __DARWIN_BYTE_ORDER     __DARWIN_BIG_ENDIAN
#if defined(KERNEL) || (!defined(_POSIX_C_SOURCE) || defined(_DARWIN_C_SOURCE))
#define BYTE_ORDER      __DARWIN_BYTE_ORDER
#endif
#endif
''')
write('ppc/_mcontext.h', '''/* PowerPC: the machine context of a signal (10.5 defined it in ppc/_structs.h) */
#ifndef _PPC__MCONTEXT_H_
#define _PPC__MCONTEXT_H_
#define __need_struct_mcontext
#include <ppc/_structs.h>
#ifndef _MCONTEXT_T
#define _MCONTEXT_T
typedef _STRUCT_MCONTEXT *mcontext_t;
#endif
#endif
''')
# ILP32 and the same C types as i386: these can be shared.
for f in ('_limits.h', 'limits.h', '_param.h'):
    src = open(os.path.join(inc, 'i386', f)).read()
    src = src.replace('_I386_', '_PPC_').replace('I386_', 'PPC_')
    src = re.sub(r'#if\s+defined\s*\(\s*__i386__\s*\)\s*\|\|\s*defined\s*\(\s*__x86_64__\s*\)', '#if defined(__ppc__)', src)
    write('ppc/' + f, src)
# math.h's machine part: nothing in the i386 one is i386-specific (float_t follows __FLT_EVAL_METHOD__, which is 0
# on PowerPC; the classification macros use compiler builtins)
os.makedirs(os.path.join(inc, 'architecture/ppc'), exist_ok=True)
src = open(os.path.join(inc, 'architecture/i386/math.h')).read()
write('architecture/ppc/math.h', src.replace('__MATH__', '__PPC_MATH__'))
for f in ('dis_tables.h', 'smp.h', 'fasttrap_isa.h'):   # DTrace and kernel internals
    write('ppc/' + f, '/* nothing for PowerPC */\n')
# libkern/_OSByteOrder.h's machine part: the compiler's byte swaps work for any CPU.
src = open(os.path.join(inc, 'libkern/i386/_OSByteOrder.h')).read()
write('libkern/ppc/_OSByteOrder.h', src.replace('I386', 'PPC'))
write('mach/ppc/fp_reg.h', '/* nothing for PowerPC */\n')

# Every chooser between i386 and arm gets a PowerPC case right after its i386 case.
inc_re = re.compile(r'^\s*#\s*include\s+([<"])((?:mach/|libkern/)?i386/([\w.]+))[>"]')
changed = []
for root, _, files in os.walk(inc):
    if set(os.path.relpath(root, inc).split(os.sep)) & {'ppc', 'i386', 'arm', 'arm64'}:
        continue
    for f in files:
        if not f.endswith('.h'):
            continue
        p = os.path.join(root, f)
        lines = open(p, errors='surrogateescape').read().split('\n')
        out, did = [], False
        for i, line in enumerate(lines):
            out.append(line)
            m = inc_re.match(line)
            if not m:
                continue
            prev = lines[i - 1] if i else ''
            nxt = lines[i + 1] if i + 1 < len(lines) else ''
            if '__i386__' not in prev or not re.match(r'\s*#\s*(elif|else)', nxt):
                continue
            ppcpath = m.group(2).replace('i386/', 'ppc/')
            if not os.path.exists(os.path.join(inc, ppcpath)):
                sys.exit(f'{p}: no PowerPC file for {m.group(2)}')
            close = '>' if m.group(1) == '<' else '"'
            out += ['#elif defined (__ppc__) || defined (__ppc64__)', f'#include {m.group(1)}{ppcpath}{close}']
            did = True
        if did:
            open(p, 'w', errors='surrogateescape').write('\n'.join(out))
            changed.append(os.path.relpath(p, inc))
# setjmp.h: PowerPC's jmp_buf (the 32-bit size of xnu-1228's bsd/ppc/setjmp.h: 26 general registers, 18 doubles
# and the vector registers' 129 words, and one more)
sj = os.path.join(inc, 'setjmp.h')
src = open(sj).read()
old = '#else\n#\terror Undefined platform for setjmp'
assert old in src, 'setjmp.h: platform list not found'
open(sj, 'w').write(src.replace(old, '''#elif defined(__ppc__)

#define _JBLEN (26 + 18*2 + 129 + 1)
typedef int jmp_buf[_JBLEN];
typedef int sigjmp_buf[_JBLEN + 1];

''' + old, 1))
changed.append('setjmp.h')
# mach_port_context_t came after 10.5 (current mach/message.h uses it)
vt = os.path.join(inc, 'mach/ppc/vm_types.h')
src = open(vt).read()
end = '#endif\t/* _MACH_PPC_VM_TYPES_H_ */'
assert end in src
open(vt, 'w').write(src.replace(end, '#ifndef ASSEMBLER\ntypedef mach_vm_address_t mach_port_context_t;\n#endif\n' + end))

# sys/cdefs.h lists the architectures the headers take
cdefs = os.path.join(inc, 'sys/cdefs.h')
src = open(cdefs).read()
old = '#elif !defined(__sys_cdefs_arch_unknown__) && defined(__arm64__)\n'
assert old in src, 'sys/cdefs.h: architecture list not found'
src = src.replace(old, old + '#elif !defined(__sys_cdefs_arch_unknown__) && defined(__ppc__)\n', 1)
# PowerPC Mac OS X had both the legacy and the UNIX03 functions, as i386 did (current headers assume any other CPU
# has only UNIX03 ones, with plain names)
old = '#ifdef XNU_PLATFORM_MacOSX\n/* Platform: MacOSX */\n#if defined(__i386__)\n'
assert old in src, 'sys/cdefs.h: MacOSX platform settings not found'
src = src.replace(old, old.replace('defined(__i386__)', 'defined(__i386__) || defined(__ppc__)'), 1)
# $DARWIN_EXTSN names came in 10.5; the PowerPC targets are 10.3 and 10.4
old = '#define __DARWIN_SUF_EXTSN              "$DARWIN_EXTSN"\n'
assert old in src, 'sys/cdefs.h: __DARWIN_SUF_EXTSN not found'
src = src.replace(old, '#if defined(__ppc__)\n#define __DARWIN_SUF_EXTSN              /* nothing */\n#else\n' + old + '#endif\n', 1)
# ctype's inline functions call ___tolower, ___toupper and ___runetype, which may not be in 10.3's libSystem; on
# PowerPC call isalpha, tolower and the rest, which every version has
old = '#endif /* !_CDEFS_H_ */'
assert old in src, 'sys/cdefs.h: end of guard not found'
src = src.replace(old, '#if defined(__ppc__) && !defined(_DONT_USE_CTYPE_INLINE_)\n#define _DONT_USE_CTYPE_INLINE_ 1\n#endif\n' + old, 1)
open(cdefs, 'w').write(src)
changed.append('sys/cdefs.h')

# With ctype's inline functions off (sys/cdefs.h above), libstdc++'s ctype<char> still asks for a character's class bits
# through __maskrune and __istype: on PowerPC they are made from the classic functions, which every version has
ct = os.path.join(inc, '_ctype.h')
src = open(ct).read()
old = '#endif /* !_CTYPE_H_ */'
assert src.count(old) == 1, '_ctype.h: end of guard not found'
src = src.replace(old, """#if defined(__ppc__) && defined(_DONT_USE_CTYPE_INLINE_)
__BEGIN_DECLS
int isalnum(int); int isalpha(int); int iscntrl(int); int isdigit(int); int isgraph(int); int islower(int);
int isprint(int); int ispunct(int); int isspace(int); int isupper(int); int isxdigit(int);
__END_DECLS
static __inline unsigned long __maskrune(__darwin_ct_rune_t _c, unsigned long _f) {
\tunsigned long _m = 0;
\tif (_c < -1 || _c > 255) return 0;
\tif (isupper(_c)) _m |= _CTYPE_U;
\tif (islower(_c)) _m |= _CTYPE_L;
\tif (isalpha(_c)) _m |= _CTYPE_A;
\tif (isdigit(_c)) _m |= _CTYPE_D;
\tif (isxdigit(_c)) _m |= _CTYPE_X;
\tif (isspace(_c)) _m |= _CTYPE_S;
\tif (isprint(_c)) _m |= _CTYPE_R;
\tif (isgraph(_c)) _m |= _CTYPE_G;
\tif (ispunct(_c)) _m |= _CTYPE_P;
\tif (iscntrl(_c)) _m |= _CTYPE_C;
\tif (_c == ' ' || _c == '\\t') _m |= _CTYPE_B;
\treturn _m & _f;
}
static __inline int __istype(__darwin_ct_rune_t _c, unsigned long _f) { return !!__maskrune(_c, _f); }
#endif
""" + old)
open(ct, 'w').write(src)
changed.append('_ctype.h')
# stdin, stdout and stderr: 10.3 and 10.4 programs that are not UNIX03 use __sF[], as Libc-498's stdio.h has them
# (__stdinp and the others are not in 10.3)
st = os.path.join(inc, '_stdio.h')
src = open(st).read()
old = 'extern FILE *__stdinp __swift_nonisolated_unsafe;\nextern FILE *__stdoutp __swift_nonisolated_unsafe;\nextern FILE *__stderrp __swift_nonisolated_unsafe;\n'
assert old in src, '_stdio.h: __stdinp not found'
src = src.replace(old, '#if defined(__ppc__) && !__DARWIN_UNIX03\nextern FILE __sF[];\n#else\n' + old + '#endif\n', 1)
old = '#define\tstdin\t__stdinp\n#define\tstdout\t__stdoutp\n#define\tstderr\t__stderrp\n'
assert old in src, '_stdio.h: stdin definitions not found'
src = src.replace(old, '#if defined(__ppc__) && !__DARWIN_UNIX03\n#define\tstdin\t(&__sF[0])\n#define\tstdout\t(&__sF[1])\n#define\tstderr\t(&__sF[2])\n#else\n' + old + '#endif\n', 1)
open(st, 'w').write(src)
changed.append('_stdio.h')
print(len(changed), 'headers now choose PowerPC too:', ' '.join(sorted(changed)))
