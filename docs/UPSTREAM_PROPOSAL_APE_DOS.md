# Proposal for Cosmopolitan: an APE file that DOS runs by itself (draft, not sent anywhere)

Status: draft for the Cosmopolitan maintainers, written from the experience of wasm-clang (browser C/C++ playground, target "Cosmopolitan fat + DOS").
Nothing in this text has been posted, sent or pushed. The patch below was made against `jart/cosmopolitan` at `adc7a323a365`, read-only; it applies with
`git apply --check`, but it has not been compiled (no cosmocc here): treat it as a sketch. The same layout is implemented, working, in `apestub.js`
(`apeDosHeader`, `apeDosLoader`) of wasm-clang, and tested as described under "Results".

## Update: the original magic works, the proposal is much smaller

After this draft was written it turned out that the changed magic is not needed. DOS (MS-DOS EXEC, FreeDOS, DOSBox) computes the image size from e_cp with a 16 bit shift, so
`MZqFpD='` wraps to a loadable 32502 paragraph image if e_cparhdr is raised (byte 9: `0x0a` -> `0x0f`) and the free fields e_minalloc..e_lfarlc are set; the stub sits in the zero padding of the
header. That is implemented (`apeDosHeaderKeepMagic` in `apestub.js`, `docs/DOS_IN_APE.md`) and tested on FreeDOS 1.3 (reports DOS 7.10) and DOSBox-X, with stock loaders, `ape`, binfmt_misc and the boot path
untouched. For upstream only `apelink.c` would change (an opt-in flag that writes those fields and the stub; no loader, `ape-m1.c`, `isapemagic.c` or `-G` changes). The sections below describe the first,
changed-magic design and its patch; read them as the alternative that is no longer needed.

## What it does

An APE file is started on DOS by the DOS loader itself, without a helper such as `APEDOS.EXE`: the same bytes run as a 32-bit DOS program (the file carries a DJGPP
program and a 1 KB real-mode stub that unpacks and runs it), as a shell script on Unix, as a PE on Windows and as ELF/Mach-O through the usual APE routes.
Opt-in (`apelink -D STUB`); files made without it are byte for byte what they were.

Why the old magic cannot be used. `MZqFpD='` read as an MZ header gives e_cblp = 0x4671, e_cp = 0x4470 (17520 pages = 9 MB claimed), e_crlc = 0x273d (10045
relocations read from the shell script) and e_cparhdr = 0x0a0a (41120 bytes of header). DOS refuses or corrupts memory (DOSBox-X hung). The new magic is chosen
so that the same eight bytes are a valid DOS header and a harmless first line for the shells.

## The header (bytes of the file; DOS fields little endian)

    offset  bytes            DOS field                 shells
    0       4d 5a            e_magic "MZ"              line 1: MZ=a   (an assignment: three letters, one lower case, no control character)
    2       3d 61            e_cblp = 0x613d (24893)   
    4       0a 00            e_cp = 10 (0x000a)        the newline ends line 1; the NUL is the first byte of line 2
    6       23 00            e_crlc = 35 ("#")         line 2 is a comment from the "#" to the newline at byte 27
    8       <o/16>           e_cparhdr = module offset / 16 (0x0100 for the usual layout: the module at 0x1000)
    10      00 0b  00 0b     e_minalloc = e_maxalloc = 0x0b00 paragraphs (the module has 64 KB to itself)
    14      00 08  00 10     e_ss:e_sp = 0x0800:0x1000 (module + 0x8000 + 0x1000: not in the code)
    18      00 00            e_csum
    20      02 00  00 00     e_ip = 2 (the relocations patch word 0 of the module), e_cs = 0
    24      <r>              e_lfarlc: file offset of 35 relocations of 4 zero bytes (140 bytes)
    26      00 0a            e_ovno; the 0x0a is the newline that ends the comment
    28      4d 5a 3d 27      line 3:  MZ='  opens the string that apelink's text has always closed at byte 40 (then ` <<'justine..'` and the heredoc, as before)
    32..39  00 ...
    40      27 20 3c 3c ...  unchanged APE text, e_lfanew (PE header offset) at 60 unchanged, everything after as before

DOS computes the file size as (e_cp-1)*512 + e_cblp = 29501 bytes, and loads from e_cparhdr*16 on: the module is the 25405 bytes at 0x1000, which are zero padding
that apelink leaves between the headers and the first ELF segment. The loaded size is below the 64 KB the stub keeps; the file may be any length longer
(an overlay). The 10 pages claim is the point: the shells need the byte after the low byte of e_cp to be a non-control character or to sit after the
first newline, and an e_cp whose high byte is a printable character would claim more than a megabyte.

