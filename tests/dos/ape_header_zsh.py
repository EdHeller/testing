#!/usr/bin/env python3
"""Probe: can one file start with a header that DOS reads as an MZ executable AND that a POSIX shell reads as the opening of a quoted string?

    python3 tests/dos/ape_header_probe.py <output folder>      (then run the .EXE in DOSBox-X: tests/dos/dosbox.js, and with sh/bash/dash)

The first bytes are  M Z = ' <newline>.  The shell sees the assignment  MZ='  and a quote that swallows everything up to the next quote (as in an APE).
DOS sees e_cblp = 0x273d ("='"), e_cp = 0x000a (the newline and a zero byte): an image of (10-1)*512+10045 = 14653 bytes, whatever the file size is.
The module (a small real-mode program) starts after the 64 byte header and must not contain a quote byte (0x27) before the shell text that closes the string.
"""
import os, struct, sys
out = sys.argv[1]
os.makedirs(out, exist_ok=True)
S = 0x0101*512-512+0x273d
hdr = bytearray(64)
hdr[0:8] = b"MZ='\x01\x01q\n"
#                   e_cblp  e_cp   crlc cparhdr min  max   ss  sp  csum ip cs  lfarlc
struct.pack_into('<HHHHHHHHH', hdr, 8, 4, 0x20, 0x20, 0, 0x100, 0, 2, 0, 0x400)  # e_cblp/e_cp/e_crlc come from the text MZ='<01><01>q<nl>; ip=2: the first code word is patched by the zero relocations
msg = b"DOS read the APE header and ran its stub.\r\n$"
code = b'\0\0' + bytes([0x0e, 0x1f, 0xba, 0, 0, 0xb4, 0x09, 0xcd, 0x21, 0xb8, 0x05, 0x4c, 0xcd, 0x21])  # push cs; pop ds; mov dx,msg; mov ah,9; int 21h; mov ax,4c05h; int 21h
code = code[:5] + struct.pack('<H', len(code)) + code[7:]
body = bytearray(hdr) + code + msg
assert b"'" not in body[4:], "a quote byte inside the DOS part would end the shell string"
body += b"\0" * (S - len(body))   # includes the (zero) relocation table at 0x400: 0x0a71 entries
tail = b"'\nprintf 'shell side ran, args: %s\\n' \"$*\"\nexit 0\n"      # closes the string; the rest of a real file (ELF, PE, ...) would follow
body += tail + os.urandom(3_000_000)                                  # far more than DOS could load: DOS only loads the claimed image
open(os.path.join(out, "APEZSH.EXE"), "wb").write(body)
print("wrote", os.path.join(out, "APEZSH.EXE"), len(body), "bytes")
