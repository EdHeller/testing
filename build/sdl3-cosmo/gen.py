#!/usr/bin/env python3
"""Generates the C file for libSDL3.a on Cosmopolitan: a layer that loads the platform's own SDL3
shared library (SDL3.dll, libSDL3.so.0 or libSDL3.dylib) with cosmo_dlopen() the first time any SDL
function is called, and forwards every SDL call to it through cosmo_dltramp().

Every exported SDL function becomes a tiny assembly stub that loads its index and jumps to a common
dispatcher, so the forwarding does not depend on the function's signature (structs by value,
variadic functions and so on all work), and no SDL header is parsed.

Usage: gen.py symbols.txt out.c helpers-dir dlopen-helper.c SDL3-include-dir
"""
import sys

names = [l.strip() for l in open(sys.argv[1]) if l.strip()]
# Functions of SDL that call back into the program (the program's main, SDL_AppInit, SDL_AppIterate ...) are not forwarded: on Windows
# SDL3.dll calls a function pointer with the Microsoft calling convention, which a Cosmopolitan program (System V) cannot be called with.
# The program-side versions below do the same job on every system without a callback from the library.
# The printf style functions are done in the program too: the Microsoft convention passes the floating point arguments of a
# variadic call differently, which a generic forwarder cannot know about.
OWN = {"SDL_RunApp", "SDL_EnterAppMainCallbacks", "SDL_RenderDebugTextFormat", "SDL_snprintf", "SDL_asprintf",
       "SDL_Log", "SDL_LogTrace", "SDL_LogVerbose", "SDL_LogDebug", "SDL_LogInfo", "SDL_LogWarn", "SDL_LogError", "SDL_LogCritical"}
# (SDL_SetError and SDL_LogMessage are the program's too; the library's own are called with "%s" and the formatted text, as __sdl3_g_<name>)
PRIVATE = {"SDL_SetError", "SDL_LogMessage"}
names = [n for n in names if n not in OWN]

# The prototypes, read from the SDL headers: for every function that has a fixed list of parameters, there is a typed wrapper that
# calls the DLL with the Microsoft calling convention when running on Windows (cosmo_dltramp() converts integer arguments only:
# a call like SDL_RenderLine(renderer, 1.0f, 2.0f, 3.0f, 4.0f) or one that takes a struct by value would go wrong).
import glob, re
def read_prototypes(include_dir):
    text = ''
    for f in sorted(glob.glob(include_dir + '/*.h')):
        t = open(f, encoding='utf8', errors='replace').read()
        t = re.sub(r'/\*.*?\*/', '', t, flags=re.S)
        t = re.sub(r'//[^\n]*', '', t)
        text += t + '\n'
    pat = re.compile(r'extern\s+SDL_DECLSPEC\s+((?:[^;{}()]|\([^()]*\))*?)\s*SDLCALL\s+(\w+)\s*\(([^;{}]*?)\)\s*((?:\w+\([^;]*?\)\s*)*);', re.S)
    found = {}
    for m in pat.finditer(text):
        found[m.group(2)] = (m.group(1).strip(), m.group(3).strip())
    return found
def split_params(p):
    parts, depth, cur = [], 0, ''
    for ch in p:
        if ch in '([': depth += 1
        if ch in ')]': depth -= 1
        if ch == ',' and depth == 0: parts.append(cur.strip()); cur = ''
        else: cur += ch
    if cur.strip(): parts.append(cur.strip())
    return parts
CTYPES = {'int', 'char', 'float', 'double', 'void', 'long', 'short', 'unsigned', 'signed', 'bool', 'const', 'struct', 'enum'}
def typed_prototype(ret, params):
    ret = re.sub(r'\bSDL_[A-Z_]*NORETURN\b|\bSDL_[A-Z_]*DEPRECATED\b', '', ret).strip()
    if not ret or '(' in ret: return None
    out = []
    plist = split_params(params)
    if plist == ['void']: plist = []
    for i, p in enumerate(plist):
        p = re.sub(r'\bSDL_[A-Z_]*_STRING\b', '', p).strip()
        if '(' in p or '[' in p or p == '...' or '...' in p: return None
        m = re.match(r'^(.*[\s\*])(\w+)$', p)
        if m and m.group(2) not in CTYPES and m.group(1).strip() and not (m.group(1).strip() in ('struct', 'enum', 'const', 'unsigned', 'signed')):
            out.append((m.group(1).strip(), m.group(2)))
        else:
            out.append((p, 'a%d' % i))
    return ret, out
