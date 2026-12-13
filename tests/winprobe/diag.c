// Diagnostic for Windows: a Cosmopolitan program that loads the SDL3 library step by step and says before each step what it is
// about to do, and (through a vectored exception handler) which module raises any exception.
// Build:  cosmocc -O1 -I<dir with SDL3/> -o diag.com diag.c libSDL3.a   then copy it to diag.exe next to SDL3.dll
#define _COSMO_SOURCE
#define SDL_MAIN_HANDLED
#include <SDL3/SDL.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <stdarg.h>
#include <cosmo.h>
#include <dlfcn.h>
#include "libc/dce.h"

static void say(const char *fmt, ...) {
  char b[600]; va_list ap; va_start(ap, fmt);
  int n = vsnprintf(b, sizeof b - 1, fmt, ap); va_end(ap);
  b[n++] = '\n'; write(2, b, n);
}
#define STEP(text) say("step: %s", text)

#ifdef __x86_64__
typedef struct { unsigned code, flags; void *chain, *addr; } Rec;
typedef struct { Rec *rec; void *ctx; } Ptrs;
static int (__attribute__((__ms_abi__)) *p_GetModuleHandleExA)(unsigned, const void *, void **);
static unsigned (__attribute__((__ms_abi__)) *p_GetModuleFileNameA)(void *, char *, unsigned);
static int seen;
static long __attribute__((__ms_abi__)) veh(Ptrs *p) {
  void *mod = 0; char name[300] = "?";
  if (p_GetModuleHandleExA && p_GetModuleHandleExA(6, p->rec->addr, &mod) && mod) {
    p_GetModuleFileNameA(mod, name, sizeof name - 1);
    say("  exception 0x%08x at %p in %s +0x%lx", p->rec->code, p->rec->addr, name, (long)((char *)p->rec->addr - (char *)mod));
  } else say("  exception 0x%08x at %p (no module)", p->rec->code, p->rec->addr);
  if (++seen > 40) _exit(98);
  return 0;   // EXCEPTION_CONTINUE_SEARCH
}
static void teb(void) {
  unsigned long base, limit, dealloc, sp;
  __asm__("movq %%gs:0x08,%0" : "=r"(base)); __asm__("movq %%gs:0x10,%0" : "=r"(limit));
  __asm__("movq %%gs:0x1478,%0" : "=r"(dealloc)); __asm__("movq %%rsp,%0" : "=r"(sp));
  say("stack: sp=%lx StackBase=%lx StackLimit=%lx DeallocationStack=%lx %s", sp, base, limit, dealloc,
      sp < base && sp >= limit ? "(sp is inside)" : "(sp is OUTSIDE the bounds)");
}
#endif

int main(int argc, char **argv) {
  say("diag: IsWindows=%d", IsWindows());
#ifdef __x86_64__
  if (IsWindows()) teb();
#endif
  STEP("SDL_GetVersion (this loads SDL3.dll)");
  say("  SDL version %d", SDL_GetVersion());
  extern int __sdl3_veh_status; say("  exception handler fix: status %d (1 = installed)", __sdl3_veh_status);
#ifdef __x86_64__
  if (IsWindows()) {
    void *k = cosmo_dlopen("kernel32.dll", RTLD_NOW);
    if (k) {
      p_GetModuleHandleExA = cosmo_dlsym(k, "GetModuleHandleExA");
      p_GetModuleFileNameA = cosmo_dlsym(k, "GetModuleFileNameA");
      void *(__attribute__((__ms_abi__)) *add)(unsigned long, void *) = cosmo_dlsym(k, "AddVectoredExceptionHandler");
      if (add) { add(1, (void *)veh); STEP("exception logging on"); }
    }
  }
#endif

  STEP("SDL_SetHint"); SDL_SetHint(SDL_HINT_APP_NAME, "diag");
  STEP("SDL_SetAppMetadata"); SDL_SetAppMetadata("diag", "1", "org.example.diag");
  STEP("SDL_Init(0)"); say("  -> %d", SDL_Init(0));
  static const struct { const char *n; SDL_InitFlags f; } subs[] = {
    {"events", SDL_INIT_EVENTS}, {"video", SDL_INIT_VIDEO}, {"audio", SDL_INIT_AUDIO}, {"joystick", SDL_INIT_JOYSTICK},
    {"haptic", SDL_INIT_HAPTIC}, {"gamepad", SDL_INIT_GAMEPAD}, {"sensor", SDL_INIT_SENSOR}};
  for (int i = 0; i < 7; i++) {
    char t[64]; snprintf(t, sizeof t, "SDL_InitSubSystem(%s)", subs[i].n); STEP(t);
    bool ok = SDL_InitSubSystem(subs[i].f);
    say("  -> %s %s", ok ? "ok" : "failed:", ok ? "" : SDL_GetError());
  }
  STEP("SDL_CreateWindow");
  SDL_Window *w = SDL_CreateWindow("diag", 320, 200, 0);
  say("  -> %p %s", (void *)w, w ? "" : SDL_GetError());
  if (w) {
    STEP("SDL_CreateRenderer"); SDL_Renderer *r = SDL_CreateRenderer(w, 0);
    say("  -> %p %s", (void *)r, r ? "" : SDL_GetError());
    if (r) { STEP("render a frame"); SDL_SetRenderDrawColor(r, 20, 120, 200, 255); SDL_RenderClear(r); SDL_RenderPresent(r); SDL_Delay(500); SDL_DestroyRenderer(r); }
    SDL_DestroyWindow(w);
  }
  STEP("SDL_Quit"); SDL_Quit();
  STEP("done: everything worked");
  return 0;
}