Constraints that fixed these bytes (all found by test, see "Results"):
* zsh executes a file that the kernel refuses (ENOEXEC) as a script only when its first line has three letters, one of them lower case (`MZ='` fails, `MZ=Q` fails, `MZ=a` works).
* dash (`dash -c ./file`, therefore `system()` and `make` on Debian and Ubuntu) refuses the file when the first line has a byte of 0x00-0x08, 0x10-0x1a or 0x1c-0x1f. That is why the newline is byte 4 and e_cp is 10.
* line 2 is a comment so that the DOS header fields can hold any value but 0x0a. NUL at its start is skipped by bash, dash and busybox; zsh prints
  `file:2: permission denied:` to stderr when it is given the file name (`zsh file`) and goes on; `zsh -c ./file`, exec from zsh and bash are silent.
* e_lfanew at byte 60 and the PE headers stay where they are: Windows only needs the "MZ" and that offset.

## The stub contract

The module at e_cparhdr*16 is a real-mode program for any DOS with a 386 (the carried program needs one anyway), at most 16 KB (the check in the patch), and it must not
contain the byte 0x27 anywhere (it lies inside the shell string). On entry: the usual MZ registers, the 35 zero relocations have added the load segment to word 0, e_ip = 2.
`build/dos/apestub.asm` (1094 bytes) does: shrink its memory block, find the environment, read its own path (DOS 3+), choose a directory (TMP, TEMP, else the file's own),
create `APxxxx.EXE`, find the program, copy it, EXEC it with the command tail and FCBs of its own PSP, delete the temporary file, exit with the program's exit code.
Where the program is: (1) in the stub's words at offsets 4 and 8 (`payoff`, `paysize`, 32 bit) when the linker filled them in; (2) otherwise a 48 byte trailer at the end of the file:
`"CDOSNAT1"`, u64 offset, u64 size, 16 unused bytes, `"CDOSNAT1"`, or right before the offset in a macOS trailer `"CSDLNAT1"` that is last. (1) lets a zip archive follow
(zipos assets: `zip -A` appends and moves the end of the file); wasm-clang uses (2) because nothing is appended after it.

## apelink patch (sketch)

`-D STUB` bundles the stub; with the Windows bit in `-V` the dos header above replaces `MZqFpD='\n\n` + `FinishGeneratingDosHeader`, and the stub and the relocations are put
into the prologue behind the headers (before the first segment). The BIOS boot sector (`CopyMasterBootRecord`) starts with the MZ header and cannot coexist: it is left out with `-D`.
The loaders (`ape/loader.c`, `ape/ape-m1.c`) and `IsApeMagic` accept the new magic; other tools that test for `MZqFpD='` (`apesign`, `apesigdump`, `assimilate`,
`pledge`, `findape`, `getprogramexecutablename_test`) need the same one-line change and are not in this sketch.

```diff
--- a/tool/build/apelink.c	2026-12-08 09:01:36.214447507 +0000
+++ b/tool/build/apelink.c	2026-12-08 09:01:47.181340450 +0000
@@ -149,6 +149,12 @@
   "  -B         force bypassing of any binfmt_misc loader\n"   \
   "             by using alternative 'APEDBG=' file magic\n"   \
   "\n"                                                         \
+  "  -D STUB    make the file start on dos by itself: STUB is\n" \
+  "             a real mode program (at most 16kb, no 0x27\n"  \
+  "             byte) that the dos header points at. needs the\n" \
+  "             windows bit in -V. replaces the 'MZqFpD='\n"   \
+  "             magic by \"MZ=a\\n\\0#\", see ape/loader.c\n"      \
+  "\n"                                                         \
   "ARGUMENTS\n"                                                \
   "\n"                                                         \
   "  OUTPUT     is your ape executable\n"                      \
@@ -259,6 +265,10 @@
 static bool force_bypass_binfmt_misc;
 static bool generate_debuggable_binary;
 static bool dont_path_lookup_ape_loader;
+static char *dos_stub;
+static size_t dos_stub_size;
+static char *r_dos_e_cparhdr;
+static char *r_dos_e_lfarlc;
 static Hacl_Hash_Blake2b_state_t *hasher;
 _Alignas(4096) static char prologue[1048576];
 static const char *macos_silicon_loader_source_path;
@@ -373,6 +383,24 @@
   HashInput(str, strlen(str));
 }
 
+static char *LoadFile(const char *path, size_t *out_size) {
+  int fd;
+  char *data;
+  ssize_t size;
+  if ((fd = open(path, O_RDONLY)) == -1)
+    DieSys(path);
+  if ((size = lseek(fd, 0, SEEK_END)) == -1)
+    DieSys(path);
+  data = Malloc(size + 1);
+  if (pread(fd, data, size, 0) != size)
+    DieSys(path);
+  if (close(fd))
+    DieSys(path);
+  HashInput(data, size);
+  *out_size = size;
+  return data;
+}
+
 static char *LoadSourceCode(const char *path) {
   int fd;
   size_t i;
@@ -997,7 +1025,7 @@
 static void GetOpts(int argc, char *argv[]) {
   int opt, bits;
   bool got_support_vector = false;
-  while ((opt = getopt(argc, argv, "hvgsGBo:l:k:S:M:V:")) != -1) {
+  while ((opt = getopt(argc, argv, "hvgsGBD:o:l:k:S:M:V:")) != -1) {
     switch (opt) {
       case 'o':
         outpath = optarg;
@@ -1042,6 +1070,10 @@
         HashInputString("-G");
         dont_path_lookup_ape_loader = true;
         break;
+      case 'D':
+        HashInputString("-D");
+        dos_stub = LoadFile(optarg, &dos_stub_size);
+        break;
       case 'M':
         HashInputString("-M");
         macos_silicon_loader_source_path = optarg;
@@ -1672,6 +1704,35 @@
   return stpcpy(p, "; then\n");
 }
 
+static char *TerminateDosHeader(char *p);
+
+// the dos header when -D is used. dos reads it as an exe: e_cblp=0x613d
+// ("=a"), e_cp=10 (the newline), e_crlc=0x23 ("#"), and loads 25.4kb of
+// the file from e_cparhdr*16 on (this is where the stub goes, see
+// PlaceDosStub). shells read line 1 as the assignment MZ=a (three letters
+// one of them lower case: zsh runs it as a script; no control character:
+// dash does too), line 2 (NUL # and header fields: any byte but newline)
+// as a comment, and line 3 starts the string that terminates at byte 40.
+static char *GenerateDosStubHeader(char *p) {
+  p = mempcpy(p, "MZ=a\n\0#\0", 8);  //  0: e_magic e_cblp e_cp e_crlc
+  r_dos_e_cparhdr = p;
+  p = WRITE16LE(p, 0);       //  8: e_cparhdr: module offset / 16 (fixed up)
+  p = WRITE16LE(p, 0x0b00);  // 10: e_minalloc: 64kb from the module start
+  p = WRITE16LE(p, 0x0b00);  // 12: e_maxalloc
+  p = WRITE16LE(p, 0x0800);  // 14: e_ss: module + 32kb, not in the code
+  p = WRITE16LE(p, 0x1000);  // 16: e_sp
+  p = WRITE16LE(p, 0);       // 18: e_csum
+  p = WRITE16LE(p, 2);       // 20: e_ip: the zero relocs patch word 0
+  p = WRITE16LE(p, 0);       // 22: e_cs
+  r_dos_e_lfarlc = p;
+  p = WRITE16LE(p, 0);       // 24: e_lfarlc: 35 zero relocs (fixed up)
+  p = WRITE16LE(p, 0xa00);   // 26: e_ovno: ends the comment (newline)
+  p = mempcpy(p, "MZ='", 4);  // 28: opens the string
+  memset(p, 0, 8);
+  p += 8;                     // 32: ... up to byte 40
+  return TerminateDosHeader(p);
+}
+
 static char *FinishGeneratingDosHeader(char *p) {
   p = WRITE16LE(p, 0x1000);  // 10: MZ: lowers upper bound load / 16
   p = WRITE16LE(p, 0xf800);  // 12: MZ: roll greed on bss
@@ -1688,7 +1749,10 @@
   p = WRITE16LE(p, 0);       // 34
   p = WRITE16LE(p, 0);       // 36
   p = WRITE16LE(p, 0);       // 38
+  return TerminateDosHeader(p);
+}
 
+static char *TerminateDosHeader(char *p) {
   // terminate the shell quote started earlier in the ape magic. the big
   // concern with shell script quoting, is that binary content might get
   // generated in the dos stub which has an ascii value that is the same
@@ -1717,6 +1781,35 @@
   return WRITE32LE(p, 0);
 }
 
+// the stub (module) and 35 zero relocations go behind the headers. dos loads
+// the file up to byte 9*512+0x613d, so the stub has to be inside that, and
+// the bytes of e_cparhdr and e_lfarlc must not be newlines (see above)
+static bool HasNewline16(unsigned x) {
+  return (x & 255) == '\n' || ((x >> 8) & 255) == '\n';
+}
+
+static char *PlaceDosStub(char *p) {
+  char *relocs, *stub;
+  if (!dos_stub_size || dos_stub_size > 16384 ||
+      memchr(dos_stub, 0x27, dos_stub_size)) {
+    Die("-D", "stub must be 1..16384 bytes and have no 0x27 byte");
+  }
+  relocs = prologue + ROUNDUP(p - prologue, 16);
+  while (HasNewline16(relocs - prologue) ||
+         HasNewline16((relocs + 144 - prologue) / 16)) {
+    relocs += 16;
+  }
+  stub = relocs + 144;
+  if (stub - prologue + dos_stub_size > 9 * 512 + 0x613d) {
+    Die("-D", "headers too big: the stub would be out of reach for dos");
+  }
+  memset(relocs, 0, 144);
+  WRITE16LE(r_dos_e_cparhdr, (stub - prologue) / 16);
+  WRITE16LE(r_dos_e_lfarlc, relocs - prologue);
+  memcpy(stub, dos_stub, dos_stub_size);
+  return stub + dos_stub_size;
+}
+
 static char *CopyMasterBootRecord(char *p) {
   Elf64_Off off;
   Elf64_Shdr *shdr;
@@ -1988,6 +2081,8 @@
       if (support_vector & (_HOSTWINDOWS | _HOSTMETAL)) {
         p = FinishGeneratingDosHeader(p);
       }
+    } else if ((support_vector & _HOSTWINDOWS) && dos_stub) {
+      p = GenerateDosStubHeader(p);
     } else if (support_vector & _HOSTWINDOWS) {
       p = stpcpy(p, "MZqFpD='\n\n");
       p = FinishGeneratingDosHeader(p);
@@ -1999,7 +2094,8 @@
         p = stpcpy(p, "jartsr=\n");
       }
     }
-    if (support_vector & _HOSTMETAL) {
+    if ((support_vector & _HOSTMETAL) && !dos_stub) {
+      // the boot sector starts with the mz header, which -D replaces
       p = CopyMasterBootRecord(p);
     }
     p = stpcpy(p, "\n");
@@ -2295,6 +2391,9 @@
   for (i = 0; i < inputs.n; ++i) {
     p = SecondPass2(p, inputs.p + i);
   }
+  if (dos_stub) {
+    p = PlaceDosStub(p);
+  }
   prologue_bytes = p - prologue;
 
   // write the output file
--- a/ape/loader.c	2026-12-08 09:01:36.216452378 +0000
+++ b/ape/loader.c	2026-12-08 09:01:36.256481619 +0000
@@ -1093,6 +1093,7 @@
      3. all elf printf lines must exist in the first 8192 bytes of file
      4. elf program headers may appear anywhere in the binary */
   if (READ64(ebuf->buf) == READ64("MZqFpD='") ||
+      READ64(ebuf->buf) == READ64("MZ=a\n\0#") ||  // apelink -D
       READ64(ebuf->buf) == READ64("jartsr='") ||
       READ64(ebuf->buf) == READ64("APEDBG='")) {
     for (p = ebuf->buf; p < pe; ++p) {
--- a/ape/ape-m1.c	2026-12-08 09:01:36.216501410 +0000
+++ b/ape/ape-m1.c	2026-12-08 09:01:36.256678252 +0000
@@ -1105,6 +1105,7 @@
      3. all elf printf lines must exist in the first 8192 bytes of file
      4. elf program headers may appear anywhere in the binary */
   if (READ64(ebuf->buf) == READ64("MZqFpD='") ||
+      READ64(ebuf->buf) == READ64("MZ=a\n\0#") ||  // apelink -D
       READ64(ebuf->buf) == READ64("jartsr='") ||
       READ64(ebuf->buf) == READ64("APEDBG='")) {
     for (p = ebuf->buf; p < pe; ++p) {
--- a/libc/calls/isapemagic.c	2026-12-08 09:01:36.218614524 +0000
+++ b/libc/calls/isapemagic.c	2026-12-08 09:01:36.257127529 +0000
@@ -25,6 +25,7 @@
 bool IsApeLoadable(char buf[8]) {
   return READ32LE(buf) == READ32LE("\177ELF") ||
          READ64LE(buf) == READ64LE("MZqFpD='") ||
+         READ64LE(buf) == READ64LE("MZ=a\n\0#") ||
          READ64LE(buf) == READ64LE("jartsr='");
 }
 
@@ -33,5 +34,6 @@
  */
 bool IsApeMagic(const char buf[8]) {
   return READ64LE(buf) == READ64LE("MZqFpD='") ||
+         READ64LE(buf) == READ64LE("MZ=a\n\0#") ||
          READ64LE(buf) == READ64LE("jartsr='");
 }
```

How a program is put into such a file today (wasm-clang): `apelink -D` (or the same bytes written afterwards by `apeDosHeader`), then the DJGPP program and the 48 byte trailer
appended; the stub is `build/dos/apestub.asm` (nasm); the program is a DJGPP COFF with CWSDSTUB.EXE in front (CWSDPMI inside the file, so no DPMI host is needed).

## Results (wasm-clang, this container: DOSBox-X 2024.03.01, FreeDOS 1.3 on QEMU 8.2.2 with a real FAT image, qemu-aarch64 8.2.2, bash 5.2, dash 0.5.12, zsh 5.9, busybox 1.36)

`tests/playground/pg_cosmo_dos_self_test.js` builds "Cosmopolitan fat + DOS" in the playground and runs the downloaded `program.com`:
* DOSBox-X: `PROGRAM.COM x y` and the same bytes as `PROG.EXE`: arguments reach the program; no temporary file left.
* FreeDOS 1.3: arguments, exit code 5 and 0, temporary file removed from the current directory and from `TMP`.
* Linux x86-64: exec directly (exit code, arguments), `sh`, `bash`, `dash`, `busybox sh`, `zsh` with the file name, and `bash`/`zsh`/`dash`/`sh -c ./file`.
* ARM64 half: the ARM64 loader that the file carries, under `qemu-aarch64-static`: runs, exit code 5.
* PE: `tests/playground/pecheck.js` (headers, sections, imports) passes; not run on Windows.
* SDL3 sample (macOS trailer last): DOS header intact, DOS trailer in front of the macOS copy, the DOS program starts from `PROGRAM.COM` by itself and draws.
* The plain "Cosmopolitan fat" target is byte for byte what it was before the change.
* `tests/dos/ape_stub_test.js`: the stub alone with a hand-made file; also with `payoff`/`paysize` filled in and a zip-like tail.

## Compatibility risks and open points

1. **MS-DOS is unverified.** e_cblp = 0x613d is above 511, which the format description calls invalid. DOSBox-X and FreeDOS compute the size as above and load it; real MS-DOS 6.x/7.x and
   Windows' NTVDM were not available. If an MS-DOS refuses, `APEDOS.EXE`-style launchers remain the fallback (wasm-clang still offers `APEDOS.EXE`, which reads the same trailer).
2. **`MZqFpD` no longer matches** for files made with `-D`: `binfmt_misc` registrations (`:APE:M::MZqFpD::/usr/bin/ape:`) do not pick them up (the kernel returns ENOEXEC and the shell takes over, so
   they run, with the shell script's own loader). A registration for the new magic is `:APE-DOS:M::MZ=a\x0a\x00#::/usr/bin/ape:`. Other `MZ` registrations (Wine) may catch the file
   because it starts with `MZ`; they already can for the old magic, but they would now also see a "valid" DOS header.
3. **Older loaders reject the new magic.** An installed `ape` and the shared `~/.ape-1.10` loader of other APE files print `didn't embed ELF magic`. wasm-clang links with `-G` (no `$PATH` lookup of `ape`), and the unpacked loader gets another file name (`.ape-d.10`) so that a stale loader of the same version is not picked. Upstream, the loader needs the new magic and the version string
   should change with it.
4. **BIOS boot (`-V` with metal)** does not work with `-D`: the first bytes `4d 5a 3d 61 0a 00` decode as `dec bp; pop dx; cmp ax,0x0a61; add [bx+si],al ...` and the boot code at byte 64 is not reached. A bootable
   file and a DOS file are different builds.
5. **Shells.** `zsh file` prints one harmless error line (above). ksh/mksh refuse files that begin with `MZ`, as before. macOS `sh`/`zsh`, FreeBSD, NetBSD and OpenBSD shells were not tested.
6. **Zip assets** (`zip -A`) append after the end of the file: use the `payoff`/`paysize` fields of the stub (above), not the trailer.
7. **Memory.** The stub asks for about 70 KB (module 25 KB + 0x0b00 paragraphs) and gives back what it does not need; the carried program is run after the stub has shrunk itself, so it gets conventional memory minus the stub.
8. **`isapemagic`, `apesign`, `assimilate`** treat the new magic as a non-APE file until they are changed. `assimilate` writes an ELF header over the first bytes; with the new header it needs the same recognition.
9. The stub writes a temporary file next to the program or into `TMP`/`TEMP`: read-only media need `TMP`. A DPMI-less machine runs the program because CWSDPMI is inside CWSDSTUB.EXE.