# (these use types of one platform's own headers, which the headers here leave out: they stay with the generic forwarder)
NO_TYPED = {'SDL_GetGDKDefaultUser', 'SDL_GetGDKTaskQueue', 'SDL_RequestAndroidPermission', 'SDL_SetWindowsMessageHook', 'SDL_SetiOSAnimationCallback',
            'SDL_Vulkan_CreateSurface', 'SDL_Vulkan_DestroySurface', 'SDL_Vulkan_GetPresentationSupport',
            # (SDL 3.5: WebGPU and OpenXR handles from SDL_wgpu.h and SDL_openxr.h, which SDL.h does not include, and an OpenHarmony-only callback type)
            'SDL_WGPU_CreateSurface', 'SDL_WGPU_DestroySurface', 'SDL_OpenXR_GetXrGetInstanceProcAddr', 'SDL_OpenXR_LoadLibrary',
            'SDL_OpenXR_UnloadLibrary', 'SDL_CreateGPUXRSession', 'SDL_CreateGPUXRSwapchain', 'SDL_DestroyGPUXRSwapchain',
            'SDL_GetGPUXRSwapchainFormats', 'SDL_RequestOpenHarmonyPermission'}
protos = {}
if len(sys.argv) > 5:
    for n, (r, p) in read_prototypes(sys.argv[5]).items():
        if n in names and n not in NO_TYPED:
            t = typed_prototype(r, p)
            if t: protos[n] = t
helpers_dir, helper_src = sys.argv[3], sys.argv[4]
out = []
w = out.append
w("// Generated by build/sdl3-cosmo/gen.py. Do not edit.")
w("#define _COSMO_SOURCE 1")
w("#include <stdio.h>")
w("#include <stdlib.h>")
w("#include <string.h>")
w("#include <dlfcn.h>")
w('#include "libc/dce.h"')
w('#include "libc/cosmo.h"')
w("")
w("#include <sys/stat.h>")
w("#include <unistd.h>")
w("#include <fcntl.h>")
w("#include <stdarg.h>")
w("#define SDL_MAIN_HANDLED 1")
w("#include <SDL3/SDL.h>")
w("#include <SDL3/SDL_main.h>")
w("#undef SDL_ThreadID  /* SDL 3.5's SDL_oldnames.h makes SDL_ThreadID() a macro that catches SDL2 code; here it is the type */")
w("#include <errno.h>")
def cbytes(name, data):
    w(f"static const unsigned char {name}[] = {{")
    for i in range(0, len(data), 24):
        w("  " + ",".join(str(b) for b in data[i:i+24]) + ",")
    w("};")
w("#if defined(__x86_64__)")
for flavor in ("glibc", "musl"):
    cbytes(f"helper_{flavor}", open(f"{helpers_dir}/helper-{flavor}-x86_64", "rb").read())
w('#define MUSL_LOADER "/lib/ld-musl-x86_64.so.1"')
w("#elif defined(__aarch64__)")
for flavor in ("glibc", "musl"):
    cbytes(f"helper_{flavor}", open(f"{helpers_dir}/helper-{flavor}-aarch64", "rb").read())
w('#define MUSL_LOADER "/lib/ld-musl-aarch64.so.1"')
w("#endif")
cbytes("helper_source", open(helper_src, "rb").read())
w(f"#define N {len(names)}")
w("static const char *const names[N] = {")
for n in names:
    w(f'  "{n}",')
w("};")
w("void *__sdl3_table[N];")
w("")
w(r'''static void *library;

// ---- Linux: cosmo_dlopen() needs a helper program ------------------------------------------------
// The first time a Cosmopolitan program loads a shared library on Linux, libc compiles a small helper
// with the system's C compiler into $TMPDIR/.cosmo/dlopen-helper (see build/make_dlopen_helpers.sh).
// On a machine with no `cc` (a fresh Ubuntu or WSL, a container) that fails with "dlopen() isn't
// supported on this platform", so when there is no compiler a ready made helper is put there instead.
static int have_compiler(void) {
  const char *path = getenv("PATH");
  if (!path) return 0;
  char file[4096];
  for (const char *p = path; *p;) {
    const char *end = strchr(p, ':');
    size_t n = end ? (size_t)(end - p) : strlen(p);
    if (n && n + 4 < sizeof file) {
      memcpy(file, p, n);
      strcpy(file + n, "/cc");
      if (access(file, X_OK) == 0) return 1;
    }
    if (!end) break;
    p = end + 1;
  }
  return 0;
}

static int write_file(const char *path, const void *data, size_t size, int mode) {
  char tmp[4096];
  if (snprintf(tmp, sizeof tmp, "%s.%d", path, (int)getpid()) >= (int)sizeof tmp) return 0;
  int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, mode);
  if (fd < 0) return 0;
  size_t done = 0;
  while (done < size) {
    ssize_t w = write(fd, (const char *)data + done, size - done);
    if (w <= 0) { close(fd); unlink(tmp); return 0; }
    done += w;
  }
  if (close(fd) || rename(tmp, path)) { unlink(tmp); return 0; }
  return 1;
}

static void stage_helper(void) {
  if (!IsLinux() || have_compiler()) return;
  const char *tmpdir = getenv("TMPDIR");
  if (!tmpdir || !*tmpdir) tmpdir = getenv("HOME");
  if (!tmpdir || !*tmpdir) tmpdir = ".";
  char dir[4096], exe[4096], src[4096];
  snprintf(dir, sizeof dir, "%s/.cosmo", tmpdir);
  snprintf(exe, sizeof exe, "%s/dlopen-helper", dir);
  snprintf(src, sizeof src, "%s/dlopen-helper.c", dir);
  if (access(exe, X_OK) == 0) return;   // already there (made earlier, here or by libc)
  if (mkdir(dir, 0755) && errno != EEXIST) return;
  int musl = access(MUSL_LOADER, F_OK) == 0;
  // The source file lets libc see that the helper matches its own source if the program is rebuilt later.
  write_file(src, helper_source, sizeof helper_source - 1, 0644);
  if (musl) write_file(exe, helper_musl, sizeof helper_musl, 0755);
  else write_file(exe, helper_glibc, sizeof helper_glibc, 0755);
}

static void *try_open(const char *dir, const char *name) {
  char path[4096];
  if (dir) {
    if (snprintf(path, sizeof path, "%s/%s", dir, name) >= (int)sizeof path) return 0;
    name = path;
  }
  return cosmo_dlopen(name, RTLD_NOW);
}

// Finds the SDL3 library of the platform the program is running on: first next to the program,
// then wherever the system looks for libraries.
// ---- Windows: let the system DLLs have their own exceptions --------------------------------------------
// Cosmopolitan installs vectored exception handlers that turn EVERY exception into a Unix signal, so a program
// that dies of SIGSEGV when a system DLL (a graphics driver, COM, ...) throws an exception it catches itself
// a moment later, which is normal there (code 0xE06D7363 is a C++ throw). Windows runs vectored handlers
// before the program's own try/catch, so Cosmopolitan sees these first and kills the process.
// Fix: before the library is loaded, take Cosmopolitan's handlers out of the system's list and put in one
// that passes on only the exceptions raised by code of this program, and leaves the rest to whoever is
// supposed to handle them. (Found by looking for handlers whose code is inside this program.)
int __sdl3_veh_status;   // 0 not tried, 1 done, -1 handlers not found, -2 no kernel32
#ifdef __x86_64__
extern char __executable_start[], _end[] __attribute__((__weak__));
typedef struct { unsigned code, flags; void *chain, *addr; } WinRec;
typedef struct { WinRec *rec; void *ctx; } WinPtrs;
static long (__attribute__((__ms_abi__)) *own_handlers[4])(WinPtrs *);
static int own_count;
static long __attribute__((__ms_abi__)) filter_veh(WinPtrs *p) {
  char *a = (char *)p->rec->addr;
  if (a >= __executable_start && a < _end)         // raised by this program: the original handlers
    for (int i = 0; i < own_count; i++) {
      long r = own_handlers[i](p);
      if (r) return r;
    }
  return 0;                                        // EXCEPTION_CONTINUE_SEARCH
}
static long __attribute__((__ms_abi__)) dummy_veh(WinPtrs *p) { return 0; }
static void fix_windows_exceptions(void) {
  if (!IsWindows() || __sdl3_veh_status) return;
  void *k = cosmo_dlopen("kernel32.dll", RTLD_NOW);
  void *(__attribute__((__ms_abi__)) *add)(unsigned long, void *) = k ? cosmo_dlsym(k, "AddVectoredExceptionHandler") : 0;
  unsigned (__attribute__((__ms_abi__)) *rem)(void *) = k ? cosmo_dlsym(k, "RemoveVectoredExceptionHandler") : 0;
  void *(__attribute__((__ms_abi__)) *dec)(void *) = k ? cosmo_dlsym(k, "DecodePointer") : 0;
  int (__attribute__((__ms_abi__)) *modof)(unsigned, const void *, void **) = k ? cosmo_dlsym(k, "GetModuleHandleExA") : 0;
  if (!add || !rem || !dec || !modof) { __sdl3_veh_status = -2; return; }
  void *first = add(1, (void *)dummy_veh);          // the handle is the first entry of the system's list
  if (!first) { __sdl3_veh_status = -2; return; }
  void *entries[8]; int n = 0;
  void **e = *(void ***)first;                      // next entry (LIST_ENTRY.Flink); the end is the list head in ntdll
  while (n < 8) {
    void *m = 0;
    if (!e || e == first || modof(6, e, &m)) break;  // inside a module: that is the list head
    entries[n++] = e;
    e = *(void ***)e;
  }
  for (int i = 0; i < n; i++) {
    for (int off = 0x10; off <= 0x20; off += 8) {   // the encoded handler pointer is one of these
      void *h = dec(((void **)((char *)entries[i] + off))[0]);
      if ((char *)h >= __executable_start && (char *)h < _end && own_count < 4) {
        own_handlers[own_count++] = h;
        rem(entries[i]);
        break;
      }
    }
  }
  rem(first);
  if (own_count) { add(1, (void *)filter_veh); __sdl3_veh_status = 1; } else __sdl3_veh_status = -1;
}
#else
static void fix_windows_exceptions(void) {}
#endif

static void *open_library(void) {
  fix_windows_exceptions();
  static const char *const win[] = {"SDL3.dll", 0};
  static const char *const mac[] = {"libSDL3.0.dylib", "libSDL3.dylib", "/opt/homebrew/lib/libSDL3.0.dylib",
                                    "/usr/local/lib/libSDL3.0.dylib", "/Library/Frameworks/SDL3.framework/SDL3", 0};
  #ifdef __aarch64__   // the site offers the ARM64 library as libSDL3-aarch64.so.0 so that it can sit next to the x86-64 one
  static const char *const unix_[] = {"libSDL3-aarch64.so.0", "libSDL3.so.0", "libSDL3.so", 0};
#else
  static const char *const unix_[] = {"libSDL3.so.0", "libSDL3.so", 0};
#endif
  const char *const *candidates = IsWindows() ? win : IsXnu() ? mac : unix_;
  char dir[4096] = {0};
  const char *self = GetProgramExecutableName();
  if (self) {
    strncpy(dir, self, sizeof dir - 1);
    char *slash = strrchr(dir, '/');
    if (!slash) slash = strrchr(dir, '\\');
    if (slash) *slash = 0; else dir[0] = 0;
  }
  const char *env = getenv("SDL3_LIBRARY");
  stage_helper();
  void *h = env && *env ? cosmo_dlopen(env, RTLD_NOW) : 0;
  for (int i = 0; !h && candidates[i]; ++i) {
    if (candidates[i][0] != '/' && dir[0]) h = try_open(dir, candidates[i]);
    if (!h) h = try_open(0, candidates[i]);
  }
  return h;
}

// ---- Windows: tell the system where this program's stack is ------------------------------------------
// Cosmopolitan runs main() on a stack it allocates itself. This publishes that stack's bounds in the thread information block
// (only if the stack pointer is inside them), as a precaution for Windows code that checks them. It was added while looking for the
// cause of the crash that fix_windows_exceptions() below really fixes; it may be unnecessary, and is harmless.
#ifdef __x86_64__
extern char ape_stack_memsz[] __attribute__((__weak__));
__attribute__((constructor(101))) static void register_windows_stack(void) {
  if (!IsWindows()) return;
  char *lo;
  long size = (long)(unsigned long)ape_stack_memsz;
  __asm__(".weak\tape_stack_vaddr\n\tmovabs\t$ape_stack_vaddr,%0" : "=r"(lo));
  if (!size || !lo) return;
  char *hi = lo + size;
  char *here = (char *)__builtin_frame_address(0);
  if (here < lo || here >= hi) return;   // not on that stack: leave the system's values alone
  __asm__ volatile("movq %0, %%gs:0x08\n\tmovq %1, %%gs:0x10\n\tmovq %2, %%gs:0x1478"
                   :: "r"(hi), "r"(lo), "r"(lo) : "memory");
}
#endif

// ---- Intel Macs: Cosmopolitan's dlopen() does not exist there ---------------------------------------
// A Cosmopolitan program on an Intel Mac is a static Mach-O program with no dynamic linker, so it cannot load
// a dylib at all. Instead, the build appends a normal native macOS build of the same program (and the SDL3
// dylib it links) to the end of the file; on an Intel Mac this constructor, which runs before main(),
// unpacks them next to each other in $TMPDIR and runs the native program in place of this one.
// Layout of the end of the file: "CSDLNAT1", offset and size of the program, offset and size of the dylib
// (little endian 64 bit), "CSDLNAT1".
extern char **__argv;
static int unpack(int fd, unsigned long off, unsigned long size, const char *path, int mode) {
  struct stat st;
  if (!stat(path, &st) && (unsigned long)st.st_size == size) return 1;   // from an earlier run
  char tmp[4096], buf[65536];
  snprintf(tmp, sizeof tmp, "%s.%d", path, (int)getpid());
  int out = open(tmp, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, mode);
  if (out < 0) return 0;
  unsigned long done = 0;
  while (done < size) {
    unsigned long want = size - done < sizeof buf ? size - done : sizeof buf;
    ssize_t got = pread(fd, buf, want, off + done);
    if (got <= 0 || write(out, buf, got) != got) { close(out); unlink(tmp); return 0; }
    done += got;
  }
  if (close(out) || chmod(tmp, mode) || rename(tmp, path)) { unlink(tmp); return 0; }
  return 1;
}
__attribute__((constructor)) static void run_native_on_intel_mac(void) {
  int force = getenv("COSMO_SDL_FORCE_NATIVE") != 0;   // lets the unpacking be tested on other systems
  if (!force && !(IsXnu() && !IsXnuSilicon())) return;
  if (getenv("COSMO_SDL_NATIVE_CHILD")) return;
  const char *self = GetProgramExecutableName();
  int fd = self ? open(self, O_RDONLY | O_CLOEXEC) : -1;
  if (fd < 0) return;
  struct stat st;
  unsigned char t[48];
  unsigned long v[4];
  if (fstat(fd, &st) || st.st_size < 48 || pread(fd, t, 48, st.st_size - 48) != 48 ||
      memcmp(t, "CSDLNAT1", 8) || memcmp(t + 40, "CSDLNAT1", 8)) { close(fd); return; }
  for (int i = 0; i < 4; ++i) { v[i] = 0; for (int j = 7; j >= 0; --j) v[i] = v[i] << 8 | t[8 + 8 * i + j]; }
  if (v[0] + v[1] > (unsigned long)st.st_size || v[2] + v[3] > (unsigned long)st.st_size) { close(fd); return; }
  const char *tmpdir = getenv("TMPDIR");
  if (!tmpdir || !*tmpdir) tmpdir = getenv("HOME");
  if (!tmpdir || !*tmpdir) tmpdir = ".";
  char dir[4096], prog[4096], lib[4096];
  snprintf(dir, sizeof dir, "%s/.cosmo-sdl-%lx", tmpdir, v[1] ^ (v[3] << 1) ^ (unsigned long)st.st_size);
  if (mkdir(dir, 0755) && errno != EEXIST) { close(fd); return; }
  snprintf(prog, sizeof prog, "%s/program", dir);
  snprintf(lib, sizeof lib, "%s/libSDL3.0.dylib", dir);
  if (!unpack(fd, v[0], v[1], prog, 0755) || !unpack(fd, v[2], v[3], lib, 0755)) { close(fd); return; }
  close(fd);
  setenv("COSMO_SDL_NATIVE_CHILD", "1", 1);
  execv(prog, __argv);
  fprintf(stderr, "Could not start the native macOS build of this program (%s): %s\n", prog, strerror(errno));
}

bool __sdl3_g_SDL_SetError(const char *fmt, ...);
void __sdl3_g_SDL_LogMessage(int category, SDL_LogPriority priority, const char *fmt, ...);

// ---- the program's entry points, in the program ----------------------------------------------------------------
// (what SDL_main.h calls: SDL_RunApp(argc, argv, SDL_main, 0), and for SDL_MAIN_USE_CALLBACKS SDL_EnterAppMainCallbacks)
int SDL_RunApp(int argc, char *argv[], SDL_main_func mainFunction, void *reserved) {
  (void)reserved;
  SDL_SetMainReady();
  return mainFunction(argc, argv);
}

int SDL_EnterAppMainCallbacks(int argc, char *argv[], SDL_AppInit_func init, SDL_AppIterate_func iterate, SDL_AppEvent_func onevent, SDL_AppQuit_func quit) {
  void *state = 0;
  SDL_AppResult result = init(&state, argc, argv);
  while (result == SDL_APP_CONTINUE) {
    SDL_Event e;
    while (result == SDL_APP_CONTINUE && SDL_PollEvent(&e)) result = onevent(state, &e);
    if (result == SDL_APP_CONTINUE) result = iterate(state);
  }
  quit(state, result);
  SDL_Quit();
  return result == SDL_APP_FAILURE ? 1 : 0;
}

// ---- printf style functions, formatted here (so floating point arguments are right on every system) ------------
static char *format(const char *fmt, va_list ap) {
  va_list copy;
  va_copy(copy, ap);
  int n = vsnprintf(0, 0, fmt, copy);
  va_end(copy);
  if (n < 0) return 0;
  char *s = SDL_malloc((size_t)n + 1);
  if (s) vsnprintf(s, (size_t)n + 1, fmt, ap);
  return s;
}
bool SDL_RenderDebugTextFormat(SDL_Renderer *renderer, float x, float y, const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); char *s = format(fmt, ap); va_end(ap);
  bool ok = s ? SDL_RenderDebugText(renderer, x, y, s) : false;
  SDL_free(s);
  return ok;
}
int SDL_snprintf(char *text, size_t maxlen, const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); int n = vsnprintf(text, maxlen, fmt, ap); va_end(ap);
  return n;
}
int SDL_asprintf(char **strp, const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); *strp = format(fmt, ap); va_end(ap);
  return *strp ? (int)strlen(*strp) : -1;
}
bool SDL_SetError(const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); char *s = format(fmt, ap); va_end(ap);
  __sdl3_g_SDL_SetError("%s", s ? s : "");
  SDL_free(s);
  return false;
}
void SDL_LogMessage(int category, SDL_LogPriority priority, const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); char *s = format(fmt, ap); va_end(ap);
  __sdl3_g_SDL_LogMessage(category, priority, "%s", s ? s : "");
  SDL_free(s);
}
void SDL_LogTrace(int category, const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); char *s = format(fmt, ap); va_end(ap);
  __sdl3_g_SDL_LogMessage(category, SDL_LOG_PRIORITY_TRACE, "%s", s ? s : "");
  SDL_free(s);
}
void SDL_LogVerbose(int category, const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); char *s = format(fmt, ap); va_end(ap);
  __sdl3_g_SDL_LogMessage(category, SDL_LOG_PRIORITY_VERBOSE, "%s", s ? s : "");
  SDL_free(s);
}
void SDL_LogDebug(int category, const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); char *s = format(fmt, ap); va_end(ap);
  __sdl3_g_SDL_LogMessage(category, SDL_LOG_PRIORITY_DEBUG, "%s", s ? s : "");
  SDL_free(s);
}
void SDL_LogInfo(int category, const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); char *s = format(fmt, ap); va_end(ap);
  __sdl3_g_SDL_LogMessage(category, SDL_LOG_PRIORITY_INFO, "%s", s ? s : "");
  SDL_free(s);
}
void SDL_LogWarn(int category, const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); char *s = format(fmt, ap); va_end(ap);
  __sdl3_g_SDL_LogMessage(category, SDL_LOG_PRIORITY_WARN, "%s", s ? s : "");
  SDL_free(s);
}
void SDL_LogError(int category, const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); char *s = format(fmt, ap); va_end(ap);
  __sdl3_g_SDL_LogMessage(category, SDL_LOG_PRIORITY_ERROR, "%s", s ? s : "");
  SDL_free(s);
}
void SDL_LogCritical(int category, const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); char *s = format(fmt, ap); va_end(ap);
  __sdl3_g_SDL_LogMessage(category, SDL_LOG_PRIORITY_CRITICAL, "%s", s ? s : "");
  SDL_free(s);
}
void SDL_Log(const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); char *s = format(fmt, ap); va_end(ap);
  __sdl3_g_SDL_LogMessage(SDL_LOG_CATEGORY_APPLICATION, SDL_LOG_PRIORITY_INFO, "%s", s ? s : "");
  SDL_free(s);
}

void *__sdl3_rawtable[N];   // the library's own function pointers (called directly on Windows)

// What went wrong, where it can be seen: the terminal, and on Windows (where a program started by a double click has a console that
// closes at once) a message box as well.
static void fatal(const char *text) {
  fputs(text, stderr);
  fflush(stderr);
  if (IsWindows()) {
    void *user32 = cosmo_dlopen("user32.dll", RTLD_NOW);
    int (*message_box)(void *, const char *, const char *, unsigned) = user32 ? cosmo_dltramp(cosmo_dlsym(user32, "MessageBoxA")) : 0;
    if (message_box) message_box(0, text, "SDL3 program", 0x10);   // MB_ICONERROR
  }
  exit(127);
}

static void *raw(unsigned index) {
  if (__sdl3_rawtable[index]) return __sdl3_rawtable[index];
  if (!library) {
    library = open_library();
    if (!library) {
      char text[1024];
      const char *what = IsWindows() ? "SDL3.dll" : IsXnu() ? "libSDL3.dylib" : "libSDL3.so.0";
      int n = snprintf(text, sizeof text, "This program needs the SDL3 shared library (%s), which it could not load.\n", what);
      if (IsXnu() && !IsXnuSilicon()) {
        snprintf(text + n, sizeof text - n, "Cosmopolitan programs cannot load shared libraries on an Intel Mac (Cosmopolitan's dlopen\n"
                 "only works on Apple silicon). Build for \"macOS Intel\" with \"Link SDL3 dynamically\" instead,\n"
                 "or run this program on Apple silicon, Linux or Windows.\n");
      } else {
        const char *why = cosmo_dlerror();
        n += snprintf(text + n, sizeof text - n, "Put it next to the program or install SDL3 for your system. (%s)\n", why ? why : "no reason given");
        if (IsLinux() && !have_compiler())
          snprintf(text + n, sizeof text - n, "(No C compiler was found. Cosmopolitan normally builds a small helper with one to load shared\n"
                   "libraries; a ready made one was put in $TMPDIR/.cosmo/. If that directory is not writable, set TMPDIR.)\n");
      }
      fatal(text);
    }
  }
  void *f = cosmo_dlsym(library, names[index]);
  if (!f) {
    char text[300];
    snprintf(text, sizeof text, "The SDL3 library has no function %s (is it an older version of SDL3?).\n", names[index]);
    fatal(text);
  }
  return __sdl3_rawtable[index] = f;
}

void *__sdl3_resolve(unsigned index) {
  return __sdl3_table[index] = cosmo_dltramp(raw(index));
}
''')
# typed wrappers (x86-64): on Windows they call the library with its own calling convention
w('#if defined(__x86_64__)')
for i, n in enumerate(names):
    if n not in protos: continue
    ret, params = protos[n]
    plist = ', '.join(f'{t} {a}' for t, a in params) or 'void'
    args = ', '.join(a for t, a in params)
    ptypes = ', '.join(t for t, a in params) or 'void'
    w(f'{ret} __sdl3_g_{n}({ptypes});')
    w(f'{ret} {n}({plist}) {{')
    if ret == 'void':
        w(f'  if (!IsWindows()) {{ __sdl3_g_{n}({args}); return; }}')
        w(f'  ((void (__attribute__((__ms_abi__)) *)({ptypes}))raw({i}))({args});')
    else:
        w(f'  if (!IsWindows()) return __sdl3_g_{n}({args});')
        w(f'  return (({ret} (__attribute__((__ms_abi__)) *)({ptypes}))raw({i}))({args});')
    w('}')
w('#endif')
w('#if defined(__x86_64__)')
w('__asm__(".text\\n"')
w('  "__sdl3_dispatch:\\n"')
for line in """
lea __sdl3_table(%rip),%r10
mov (%r10,%r11,8),%rax
test %rax,%rax
jz 1f
jmp *%rax
1:
push %rbp
mov %rsp,%rbp
sub $0xD0,%rsp
mov %rdi,-0x08(%rbp)
mov %rsi,-0x10(%rbp)
mov %rdx,-0x18(%rbp)
mov %rcx,-0x20(%rbp)
mov %r8,-0x28(%rbp)
mov %r9,-0x30(%rbp)
movdqu %xmm0,-0x40(%rbp)
movdqu %xmm1,-0x50(%rbp)
movdqu %xmm2,-0x60(%rbp)
movdqu %xmm3,-0x70(%rbp)
movdqu %xmm4,-0x80(%rbp)
movdqu %xmm5,-0x90(%rbp)
movdqu %xmm6,-0xA0(%rbp)
movdqu %xmm7,-0xB0(%rbp)
mov %r11d,%edi
call __sdl3_resolve
mov -0x08(%rbp),%rdi
mov -0x10(%rbp),%rsi
mov -0x18(%rbp),%rdx
mov -0x20(%rbp),%rcx
mov -0x28(%rbp),%r8
mov -0x30(%rbp),%r9
movdqu -0x40(%rbp),%xmm0
movdqu -0x50(%rbp),%xmm1
movdqu -0x60(%rbp),%xmm2
movdqu -0x70(%rbp),%xmm3
movdqu -0x80(%rbp),%xmm4
movdqu -0x90(%rbp),%xmm5
movdqu -0xA0(%rbp),%xmm6
movdqu -0xB0(%rbp),%xmm7
leave
jmp *%rax
""".strip().splitlines():
    w(f'  "{line}\\n"')
for i, n in enumerate(names):
    l = '__sdl3_g_' + n if (n in protos or n in PRIVATE) else n
    w(f'  ".globl {l}\\n.type {l},@function\\n{l}: movl ${i},%r11d\\njmp __sdl3_dispatch\\n"')
w(');')
w('#elif defined(__aarch64__)')
w('__asm__(".text\\n"')
w('  "__sdl3_dispatch:\\n"')
for line in """
adrp x17,__sdl3_table
add x17,x17,:lo12:__sdl3_table
ldr x17,[x17,x16,lsl #3]
cbz x17,1f
br x17
1:
stp x29,x30,[sp,#-0xF0]!
mov x29,sp
stp x0,x1,[sp,#0x10]
stp x2,x3,[sp,#0x20]
stp x4,x5,[sp,#0x30]
stp x6,x7,[sp,#0x40]
str x8,[sp,#0x50]
stp q0,q1,[sp,#0x60]
stp q2,q3,[sp,#0x80]
stp q4,q5,[sp,#0xA0]
stp q6,q7,[sp,#0xC0]
mov w0,w16
bl __sdl3_resolve
mov x17,x0
ldp x0,x1,[sp,#0x10]
ldp x2,x3,[sp,#0x20]
ldp x4,x5,[sp,#0x30]
ldp x6,x7,[sp,#0x40]
ldr x8,[sp,#0x50]
ldp q0,q1,[sp,#0x60]
ldp q2,q3,[sp,#0x80]
ldp q4,q5,[sp,#0xA0]
ldp q6,q7,[sp,#0xC0]
ldp x29,x30,[sp],#0xF0
br x17
""".strip().splitlines():
    w(f'  "{line}\\n"')
for i, n in enumerate(names):
    l = '__sdl3_g_' + n if n in PRIVATE else n
    w(f'  ".globl {l}\\n.type {l},%function\\n{l}: mov x16,#{i}\\nb __sdl3_dispatch\\n"')
w(');')
w('#endif')
open(sys.argv[2], 'w').write("\n".join(out) + "\n")
