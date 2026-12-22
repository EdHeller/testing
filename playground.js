/*
 * Copyright 2020 WebAssembly Community Group participants
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

const $ = id => document.getElementById(id);
const formatSize = n =>
    n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB`
                                      : `${(n / 1048576).toFixed(1)} MB`;
const encoder = new TextEncoder();
const decoder = new TextDecoder('utf-8', {fatal: true});

// ---- Samples ----------------------------------------------------------------

const SAMPLES = {
  'Hello (C++)': {
    'main.cpp': `#include <algorithm>
#include <iostream>
#include <string>
#include <vector>

int main() {
  std::vector<std::string> words = {"wasm", "clang", "lld", "libc++"};
  std::sort(words.begin(), words.end());
  for (const auto& word : words) {
    std::cout << word << " has " << word.size() << " letters\\n";
  }
  return 0;
}
`},
  'Hello (C)': {
    'main.c': `#include <stdio.h>

int fib(int n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }

int main(void) {
  for (int i = 1; i <= 10; ++i) {
    printf("fib(%d) = %d\\n", i, fib(i));
  }
  return 0;
}
`},
  'Several files (C and C++)': {
    'main.cpp': `#include <iostream>
#include "shapes.h"

extern "C" int add(int a, int b);  // from add.c

int main() {
  std::cout << "2 + 3 = " << add(2, 3) << "\\n";
  for (const Shape& shape : {Shape{"square", 4}, Shape{"triangle", 3}}) {
    std::cout << shape.name << " has " << shape.sides << " sides, perimeter "
              << perimeter(shape, 2.0) << "\\n";
  }
}
`,
    'shapes.h': `#pragma once
#include <string>

struct Shape {
  std::string name;
  int sides;
};

// Perimeter of a regular shape with the given side length.
double perimeter(const Shape& shape, double side);
`,
    'shapes.cpp': `#include "shapes.h"

double perimeter(const Shape& shape, double side) {
  return shape.sides * side;
}
`,
    'add.c': `int add(int a, int b) { return a + b; }
`},
  'Project with folders (C++)': {
    'src/main.cpp': `#include <iostream>
#include "geometry/circle.h"  // found in include/ (folders named include are searched)

int main() {
  for (double r : {1.0, 2.5}) {
    std::cout << "radius " << r << ": area " << geometry::area(r) << "\\n";
  }
}
`,
    'src/geometry/circle.cpp': `#include "geometry/circle.h"

namespace geometry {
double area(double radius) { return kPi * radius * radius; }
}  // namespace geometry
`,
    'include/geometry/circle.h': `#pragma once

namespace geometry {
constexpr double kPi = 3.14159265358979;
double area(double radius);
}  // namespace geometry
`},
  'Canvas graphics (C++)': {
    'main.cpp': `#include <canvas.h>
#include <stdint.h>

const int w = 640;
const int h = 400;
Canvas c{w, h};
ImageData image{w, h};

int main() {
  for (int y = 0; y < h; ++y) {
    for (int x = 0; x < w; ++x) {
      image.data[y * w + x] = RGB(x * 255 / w, y * 255 / h, 128);
    }
  }
  image.commit();
  c.putImageData(image, 0, 0);

  c.setFillStyle("white");
  c.setFont("bold 60px sans-serif");
  const char* msg = "Hello, canvas!";
  c.fillText(msg, (w - c.measureText(msg)) / 2, h / 2);
}
`},
  'Canvas animation (C++)': {
    'main.cpp': `#include <canvas_main.h>
#include <math.h>

Canvas c{640, 400};

void setup() {}

void loop(double timeSec, double elapsedSec) {
  c.setFillStyle("#101030");
  c.fillRect(0, 0, 640, 400);
  c.setFillStyle("orange");
  for (int i = 0; i < 12; ++i) {
    double angle = timeSec * 1.5 + i * 3.14159265 / 6;
    double x = 320 + 140 * cos(angle);
    double y = 200 + 140 * sin(angle);
    c.beginPath();
    c.arc(x, y, 16, 0, 6.2831853, false);
    c.fill(FILL_RULE_NONZERO);
  }
}
`},
  'SDL3 graphics (C)': {
    'main.c': `// SDL3 draws to the page's canvas on WebAssembly, and to a window on Windows
// and macOS (close the window to quit). The Linux builds here have no display
// server: the program then draws 60 frames into memory, saves the last one as
// sdl_frame.bmp and exits. (On macOS, add "#define WASMCLANG_SDL_HEADLESS" at the
// top for a build without Cocoa, which does the same.)
// SDL_MAIN_USE_CALLBACKS lets the browser show each frame between calls to
// SDL_AppIterate.
#define SDL_MAIN_USE_CALLBACKS 1
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#include <stdio.h>
#include <string.h>

static SDL_Window *window;
static SDL_Surface *surface;
static int frame;
static bool headless;

// Reports what went wrong. printf goes to the Output panel or the terminal;
// SDL_GetError() says why the SDL call failed.
static SDL_AppResult fail(const char *what) {
  fprintf(stderr, "SDL error: %s failed: %s\\n", what, SDL_GetError());
  fflush(stderr);
  return SDL_APP_FAILURE;
}

SDL_AppResult SDL_AppInit(void **state, int argc, char **argv) {
  if (!SDL_Init(SDL_INIT_VIDEO)) return fail("SDL_Init(SDL_INIT_VIDEO)");
  window = SDL_CreateWindow("SDL3", 320, 200, 0);
  if (!window) return fail("SDL_CreateWindow");
  surface = SDL_GetWindowSurface(window);
  if (!surface) return fail("SDL_GetWindowSurface");

  const char *driver = SDL_GetCurrentVideoDriver();
  headless = driver && (strcmp(driver, "dummy") == 0 || strcmp(driver, "offscreen") == 0);
  int v = SDL_GetVersion();
  printf("SDL %d.%d.%d, video driver \\"%s\\"%s\\n", SDL_VERSIONNUM_MAJOR(v),
         SDL_VERSIONNUM_MINOR(v), SDL_VERSIONNUM_MICRO(v), driver ? driver : "?",
         headless ? " (headless: nothing is shown on screen)" : "");
  fflush(stdout);
  return SDL_APP_CONTINUE;
}

SDL_AppResult SDL_AppEvent(void *state, SDL_Event *event) {
  return event->type == SDL_EVENT_QUIT ? SDL_APP_SUCCESS : SDL_APP_CONTINUE;
}

SDL_AppResult SDL_AppIterate(void *state) {
  if (!SDL_FillSurfaceRect(surface, NULL, SDL_MapSurfaceRGB(surface, 16, 16, 48)))
    return fail("SDL_FillSurfaceRect (background)");
  SDL_Rect box = {20 + (frame * 3) % 240, 70, 60, 60};
  if (!SDL_FillSurfaceRect(surface, &box, SDL_MapSurfaceRGB(surface, 255, 160, 0)))
    return fail("SDL_FillSurfaceRect (box)");
  if (!SDL_UpdateWindowSurface(window)) return fail("SDL_UpdateWindowSurface");
  ++frame;

  if (headless && frame == 60) {
    if (!SDL_SaveBMP(surface, "sdl_frame.bmp")) return fail("SDL_SaveBMP");
    printf("Drew %d frames. Saved the last one as sdl_frame.bmp in the current folder.\\n", frame);
    fflush(stdout);
    return SDL_APP_SUCCESS;
  }
  return SDL_APP_CONTINUE;
}

void SDL_AppQuit(void *state, SDL_AppResult result) {
  if (result == SDL_APP_FAILURE) {
    fprintf(stderr, "The program stopped because of the error above.\\n");
    fflush(stderr);
  }
}
`,
    'Makefile': `# make [SDL=static|dynamic] [CC=compiler] [SDL_DIR=folder with include/ and lib/] [APP=name]
# The target comes from the compiler: CC="clang --target=x86_64-w64-windows-gnu", CC=cosmocc, ...
APP     ?= program
SDL_DIR ?= /usr/local
CC      ?= cc
CFLAGS  ?= -O2 -Wall
SRC     ?= $(wildcard *.c)

TRIPLE := $(shell $(CC) -dumpmachine 2>/dev/null)
ifneq (,$(findstring cosmo,$(TRIPLE)$(CC)))
  OS := cosmo
else ifneq (,$(findstring wasm,$(TRIPLE)))
  OS := wasi
else ifneq (,$(findstring mingw,$(TRIPLE))$(findstring windows,$(TRIPLE)))
  OS := windows
else ifneq (,$(findstring apple,$(TRIPLE))$(findstring darwin,$(TRIPLE)))
  OS := macos
else ifneq (,$(findstring musl,$(TRIPLE)))
  OS := musl
else ifneq (,$(findstring linux,$(TRIPLE)))
  OS := glibc
else
  $(error cannot tell the target from "$(CC) -dumpmachine": $(TRIPLE))
endif

ifeq ($(OS),wasi)
  SDL ?= static
endif
SDL ?= dynamic

ifeq ($(SDL),static)
  ifeq ($(OS),cosmo)
    $(error SDL=static is not possible for Cosmopolitan: the program loads SDL3 when it starts)
  endif
else ifeq ($(SDL),dynamic)
  ifeq ($(OS),wasi)
    $(error SDL=dynamic is not possible for WebAssembly: SDL3 is built into the program)
  endif
else
  $(error SDL must be static or dynamic, not "$(SDL)")
endif

CPPFLAGS += -I$(SDL_DIR)/include
LDFLAGS  += -L$(SDL_DIR)/lib
SYSLIBS_WINDOWS := -lgdi32 -lwinmm -lole32 -loleaut32 -limm32 -lversion -lsetupapi -luuid -lcomdlg32 -lbcrypt
SYSLIBS_MACOS   := -framework Cocoa -framework IOKit -framework CoreAudio -framework AudioToolbox -framework Metal -framework CoreVideo -framework Carbon -framework ForceFeedback -framework GameController -framework CoreHaptics -lobjc

ifeq ($(OS),windows)
  EXE := .exe
  ifeq ($(SDL),static)
    LDLIBS := -static -lSDL3 $(SYSLIBS_WINDOWS)
  else
    LDLIBS := -lSDL3
  endif
else ifeq ($(OS),macos)
  ifeq ($(SDL),static)
    LDLIBS := $(SDL_DIR)/lib/libSDL3.a $(SYSLIBS_MACOS)
  else
    LDLIBS := -lSDL3 -Wl,-rpath,@executable_path
  endif
else ifeq ($(OS),cosmo)
  EXE := .com
  LDLIBS := -lSDL3
else ifeq ($(OS),wasi)
  EXE := .wasm
  LDLIBS := -lSDL3
else
  ifeq ($(SDL),static)
    LDLIBS := -Wl,-Bstatic sdl3.ld -Wl,-Bdynamic -lm -ldl -lpthread
  else
    LDLIBS := sdl3.ld -Wl,-rpath,'$$ORIGIN'
  endif
endif

all: $(APP)$(EXE)

$(APP)$(EXE): $(SRC) sdl3.ld Makefile .mode
	$(CC) $(CPPFLAGS) $(CFLAGS) $(SRC) -o $@ $(LDFLAGS) $(LDLIBS)

.mode: FORCE
	@echo "$(OS) $(SDL) $(CC) $(SDL_DIR)" | cmp -s - $@ || echo "$(OS) $(SDL) $(CC) $(SDL_DIR)" > $@

FORCE:

info:
	@echo target $(OS) \\($(TRIPLE)\\), SDL3 $(SDL)
	@echo $(CC) $(CPPFLAGS) $(CFLAGS) $(SRC) -o $(APP)$(EXE) $(LDFLAGS) $(LDLIBS)

clean:
	rm -f $(APP) $(APP).exe $(APP).com .mode

.PHONY: all info clean FORCE
`,
    'sdl3.ld': `/* SDL3 as one input file of the link line. The Makefile puts -Bstatic or -Bdynamic around it. */
GROUP(-lSDL3)
`},
  'SDL3 graphics, DOS (C)': {
    'main.c': `// SDL3 on 32-bit DOS (target "DOS 32-bit (DJGPP)"). It draws with the software renderer into a VESA frame buffer
// (upstream SDL's DOS video driver: the closest mode to the window size, linear frame buffer or banked), reads the keyboard (IRQ 1) and the
// mouse (int 33h). Esc quits.
#include <SDL3/SDL.h>
#include <stdio.h>

int main(int argc, char **argv) {
  if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_EVENTS)) { printf("SDL_Init failed: %s\\n", SDL_GetError()); return 1; }
  SDL_Window *window = SDL_CreateWindow("SDL3 on DOS", 640, 480, 0);
  SDL_Renderer *renderer = window ? SDL_CreateRenderer(window, NULL) : NULL;
  if (!renderer) { printf("no window: %s\\n", SDL_GetError()); SDL_Quit(); return 1; }
  float mx = 320, my = 240;
  bool run = true;
  Uint64 t0 = SDL_GetTicks();
  while (run) {
    SDL_Event e;
    while (SDL_PollEvent(&e)) {
      if (e.type == SDL_EVENT_QUIT) run = false;
      if (e.type == SDL_EVENT_KEY_DOWN && e.key.key == SDLK_ESCAPE) run = false;
      if (e.type == SDL_EVENT_MOUSE_MOTION) { mx = e.motion.x; my = e.motion.y; }
    }
    float t = (SDL_GetTicks() - t0) / 1000.0f;
    SDL_SetRenderDrawColor(renderer, 16, 16, 48, 255);
    SDL_RenderClear(renderer);
    for (int i = 0; i < 8; i++) {
      SDL_FRect r = {40.0f + i * 70 + 30 * SDL_sinf(t * 2 + i), 200 + 80 * SDL_cosf(t * 3 + i), 50, 50};
      SDL_SetRenderDrawColor(renderer, 255 - i * 28, 80 + i * 20, 60 + i * 24, 255);
      SDL_RenderFillRect(renderer, &r);
    }
    SDL_FRect m = {mx - 6, my - 6, 12, 12};
    SDL_SetRenderDrawColor(renderer, 255, 255, 255, 255);
    SDL_RenderFillRect(renderer, &m);
    SDL_RenderPresent(renderer);
    SDL_Delay(10);
  }
  SDL_Quit();
  return 0;
}
`},
  'SDL3 tour, fat Cosmopolitan (C)': {
    'main.c': `// SDL3 tour for a fat Cosmopolitan binary (target "Cosmopolitan fat", x86-64 + ARM64
// in one file that runs on Linux, macOS, Windows, BSDs). SDL3 is NOT linked in: on
// start the program loads the SDL3 library of the machine it runs on (SDL3.dll,
// libSDL3.0.dylib or libSDL3.so.0, offered as downloads next to program.com) with
// cosmo_dlopen, so keep the library next to the program.
//
// Every SDL3 option is a line in the tables below. Change the 1s and 0s, or pass
// words on the command line (for example: program.com audio=0 vsync=2 fullscreen).
// Without a display (SSH, CI) it uses SDL's "dummy" video and "dummy" audio drivers,
// prints what it finds and saves sdl_frame.bmp.
//
// Note for Windows: SDL3.dll cannot call functions of a Cosmopolitan program (different calling conventions), so the program
// hands SDL no callbacks: no SDL_AddTimer, SDL_SetEventFilter, SDL_CreateThread, callback audio streams or log functions.
// (SDL_AppInit, SDL_AppIterate and the others are fine: they are called by this program's own loop.)
//
// Keys while it runs: Esc quit, F fullscreen, T text input on/off, M relative mouse,
// C copy the info line to the clipboard, V paste, R rumble, Space beep.
#define SDL_MAIN_USE_CALLBACKS 1
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// ---- 1. SDL_Init subsystems (SDL_INIT_*) -------------------------------------
static struct { const char *name; SDL_InitFlags flag; int on; } SUBSYSTEMS[] = {
  {"video", SDL_INIT_VIDEO, 1}, {"audio", SDL_INIT_AUDIO, 1}, {"joystick", SDL_INIT_JOYSTICK, 1},
  {"haptic", SDL_INIT_HAPTIC, 1}, {"gamepad", SDL_INIT_GAMEPAD, 1}, {"events", SDL_INIT_EVENTS, 1},
  {"sensor", SDL_INIT_SENSOR, 1}, {"camera", SDL_INIT_CAMERA, 0},
};

// ---- 2. Hints (SDL_SetHint): name, value ------------------------------------
static const char *const HINTS[][2] = {
  {SDL_HINT_APP_NAME, "SDL3 tour"},
  {SDL_HINT_RENDER_VSYNC, "1"},
  {SDL_HINT_MOUSE_FOCUS_CLICKTHROUGH, "1"},
  {SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1"},
  {SDL_HINT_TIMER_RESOLUTION, "1"},
  {SDL_HINT_VIDEO_ALLOW_SCREENSAVER, "0"},
  {SDL_HINT_QUIT_ON_LAST_WINDOW_CLOSE, "1"},
  {SDL_HINT_AUDIO_DEVICE_STREAM_NAME, "SDL3 tour tone"},
  {SDL_HINT_AUTO_UPDATE_JOYSTICKS, "1"},
};

// ---- 3. Window and renderer options ----------------------------------------
static struct {
  int width, height;
  int resizable, borderless, always_on_top, high_dpi, fullscreen, hidden, maximized, transparent;
  int vsync;           // 0 off, 1 on, 2 adaptive (-1 in SDL), else the number of frames
  int audio, tone_hz;  // play a tone through an SDL audio stream
  int text_input, relative_mouse;
  int frames_headless; // frames drawn before it quits when there is no display
} OPT = {640, 400, 1, 0, 0, 1, 0, 0, 0, 0, 1, 1, 440, 0, 0, 60};

typedef struct {
  SDL_Window *window; SDL_Renderer *renderer; SDL_Texture *texture;
  SDL_AudioStream *audio; SDL_Gamepad *pad; SDL_Joystick *stick;
  bool headless; Uint64 start, last; int frame; float fps;
  float phase; char last_event[160]; char info[256]; bool fullscreen, text, relative;
  float mx, my; int keys_down;
} App;

// SDL_Log would write nothing on Windows (SDL prints to a debugger there unless it started the console itself), so the program prints.
static void say(const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); vprintf(fmt, ap); va_end(ap);
  putchar('\\n'); fflush(stdout);
}

static SDL_AppResult fail(const char *what) {
  say("SDL error: %s failed: %s", what, SDL_GetError());
  return SDL_APP_FAILURE;
}

static void word(const char *arg) {            // command line: name=value or a switch
  char name[48]; int v = 1;
  const char *eq = strchr(arg, '=');
  size_t n = eq ? (size_t)(eq - arg) : strlen(arg);
  if (n >= sizeof name) return;
  memcpy(name, arg, n); name[n] = 0;
  if (eq) v = atoi(eq + 1);
  for (size_t i = 0; i < SDL_arraysize(SUBSYSTEMS); i++)
    if (!strcmp(name, SUBSYSTEMS[i].name)) SUBSYSTEMS[i].on = v;
  if (!strcmp(name, "width")) OPT.width = v;       else if (!strcmp(name, "height")) OPT.height = v;
  else if (!strcmp(name, "resizable")) OPT.resizable = v; else if (!strcmp(name, "borderless")) OPT.borderless = v;
  else if (!strcmp(name, "ontop")) OPT.always_on_top = v; else if (!strcmp(name, "highdpi")) OPT.high_dpi = v;
  else if (!strcmp(name, "fullscreen")) OPT.fullscreen = v; else if (!strcmp(name, "hidden")) OPT.hidden = v;
  else if (!strcmp(name, "maximized")) OPT.maximized = v; else if (!strcmp(name, "transparent")) OPT.transparent = v;
  else if (!strcmp(name, "vsync")) OPT.vsync = v;   else if (!strcmp(name, "audio")) OPT.audio = v;
  else if (!strcmp(name, "tone")) OPT.tone_hz = v;  else if (!strcmp(name, "text")) OPT.text_input = v;
  else if (!strcmp(name, "relative")) OPT.relative_mouse = v; else if (!strcmp(name, "frames")) OPT.frames_headless = v;
}

// ---- report ---------------------------------------------------------------
static void report(App *a) {
  say("SDL %d.%d.%d (header %d.%d.%d), revision %s", SDL_GetVersion() / 1000000, SDL_GetVersion() / 1000 % 1000,
          SDL_GetVersion() % 1000, SDL_MAJOR_VERSION, SDL_MINOR_VERSION, SDL_MICRO_VERSION, SDL_GetRevision());
  say("platform %s, %d CPU cores, %d MB RAM, SIMD alignment %d", SDL_GetPlatform(), SDL_GetNumLogicalCPUCores(),
          SDL_GetSystemRAM(), (int)SDL_GetSIMDAlignment());
  say("CPU features: SSE2=%d SSE4.2=%d AVX2=%d NEON=%d", SDL_HasSSE2(), SDL_HasSSE42(), SDL_HasAVX2(), SDL_HasNEON());
  int secs = 0, pct = 0; SDL_PowerState ps = SDL_GetPowerInfo(&secs, &pct);
  say("power state %d, %d%% (%d s left)", (int)ps, pct, secs);
  int n = 0; SDL_Locale **loc = SDL_GetPreferredLocales(&n);
  if (loc && n) say("locale %s%s%s", loc[0]->language, loc[0]->country ? "_" : "", loc[0]->country ? loc[0]->country : "");
  SDL_free(loc);
  const char *base = SDL_GetBasePath(); char *pref = SDL_GetPrefPath("example", "sdl3-tour");
  say("base path %s, pref path %s", base ? base : "?", pref ? pref : "?"); SDL_free(pref);
  say("video driver \\"%s\\" (%d available), audio driver \\"%s\\"", SDL_GetCurrentVideoDriver() ? SDL_GetCurrentVideoDriver() : "none",
          SDL_GetNumVideoDrivers(), SDL_GetCurrentAudioDriver() ? SDL_GetCurrentAudioDriver() : "none");
  int nd = 0; SDL_DisplayID *d = SDL_GetDisplays(&nd);
  for (int i = 0; d && i < nd; i++) {
    const SDL_DisplayMode *m = SDL_GetCurrentDisplayMode(d[i]);
    say("display %d \\"%s\\": %dx%d @ %.1f Hz, content scale %.2f", i, SDL_GetDisplayName(d[i]), m ? m->w : 0, m ? m->h : 0,
            m ? m->refresh_rate : 0, SDL_GetDisplayContentScale(d[i]));
  }
  SDL_free(d);
  say("audio drivers built into SDL3:");
  for (int i = 0; i < SDL_GetNumAudioDrivers(); i++) say("  %s", SDL_GetAudioDriver(i));
  say("render drivers built into SDL3:");
  for (int i = 0; i < SDL_GetNumRenderDrivers(); i++) say("  %s", SDL_GetRenderDriver(i));
  int na = 0; SDL_AudioDeviceID *out = SDL_GetAudioPlaybackDevices(&na);
  for (int i = 0; out && i < na; i++) say("playback device %d: %s", i, SDL_GetAudioDeviceName(out[i]));
  SDL_free(out);
  int nr = 0; SDL_AudioDeviceID *in = SDL_GetAudioRecordingDevices(&nr); say("%d recording devices", nr); SDL_free(in);
  int nj = 0; SDL_JoystickID *js = SDL_GetJoysticks(&nj); say("%d joysticks", nj);
  for (int i = 0; js && i < nj; i++) say("  joystick %d: %s%s", i, SDL_GetJoystickNameForID(js[i]), SDL_IsGamepad(js[i]) ? " (gamepad)" : "");
  SDL_free(js);
  int nk = 0; SDL_KeyboardID *kb = SDL_GetKeyboards(&nk); int nm = 0; SDL_MouseID *mi = SDL_GetMice(&nm);
  int nt = 0; SDL_free(SDL_GetTouchDevices(&nt));
  say("%d keyboards, %d mice, %d touch devices", nk, nm, nt); SDL_free(kb); SDL_free(mi);
  int ns = 0; SDL_SensorID *ss = SDL_GetSensors(&ns); say("%d sensors", ns); SDL_free(ss);
  (void)a;
}

// ---- audio: a sine tone, pushed into an SDL_AudioStream from SDL_AppIterate ------------------------------
// (SDL can also call a function of yours when the stream wants data, but that is not possible from a Cosmopolitan program on
// Windows: SDL3.dll calls it the Windows way. Keep the stream filled from the main loop instead.)
static void feed_tone(App *a) {
  float buf[1024];
  while (SDL_GetAudioStreamQueued(a->audio) < 16384) {
    for (int i = 0; i < 1024; i++) { buf[i] = 0.15f * SDL_sinf(a->phase); a->phase += 6.2831853f * OPT.tone_hz / 48000.f; if (a->phase > 6.2831853f) a->phase -= 6.2831853f; }
    if (!SDL_PutAudioStreamData(a->audio, buf, sizeof buf)) break;
  }
}

SDL_AppResult SDL_AppInit(void **state, int argc, char **argv) {
  for (int i = 1; i < argc; i++) word(argv[i]);
  App *a = SDL_calloc(1, sizeof *a); if (!a) return SDL_APP_FAILURE; *state = a;
  for (size_t i = 0; i < SDL_arraysize(HINTS); i++) SDL_SetHint(HINTS[i][0], HINTS[i][1]);
  SDL_SetAppMetadata("SDL3 tour", "1.0", "org.example.sdl3tour");
  SDL_SetAppMetadataProperty(SDL_PROP_APP_METADATA_CREATOR_STRING, "an SDL3 sample");

  SDL_InitFlags flags = 0;
  for (size_t i = 0; i < SDL_arraysize(SUBSYSTEMS); i++) if (SUBSYSTEMS[i].on) flags |= SUBSYSTEMS[i].flag;
  setvbuf(stdout, NULL, _IONBF, 0);              // every line appears at once, even if the next step crashes
#ifdef __COSMOPOLITAN__
  { extern void ShowCrashReports(void); ShowCrashReports(); }                            // say what happened if the program dies
#endif
  // one subsystem at a time, video first: a missing device is not fatal, and the last line printed says where a crash is
  if (!SDL_Init(SDL_INIT_VIDEO)) return fail("SDL_Init(SDL_INIT_VIDEO)");
  say("init video ok");
  for (size_t i = 0; i < SDL_arraysize(SUBSYSTEMS); i++)
    if (SUBSYSTEMS[i].on && SUBSYSTEMS[i].flag != SDL_INIT_VIDEO) {
      say("init %s ...", SUBSYSTEMS[i].name);
      bool ok = SDL_InitSubSystem(SUBSYSTEMS[i].flag);
      say("  %-8s %s%s", SUBSYSTEMS[i].name, ok ? "ok" : "failed: ", ok ? "" : SDL_GetError());
    }
  const char *driver = SDL_GetCurrentVideoDriver();
  a->headless = !driver || !strcmp(driver, "dummy") || !strcmp(driver, "offscreen");

  // the window with a property bag (SDL_CreateWindowWithProperties) instead of flags: it can say more
  SDL_PropertiesID p = SDL_CreateProperties();
  SDL_SetStringProperty(p, SDL_PROP_WINDOW_CREATE_TITLE_STRING, "SDL3 tour");
  SDL_SetNumberProperty(p, SDL_PROP_WINDOW_CREATE_WIDTH_NUMBER, OPT.width);
  SDL_SetNumberProperty(p, SDL_PROP_WINDOW_CREATE_HEIGHT_NUMBER, OPT.height);
  SDL_SetBooleanProperty(p, SDL_PROP_WINDOW_CREATE_RESIZABLE_BOOLEAN, OPT.resizable);
  SDL_SetBooleanProperty(p, SDL_PROP_WINDOW_CREATE_BORDERLESS_BOOLEAN, OPT.borderless);
  SDL_SetBooleanProperty(p, SDL_PROP_WINDOW_CREATE_ALWAYS_ON_TOP_BOOLEAN, OPT.always_on_top);
  SDL_SetBooleanProperty(p, SDL_PROP_WINDOW_CREATE_HIGH_PIXEL_DENSITY_BOOLEAN, OPT.high_dpi);
  SDL_SetBooleanProperty(p, SDL_PROP_WINDOW_CREATE_FULLSCREEN_BOOLEAN, OPT.fullscreen);
  SDL_SetBooleanProperty(p, SDL_PROP_WINDOW_CREATE_HIDDEN_BOOLEAN, OPT.hidden);
  SDL_SetBooleanProperty(p, SDL_PROP_WINDOW_CREATE_MAXIMIZED_BOOLEAN, OPT.maximized);
  SDL_SetBooleanProperty(p, SDL_PROP_WINDOW_CREATE_TRANSPARENT_BOOLEAN, OPT.transparent);
  a->window = SDL_CreateWindowWithProperties(p); SDL_DestroyProperties(p);
  if (!a->window) return fail("SDL_CreateWindowWithProperties");
  SDL_SetWindowMinimumSize(a->window, 200, 120);
  a->fullscreen = OPT.fullscreen;

  a->renderer = SDL_CreateRenderer(a->window, NULL);   // NULL: the best driver
  if (!a->renderer) return fail("SDL_CreateRenderer");
  SDL_SetRenderVSync(a->renderer, OPT.vsync == 2 ? SDL_RENDERER_VSYNC_ADAPTIVE : OPT.vsync);
  SDL_SetRenderLogicalPresentation(a->renderer, OPT.width, OPT.height, SDL_LOGICAL_PRESENTATION_LETTERBOX);
  SDL_SetRenderDrawBlendMode(a->renderer, SDL_BLENDMODE_BLEND);
  say("renderer \\"%s\\"", SDL_GetRendererName(a->renderer));

  // a streaming texture that is filled with pixels every frame
  a->texture = SDL_CreateTexture(a->renderer, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STREAMING, 64, 64);
  if (a->texture) SDL_SetTextureScaleMode(a->texture, SDL_SCALEMODE_NEAREST);

  if (OPT.audio && (flags & SDL_INIT_AUDIO)) {
    SDL_AudioSpec spec = {SDL_AUDIO_F32, 1, 48000};
    a->audio = SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec, NULL, NULL);
    if (a->audio) SDL_ResumeAudioStreamDevice(a->audio); else say("no audio: %s", SDL_GetError());
  }
  int nj = 0; SDL_JoystickID *js = (flags & SDL_INIT_GAMEPAD) ? SDL_GetJoysticks(&nj) : NULL;
  for (int i = 0; js && i < nj && !a->pad && !a->stick; i++) {
    if (SDL_IsGamepad(js[i])) a->pad = SDL_OpenGamepad(js[i]); else a->stick = SDL_OpenJoystick(js[i]);
  }
  SDL_free(js);
  if (OPT.text_input && !a->headless) { SDL_StartTextInput(a->window); a->text = true; }
  if (OPT.relative_mouse && !a->headless) { SDL_SetWindowRelativeMouseMode(a->window, true); a->relative = true; }
  report(a);
  a->start = a->last = SDL_GetPerformanceCounter();
  return SDL_APP_CONTINUE;
}

SDL_AppResult SDL_AppEvent(void *state, SDL_Event *e) {
  App *a = state;
  switch (e->type) {
    case SDL_EVENT_QUIT: return SDL_APP_SUCCESS;
    case SDL_EVENT_KEY_DOWN:
      a->keys_down++;
      SDL_snprintf(a->last_event, sizeof a->last_event, "key %s (scancode %d)%s", SDL_GetKeyName(e->key.key), (int)e->key.scancode, e->key.repeat ? " repeat" : "");
      switch (e->key.key) {
        case SDLK_ESCAPE: return SDL_APP_SUCCESS;
        case SDLK_F: a->fullscreen = !a->fullscreen; SDL_SetWindowFullscreen(a->window, a->fullscreen); break;
        case SDLK_T: a->text ? SDL_StopTextInput(a->window) : (void)SDL_StartTextInput(a->window); a->text = !a->text; break;
        case SDLK_M: a->relative = !a->relative; SDL_SetWindowRelativeMouseMode(a->window, a->relative); break;
        case SDLK_C: SDL_SetClipboardText(a->info); break;
        case SDLK_V: { char *t = SDL_GetClipboardText(); say("clipboard: %s", t); SDL_free(t); } break;
        case SDLK_R: if (a->pad) SDL_RumbleGamepad(a->pad, 0xffff, 0xffff, 300); break;
        case SDLK_SPACE: if (a->audio) SDL_FlushAudioStream(a->audio); break;
      } break;
    case SDL_EVENT_KEY_UP: a->keys_down--; break;
    case SDL_EVENT_TEXT_INPUT: SDL_snprintf(a->last_event, sizeof a->last_event, "text \\"%s\\"", e->text.text); break;
    case SDL_EVENT_MOUSE_MOTION: a->mx = e->motion.x; a->my = e->motion.y; break;
    case SDL_EVENT_MOUSE_BUTTON_DOWN: SDL_snprintf(a->last_event, sizeof a->last_event, "mouse button %d x%d at %.0f,%.0f", e->button.button, e->button.clicks, e->button.x, e->button.y); break;
    case SDL_EVENT_MOUSE_WHEEL: SDL_snprintf(a->last_event, sizeof a->last_event, "wheel %.1f,%.1f", e->wheel.x, e->wheel.y); break;
    case SDL_EVENT_FINGER_DOWN: a->mx = e->tfinger.x * OPT.width; a->my = e->tfinger.y * OPT.height; break;
    case SDL_EVENT_DROP_FILE: SDL_snprintf(a->last_event, sizeof a->last_event, "dropped %s", e->drop.data); break;
    case SDL_EVENT_GAMEPAD_ADDED: if (!a->pad) a->pad = SDL_OpenGamepad(e->gdevice.which); break;
    case SDL_EVENT_GAMEPAD_REMOVED: if (a->pad && SDL_GetGamepadID(a->pad) == e->gdevice.which) { SDL_CloseGamepad(a->pad); a->pad = NULL; } break;
    case SDL_EVENT_GAMEPAD_BUTTON_DOWN: SDL_snprintf(a->last_event, sizeof a->last_event, "gamepad button %s", SDL_GetGamepadStringForButton((SDL_GamepadButton)e->gbutton.button)); break;
    case SDL_EVENT_WINDOW_RESIZED: SDL_snprintf(a->last_event, sizeof a->last_event, "resized %dx%d", e->window.data1, e->window.data2); break;
    case SDL_EVENT_WINDOW_FOCUS_GAINED: case SDL_EVENT_WINDOW_FOCUS_LOST: SDL_snprintf(a->last_event, sizeof a->last_event, "focus %s", e->type == SDL_EVENT_WINDOW_FOCUS_GAINED ? "gained" : "lost"); break;
    case SDL_EVENT_DISPLAY_ADDED: case SDL_EVENT_AUDIO_DEVICE_ADDED: SDL_snprintf(a->last_event, sizeof a->last_event, "device added"); break;
  }
  return SDL_APP_CONTINUE;
}

SDL_AppResult SDL_AppIterate(void *state) {
  App *a = state;
  Uint64 now = SDL_GetPerformanceCounter(), f = SDL_GetPerformanceFrequency();
  float dt = (float)(now - a->last) / (float)f; a->last = now;
  if (dt > 0) a->fps = a->fps * 0.9f + 0.1f / dt;
  float t = (float)(now - a->start) / (float)f;

  if (a->audio) feed_tone(a);
  SDL_SetRenderDrawColor(a->renderer, 16, 16, 48, 255); SDL_RenderClear(a->renderer);
  // primitives: filled and outlined rectangles, lines, points, and a rotating polygon from SDL_RenderGeometry
  SDL_SetRenderDrawColor(a->renderer, 255, 160, 0, 255);
  SDL_FRect box = {20 + fmodf(t * 120.f, OPT.width - 100), 60, 60, 60}; SDL_RenderFillRect(a->renderer, &box);
  SDL_SetRenderDrawColor(a->renderer, 80, 200, 255, 255); SDL_RenderRect(a->renderer, &box);
  SDL_RenderLine(a->renderer, 0, OPT.height - 1, a->mx, a->my);
  for (int i = 0; i < 32; i++) SDL_RenderPoint(a->renderer, 10 + i * 4, 140 + 20 * SDL_sinf(t * 3 + i * 0.4f));
  SDL_Vertex v[3]; for (int i = 0; i < 3; i++) {
    float ang = t + i * 2.0944f; SDL_FColor c = {i == 0, i == 1, i == 2, 1};
    v[i] = (SDL_Vertex){{OPT.width - 110 + 60 * SDL_cosf(ang), 110 + 60 * SDL_sinf(ang)}, c, {0, 0}};
  }
  SDL_RenderGeometry(a->renderer, NULL, v, 3, NULL, 0);
  // the texture: update pixels with SDL_LockTexture each frame, draw it rotated
  if (a->texture) {
    void *px; int pitch;
    if (SDL_LockTexture(a->texture, NULL, &px, &pitch)) {
      for (int y = 0; y < 64; y++) for (int x = 0; x < 64; x++) { Uint8 *q = (Uint8 *)px + y * pitch + x * 4; q[0] = (Uint8)(x * 4 + t * 60); q[1] = (Uint8)(y * 4); q[2] = (Uint8)(128 + 100 * SDL_sinf(t)); q[3] = 255; }
      SDL_UnlockTexture(a->texture);
    }
    SDL_FRect dst = {20, 220, 128, 128}; SDL_RenderTextureRotated(a->renderer, a->texture, NULL, &dst, t * 40, NULL, SDL_FLIP_NONE);
  }
  // text: the debug font that is built into SDL3
  SDL_SetRenderDrawColor(a->renderer, 255, 255, 255, 255);
  SDL_snprintf(a->info, sizeof a->info, "%.0f fps, frame %d, %s", a->fps, a->frame, SDL_GetCurrentVideoDriver());
  SDL_RenderDebugText(a->renderer, 8, 8, a->info);
  SDL_RenderDebugTextFormat(a->renderer, 8, 20, "event: %s", a->last_event[0] ? a->last_event : "(none yet)");
  SDL_RenderDebugTextFormat(a->renderer, 8, 32, "text input %s, relative mouse %s, fullscreen %s", a->text ? "on" : "off", a->relative ? "on" : "off", a->fullscreen ? "on" : "off");
  if (a->pad) SDL_RenderDebugTextFormat(a->renderer, 8, 44, "gamepad \\"%s\\" left stick %.2f,%.2f", SDL_GetGamepadName(a->pad),
      SDL_GetGamepadAxis(a->pad, SDL_GAMEPAD_AXIS_LEFTX) / 32768.f, SDL_GetGamepadAxis(a->pad, SDL_GAMEPAD_AXIS_LEFTY) / 32768.f);
  SDL_RenderPresent(a->renderer);
  a->frame++;

  if (a->headless && a->frame == OPT.frames_headless) {   // nothing to look at: keep the last frame in a file
    SDL_Surface *s = SDL_RenderReadPixels(a->renderer, NULL);
    if (!s || !SDL_SaveBMP(s, "sdl_frame.bmp")) return fail("saving sdl_frame.bmp");
    SDL_DestroySurface(s);
    say("drew %d frames, saved the last one as sdl_frame.bmp in the current folder", a->frame);
    return SDL_APP_SUCCESS;
  }
  return SDL_APP_CONTINUE;
}

void SDL_AppQuit(void *state, SDL_AppResult result) {
  App *a = state; if (!a) return;
  if (result == SDL_APP_FAILURE) say("the program stopped because of the error above");
  if (a->audio) SDL_DestroyAudioStream(a->audio);
  if (a->pad) SDL_CloseGamepad(a->pad);
  if (a->stick) SDL_CloseJoystick(a->stick);
  if (a->texture) SDL_DestroyTexture(a->texture);
  if (a->renderer) SDL_DestroyRenderer(a->renderer);
  if (a->window) SDL_DestroyWindow(a->window);
  SDL_free(a);
}
`,
    'Makefile': `# make [SDL=static|dynamic] [CC=compiler] [SDL_DIR=folder with include/ and lib/] [APP=name]
# The target comes from the compiler: CC="clang --target=x86_64-w64-windows-gnu", CC=cosmocc, ...
APP     ?= program
SDL_DIR ?= /usr/local
CC      ?= cc
CFLAGS  ?= -O2 -Wall
SRC     ?= $(wildcard *.c)

TRIPLE := $(shell $(CC) -dumpmachine 2>/dev/null)
ifneq (,$(findstring cosmo,$(TRIPLE)$(CC)))
  OS := cosmo
else ifneq (,$(findstring wasm,$(TRIPLE)))
  OS := wasi
else ifneq (,$(findstring mingw,$(TRIPLE))$(findstring windows,$(TRIPLE)))
  OS := windows
else ifneq (,$(findstring apple,$(TRIPLE))$(findstring darwin,$(TRIPLE)))
  OS := macos
else ifneq (,$(findstring musl,$(TRIPLE)))
  OS := musl
else ifneq (,$(findstring linux,$(TRIPLE)))
  OS := glibc
else
  $(error cannot tell the target from "$(CC) -dumpmachine": $(TRIPLE))
endif

ifeq ($(OS),wasi)
  SDL ?= static
endif
SDL ?= dynamic

ifeq ($(SDL),static)
  ifeq ($(OS),cosmo)
    $(error SDL=static is not possible for Cosmopolitan: the program loads SDL3 when it starts)
  endif
else ifeq ($(SDL),dynamic)
  ifeq ($(OS),wasi)
    $(error SDL=dynamic is not possible for WebAssembly: SDL3 is built into the program)
  endif
else
  $(error SDL must be static or dynamic, not "$(SDL)")
endif

CPPFLAGS += -I$(SDL_DIR)/include
LDFLAGS  += -L$(SDL_DIR)/lib
SYSLIBS_WINDOWS := -lgdi32 -lwinmm -lole32 -loleaut32 -limm32 -lversion -lsetupapi -luuid -lcomdlg32 -lbcrypt
SYSLIBS_MACOS   := -framework Cocoa -framework IOKit -framework CoreAudio -framework AudioToolbox -framework Metal -framework CoreVideo -framework Carbon -framework ForceFeedback -framework GameController -framework CoreHaptics -lobjc

ifeq ($(OS),windows)
  EXE := .exe
  ifeq ($(SDL),static)
    LDLIBS := -static -lSDL3 $(SYSLIBS_WINDOWS)
  else
    LDLIBS := -lSDL3
  endif
else ifeq ($(OS),macos)
  ifeq ($(SDL),static)
    LDLIBS := $(SDL_DIR)/lib/libSDL3.a $(SYSLIBS_MACOS)
  else
    LDLIBS := -lSDL3 -Wl,-rpath,@executable_path
  endif
else ifeq ($(OS),cosmo)
  EXE := .com
  LDLIBS := -lSDL3
else ifeq ($(OS),wasi)
  EXE := .wasm
  LDLIBS := -lSDL3
else
  ifeq ($(SDL),static)
    LDLIBS := -Wl,-Bstatic sdl3.ld -Wl,-Bdynamic -lm -ldl -lpthread
  else
    LDLIBS := sdl3.ld -Wl,-rpath,'$$ORIGIN'
  endif
endif

all: $(APP)$(EXE)

$(APP)$(EXE): $(SRC) sdl3.ld Makefile .mode
	$(CC) $(CPPFLAGS) $(CFLAGS) $(SRC) -o $@ $(LDFLAGS) $(LDLIBS)

.mode: FORCE
	@echo "$(OS) $(SDL) $(CC) $(SDL_DIR)" | cmp -s - $@ || echo "$(OS) $(SDL) $(CC) $(SDL_DIR)" > $@

FORCE:

info:
	@echo target $(OS) \\($(TRIPLE)\\), SDL3 $(SDL)
	@echo $(CC) $(CPPFLAGS) $(CFLAGS) $(SRC) -o $(APP)$(EXE) $(LDFLAGS) $(LDLIBS)

clean:
	rm -f $(APP) $(APP).exe $(APP).com .mode

.PHONY: all info clean FORCE
`,
    'sdl3.ld': `/* SDL3 as one input file of the link line. The Makefile puts -Bstatic or -Bdynamic around it. */
GROUP(-lSDL3)
`},
  'Exceptions (C++)': {
    'main.cpp': `#include <iostream>
#include <stdexcept>
#include <vector>

struct Guard {
  ~Guard() { std::cout << "  (cleaned up)\\n"; }
};

int risky(int n) {
  Guard guard;
  if (n > 2) throw std::out_of_range("n is too big");
  return n;
}

int main() {
  try {
    risky(1);
    risky(5);
  } catch (const std::exception& e) {
    std::cout << "caught: " << e.what() << "\\n";
  }
  try {
    std::vector<int> v(3);
    v.at(10);
  } catch (const std::out_of_range&) {
    std::cout << "vector::at threw\\n";
  }
}
`},
};
const SAMPLE_NEEDS_EXCEPTIONS = new Set(['Exceptions (C++)']);

// ---- The virtual file system -------------------------------------------------
//
// path -> {bytes: Uint8Array, build: boolean}. Paths use '/' and have no
// leading slash. `build` says whether the file takes part in a build: sources
// are compiled and .o/.a files are linked in.

const vfs = new Map();
const SOURCE_EXTS = new Set(['c', 'cc', 'cpp', 'cxx', 'c++', 's', 'S']);
const LINK_EXTS = new Set(['o', 'a']);
const TEXT_EXTS = new Set(['c', 'cc', 'cpp', 'cxx', 'c++', 'h', 'hh', 'hpp', 'hxx',
    's', 'S', 'txt', 'md', 'json', 'cmake', 'mk', 'py', 'js', 'html', 'css', 'xml', 'csv']);
const extOf = path => (path.match(/\.([^./]+)$/) || [])[1] || '';
const baseName = path => path.split('/').pop();
const defaultBuild = path => SOURCE_EXTS.has(extOf(path)) || LINK_EXTS.has(extOf(path));

function isText(path, bytes) {
  if (TEXT_EXTS.has(extOf(path))) return true;
  if (bytes.includes(0)) return false;
  try { decoder.decode(bytes); return true; } catch (e) { return false; }
}

function validPath(path) {
  return path && !path.startsWith('/') && !path.endsWith('/') &&
         !path.split('/').some(part => part === '' || part === '.' || part === '..');
}

// Persistence (IndexedDB, best effort).
let dbPromise = new Promise(resolve => {
  try {
    const request = indexedDB.open('wasm-clang-playground', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('kv');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => resolve(null);
  } catch (e) { resolve(null); }
});
let saveTimer = null;
function scheduleSave() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    const db = await dbPromise;
    if (!db) return;
    const data = [...vfs].map(([path, f]) => ({path, bytes: f.bytes.slice().buffer, build: f.build}));
    try { db.transaction('kv', 'readwrite').objectStore('kv').put({files: data, folders: [...folders], active}, 'project'); } catch (e) {}
  }, 300);
}
async function loadSaved() {
  const db = await dbPromise;
  if (!db) return null;
  return new Promise(resolve => {
    try {
      const request = db.transaction('kv').objectStore('kv').get('project');
      request.onsuccess = () => resolve(request.result || null);
      request.onerror = () => resolve(null);
    } catch (e) { resolve(null); }
  });
}

// ---- The editor ----------------------------------------------------------------
//
// Monaco (the editor from VS Code), loaded from vendor/monaco as plain static
// files with its AMD loader. If it can't load, a textarea takes over.

let editor = null;           // {setValue, getValue} once Monaco is up (tests use it too)
let monacoEditor = null;
let monacoApi = null;
let monacoState = 'loading';  // 'loading' | 'ready' | 'failed'
const models = new Map();    // path -> Monaco text model
const openTabs = [];         // paths with a tab, in order
let active = null;           // Path of the open file.
let ignoreChange = false;

const prefersLight = window.matchMedia && matchMedia('(prefers-color-scheme: light)').matches;
let theme = 'dark';
try { theme = localStorage.getItem('playground-theme') || 'dark'; } catch (e) {}  // dark unless the visitor chose light
function applyTheme() {
  document.documentElement.dataset.theme = theme;
  $('themeBtn').title = theme === 'dark' ? 'Dark mode (click for light mode)' : 'Light mode (click for dark mode)';
  if (monacoApi) monacoApi.editor.setTheme(theme === 'light' ? 'vs' : 'vs-dark');
}
applyTheme();
$('themeBtn').addEventListener('click', () => {
  theme = theme === 'light' ? 'dark' : 'light';
  try { localStorage.setItem('playground-theme', theme); } catch (e) {}
  applyTheme();
});

// Monaco cancels its own pending requests (for example when a model is closed)
// by rejecting them with "Canceled"; that's normal, not an error.
window.addEventListener('unhandledrejection', event => {
  const reason = event.reason;
  if (reason && (reason.name === 'Canceled' || reason.message === 'Canceled' || reason === 'Canceled')) event.preventDefault();
});

const monacoReady = new Promise(resolve => {
  if (typeof require === 'undefined' || !require.config) { resolve(null); return; }
  const base = new URL('vendor/monaco/', location.href).href;
  require.config({paths: {vs: base + 'vs'}});
  // Only the base editor worker is shipped (no CSS, HTML, JSON or TypeScript language services).
  self.MonacoEnvironment = {getWorkerUrl: () => base + 'vs/assets/editor.worker.js'};
  require(['vs/editor/editor.main'], () => resolve(window.monaco), () => resolve(null));
});

function registerMakefileLanguage(m) {
  m.languages.register({id: 'makefile', aliases: ['Makefile', 'make'], filenames: ['Makefile', 'makefile', 'GNUmakefile'], extensions: ['.mk', '.mak']});
  m.languages.setLanguageConfiguration('makefile', {comments: {lineComment: '#'}, brackets: [['(', ')'], ['{', '}']], autoClosingPairs: [{open: '(', close: ')'}, {open: '{', close: '}'}, {open: '"', close: '"'}]});
  m.languages.setMonarchTokensProvider('makefile', {
    tokenizer: {
      root: [
        [/^\t/, 'white', '@recipe'],
        [/#.*$/, 'comment'],
        [/^\s*(ifeq|ifneq|ifdef|ifndef|else|endif|include|-include|sinclude|define|endef|export|unexport|override)\b/, 'keyword'],
        [/^[^\s:=#$][^:=#]*(?=:(?!=))/, 'type.identifier'],
        [/^[A-Za-z_][\w.-]*(?=\s*(\?=|\+=|:=|::=|!=|=))/, 'variable'],
        {include: '@common'},
      ],
      recipe: [{include: '@common'}, [/[^$"'\d]+/, ''], [/./, ''], [/$/, '', '@pop']],
      common: [
        [/\$[$@<^+?*%]/, 'variable.predefined'],
        [/\$[({]/, 'variable', '@ref'],
        [/"[^"]*"/, 'string'], [/'[^']*'/, 'string'],
        [/\b\d+\b/, 'number'],
      ],
      ref: [[/[)}]/, 'variable', '@pop'], [/\$[({]/, 'variable', '@push'], [/\b(shell|wildcard|subst|patsubst|filter|filter-out|findstring|sort|strip|word|words|firstword|lastword|dir|notdir|basename|suffix|addprefix|addsuffix|join|if|or|and|foreach|call|value|origin|error|warning|info)\b/, 'keyword'], [/[^$()}{]+/, 'variable']],
    },
  });
}
function languageOf(path) {
  const ext = extOf(path);
  if (ext === 'c') return 'c';
  if (['cc', 'cpp', 'cxx', 'c++', 'h', 'hh', 'hpp', 'hxx'].includes(ext)) return 'cpp';
  if (ext === 'json') return 'json';
  if (/^(GNUmakefile|makefile|Makefile)$/.test(baseName(path)) || ext === 'mk' || ext === 'mak') return 'makefile';
  if (ext === 'md') return 'markdown';
  return 'plaintext';
}

function setBytes(path, text) {
  const file = vfs.get(path);
  if (!file) return;
  file.bytes = encoder.encode(text);
  scheduleSave();
}

function modelFor(path) {
  let model = models.get(path);
  if (!model) {
    model = monacoApi.editor.createModel(decoder.decode(vfs.get(path).bytes), languageOf(path),
                                         monacoApi.Uri.parse('file:///' + encodeURI(path)));
    model.onDidChangeContent(event => { if (!ignoreChange) { shiftBreakpoints(path, event.changes); setBytes(path, model.getValue()); scheduleLiveCheck(); } });
    model.updateOptions({tabSize: indentWidth(), insertSpaces: true});
    models.set(path, model);
  }
  return model;
}
function dropModel(path) {
  const model = models.get(path);
  if (model) { if (monacoApi) monacoApi.editor.setModelMarkers(model, 'clang', []); model.dispose(); models.delete(path); }   // (the markers of a model that is gone would stay)
}

monacoReady.then(m => {
  $('loadNote').hidden = true;
  if (!m) {
    monacoState = 'failed';
    $('fallback').addEventListener('keydown', event => {
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) run();
    });
    $('fallback').addEventListener('input', () => { if (active) setBytes(active, $('fallback').value); });
    if (active) openFile(active);
    return;
  }
  monacoApi = m;
  registerFormatters(m);
  registerMakefileLanguage(m);
  applyIndent();
  monacoEditor = m.editor.create($('editor'), {
    automaticLayout: true, minimap: {enabled: !phoneLayout(), renderCharacters: false}, wordWrap: phoneLayout() ? 'on' : 'off', fontSize: fontSize('editor'), tabSize: 2,
    fontFamily: editorFont.family, fontLigatures: editorFont.ligatures, lineNumbersMinChars: 3,
    scrollBeyondLastLine: false, renderWhitespace: 'selection', theme: theme === 'light' ? 'vs' : 'vs-dark',
    model: null, fixedOverflowWidgets: true, smoothScrolling: true, cursorSmoothCaretAnimation: 'on',
    glyphMargin: true, renderLineHighlight: 'all', bracketPairColorization: {enabled: true}, guides: {bracketPairs: 'active', indentation: true},
    stickyScroll: {enabled: true}, padding: {top: 4}, folding: true, showFoldingControls: 'always', foldingHighlight: true,
  });
  // Ctrl + mouse wheel changes the Editor font size of Settings > Font Sizes (Monaco's own wheel zoom is not kept)
  $('editor').addEventListener('wheel', event => {
    if (!(event.ctrlKey || event.metaKey) || !event.deltaY) return;
    event.preventDefault(); event.stopPropagation();
    setFontSize('editor', fontSize('editor') + (event.deltaY < 0 ? 1 : -1));
  }, {capture: true, passive: false});
  monacoEditor.onDidChangeCursorPosition(() => { updateCursorStatus(); updateBreadcrumbs(); });
  monacoEditor.onDidChangeCursorSelection(updateCursorStatus);
  monacoEditor.addCommand(m.KeyMod.CtrlCmd | m.KeyCode.Enter, () => run());
  setUpBreakpointGutter(m);
  registerCodeHelp(m);
  monacoEditor.updateOptions({inlayHints: {enabled: ($('paramHints').checked || $('typeHints').checked) && $('codeHelp').checked ? 'on' : 'off'}, codeLens: $('codeHelp').checked, links: true});
  editor = {
    setValue: text => monacoEditor.setValue(text),
    getValue: () => monacoEditor.getValue(),
  };
  monacoState = 'ready';
  if (active) openFile(active);
  scheduleLiveCheck();
  window.monacoReady = true;
});

// Write the open file's text back into the file system (before a build).
function flushEditor() {
  if (!active || !vfs.has(active)) return;
  const file = vfs.get(active);
  if (!isText(active, file.bytes)) return;
  const model = models.get(active);
  const text = monacoState === 'ready' ? (model && model.getValue()) : (monacoState === 'failed' ? $('fallback').value : undefined);
  if (typeof text === 'string') file.bytes = encoder.encode(text);
}

function renderTabs() {
  const bar = $('tabbar');
  for (const el of [...bar.querySelectorAll('.tabfile')]) el.remove();
  for (const path of openTabs) {
    const tab = document.createElement('div');
    tab.className = 'tabfile' + (path === active ? ' active' : '');
    tab.dataset.path = path;
    tab.title = path;
    const icon = iconFor(path);
    const tabIcon = document.createElement('span');
    tabIcon.className = `tabicon ${icon.cls}`;
    tabIcon.textContent = icon.text;
    const name = document.createElement('span');
    name.textContent = baseName(path);
    const close = document.createElement('button');
    close.textContent = '✕';
    close.title = 'Close';
    close.setAttribute('aria-label', `Close ${path}`);
    close.addEventListener('click', event => { event.stopPropagation(); closeTab(path); });
    tab.append(tabIcon, name, close);
    tab.addEventListener('click', () => openFile(path));
    tab.addEventListener('auxclick', event => { if (event.button === 1) closeTab(path); });
    bar.append(tab);
  }
}
function closeTab(path) {
  const at = openTabs.indexOf(path);
  if (at < 0) return;
  openTabs.splice(at, 1);
  if (path === active) openFile(openTabs[Math.min(at, openTabs.length - 1)] || null);
  else renderTabs();
}

// Converts an image file of the project to another format with LibreSprite (batch mode, in the worker) and adds the result.
async function convertImage(path, to) {
  const file = vfs.get(path);
  if (!file) return;
  setStatus(`Converting ${path} to ${to}…`);
  const r = await request({id: 'convert', from: extOf(path).toLowerCase(), to, name: path.split('/').pop().replace(/[^A-Za-z0-9._-]/g, '_'), bytes: file.bytes.slice().buffer});
  if (!r.ok) { setStatus(`Could not convert ${path}: ${r.message}`); return; }
  let stem = path.replace(/\.[^./]*$/, '');
  if (r.width && !/\d+x\d+$/.test(stem)) stem += `_${r.width}x${r.height}`;   // a raw file has no header: its size goes into its name
  let name = `${stem}.${to}`;
  for (let i = 2; vfs.has(name); ++i) name = `${stem}-${i}.${to}`;
  addFile(name, new Uint8Array(r.bytes), false);
  renderFiles();
  setStatus(`Converted ${path} to ${name}.`);
}
function convertMenu(path, x, y) {
  const from = extOf(path).toLowerCase();
  showMenu(x, y, IMAGE_FORMATS.filter(([, ext]) => ext !== from && !(ext === 'jpg' && from === 'jpeg')).map(([label, ext]) => ({label, run: () => convertImage(path, ext)})));
}

function openFile(path) {
  flushEditor();
  active = path;
  const file = vfs.get(path);
  if (file) selected = path;
  if (file && phoneLayout() && !$('filesPanel').classList.contains('hidden')) toggleSidebar();   // a phone: the drawer closes once a file is picked
  $('welcome').hidden = !!file;
  if (file && !openTabs.includes(path)) openTabs.push(path);
  $('filename').textContent = path || '';
  const text = file && isText(path, file.bytes);
  const failed = monacoState === 'failed';
  const image = !!file && !text && IMAGE_EDITOR_EXTS.has(extOf(path).toLowerCase());
  if (imageSession && (!image || imageSession.path !== path)) closeImageEditor();
  $('binaryNote').hidden = !file || text || image;
  $('imageEditor').hidden = !image;
  $('editor').hidden = monacoState !== 'ready' || !text;
  $('fallback').hidden = !failed || !text;
  if (image) {
    openImageEditor(path);
  } else if (file && !text) {
    $('binaryNote').textContent = `${path} is a binary file (${formatSize(file.bytes.length)}). ` +
        'It can be linked into a build or downloaded, but not edited here.';
  } else if (file && text) {
    ignoreChange = true;
    if (monacoState === 'ready') {
      monacoEditor.setModel(modelFor(path));
      if (!phoneLayout()) monacoEditor.focus();   // (on a phone focusing would open the keyboard)
      renderBreakpoints();
    } else if (failed) {
      $('fallback').value = decoder.decode(file.bytes);
    }
    ignoreChange = false;
  } else if (monacoState === 'ready') {
    monacoEditor.setModel(null);
  }
  renderTabs();
  renderFiles();
  updateLangStatus();
  updateBreadcrumbs();
  updateCursorStatus();
  scheduleSave();
}

// ---- Image editor (LibreSprite) -----------------------------------------------------------------------------------
// A PNG, ICO, GIF or Aseprite file opens in LibreSprite, built to WebAssembly (build/libresprite-wasi), in place of the text
// editor. It runs in the worker like any program: its canvas is moved into the editor area, mouse and keyboard go to it
// (see "Input for a running program"), and what it saves into the project is copied back into the file.
// Image formats LibreSprite reads and writes (also used by "Convert to...")
const IMAGE_FORMATS = [
  ['PNG', 'png'], ['JPEG', 'jpg'], ['WebP', 'webp'], ['GIF', 'gif'], ['BMP', 'bmp'], ['ICO (Windows icon)', 'ico'], ['TGA', 'tga'],
  ['PCX', 'pcx'], ['QOI', 'qoi'], ['Aseprite / LibreSprite', 'aseprite'],
  ['TIFF', 'tif'], ['Photoshop (flattened)', 'psd'], ['Netpbm PPM (colour)', 'ppm'], ['Netpbm PGM (gray)', 'pgm'], ['Netpbm PBM (black and white)', 'pbm'],
  ['Netpbm PAM (with alpha)', 'pam'], ['farbfeld', 'ff'], ['X bitmap (.xbm)', 'xbm'], ['X pixmap (.xpm)', 'xpm'],
  ['Raw RGB pixels (.rgb)', 'rgb'], ['Raw RGBA pixels (.rgba)', 'rgba'], ['Raw gray pixels (.gray)', 'gray'],
  ['NES / Famicom tiles (.chr)', 'chr'], ['Game Boy tiles (.2bpp)', '2bpp'], ['Super Nintendo tiles (.4bpp)', '4bpp'],
  ['Mega Drive / Genesis tiles (.md4)', 'md4'], ['Amiga IFF ILBM', 'iff'], ['ZX Spectrum screen (.scr)', 'scr'],
  ['Commodore 64 Koala (.koa)', 'koa'],
];
const IMAGE_EDITOR_EXTS = new Set(['png', 'ico', 'gif', 'ase', 'aseprite', 'jpg', 'jpeg', 'webp', 'bmp', 'tga', 'pcx', 'qoi', 'flc', 'fli',
    'chr', '2bpp', '4bpp', 'md4', 'iff', 'lbm', 'ilbm', 'scr', 'koa', 'kla',
    'cr2', 'cr3', 'crw', 'nef', 'nrw', 'arw', 'srf', 'sr2', 'dng', 'raf', 'orf', 'rw2', 'rwl', 'pef', 'srw', '3fr', 'mef', 'mrw', 'erf', 'kdc', 'dcr', 'x3f', 'iiq', 'fff', 'mos',   // camera RAW (read only)
    'tif', 'tiff', 'psd', 'ppm', 'pgm', 'pbm', 'pnm', 'pam', 'ff', 'xbm', 'xpm', 'raw', 'rgb', 'rgba', 'gray']);
let imageSession = null;   // {path, done: Promise, timer}
function fitImageCanvas() {
  const host = $('imageCanvasHost');
  if (!imageSession || !canvasEl.width) return;
  const scale = Math.min(host.clientWidth / canvasEl.width, host.clientHeight / canvasEl.height);
  canvasEl.style.width = Math.max(1, Math.floor(canvasEl.width * scale)) + 'px';
  canvasEl.style.height = Math.max(1, Math.floor(canvasEl.height * scale)) + 'px';
  canvasEl.style.maxWidth = canvasEl.style.maxHeight = 'none';
}
// The editor's window follows the size of the area it is in.
let resizeTimer = null;
function sendImageEditorSize() {
  if (!imageSession) return;
  const host = $('imageCanvasHost');
  const w = Math.min(2400, Math.floor(host.clientWidth)), h = Math.min(1600, Math.floor(host.clientHeight));
  if (w >= 320 && h >= 240) sendInput({type: 8, a: w, b: h});
}
new ResizeObserver(() => { fitImageCanvas(); clearTimeout(resizeTimer); resizeTimer = setTimeout(sendImageEditorSize, 150); }).observe($('imageCanvasHost'));
async function openImageEditor(path) {
  if (imageSession && imageSession.path === path) return;
  $('imageEditorTitle').textContent = path;
  $('imageEditorNote').textContent = typeof WebAssembly.Suspending === 'function' ? 'LibreSprite' :
      "This browser can't run the image editor (it needs WebAssembly JavaScript Promise Integration, in Chrome 137+ and Edge).";
  if (typeof WebAssembly.Suspending !== 'function') return;
  const session = imageSession = {path, timer: null};
  // The canvas element is replaced when the worker starts, so start it before moving the canvas.
  if (!worker) startWorker();
  $('imageCanvasHost').appendChild(canvasEl);
  canvasEl.tabIndex = 0;
  session.timer = setInterval(() => syncImageFile(session), 1500);
  session.fit = setInterval(fitImageCanvas, 250);   // the editor may resize its window
  session.done = request({id: 'editor', files: projectFiles(), open: path, imageEditor: true}).then(result => {
    if (result && result.files) applyEditorFiles(result.files);
    if (imageSession === session) closeImageEditor(false);
    if (result && !result.ok) setStatus(result.message || 'The image editor stopped.');
  });
  setTimeout(() => { if (imageSession === session) canvasEl.focus(); }, 0);
  for (const ms of [1500, 3000, 6000]) setTimeout(() => { if (imageSession === session) sendImageEditorSize(); }, ms);   // once its window exists
}
// Files the editor saved into the project replace the project's copies.
function applyEditorFiles(files) {
  let changed = false;
  for (const f of files) {
    const file = vfs.get(f.path);
    const bytes = new Uint8Array(f.bytes);
    if (!file || (file.bytes.length === bytes.length && file.bytes.every((b, i) => b === bytes[i]))) continue;
    file.bytes = bytes;
    changed = true;
  }
  if (changed) { renderFiles(); scheduleSave(); }
}
async function syncImageFile(session) {
  if (imageSession !== session || !worker) return;
  const r = await request({id: 'editorFiles', paths: [session.path]});
  if (imageSession === session && r.files) applyEditorFiles(r.files);
}
async function closeImageEditor(wait = true) {
  const session = imageSession;
  if (!session) return;
  imageSession = null;
  clearInterval(session.timer);
  clearInterval(session.fit);
  if (worker) worker.postMessage({id: 'stopAnimation'});
  $('imageEditor').hidden = true;
  canvasEl.style.width = canvasEl.style.height = canvasEl.style.maxWidth = canvasEl.style.maxHeight = '';
  const holder = $('canvasWrap');
  if (canvasEl.parentElement !== holder) holder.insertBefore(canvasEl, holder.firstChild);
  if (wait && session.done) await session.done;
}

// Compiler messages ("/work/main.cpp:5:3: error: ...") become squiggles in the editor.
function showMarkers(log) {
  problems = [];
  const byPath = new Map();
  const re = /^\/?(?:work\/)?([^\s:][^:\n]*):(\d+):(\d+): (error|warning|note): (.*)$/gm;
  let m;
  while ((m = re.exec(log))) {
    const path = m[1];
    if (!vfs.has(path)) continue;
    problems.push({path, line: +m[2], column: +m[3], severity: m[4], message: m[5]});
    if (!monacoApi) continue;
    const severity = {error: monacoApi.MarkerSeverity.Error, warning: monacoApi.MarkerSeverity.Warning,
                      note: monacoApi.MarkerSeverity.Info}[m[4]];
    const list = byPath.get(path) || [];
    list.push({severity, message: m[5], startLineNumber: +m[2], startColumn: +m[3],
               endLineNumber: +m[2], endColumn: +m[3] + 1});
    byPath.set(path, list);
  }
  renderProblems();
  if (!monacoApi) return;
  for (const model of monacoApi.editor.getModels()) monacoApi.editor.setModelMarkers(model, 'clang', []);
  for (const [path, markers] of byPath) {
    const model = modelFor(path);
    for (const marker of markers) {
      const word = model.getWordAtPosition({lineNumber: marker.startLineNumber, column: marker.startColumn});
      if (word) marker.endColumn = word.endColumn;
    }
    monacoApi.editor.setModelMarkers(model, 'clang', markers);
  }
}

// ---- File operations -----------------------------------------------------------

// Folders that exist even when they hold no files. Folders that hold files are
// implied by the file paths.
const folders = new Set();
const dirOf = path => path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '';
const joinPath = (dir, name) => dir ? `${dir}/${name}` : name;
const inside = (path, dir) => path === dir || path.startsWith(dir + '/');

function allFolders() {
  const all = new Set();
  const addWithParents = path => {
    const parts = path.split('/');
    for (let i = 1; i <= parts.length; ++i) all.add(parts.slice(0, i).join('/'));
  };
  for (const f of folders) addWithParents(f);
  for (const p of vfs.keys()) { const d = dirOf(p); if (d) addWithParents(d); }
  return all;
}
const isFolder = path => allFolders().has(path);
// Folders with nothing in them (these need their own entry in a .tar).
function emptyFolders() {
  const all = allFolders();
  return [...all].filter(d => ![...vfs.keys()].some(p => p.startsWith(d + '/')) &&
                              ![...all].some(o => o.startsWith(d + '/')));
}

function addFile(path, bytes, build = defaultBuild(path)) {
  vfs.set(path, {bytes, build});
  dropModel(path);  // The text may have changed.
  scheduleSave();
}

function deleteFile(path) {
  // A folder row deletes everything below it.
  const doomed = [...vfs.keys()].filter(p => inside(p, path));
  for (const p of doomed) {
    vfs.delete(p);
    dropModel(p);
    breakpoints.delete(p);
    const at = openTabs.indexOf(p);
    if (at >= 0) openTabs.splice(at, 1);
  }
  for (const f of [...folders]) if (inside(f, path)) folders.delete(f);
  if (selected && inside(selected, path)) selected = '';
  if (active && doomed.includes(active)) {
    openFile(openTabs[openTabs.length - 1] || [...vfs.keys()].sort()[0] || null);
  } else {
    renderTabs();
    renderFiles();
  }
  scheduleSave();
}

function renameFile(oldPath, newPath) {
  if (!validPath(newPath)) { setStatus(`"${newPath}" isn't a valid name.`); return false; }
  if (newPath === oldPath) return true;
  if (inside(newPath, oldPath)) { setStatus("A folder can't be moved into itself."); return false; }
  const moving = [...vfs.keys()].filter(p => inside(p, oldPath));
  const renamed = moving.map(p => [p, newPath + p.slice(oldPath.length)]);
  const taken = to => (vfs.has(to) && !moving.includes(to)) || (isFolder(to) && !inside(to, oldPath));
  if (taken(newPath) || renamed.some(([, to]) => taken(to))) {
    setStatus(`"${newPath}" already exists.`);
    return false;
  }
  flushEditor();
  const entries = renamed.map(([from, to]) => [to, vfs.get(from)]);
  for (const [from, to] of renamed) {
    vfs.delete(from);
    dropModel(from);
    if (breakpoints.has(from)) { breakpoints.set(to, breakpoints.get(from)); breakpoints.delete(from); }
    const at = openTabs.indexOf(from);
    if (at >= 0) openTabs[at] = to;
  }
  for (const [to, file] of entries) vfs.set(to, file);
  for (const f of [...folders]) {
    if (inside(f, oldPath)) { folders.delete(f); folders.add(newPath + f.slice(oldPath.length)); }
  }
  if (collapsed.has(oldPath)) { collapsed.delete(oldPath); collapsed.add(newPath); }
  if (selected && inside(selected, oldPath)) selected = newPath + selected.slice(oldPath.length);
  if (active) {
    const hit = renamed.find(([from]) => from === active);
    if (hit) active = hit[1];
  }
  openFile(active);
  return true;
}

function downloadBytes(name, bytes) {
  const url = URL.createObjectURL(new Blob([bytes], {type: 'application/octet-stream'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}
function downloadFile(path) {
  flushEditor();
  downloadBytes(baseName(path), vfs.get(path).bytes);
}

// A minimal tar writer. An entry whose bytes are null is a (empty) folder. Names are UTF-8; a name longer than 100 bytes gets a GNU
// "long name" entry in front of it (shared.js reads those back, and tar and bsdtar do too).
function makeTar(entries) {
  const blocks = [];
  const field = (value, length) => {
    const bytes = new Uint8Array(length);
    bytes.set(typeof value === 'string' ? encoder.encode(value).slice(0, length) : value.slice(0, length));
    return bytes;
  };
  const header = (nameBytes, size, typeChar, mode) => {
    const h = new Uint8Array(512);
    h.set(field(nameBytes, 100), 0);
    h.set(field(mode, 8), 100);
    h.set(field('0000000\0', 8), 108);
    h.set(field('0000000\0', 8), 116);
    h.set(field(size.toString(8).padStart(11, '0') + '\0', 12), 124);
    h.set(field(Math.floor(Date.now() / 1000).toString(8).padStart(11, '0') + '\0', 12), 136);
    h.set(field('        ', 8), 148);
    h[156] = typeChar.charCodeAt(0);
    h.set(field('ustar  \0', 8), 257);   // (GNU format: "ustar  ")
    const sum = h.reduce((a, b) => a + b, 0);
    h.set(field(sum.toString(8).padStart(6, '0') + '\0 ', 8), 148);
    return h;
  };
  const pad = n => new Uint8Array((512 - (n % 512)) % 512);
  for (const [path, bytes] of entries) {
    const isDir = bytes === null;
    const nameBytes = encoder.encode(isDir ? path + '/' : path);
    const data = isDir ? new Uint8Array(0) : bytes;
    if (nameBytes.length > 100) {
      const long = new Uint8Array(nameBytes.length + 1);
      long.set(nameBytes);
      blocks.push(header(encoder.encode('././@LongLink'), long.length, 'L', '0000644\0'), long, pad(long.length));
    }
    // (a name that is cut at 100 bytes may end inside a character; readers use the long name entry then)
    blocks.push(header(nameBytes, data.length, isDir ? '5' : '0', isDir ? '0000755\0' : '0000644\0'), data, pad(data.length));
  }
  blocks.push(new Uint8Array(1024));
  return new Blob(blocks, {type: 'application/x-tar'});
}
function tarOf(prefix) {  // Everything in the project, or just what is under a folder.
  flushEditor();
  const entries = [...vfs].filter(([p]) => !prefix || inside(p, prefix)).map(([p, f]) => [p, f.bytes]);
  for (const d of emptyFolders()) if (!prefix || inside(d, prefix)) entries.push([d, null]);
  return makeTar(entries);
}

// Adding files from the computer: <input>, or dropped files and folders. `dir` is
// the folder they go into.
async function addFromFileList(entries, dir = '') {  // [{path, file} | {path, dir: true}]
  let count = 0, made = 0;
  let firstFile = null;
  for (const entry of entries) {
    const path = joinPath(dir, entry.path);
    if (!validPath(path)) continue;
    if (entry.dir) { folders.add(path); made++; continue; }
    addFile(path, new Uint8Array(await entry.file.arrayBuffer()));
    firstFile = firstFile || path;
    count++;
  }
  if (dir) collapsed.delete(dir);
  if (count || made) {
    const parts = [];
    if (count) parts.push(`${count} file${count === 1 ? '' : 's'}`);
    if (made) parts.push(`${made} folder${made === 1 ? '' : 's'}`);
    setStatus(`Added ${parts.join(' and ')}.`);
    scheduleSave();
    if (!active || !vfs.has(active)) openFile([...vfs.keys()].sort()[0] || null);
    else if (count === 1) openFile(firstFile);
    else if (entries.some(e => !e.dir && joinPath(dir, e.path) === active)) openFile(active);  // Refresh it.
    else renderFiles();
  }
}

async function collectDropped(dataTransfer) {
  const found = [];
  const walk = async (entry, prefix) => {
    if (entry.isFile) {
      const file = await new Promise((ok, fail) => entry.file(ok, fail));
      found.push({path: prefix + entry.name, file});
    } else if (entry.isDirectory) {
      found.push({path: prefix + entry.name, dir: true});
      const reader = entry.createReader();
      for (;;) {
        const batch = await new Promise((ok, fail) => reader.readEntries(ok, fail));
        if (!batch.length) break;
        for (const child of batch) await walk(child, `${prefix}${entry.name}/`);
      }
    }
  };
  const items = [...(dataTransfer.items || [])];
  // Entries must be grabbed synchronously, before the first await.
  const entries = items.map(item => item.kind === 'file' && item.webkitGetAsEntry
                                        ? item.webkitGetAsEntry() : null);
  const plainFiles = items.map(item => item.kind === 'file' ? item.getAsFile() : null);
  for (let i = 0; i < items.length; ++i) {
    if (entries[i]) await walk(entries[i], '');
    else if (plainFiles[i]) found.push({path: plainFiles[i].name, file: plainFiles[i]});
  }
  if (!items.length) {
    for (const file of dataTransfer.files) found.push({path: file.name, file});
  }
  return found;
}

// ---- The Explorer (like VS Code's) -------------------------------------------------------------

const collapsed = new Set();  // folders that are folded shut
let selected = '';            // the highlighted file or folder; New File/Folder go inside it

function iconFor(path) {
  const ext = extOf(path);
  if (ext === 'c') return {text: 'C', cls: 'c'};
  if (['cc', 'cpp', 'cxx', 'c++'].includes(ext)) return {text: 'C+', cls: 'cpp'};
  if (['h', 'hh', 'hpp', 'hxx'].includes(ext)) return {text: 'H', cls: 'h'};
  if (['s', 'S'].includes(ext)) return {text: 'S', cls: 'asm'};
  if (LINK_EXTS.has(ext)) return {text: '▪', cls: 'bin'};
  return {text: '≡', cls: 'bin'};
}

function renderFiles() {
  if (typeof updateLinkScripts === 'function') { updateLinkScripts(); refreshLinkCommands(); }
  const list = $('fileList');
  list.textContent = '';
  const all = allFolders();
  const kids = new Map([['', {d: [], f: []}]]);
  for (const d of all) kids.set(d, {d: [], f: []});
  for (const d of all) kids.get(dirOf(d)).d.push(d);
  for (const p of vfs.keys()) kids.get(dirOf(p)).f.push(p);
  const byName = (a, b) => baseName(a).localeCompare(baseName(b));
  const walk = (dir, depth) => {
    const entry = kids.get(dir);
    for (const d of entry.d.sort(byName)) {
      list.append(rowFor(d, depth, true));
      if (!collapsed.has(d)) walk(d, depth + 1);
    }
    for (const f of entry.f.sort(byName)) list.append(rowFor(f, depth, false));
  };
  walk('', 0);
}

function setBuild(paths, value) {
  for (const p of paths) { const f = vfs.get(p); if (f) f.build = value; }
  scheduleSave();
  renderFiles();
}
const filesUnder = path => [...vfs.keys()].filter(p => inside(p, path));

function rowFor(path, depth, isDir) {
  const li = document.createElement('li');
  li.dataset.path = path;
  const file = isDir ? null : vfs.get(path);
  li.className = (isDir ? 'folder' : '') + (path === active ? ' active' : '') +
                 (path === selected ? ' selected' : '') + (file && !file.build ? ' off' : '');
  li.style.paddingLeft = `${6 + depth * 12}px`;
  li.draggable = true;
  li.setAttribute('role', 'treeitem');
  li.addEventListener('dragstart', event => {
    event.dataTransfer.setData('application/x-wasmclang-path', path);
    event.dataTransfer.effectAllowed = 'move';
  });

  const chevron = document.createElement('span');
  chevron.className = 'chevron';
  chevron.textContent = isDir ? (collapsed.has(path) ? '▸' : '▾') : '';
  li.append(chevron);
  if (!isDir) {
    const icon = iconFor(path);
    const iconEl = document.createElement('span');
    iconEl.className = `icon ${icon.cls}`;
    iconEl.textContent = icon.text;
    li.append(iconEl);
  }

  if (isDir) {
    li.setAttribute('aria-expanded', String(!collapsed.has(path)));
    li.addEventListener('click', () => {
      selected = path;
      if (collapsed.has(path)) collapsed.delete(path); else collapsed.add(path);
      renderFiles();
    });
  } else {
    li.addEventListener('click', () => { selected = path; openFile(path); });
    li.addEventListener('dblclick', () => startRename(path));
  }
  li.addEventListener('contextmenu', event => {
    event.preventDefault();
    event.stopPropagation();
    selected = path;
    $('fileList').querySelectorAll('li.selected').forEach(el => el.classList.remove('selected'));
    li.classList.add('selected');
    showMenu(event.clientX, event.clientY, treeMenu(path, isDir));
  });
  const name = document.createElement('span');
  name.className = 'name';
  name.textContent = baseName(path);
  name.title = isDir ? path : (file.build ? path : `${path} (not part of the build)`);
  li.append(name);

  const actions = document.createElement('span');
  actions.className = 'actions';
  const button = (glyph, title, className, handler) => {
    const b = document.createElement('button');
    b.textContent = glyph;
    b.setAttribute('aria-label', title);
    b.title = title;
    b.className = className;
    b.addEventListener('click', event => { event.stopPropagation(); handler(); });
    actions.append(b);
  };
  button('✎', `Rename ${path}`, 'file-rename', () => startRename(path));
  button('⬇', `Download ${path}`, 'file-download', () => downloadItem(path, isDir));
  if (!isDir) {
    button(file.build ? '⊘' : '✓',
           file.build ? `Leave ${path} out of the build` : `Include ${path} in the build`,
           'file-build', () => setBuild([path], !file.build));
  }
  button('✕', `Delete ${path}`, 'file-delete', () => confirmDelete(path, isDir));
  li.append(actions);

  if (file && !file.build) {
    const badge = document.createElement('span');
    badge.className = 'offbadge';
    badge.textContent = '⊘';
    badge.title = 'Not part of the build: not compiled or linked';
    li.append(badge);
  }
  return li;
}

function confirmDelete(path, isDir) {
  let message = `Delete ${path}?`;
  if (isDir) {
    const n = filesUnder(path).length;
    const subfolders = [...allFolders()].filter(d => d !== path && inside(d, path)).length;
    const what = [n ? `${n} file${n === 1 ? '' : 's'}` : '', subfolders ? `${subfolders} subfolder${subfolders === 1 ? '' : 's'}` : ''].filter(Boolean).join(' and ');
    message = what ? `Delete the folder "${path}" and the ${what} in it? This can't be undone.`
                   : `Delete the empty folder "${path}"?`;
  }
  if (confirm(message)) deleteFile(path);
}
function downloadItem(path, isDir) {
  if (isDir) downloadBytes(`${baseName(path)}.tar`, tarOf(path));
  else downloadFile(path);
}

function treeMenu(path, isDir) {
  const dir = isDir ? path : dirOf(path);
  const items = [
    {label: 'New File…', run: () => startNew('file', dir)},
    {label: 'New Folder…', run: () => startNew('folder', dir)},
    '-',
  ];
  if (!isDir) {
    const file = vfs.get(path);
    items.push({label: 'Open', run: () => openFile(path)});
    items.push({label: file.build ? 'Leave Out of the Build' : 'Include in the Build',
                run: () => setBuild([path], !file.build)});
  } else {
    const below = filesUnder(path);
    items.push({label: 'Include Everything in the Build', disabled: !below.length, run: () => setBuild(below, true)});
    items.push({label: 'Leave Everything Out of the Build', disabled: !below.length, run: () => setBuild(below, false)});
  }
  items.push('-',
    {label: 'Rename…', key: 'F2', run: () => startRename(path)},
    ...(!isDir && IMAGE_EDITOR_EXTS.has(extOf(path).toLowerCase()) ? [{label: 'Convert to…', run: () => convertMenu(path, lastMenuPos.x, lastMenuPos.y)}] : []),
    {label: isDir ? 'Download Folder (.tar)' : 'Download', run: () => downloadItem(path, isDir)},
    {label: 'Copy Path', run: () => { try { navigator.clipboard.writeText(path); } catch (e) {} }},
    '-',
    {label: 'Delete', key: 'Del', run: () => confirmDelete(path, isDir)});
  return items;
}
function rootMenu() {
  return [
    {label: 'New File…', run: () => startNew('file', '')},
    {label: 'New Folder…', run: () => startNew('folder', '')},
    '-',
    {label: 'Upload Files…', run: () => $('uploadInput').click()},
    {label: 'Upload Folder…', run: () => $('uploadDirInput').click()},
    {label: 'Download All (.tar)', run: () => downloadBytes('project.tar', tarOf(''))},
  ];
}
$('fileList').addEventListener('contextmenu', event => {
  event.preventDefault();
  selected = '';
  showMenu(event.clientX, event.clientY, rootMenu());
});
// Clicking the empty part of the list selects the top level.
$('fileList').addEventListener('click', event => {
  if (event.target === $('fileList')) { selected = ''; renderFiles(); }
});

// An inline text box in the tree, for naming a new file or folder or renaming one.
function inlineName(li, nameEl, initial, commit) {
  const input = document.createElement('input');
  input.className = 'rename';
  input.value = initial;
  input.spellcheck = false;
  nameEl.replaceWith(input);
  let done = false;
  const finish = ok => {
    if (done) return;
    done = true;
    const value = input.value.trim();
    if (ok && value && value !== initial) commit(value);
    else renderFiles();
  };
  input.addEventListener('keydown', event => {
    event.stopPropagation();
    if (event.key === 'Enter') finish(true);
    if (event.key === 'Escape') finish(false);
  });
  input.addEventListener('blur', () => finish(true));
  input.addEventListener('click', event => event.stopPropagation());
  input.focus();
  const dot = initial.lastIndexOf('.');
  input.setSelectionRange(0, dot > 0 ? dot : initial.length);
}

function startRename(path) {
  const li = [...$('fileList').children].find(el => el.dataset.path === path);
  if (!li) return;
  const dir = dirOf(path);
  inlineName(li, li.querySelector('.name'), baseName(path), value => {
    // A name with a slash is a path from the top; otherwise it stays in the same folder.
    const to = value.includes('/') ? value : joinPath(dir, value);
    if (!renameFile(path, to)) renderFiles();
  });
}

// The folder New File / New Folder will use: the selected folder, the folder of the
// selected file, or the top level.
function targetDir() {
  if (!selected) return '';
  return isFolder(selected) ? selected : dirOf(selected);
}

// kind is 'file' or 'folder'. A name like "a/b/c.h" also creates the folders a and a/b.
function startNew(kind, dir = targetDir()) {
  showSidebar();
  for (let d = dir; d; d = dirOf(d)) collapsed.delete(d);
  renderFiles();
  const parent = dir ? [...$('fileList').children].find(el => el.dataset.path === dir) : null;
  const li = document.createElement('li');
  li.dataset.path = '';
  li.style.paddingLeft = `${6 + (dir ? dir.split('/').length : 0) * 12}px`;
  const chevron = document.createElement('span');
  chevron.className = 'chevron';
  const iconEl = document.createElement('span');
  iconEl.className = 'icon';
  iconEl.textContent = kind === 'folder' ? '' : '≡';
  const name = document.createElement('span');
  name.className = 'name';
  li.append(chevron, iconEl, name);
  if (parent) parent.after(li); else $('fileList').prepend(li);
  inlineName(li, name, '', value => {
    const full = joinPath(dir, value);
    if (!validPath(full)) { setStatus(`"${value}" isn't a valid name.`); renderFiles(); return; }
    const parts = full.split('/');
    for (let i = 1; i <= parts.length; ++i) {
      const prefix = parts.slice(0, i).join('/');
      const isLast = i === parts.length;
      if (vfs.has(prefix)) {
        setStatus(`"${prefix}" already exists${isLast ? '' : ' as a file'}.`);
        renderFiles();
        return;
      }
    }
    if (kind === 'file') {
      if (isFolder(full)) { setStatus(`"${full}" already exists as a folder.`); renderFiles(); return; }
      addFile(full, encoder.encode(''));
      selected = full;
      openFile(full);
    } else {
      if (isFolder(full)) { setStatus(`"${full}" already exists.`); renderFiles(); return; }
      folders.add(full);
      for (let d = full; d; d = dirOf(d)) collapsed.delete(d);
      selected = full;
      scheduleSave();
      renderFiles();
      setStatus(`Created folder ${full}.`);
    }
  });
}
const startNewFile = () => startNew('file');
const startNewFolder = () => startNew('folder');

$('newFile').addEventListener('click', () => startNew('file'));
$('newFolder').addEventListener('click', () => startNew('folder'));
$('welcomeNew').addEventListener('click', event => { event.preventDefault(); selected = ''; startNew('file', ''); });
$('uploadBtn').addEventListener('click', () => $('uploadInput').click());
$('uploadInput').addEventListener('change', async () => {
  await addFromFileList([...$('uploadInput').files].map(file => ({path: file.name, file})), targetDir());
  $('uploadInput').value = '';
});
$('uploadDirInput').addEventListener('change', async () => {
  const files = [...$('uploadDirInput').files];
  const entries = files.map(file => ({path: file.webkitRelativePath || file.name, file}));
  const top = new Set(files.map(f => (f.webkitRelativePath || '').split('/')[0]).filter(Boolean));
  for (const t of top) entries.push({path: t, dir: true});
  await addFromFileList(entries, targetDir());
  $('uploadDirInput').value = '';
});
$('downloadAll').addEventListener('click', () => downloadBytes('project.tar', tarOf('')));
document.addEventListener('keydown', event => {
  if (document.activeElement && document.activeElement.closest('#fileList') &&
      document.activeElement.tagName !== 'INPUT') {
    const target = selected || active;
    if (!target) return;
    if (event.key === 'Delete') confirmDelete(target, isFolder(target));
    if (event.key === 'F2') startRename(target);
  }
});

// Moving things around inside the tree with the mouse.
function moveInto(source, destDir) {
  const to = joinPath(destDir, baseName(source));
  if (to === source) return;
  renameFile(source, to);
}
const internalDrag = event => [...(event.dataTransfer.types || [])].includes('application/x-wasmclang-path');
let dropRow = null;
function setDropRow(el) {
  if (dropRow === el) return;
  if (dropRow) dropRow.classList.remove('dropinto');
  dropRow = el;
  if (dropRow) dropRow.classList.add('dropinto');
}
function dropDirFor(event) {
  const li = event.target.closest && event.target.closest('#fileList li');
  if (!li || !li.dataset.path) return {dir: '', row: null};
  const isDir = li.classList.contains('folder');
  return {dir: isDir ? li.dataset.path : dirOf(li.dataset.path), row: isDir ? li : null};
}
$('fileList').addEventListener('dragover', event => {
  if (!internalDrag(event)) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = 'move';
  setDropRow(dropDirFor(event).row);
});
$('fileList').addEventListener('dragleave', event => { if (event.target === $('fileList')) setDropRow(null); });
$('fileList').addEventListener('drop', event => {
  if (!internalDrag(event)) return;
  event.preventDefault();
  event.stopPropagation();
  const source = event.dataTransfer.getData('application/x-wasmclang-path');
  const {dir} = dropDirFor(event);
  setDropRow(null);
  if (source) moveInto(source, dir);
});
document.addEventListener('dragend', () => setDropRow(null));

// Drag the dividers to resize the side bar and the bottom panel.
function dragResize(handle, onMove) {
  handle.addEventListener('pointerdown', event => {
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    const move = e => onMove(e);
    const up = () => { handle.removeEventListener('pointermove', move); handle.removeEventListener('pointerup', up); };
    handle.addEventListener('pointermove', move);
    handle.addEventListener('pointerup', up);
  });
}
dragResize($('splitV'), e => {
  $('filesPanel').style.width = `${Math.max(120, Math.min(e.clientX - $('activitybar').offsetWidth, innerWidth - 340))}px`;
});
dragResize($('splitH'), e => {
  const bottom = innerHeight - e.clientY - $('statusbar').offsetHeight;
  $('bottom').style.height = `${Math.max(60, Math.min(bottom, innerHeight - 220))}px`;
});

// Drag and drop of files from the computer, anywhere on the page. Dropping on a
// folder in the Explorer puts them in that folder.
let dragDepth = 0;
const hasFiles = event => event.dataTransfer && [...(event.dataTransfer.types || [])].includes('Files');
document.addEventListener('dragenter', event => {
  if (!hasFiles(event)) return;
  event.preventDefault();
  dragDepth++;
  $('dropOverlay').hidden = false;
  $('filesPanel').classList.add('dragging');
});
document.addEventListener('dragover', event => {
  if (!hasFiles(event)) return;
  event.preventDefault();
  setDropRow(dropDirFor(event).row);
});
document.addEventListener('dragleave', event => {
  if (!hasFiles(event)) return;
  if (--dragDepth <= 0) { dragDepth = 0; $('dropOverlay').hidden = true; $('filesPanel').classList.remove('dragging'); }
});
document.addEventListener('drop', async event => {
  if (!hasFiles(event)) return;
  event.preventDefault();
  const {dir} = dropDirFor(event);
  dragDepth = 0;
  setDropRow(null);
  $('dropOverlay').hidden = true;
  $('filesPanel').classList.remove('dragging');
  await addFromFileList(await collectDropped(event.dataTransfer), dir);
});

// ---- Samples -----------------------------------------------------------------------

// Samples too big to ship inside this file: JSON ({files: {path: text}}), gzipped, fetched when picked.
// Built by build/make_ctorture_sample.js and build/make_c_selftest_sample.js.
const LAZY_SAMPLES = {
  'GCC c-torture tests (C, make check)': 'samples/c-torture.json.gz',
  'C self-test (C, Linux/macOS/Cosmopolitan)': 'samples/c-selftest.json.gz',
  'C self-test, Windows (C)': 'samples/c-selftest-windows.json.gz',
};
for (const name of [...Object.keys(SAMPLES), ...Object.keys(LAZY_SAMPLES)]) {
  const option = document.createElement('option');
  option.value = name;
  option.textContent = name;
  $('sample').append(option);
}
async function fetchLazySample(name) {
  const res = await fetch(LAZY_SAMPLES[name]);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const stream = res.body.pipeThrough(new DecompressionStream('gzip'));
  return JSON.parse(await new Response(stream).text()).files;
}
function loadSample(name) {
  if (LAZY_SAMPLES[name]) {
    setStatus(`Loading sample ${name}...`);
    return fetchLazySample(name).then(files => { setStatus(''); fillSample(name, files); },
                                      e => { setStatus(''); alert(`Could not load the sample: ${e.message}`); });
  }
  fillSample(name, SAMPLES[name]);
}
function fillSample(name, files) {
  vfs.clear();
  folders.clear();
  collapsed.clear();
  selected = '';
  for (const p of [...models.keys()]) dropModel(p);
  openTabs.length = 0;
  for (const [path, text] of Object.entries(files)) addFile(path, encoder.encode(text));
  openFile(Object.keys(files)[0]);
  showMarkers('');
  if (SAMPLE_NEEDS_EXCEPTIONS.has(name)) setExceptions(true);
}
$('sample').addEventListener('change', () => {
  const name = $('sample').value;
  $('sample').value = '';
  if (!name) return;
  if (vfs.size && !confirm('Replace the files in your project with this sample?')) return;
  loadSample(name);
});

// ---- Status, Data Saver ---------------------------------------------------------------

function setStatus(text) { $('status').textContent = text; }

// navigator.connection.saveData (Network Information API, see
// https://developer.mozilla.org/en-US/docs/Web/API/NetworkInformation/saveData)
// is true when the user asked the browser to save data. It's undefined in
// browsers that don't implement the API (Firefox, Safari), so there are three
// states: 'on', 'off' and 'unsupported'.
const connection =
    navigator.connection || navigator.mozConnection || navigator.webkitConnection;
function saveDataState() {
  if (!connection || !('saveData' in connection)) return 'unsupported';
  return connection.saveData ? 'on' : 'off';
}
const saveDataOn = () => saveDataState() === 'on';
const SAVE_DATA_NOTES = {
  on: "Data Saver is on: a target's libraries (a few MB) are only downloaded when you click Build.",
  off: "A target's libraries are downloaded in the background as soon as you select it.",
  unsupported: "This browser doesn't report Data Saver, so a target's libraries are downloaded as soon as you select it.",
};
const updateSaveDataNote = () => { $('saveDataNote').textContent = SAVE_DATA_NOTES[saveDataState()]; };

// ---- C++ exceptions in WebAssembly ------------------------------------------------------
//
// wasi-sdk's libc++ for exceptions uses the standard encoding with exnref
// (try_table, throw_ref), part of WebAssembly 3.0, so programs have to as well.
// Older browsers only know the earlier "legacy" encoding; check whether this one
// accepts a tiny module using try_table.

// Probes this browser for exnref exception handling. Validating a module is not
// enough to be sure, so it also builds and runs a tiny module that throws a tag
// and catches it with try_table/catch_all. Returns the result of each step.
function probeExnref() {
  const bytes = new Uint8Array([
    0, 0x61, 0x73, 0x6d, 1, 0, 0, 0,
    0x01, 0x08, 0x02, 0x60, 0, 0, 0x60, 0, 1, 0x7f,   // types: () -> (), () -> i32
    0x03, 0x02, 0x01, 0x01,                             // one function, of type 1
    0x0d, 0x03, 0x01, 0x00, 0x00,                       // one tag, of type 0
    0x07, 0x05, 0x01, 0x01, 0x66, 0x00, 0x00,           // export "f"
    0x0a, 0x14, 0x01, 0x12, 0x00,                       // code: one body, no locals
    0x02, 0x40,                                         //   block
    0x1f, 0x40, 0x01, 0x02, 0x00,                       //     try_table (catch_all -> the block)
    0x08, 0x00,                                         //       throw tag 0
    0x0b,                                               //     end
    0x41, 0x00, 0x0f,                                   //     i32.const 0; return (not reached)
    0x0b,                                               //   end
    0x41, 0x01,                                         //   i32.const 1 (the exception was caught)
    0x0b]);
  const result = {validates: false, instantiates: false, catches: false, error: ''};
  try {
    result.validates = WebAssembly.validate(bytes);
    if (!result.validates) return result;
    const instance = new WebAssembly.Instance(new WebAssembly.Module(bytes));
    result.instantiates = true;
    result.catches = instance.exports.f() === 1;
  } catch (e) { result.error = String(e.message || e); }
  return result;
}
const exnrefProbe = probeExnref();
const exnrefSupported = () => exnrefProbe.validates && exnrefProbe.instantiates && exnrefProbe.catches;
// Without exnref there is nothing to choose, so the option isn't shown at all.
if (!exnrefSupported()) {
  $('exceptions').checked = false;
  $('exceptions').disabled = true;
  $('ehLabel').hidden = true;
}
function setExceptions(on) {
  if ($('exceptions').disabled) return;
  $('exceptions').checked = on;
  if (on) prefetchExceptions();
}
$('exceptions').addEventListener('change', () => {
  setExceptions($('exceptions').checked);
  try { localStorage.setItem('playground-exceptions', $('exceptions').checked ? '1' : '0'); } catch (e) {}
});
// On by default where the browser supports it (the cost is the extra libraries, about 3 MB, and a program about 6% bigger);
// Data Saver starts it off, and the visitor's own choice is remembered.
if (exnrefSupported()) {
  let stored = null;
  try { stored = localStorage.getItem('playground-exceptions'); } catch (e) {}
  $('exceptions').checked = stored === null ? !saveDataOn() : stored === '1';
}
// Only C++ code can throw, so a C-only project does not need the exception libraries.
const hasCxxSources = () => [...vfs].some(([path, f]) => f.build && ['cc', 'cpp', 'cxx', 'c++'].includes(extOf(path)));
const exceptionsMode = () => $('exceptions').checked && hasCxxSources() ? 'exnref' : undefined;

// ---- WebAssembly 3.0 features for programs ------------------------------------------------------
//
// With the box ticked, programs are compiled for the features of WebAssembly 3.0 this browser
// accepts (see wasmfeatures.js). Untick it for output that also runs on older engines.
const wasm3Supported = WasmFeatures.codegen();
if (!wasm3Supported.length) {
  $('wasm3').checked = false;
  $('wasm3').disabled = true;
  $('wasm3Label').title = "This browser doesn't support any WebAssembly 3.0 code features.";
}
const wasm3List = () => $('wasm3').checked ? wasm3Supported : [];
function showFeatures(features, exceptions) {
  const used = (features || []).filter(f => wasm3Supported.includes(f) || f === 'exception-handling');
  const shown = used.map(f => f === 'exception-handling' ? 'exceptions (exnref)' : f);
  $('featureNote').textContent = shown.length ? `Compiled with WebAssembly 3.0 features: ${shown.join(', ')}.` : '';
}

// ---- Targets -------------------------------------------------------------------------------

for (const [label, kinds, experimental] of [['Programs', ['hosted', 'wasi']], ['Object files only', ['obj']], ['Experimental', ['hosted'], true]]) {
  const group = document.createElement('optgroup');
  group.label = label;
  for (const t of TARGETS.filter(t => kinds.includes(t.kind) && !!t.experimental === !!experimental)) {
    const option = document.createElement('option');
    option.value = t.id;
    option.textContent = t.label;
    group.append(option);
  }
  if (group.children.length) $('target').append(group);
}
const currentTarget = () => TARGETS.find(t => t.id === $('target').value);

// SDL3 is linked statically unless the Linker options say SDL=dynamic (the same flag the project's Makefile takes). Targets that only
// have one way (WebAssembly: static; glibc and Cosmopolitan: dynamic) ignore it.
const SDL_FLAG = /(^|\s)SDL=(static|dynamic)(?=\s|$)/g;
const sdlDynamicChosen = () => { let m, mode = 'static'; SDL_FLAG.lastIndex = 0; while ((m = SDL_FLAG.exec($('linkFlags').value))) mode = m[2]; return mode === 'dynamic'; };
function updateTargetNote() {
  const t = currentTarget();
  let note = `${t.triple} — ${t.runsOn}`;
  if (t.kind === 'obj') note += ' (no C library; only object files are produced)';
  if (t.dosPart) note += '. DOS header: tick "DOS starts program.com by itself" below Build for (then NetBSD needs program.elf); left off, the BSDs start program.com by name and DOS uses APEDOS program.com.';
  $('targetNote').textContent = note;
  $('dosInComLabel').hidden = !t.dosPart;
  updateTargetStatus();
}
// Cosmopolitan fat + DOS: off by default, so program.com starts by name on the BSDs; on, DOS starts it by itself (and NetBSD needs program.elf).
try { $('dosInCom').checked = localStorage.getItem('playground-dos-in-com') === '1'; } catch (e) {}
$('dosInCom').addEventListener('change', () => { try { localStorage.setItem('playground-dos-in-com', $('dosInCom').checked ? '1' : '0'); } catch (e) {} });

// ---- The worker -------------------------------------------------------------------------------

let worker = null;
let nextRequestId = 0;
const pending = new Map();
let canvasEl = $('canvas');
let animating = false;

function startWorker() {
  worker = new Worker('targets_worker.js');
  worker.onmessage = event => {
    const data = event.data;
    if (data.id === 'program-output') {
      appendOutput(data.text);
    } else if (data.id === 'debug-built') {
      onDebugBuilt(data);
    } else if (data.id === 'debug-paused') {
      onPaused(data);
    } else if (data.id === 'debug-resumed') {
      onResumed();
    } else if (data.id === 'canvas-used') {
      if (!imageSession) showTab('canvas'); else setTimeout(sendImageEditorSize, 500);
    } else {
      const resolve = pending.get(data.requestId);
      pending.delete(data.requestId);
      if (resolve) resolve(data);
    }
  };
  // Give the worker the canvas (a canvas can only be handed over once, so each
  // worker gets a fresh element).
  if (canvasEl.transferControlToOffscreen) {
    const fresh = canvasEl.cloneNode(false);
    canvasEl.replaceWith(fresh);
    canvasEl = fresh;
    const offscreen = canvasEl.transferControlToOffscreen();
    worker.postMessage({id: 'postCanvas', canvas: offscreen}, [offscreen]);
  } else {
    $('canvasNote').textContent = "This browser can't draw from a worker (no OffscreenCanvas), so graphics won't show.";
  }
}
// ---- Input for a running program ----------------------------------------------------------------------
// Mouse and keyboard events on the canvas are sent to the worker, which queues them for the program's SDL (the program
// reads them with SDL_PollEvent / SDL_WaitEvent). Keys go to the program while the canvas has the focus.
const SDL_SCANCODES = (() => {
  const m = {Enter: 40, Escape: 41, Backspace: 42, Tab: 43, Space: 44, Minus: 45, Equal: 46, BracketLeft: 47, BracketRight: 48,
    Backslash: 49, Semicolon: 51, Quote: 52, Backquote: 53, Comma: 54, Period: 55, Slash: 56, CapsLock: 57, PrintScreen: 70,
    ScrollLock: 71, Pause: 72, Insert: 73, Home: 74, PageUp: 75, Delete: 76, End: 77, PageDown: 78, ArrowRight: 79, ArrowLeft: 80,
    ArrowDown: 81, ArrowUp: 82, NumLock: 83, NumpadDivide: 84, NumpadMultiply: 85, NumpadSubtract: 86, NumpadAdd: 87,
    NumpadEnter: 88, Numpad0: 98, NumpadDecimal: 99, ControlLeft: 224, ShiftLeft: 225, AltLeft: 226, MetaLeft: 227,
    ControlRight: 228, ShiftRight: 229, AltRight: 230, MetaRight: 231, ContextMenu: 101};
  for (let i = 0; i < 26; ++i) m['Key' + String.fromCharCode(65 + i)] = 4 + i;
  for (let i = 1; i <= 9; ++i) { m['Digit' + i] = 29 + i; m['Numpad' + i] = 88 + i; }
  m.Digit0 = 39;
  for (let i = 1; i <= 12; ++i) m['F' + i] = 57 + i;
  return m;
})();
function sendInput(event) { if (worker) worker.postMessage({id: 'input', event}); }
function canvasPoint(e) {
  const r = canvasEl.getBoundingClientRect();
  return [Math.round((e.clientX - r.left) * canvasEl.width / (r.width || 1)), Math.round((e.clientY - r.top) * canvasEl.height / (r.height || 1))];
}
{
  const wrap = document;   // the canvas can be in the Canvas panel or in the image editor
  const onCanvas = e => e.target === canvasEl;
  // JS buttons 0 left, 1 middle, 2 right, 3 back, 4 forward -> SDL 1 left, 2 middle, 3 right, 4 X1, 5 X2
  const sdlButton = b => ({0: 1, 1: 2, 2: 3, 3: 4, 4: 5})[b] || 1;
  wrap.addEventListener('pointermove', e => { if (onCanvas(e)) { const [a, b] = canvasPoint(e); sendInput({type: 1, a, b}); } });
  wrap.addEventListener('pointerdown', e => {
    if (!onCanvas(e)) return;
    canvasEl.tabIndex = 0; canvasEl.focus(); canvasEl.setPointerCapture(e.pointerId);
    const [a, b] = canvasPoint(e); sendInput({type: 2, a, b, c: sdlButton(e.button)}); e.preventDefault();
  });
  wrap.addEventListener('pointerup', e => { if (onCanvas(e)) { const [a, b] = canvasPoint(e); sendInput({type: 3, a, b, c: sdlButton(e.button)}); e.preventDefault(); } });
  wrap.addEventListener('contextmenu', e => { if (onCanvas(e)) e.preventDefault(); });
  wrap.addEventListener('wheel', e => {
    if (!onCanvas(e)) return;
    const k = e.deltaMode === 0 ? 1 / 40 : 1;   // pixels -> lines
    sendInput({type: 4, a: Math.round(e.deltaX * k * 100), b: Math.round(-e.deltaY * k * 100)}); e.preventDefault();
  }, {passive: false});
  const key = (e, type) => {
    if (!onCanvas(e)) return;
    const code = SDL_SCANCODES[e.code];
    if (code !== undefined) sendInput({type, a: code});
    if (type === 5 && e.key.length > 0 && [...e.key].length === 1 && !e.ctrlKey && !e.metaKey) sendInput({type: 7, text: e.key});
    if (code !== undefined && e.key !== 'F5' && e.key !== 'F12') e.preventDefault();   // the program has the focus (F5 and F12 stay with the browser)
  };
  // In the capture phase and stopped there: the page's own shortcuts (Ctrl+S, Ctrl+P, ...) must not fire while the program has the keyboard.
  wrap.addEventListener('keydown', e => { if (onCanvas(e)) { key(e, 5); e.stopPropagation(); } }, true);
  wrap.addEventListener('keyup', e => { if (onCanvas(e)) { key(e, 6); e.stopPropagation(); } }, true);
}

// While the image editor runs it holds the worker, so anything that needs the worker (a build, formatting) first closes it.
const IMAGE_EDITOR_OK = new Set(['editor', 'editorFiles', 'linkpreview', 'compilepreview']);   // ('convert' needs the worker: it closes the editor)
const request = async message => {
  if (imageSession && !IMAGE_EDITOR_OK.has(message.id)) await closeImageEditor();
  return new Promise(resolve => {
    if (!worker) startWorker();
    const requestId = nextRequestId++;
    pending.set(requestId, resolve);
    worker.postMessage({...message, requestId, ...(message.id === 'project' && $('hardening') ? {hardening: $('hardening').value} : {})});
  });
};

function projectFiles() {
  flushEditor();
  return [...vfs].map(([path, f]) => ({path, bytes: f.bytes.slice().buffer, build: f.build}));
}

// ---- Output and tabs -----------------------------------------------------------------------------

function showTab(name) {
  showPanel();
  $('tabDecompile').classList.toggle('active', name === 'decompile');
  $('decompileWrap').hidden = name !== 'decompile';
  if (name === 'decompile') refreshDecompile();
  $('tabCompiler').classList.toggle('active', name === 'compiler');
  $('compilerWrap').hidden = name !== 'compiler';
  if (name === 'compiler') refreshCompileCommands();
  $('tabLinker').classList.toggle('active', name === 'linker');
  $('linkerWrap').hidden = name !== 'linker';
  if (name === 'linker') refreshLinkCommands();
  $('tabMake').classList.toggle('active', name === 'make');
  $('makeWrap').hidden = name !== 'make';
  $('tabProblems').classList.toggle('active', name === 'problems');
  $('problemsWrap').hidden = name !== 'problems';
  $('tabOutput').classList.toggle('active', name === 'output');
  $('tabCanvas').classList.toggle('active', name === 'canvas');
  $('tabBuild').classList.toggle('active', name === 'build');
  $('outputWrap').hidden = name !== 'output';
  $('canvasWrap').hidden = name !== 'canvas';
  $('buildWrap').hidden = name !== 'build';
}
$('tabProblems').addEventListener('click', () => showTab('problems'));
$('tabLinker').addEventListener('click', () => showTab('linker'));
$('tabMake').addEventListener('click', () => showTab('make'));
$('tabCompiler').addEventListener('click', () => showTab('compiler'));
$('tabDecompile').addEventListener('click', () => showTab('decompile'));
$('tabOutput').addEventListener('click', () => showTab('output'));
$('tabCanvas').addEventListener('click', () => showTab('canvas'));
$('tabBuild').addEventListener('click', () => showTab('build'));

let outputStarted = false;
function appendOutput(text) {
  if (!outputStarted) { $('output').textContent = ''; outputStarted = true; }
  $('output').textContent += text;
}
function showDiagnostics(text, failed) {
  $('diagnostics').textContent = text;
  $('diagnostics').classList.toggle('failed', !!failed);
  $('diagnostics').hidden = !text;
  showMarkers(text);
}
// Compiler messages without the progress lines the tools print.
const diagnostics = log =>
    log.split('\n').filter(line => !line.startsWith('>') && !line.startsWith('fix-it:') &&
                                    !/^\s*done\./.test(line) && line.trim() !== '').join('\n');

function setBusy(busy, what) {
  $('run').disabled = busy;
  $('lint').disabled = busy;
  $('analyze').disabled = busy;
  $('tidy').disabled = busy;
  $('formatBtn').disabled = busy;
  $('build').disabled = busy;
  $('stop').hidden = !busy && !animating;
  if (!busy) { debugRun = false; paused = false; currentSpot = null; renderBreakpoints(); }
  updatePauseButton();
  if (what !== undefined) setStatus(what);
}

$('stop').addEventListener('click', () => {
  if (animating && !$('run').disabled) {
    // Only an animation is running: stop its frames; keep the picture.
    worker.postMessage({id: 'stopAnimation'});
    animating = false;
    setBusy(false, 'Stopped the animation.');
    return;
  }
  worker.terminate();
  pending.clear();
  worker = null;
  animating = false;
  setBusy(false, 'Stopped.');
  $('output').classList.add('failed');
  appendOutput('\nStopped.');
});

// ---- Code help: what Monaco gives TypeScript, JSON and CSS, for C and C++ ------------------------------------------------------------
// Suggestions (keywords, snippets, the project's names, the C and C++ library, #include names), hover, signature help, Go to Definition and
// Declaration (also in another file), Find References, Rename, highlight of the same name, outline (Ctrl+Shift+O), folding, expand selection
// (Shift+Alt+Right), links on #include "file", Run above main, reference counts, parameter name hints and quick fixes from clang's own fix-it hints.
// The project is read by the scanner of cppservice.js (no language server); see there for what it can and cannot tell.

const helpOn = () => $('codeHelp').checked && monacoState === 'ready';
const helpIndexes = new Map();   // path -> {version, index}
const pathOfUri = uri => decodeURIComponent(uri.path.replace(/^\//, ''));
const uriOfPath = path => monacoApi.Uri.parse('file:///' + encodeURI(path));
const isCode = path => ['c', 'cpp'].includes(languageOf(path)) && vfs.has(path) && isText(path, vfs.get(path).bytes);

function helpIndex(path) {
  const model = modelFor(path);
  const cached = helpIndexes.get(path);
  if (cached && cached.version === model.getVersionId()) return cached.index;
  const index = CppService.scan(model.getValue(), languageOf(path));
  helpIndexes.set(path, {version: model.getVersionId(), index});
  return index;
}
function projectIndexes() {
  const all = new Map();
  for (const path of vfs.keys()) if (isCode(path)) all.set(path, helpIndex(path));
  return all;
}
function symbolRange(symbol) {
  return new monacoApi.Range(symbol.nameLine, symbol.nameCol, symbol.nameLine, symbol.nameCol + symbol.name.length);
}
function locationOf(path, symbol) { return {uri: uriOfPath(path), range: symbolRange(symbol)}; }
const markdownOf = symbol => {
  const parts = [{value: '```cpp\n' + (symbol.macro ? symbol.detail : symbol.detail) + '\n```'}];
  if (symbol.doc) parts.push({value: symbol.doc.replace(/\n/g, '  \n')});
  return parts;
};
// Is this position in code (not in a comment or a string)?
function inCode(index, model, position) {
  const offset = model.getOffsetAt(position);
  const c = index.clean[Math.max(0, offset - 1)], r = index.text[Math.max(0, offset - 1)];
  return !(c === ' ' && r !== ' ' && r !== '\t' && r !== undefined) && !(c === ' ' && /\S/.test(r || ''));
}
function symbolWord(model, position) {
  return CppService.wordAt(model.getLineContent(position.lineNumber), position.column);
}
function libraryEntry(word) {
  return CppService.LIBRARY.find(e => e[0] === word) || CppService.STD_NAMES.find(e => e[0] === 'std::' + word);
}
function libraryParams(signature) {
  const open = signature.indexOf('('), close = signature.lastIndexOf(')');
  return open >= 0 && close > open ? CppService.parseParams(signature.slice(open + 1, close)) : [];
}

// ---- Asking clang (types, completions, overloads) ----------------------------------------------------------------------------------------
// The scanner knows names; clang knows types. A question goes to the worker as a compile that stops early: -code-completion-at gives what fits
// at a position (members of a variable, the overloads of a call), and a small extra statement `__typeof__(x) *p; p->__vibe` makes clang print
// the type of x in its error message. Takes a second or so, so it only answers the question asked and gives up after a few seconds;
// then the scanner's answer stands. Not asked while a program runs.

const clangOn = () => helpOn() && $('clangHelp').checked;
const clangCache = new Map();
let clangFlight = Promise.resolve();
function askClang(model, extra, text) {
  if (!clangOn() || $('run').disabled || animating || $('lint').disabled) return Promise.resolve(null);
  const path = pathOfUri(model.uri);
  const key = `${path}@${model.getVersionId()}|${text === undefined ? '' : text.length + ':' + text.slice(0, 40)}|${extra.line || ''}:${extra.col || ''}`;
  if (clangCache.has(key)) return Promise.resolve(clangCache.get(key));
  const ask = clangFlight.then(async () => {
    if (!clangOn() || $('run').disabled) return null;
    const files = projectFiles();
    const result = await request({id: 'query', target: 'wasi', files, path, lang: languageOf(path) === 'c' ? 'c' : 'c++', text: text === undefined ? model.getValue() : text,
                                  exceptions: exceptionsMode(), wasm3: wasm3List(), compilerFlags: $('compileFlags').value, ...extra});
    return result.log || '';
  });
  clangFlight = ask.catch(() => null);
  // A slow first answer (clang is still being loaded) is not shown late, but it is kept, so the next request is instant.
  const keep = log => { if (log !== null && log !== undefined) { if (clangCache.size > 60) clangCache.clear(); clangCache.set(key, log); } return log; };
  ask.then(keep, () => {});
  return Promise.race([ask, new Promise(r => setTimeout(() => r(null), 6000))]).catch(() => null);
}
// the type of an expression at a position of the file: Promise of a string or null
async function typesOf(model, wants) {
  // wants: [{id, offset, end}] offsets of the identifier in the file
  const text = model.getValue();
  const clean = helpIndex(pathOfUri(model.uri)).clean;
  const sites = [];
  for (const w of wants) {
    const at = w.at !== undefined ? w.at : CppService.probeSite(clean, w.end);
    if (at < 0) continue;
    sites.push({id: w.id, at, expr: w.expr || CppService.expressionAt(clean, w.offset, w.end).expr});
  }
  if (!sites.length) return new Map();
  const built = CppService.buildProbes(text, sites);
  const log = await askClang(model, {}, built.text);
  if (log === null) return new Map();
  return CppService.parseProbeResults(log, built.probes);
}
const clangKindOf = (K, item) => item.kind === 'function' ? K.Function : item.kind === 'type' ? K.Class : K.Field;
async function completeWithClang(m, model, position, base) {
  if (!clangOn() || !base || !base.suggestions) return base;
  const word = model.getWordUntilPosition(position);
  const before = model.getLineContent(position.lineNumber).slice(0, word.startColumn - 1);
  if (/^\s*#\s*include/.test(before) || /^\s*#/.test(before) && !/\w/.test(before.replace(/^\s*#\s*/, ''))) return base;
  const here = pathOfUri(model.uri);
  if (!inCode(helpIndex(here), model, {lineNumber: position.lineNumber, column: Math.max(1, word.startColumn)})) return base;
  const log = await askClang(model, {line: position.lineNumber, col: word.startColumn});
  if (log === null) return base;
  const items = CppService.parseCompletions(log);
  if (!items.length) return base;
  const K = CppService.COMPLETION;
  const range = {startLineNumber: position.lineNumber, endLineNumber: position.lineNumber, startColumn: word.startColumn, endColumn: word.endColumn};
  const memberLike = /(?:\.|->|::)\s*$/.test(before);
  const mine = items.map(item => ({label: item.label, kind: clangKindOf(K, item), detail: `${item.resultType ? item.resultType + ' ' : ''}${item.signature || item.label}`.trim(),
                                   documentation: item.brief ? {value: item.brief} : undefined, range, sortText: '0' + item.label,
                                   insertText: item.kind === 'function' ? item.snippet : item.label, insertTextRules: item.kind === 'function' ? 4 : undefined}));
  const names = new Set(mine.map(x => x.label));
  const keep = base.suggestions.filter(s => memberLike ? false : !(names.has(s.label) && s.kind !== K.Snippet && s.kind !== K.Keyword));
  return {suggestions: [...mine, ...keep]};
}
async function hoverWithType(m, model, position, base) {
  if (!clangOn()) return base;
  const w = symbolWord(model, position);
  if (!w) return base;
  const path = pathOfUri(model.uri);
  const index = helpIndex(path);
  if (!inCode(index, model, {lineNumber: position.lineNumber, column: w.startCol + 1})) return base;
  if (CppService.CPP_KEYWORDS.includes(w.word) || CppService.C_KEYWORDS.includes(w.word) || /^\d/.test(w.word)) return base;
  const line0 = model.getOffsetAt({lineNumber: position.lineNumber, column: 1});
  const start = line0 + w.startCol - 1, end = line0 + w.endCol - 1;
  const found = [...CppService.findSymbols(projectIndexes(), w.word)];
  if (found.some(x => [CppService.SYMBOL.Class, CppService.SYMBOL.Struct, CppService.SYMBOL.Enum, CppService.SYMBOL.Interface, CppService.SYMBOL.Namespace].includes(x.symbol.kind))) return base;
  const answer = await typesOf(model, [{id: 'hover', offset: start, end}]);
  const type = answer.get('hover');
  if (!type) return base;
  const expr = CppService.expressionAt(index.clean, start, end).expr;
  const line = {value: '```cpp\n' + (expr.length > 60 ? w.word : expr) + ' : ' + type + '\n```'};
  if (!base) return {range: new m.Range(position.lineNumber, w.startCol, position.lineNumber, w.endCol), contents: [line, {value: '*type from clang*'}]};
  return {...base, contents: [...base.contents, line]};
}
async function overloadsWithClang(m, model, position, base) {
  if (!clangOn()) return base;
  const before = model.getValue().slice(0, model.getOffsetAt(position));
  const call = CppService.callAt(CppService.blank(before, languageOf(pathOfUri(model.uri))));
  if (!call) return base;
  const log = await askClang(model, {line: position.lineNumber, col: position.column});
  if (log === null) return base;
  const overloads = CppService.parseOverloads(log);
  if (!overloads.length) return base;
  overloads.sort((x, y) => x.params.length - y.params.length);
  const signatures = overloads.map(o => ({label: o.label, parameters: o.params.map(p => ({label: p}))}));
  // the documentation of the scanner's match, when it has one
  for (const s of signatures) { const known = CppService.findSymbols(projectIndexes(), call.name).find(x => x.symbol.doc); if (known) s.documentation = {value: known.symbol.doc}; }
  const best = Math.max(0, signatures.findIndex(s => s.parameters.length > call.active));
  return {value: {signatures, activeSignature: best, activeParameter: Math.min(call.active, Math.max(0, signatures[best].parameters.length - 1))}, dispose() {}};
}
async function autoTypeHints(m, model) {
  if (!clangOn() || !$('typeHints').checked) return [];
  const clean = helpIndex(pathOfUri(model.uri)).clean;
  const autos = CppService.autoDeclarations(clean);
  if (!autos.length || autos.length > 40) return [];
  const answers = await typesOf(model, autos.map((a, i) => ({id: i, at: a.at, expr: a.expr})));
  const hints = [];
  autos.forEach((a, i) => {
    const t = answers.get(i);
    if (!t) return;
    const p = model.getPositionAt(a.nameEnd);
    hints.push({kind: m.languages.InlayHintKind.Type, position: p, label: `: ${t}`, paddingLeft: true});
  });
  return hints;
}

function registerCodeHelp(m) {
  const K = CppService.COMPLETION;
  const kindOf = s => ({[CppService.SYMBOL.Function]: K.Function, [CppService.SYMBOL.Method]: K.Method, [CppService.SYMBOL.Constructor]: K.Constructor, [CppService.SYMBOL.Field]: K.Field,
    [CppService.SYMBOL.Variable]: K.Variable, [CppService.SYMBOL.Constant]: K.Constant, [CppService.SYMBOL.Class]: K.Class, [CppService.SYMBOL.Struct]: K.Struct,
    [CppService.SYMBOL.Enum]: K.Enum, [CppService.SYMBOL.EnumMember]: K.EnumMember, [CppService.SYMBOL.Namespace]: K.Module, [CppService.SYMBOL.Interface]: K.Interface}[s.kind] ?? K.Text);
  const callSnippet = (name, params) => params.length ? `${name}(${params.map((p, i) => `\${${i + 1}:${(p.name || 'arg' + (i + 1)).replace(/[$}\\]/g, '')}}`).join(', ')})` : `${name}()`;

  for (const lang of ['c', 'cpp']) {
    const isCpp = lang === 'cpp';
    // Suggestions
    m.languages.registerCompletionItemProvider(lang, {
      triggerCharacters: ['.', ':', '>', '<', '"', '/', '#'],
      provideCompletionItems(model, position) { return completeWithClang(m, model, position, this.scan(model, position)); },
      scan(model, position) {
        if (!helpOn()) return {suggestions: []};
        const before = model.getLineContent(position.lineNumber).slice(0, position.column - 1);
        const word = model.getWordUntilPosition(position);
        const range = {startLineNumber: position.lineNumber, endLineNumber: position.lineNumber, startColumn: word.startColumn, endColumn: word.endColumn};
        const here = pathOfUri(model.uri);
        const indexes = projectIndexes();
        const out = [];
        let match = /^\s*#\s*include\s*([<"])([^>"]*)$/.exec(before);
        if (match) {
          const typed = match[2];
          const r = {...range, startColumn: position.column - typed.length};
          const names = new Set();
          if (match[1] === '"') for (const path of vfs.keys()) if (path !== here && /\.(h|hh|hpp|hxx)$/.test(path)) names.add(path);
          for (const h of isCpp ? [...CppService.CPP_HEADERS, ...CppService.C_HEADERS] : CppService.C_HEADERS) if (match[1] === '<' || false) names.add(h);
          for (const name of names) out.push({label: name, kind: K.File, insertText: name, range: r, sortText: '0' + name});
          return {suggestions: out};
        }
        if (/\bstd::\w*$/.test(before) && isCpp) {
          for (const [full, signature, doc, header] of CppService.STD_NAMES) out.push({label: full.slice(5), kind: K.Class, detail: signature, documentation: {value: `${doc}  \n\`#include <${header}>\``}, insertText: full.slice(5), range, sortText: '0' + full});
          return {suggestions: out};
        }
        const scope = /([A-Za-z_]\w*)\s*::\s*\w*$/.exec(before);
        const member = /(?:\.|->)\s*\w*$/.test(before);
        const seen = new Set();
        const push = (item) => { const key = item.label + ':' + item.kind; if (!seen.has(key)) { seen.add(key); out.push(item); } };
        for (const [path, index] of indexes) {
          for (const s of index.symbols) {
            const isMember = s.kind === CppService.SYMBOL.Field || s.kind === CppService.SYMBOL.Method || s.kind === CppService.SYMBOL.Constructor;
            if (scope) { if (!(s.container === scope[1] || s.container.endsWith('::' + scope[1]))) continue; }
            else if (member) { if (!isMember) continue; }
            else if (isMember && !s.container) { /* a method defined outside its class: offered with the class */ }
            else if (isMember || s.enumerator && false) continue;
            if (s.kind === CppService.SYMBOL.Constructor || s.name.startsWith('~')) continue;
            const isFn = s.kind === CppService.SYMBOL.Function || s.kind === CppService.SYMBOL.Method || (s.macro && s.params);
            push({label: s.name, kind: kindOf(s), detail: `${s.detail}${path !== here ? '   — ' + path : ''}`, documentation: s.doc ? {value: s.doc} : undefined,
                  insertText: isFn ? callSnippet(s.name, s.params || []) : s.name, insertTextRules: isFn ? 4 : undefined, range, sortText: '0' + s.name});
          }
        }
        if (scope || member) return {suggestions: out};
        for (const w of isCpp ? CppService.CPP_KEYWORDS : CppService.C_KEYWORDS) push({label: w, kind: K.Keyword, insertText: w, range, sortText: '2' + w});
        for (const [label, body, doc, only] of CppService.SNIPPETS) {
          if (only && only !== lang) continue;
          push({label, kind: K.Snippet, detail: doc, insertText: body, insertTextRules: 4, range: label.startsWith('#') ? {...range, startColumn: Math.max(1, word.startColumn - 1)} : range, sortText: '1' + label});
        }
        for (const [name, signature, doc, header] of CppService.LIBRARY) {
          const params = libraryParams(signature);
          push({label: name, kind: K.Function, detail: signature, documentation: {value: `${doc}  \n\`#include <${header}>\``}, insertText: callSnippet(name, params), insertTextRules: 4, range, sortText: '3' + name});
        }
        if (isCpp) push({label: 'std', kind: K.Module, insertText: 'std', range, sortText: '3std', detail: 'namespace std'});
        return {suggestions: out};
      },
    });

    // Hover
    m.languages.registerHoverProvider(lang, {
      provideHover(model, position) { return hoverWithType(m, model, position, this.scan(model, position)); },
      scan(model, position) {
        if (!helpOn()) return null;
        const w = symbolWord(model, position);
        if (!w) return null;
        const path = pathOfUri(model.uri);
        const index = helpIndex(path);
        if (!inCode(index, model, {lineNumber: position.lineNumber, column: w.startCol + 1})) return null;
        const range = new m.Range(position.lineNumber, w.startCol, position.lineNumber, w.endCol);
        // a parameter of the function the cursor is in
        const enclosing = index.symbols.filter(s => (s.kind === CppService.SYMBOL.Function || s.kind === CppService.SYMBOL.Method || s.kind === CppService.SYMBOL.Constructor) && !s.decl &&
                                                    position.lineNumber >= s.line && position.lineNumber <= s.endLine).sort((a, b) => b.line - a.line)[0];
        const param = enclosing && (enclosing.params || []).find(p => p.name === w.word);
        const found = [...CppService.findSymbols(projectIndexes(), w.word)].filter(x => !x.symbol.enumerator || true);
        if (param && !found.some(x => x.symbol.line === position.lineNumber && x.symbol.nameCol === w.startCol)) {
          return {range, contents: [{value: '```cpp\n(parameter) ' + param.text + '\n```'}]};
        }
        if (found.length) {
          const best = found.find(x => !x.symbol.decl) || found[0];
          const contents = markdownOf(best.symbol);
          contents.push({value: `*${best.path}:${best.symbol.line}*`});
          return {range, contents};
        }
        const lib = libraryEntry(w.word);
        if (lib) return {range, contents: [{value: '```cpp\n' + lib[1] + '\n```'}, {value: `${lib[2]}  \n\`#include <${lib[3]}>\``}]};
        return null;
      },
    });

    // Signature help
    m.languages.registerSignatureHelpProvider(lang, {
      signatureHelpTriggerCharacters: ['(', ','], signatureHelpRetriggerCharacters: [')'],
      provideSignatureHelp(model, position) { return overloadsWithClang(m, model, position, this.scan(model, position)); },
      scan(model, position) {
        if (!helpOn()) return null;
        const path = pathOfUri(model.uri);
        const index = helpIndex(path);
        const call = CppService.callAt(index.clean.slice(0, model.getOffsetAt(position)));
        if (!call) return null;
        const signatures = [];
        for (const {symbol} of CppService.findSymbols(projectIndexes(), call.name)) {
          if (!symbol.params || symbol.kind === CppService.SYMBOL.Interface) continue;
          const label = symbol.macro ? symbol.detail.replace(/\s.*$/, '') + ' ' + symbol.detail.replace(/^#define\s+/, '') : symbol.detail.replace(/\s+/g, ' ');
          if (signatures.some(x => x.label === label)) continue;
          signatures.push({label, documentation: symbol.doc ? {value: symbol.doc} : undefined, parameters: symbol.params.map(p => ({label: p.text}))});
        }
        const lib = libraryEntry(call.name);
        if (!signatures.length && lib) signatures.push({label: lib[1], documentation: {value: lib[2]}, parameters: libraryParams(lib[1]).map(p => ({label: p.text}))});
        if (!signatures.length) return null;
        const best = Math.max(0, signatures.findIndex(x => x.parameters.length > call.active));
        return {value: {signatures, activeSignature: best, activeParameter: Math.min(call.active, Math.max(0, signatures[best].parameters.length - 1))}, dispose() {}};
      },
    });

    // Go to Definition / Declaration / References / Rename / same-name highlight
    const definitions = (model, position, wantDeclarations) => {
      if (!helpOn()) return null;
      const w = symbolWord(model, position);
      if (!w) return null;
      const found = CppService.findSymbols(projectIndexes(), w.word);
      const chosen = wantDeclarations ? found.filter(x => x.symbol.decl) : (found.some(x => !x.symbol.decl) ? found.filter(x => !x.symbol.decl) : found);
      return chosen.map(x => { modelFor(x.path); return locationOf(x.path, x.symbol); });
    };
    m.languages.registerDefinitionProvider(lang, {provideDefinition: (model, position) => definitions(model, position, false)});
    m.languages.registerDeclarationProvider(lang, {provideDeclaration: (model, position) => definitions(model, position, true)});
    m.languages.registerReferenceProvider(lang, {
      provideReferences(model, position, context) {
        if (!helpOn()) return null;
        const w = symbolWord(model, position);
        if (!w) return null;
        const out = [];
        const defs = new Set(CppService.findSymbols(projectIndexes(), w.word).map(x => `${x.path}:${x.symbol.nameLine}:${x.symbol.nameCol}`));
        for (const [path, index] of projectIndexes()) {
          for (const o of CppService.occurrences(index, w.word)) {
            if (!context.includeDeclaration && defs.has(`${path}:${o.line}:${o.col}`)) continue;
            out.push({uri: modelFor(path).uri, range: new m.Range(o.line, o.col, o.line, o.col + o.length)});
          }
        }
        return out;
      },
    });
    m.languages.registerRenameProvider(lang, {
      resolveRenameLocation(model, position) {
        const w = symbolWord(model, position);
        const range = w && new m.Range(position.lineNumber, w.startCol, position.lineNumber, w.endCol);
        if (!helpOn() || !w) return {range: new m.Range(1, 1, 1, 1), text: '', rejectReason: 'There is no name here.'};
        if (CppService.NOT_NAMES.has(w.word)) return {range, text: w.word, rejectReason: `"${w.word}" is a keyword.`};
        if (!inCode(helpIndex(pathOfUri(model.uri)), model, {lineNumber: position.lineNumber, column: w.startCol + 1})) return {range, text: w.word, rejectReason: 'This is in a comment or a string.'};
        if (libraryEntry(w.word) && !CppService.findSymbols(projectIndexes(), w.word).length) return {range, text: w.word, rejectReason: `"${w.word}" belongs to the C or C++ library, not to the project.`};
        return {range, text: w.word};
      },
      provideRenameEdits(model, position, newName) {
        const w = symbolWord(model, position);
        if (!w) return null;
        if (!/^[A-Za-z_]\w*$/.test(newName) || CppService.NOT_NAMES.has(newName)) return {edits: [], rejectReason: `"${newName}" is not a name that can be used.`};
        const edits = [];
        for (const [path, index] of projectIndexes()) {
          const target = modelFor(path);
          for (const o of CppService.occurrences(index, w.word)) {
            edits.push({resource: target.uri, versionId: undefined, textEdit: {range: new m.Range(o.line, o.col, o.line, o.col + o.length), text: newName}});
          }
        }
        return {edits};
      },
    });
    m.languages.registerDocumentHighlightProvider(lang, {
      provideDocumentHighlights(model, position) {
        if (!helpOn()) return null;
        const w = symbolWord(model, position);
        if (!w || CppService.NOT_NAMES.has(w.word)) return null;
        const index = helpIndex(pathOfUri(model.uri));
        return CppService.occurrences(index, w.word).map(o => ({range: new m.Range(o.line, o.col, o.line, o.col + o.length),
          kind: /^\s*(?:[-+*\/%&|^]|<<|>>)?=(?!=)/.test(model.getLineContent(o.line).slice(o.col - 1 + o.length)) ? m.languages.DocumentHighlightKind.Write : m.languages.DocumentHighlightKind.Read}));
      },
    });

    // Outline
    m.languages.registerDocumentSymbolProvider(lang, {
      displayName: 'C and C++',
      provideDocumentSymbols(model) {
        if (!helpOn()) return [];
        const index = helpIndex(pathOfUri(model.uri));
        const convert = s => {
          const endLine = Math.max(s.endLine, s.nameLine), endCol = s.endLine > s.nameLine ? s.endCol : Math.max(s.endCol, s.nameCol + s.name.length);
          return {name: s.container && s.qualified.includes('::') && !s.qualified.startsWith(s.container + '::') ? s.qualified : s.name, detail: s.doc ? s.doc.split('\n')[0] : '', kind: s.macro ? CppService.SYMBOL.Constant : s.kind, tags: [],
                  range: new m.Range(s.line, s.col, endLine, endCol), selectionRange: symbolRange(s), children: s.children.map(convert)};
        };
        return index.roots.map(convert);
      },
    });

    // Folding
    m.languages.registerFoldingRangeProvider(lang, {
      provideFoldingRanges(model) {
        if (!helpOn()) return [];
        const index = helpIndex(pathOfUri(model.uri));
        const ranges = [], stack = [], ifs = [];
        const clean = index.clean;
        for (let i = 0; i < clean.length; i++) {
          if (clean[i] === '{') stack.push(i);
          else if (clean[i] === '}' && stack.length) {
            const open = index.where(stack.pop()), close = index.where(i);
            if (close.line - 1 > open.line) ranges.push({start: open.line, end: close.line - 1});
            else if (close.line > open.line) ranges.push({start: open.line, end: close.line - 1});
          }
        }
        const lines = index.text.split('\n');
        lines.forEach((line, n) => {
          if (/^\s*#\s*(if|ifdef|ifndef)\b/.test(line)) ifs.push(n + 1);
          else if (/^\s*#\s*endif\b/.test(line) && ifs.length) { const start = ifs.pop(); if (n > start) ranges.push({start, end: n}); }
          else if (/^\s*(\/\/\s*)?#?\s*(pragma\s+)?region\b/i.test(line)) ifs.push(n + 1);
        });
        const comment = /\/\*[\s\S]*?\*\//g;
        let c;
        while ((c = comment.exec(index.text))) {
          const a = index.where(c.index), b = index.where(c.index + c[0].length - 1);
          if (b.line > a.line) ranges.push({start: a.line, end: b.line, kind: m.languages.FoldingRangeKind.Comment});
        }
        return ranges.filter(r => r.end > r.start);
      },
    });

    // Expand selection
    m.languages.registerSelectionRangeProvider(lang, {
      provideSelectionRanges(model, positions) {
        return positions.map(position => {
          const index = helpIndex(pathOfUri(model.uri));
          const offset = model.getOffsetAt(position);
          const chain = [];
          const w = symbolWord(model, position);
          if (w) chain.push(new m.Range(position.lineNumber, w.startCol, position.lineNumber, w.endCol));
          const pairs = [], stack = [];
          for (let i = 0; i < index.clean.length; i++) {
            const ch = index.clean[i];
            if ('([{'.includes(ch)) stack.push([i, ch]);
            else if (')]}'.includes(ch) && stack.length) { const [open] = stack.pop(); if (open < offset && offset <= i) pairs.push([open, i]); }
          }
          pairs.sort((a, b) => (a[1] - a[0]) - (b[1] - b[0]));
          const toRange = (a, b) => { const s = model.getPositionAt(a), e = model.getPositionAt(b); return new m.Range(s.lineNumber, s.column, e.lineNumber, e.column); };
          const line = model.getLineContent(position.lineNumber);
          const first = line.length - line.trimStart().length;
          chain.push(new m.Range(position.lineNumber, first + 1, position.lineNumber, line.trimEnd().length + 1));
          for (const [a, b] of pairs) { chain.push(toRange(a + 1, b)); chain.push(toRange(a, b + 1)); }
          chain.push(model.getFullModelRange());
          const unique = chain.filter((r, i) => chain.findIndex(o => o.equalsRange(r)) === i && !r.isEmpty() && r.containsPosition(position))
              .sort((a, b) => (model.getOffsetAt({lineNumber: a.endLineNumber, column: a.endColumn}) - model.getOffsetAt({lineNumber: a.startLineNumber, column: a.startColumn})) -
                              (model.getOffsetAt({lineNumber: b.endLineNumber, column: b.endColumn}) - model.getOffsetAt({lineNumber: b.startLineNumber, column: b.startColumn})));
          return unique.map(range => ({range}));
        });
      },
    });

    // Links on #include "file"
    m.languages.registerLinkProvider(lang, {
      provideLinks(model) {
        if (!helpOn()) return {links: []};
        const path = pathOfUri(model.uri);
        const links = [];
        for (const inc of helpIndex(path).includes) {
          if (!inc.quoted) continue;
          const target = resolveInclude(path, inc.name);
          if (target) links.push({range: new m.Range(inc.line, inc.col, inc.line, inc.endCol), url: uriOfPath(target), tooltip: `Open ${target}`});
        }
        return {links};
      },
    });

    // Run above main, reference counts
    m.languages.registerCodeLensProvider(lang, {
      provideCodeLenses(model) {
        if (!helpOn()) return {lenses: [], dispose() {}};
        const path = pathOfUri(model.uri);
        const index = helpIndex(path);
        const lenses = [];
        const all = projectIndexes();
        for (const s of index.symbols) {
          const top = [CppService.SYMBOL.Function, CppService.SYMBOL.Method, CppService.SYMBOL.Class, CppService.SYMBOL.Struct, CppService.SYMBOL.Enum].includes(s.kind) && !s.decl && !s.macro;
          if (!top) continue;
          const range = new m.Range(s.line, 1, s.line, 1);
          if (s.name === 'main' && s.kind === CppService.SYMBOL.Function) {
            lenses.push({range, command: {id: 'playground.run', title: '▶ Run'}});
            lenses.push({range, command: {id: 'playground.check', title: '✓ Check Code'}});
          }
          if ($('refLens').checked && s.name !== 'main') {
            let n = 0;
            for (const [, other] of all) n += CppService.occurrences(other, s.name).length;
            n = Math.max(0, n - 1);
            lenses.push({range, command: {id: 'editor.action.findReferences', title: `${n} reference${n === 1 ? '' : 's'}`, arguments: [model.uri, {lineNumber: s.nameLine, column: s.nameCol}]}});
          }
        }
        return {lenses, dispose() {}};
      },
      resolveCodeLens: (model, lens) => lens,
    });

    // Parameter name hints
    m.languages.registerInlayHintsProvider(lang, {
      async provideInlayHints(model, range) {
        const hints = [];
        if (helpOn() && $('typeHints').checked) hints.push(...await autoTypeHints(m, model));
        if (!helpOn() || !$('paramHints').checked) return {hints, dispose() {}};
        const index = helpIndex(pathOfUri(model.uri));
        const all = projectIndexes();
        const names = new Set();
        for (const [, other] of all) for (const s of other.symbols) if (s.params && !s.macro && s.kind !== CppService.SYMBOL.Interface) names.add(s.name);
        const declared = new Set(index.symbols.map(s => `${s.nameLine}:${s.nameCol}`));
        for (const call of CppService.callsIn(index, range.startLineNumber, range.endLineNumber)) {
          if (!names.has(call.name)) continue;
          const at = index.where(call.nameOffset);
          if (declared.has(`${at.line}:${at.col}`)) continue;
          const candidates = CppService.findSymbols(all, call.name).filter(x => x.symbol.params && !x.symbol.macro);
          const target = candidates.find(x => x.symbol.params.length === call.args.length) || candidates[0];
          if (!target) continue;
          call.args.forEach((arg, i) => {
            const param = target.symbol.params[i];
            if (!param || !param.name || arg.text === param.name) return;
            const p = model.getPositionAt(arg.start);
            hints.push({kind: m.languages.InlayHintKind.Parameter, position: p, label: `${param.name}:`, paddingRight: true});
          });
        }
        return {hints, dispose() {}};
      },
    });

    // Quick fixes: clang's fix-it hints
    m.languages.registerCodeActionProvider(lang, {
      provideCodeActions(model, range) {
        if (!helpOn()) return {actions: [], dispose() {}};
        const path = pathOfUri(model.uri);
        const entry = fixits.get(path);
        const actions = [];
        if (entry && entry.version === model.getVersionId()) {
          for (const fix of entry.list) {
            if (fix.startLine > range.endLineNumber || fix.endLine < range.startLineNumber) continue;
            const text = fix.text;
            const title = fix.startLine === fix.endLine && fix.startCol === fix.endCol ? `Insert '${text}'` : text === '' ? 'Remove the text' : `Replace with '${text}'`;
            actions.push({title, kind: 'quickfix', isPreferred: true, diagnostics: [], edit: {edits: [{resource: model.uri, versionId: model.getVersionId(),
              textEdit: {range: new m.Range(fix.startLine, fix.startCol, fix.endLine, fix.endCol), text}}]}});
          }
        }
        return {actions, dispose() {}};
      },
    }, {providedCodeActionKinds: ['quickfix']});
  }

  // Navigation into another file (Go to Definition, References) and links
  m.editor.registerEditorOpener({
    openCodeEditor(source, resource, selectionOrPosition) {
      const path = pathOfUri(resource);
      if (!vfs.has(path)) return false;
      if (active !== path) openFile(path);
      const r = selectionOrPosition;
      if (r && monacoEditor) {
        const line = r.startLineNumber || r.lineNumber, column = r.startColumn || r.column;
        monacoEditor.setPosition({lineNumber: line, column});
        monacoEditor.revealPositionInCenter({lineNumber: line, column});
        if (r.startLineNumber) monacoEditor.setSelection(r);
      }
      return true;
    },
  });
  m.editor.registerLinkOpener({
    open(uri) {
      if (uri.scheme !== 'file') return false;
      const path = pathOfUri(uri);
      if (!vfs.has(path)) return false;
      openFile(path);
      return true;
    },
  });
  m.editor.registerCommand('playground.run', () => run());
  m.editor.registerCommand('playground.check', () => lint());
}

// Where #include "name" in |from| is: next to it, at the root of the project, or in a folder called include or inc.
function resolveInclude(from, name) {
  const dir = dirOf(from);
  const candidates = [joinPath(dir, name), name];
  for (const path of vfs.keys()) {
    const parts = path.split('/');
    for (let i = 0; i < parts.length - 1; i++) if (parts[i] === 'include' || parts[i] === 'inc') candidates.push(joinPath(parts.slice(0, i + 1).join('/'), name));
  }
  const clean = p => { const out = []; for (const part of p.split('/')) { if (part === '..') out.pop(); else if (part !== '.') out.push(part); } return out.join('/'); };
  return candidates.map(clean).find(c => vfs.has(c)) || null;
}

// The clang fix-it hints of the last check: path -> {version, list: [{startLine, startCol, endLine, endCol, text}]}
const fixits = new Map();
function readFixits(log, versions) {
  fixits.clear();
  if (!versions) return;
  for (const line of log.split('\n')) {
    const m = /^fix-it:"([^"]*)":\{(\d+):(\d+)-(\d+):(\d+)\}:"((?:[^"\\]|\\.)*)"$/.exec(line);
    if (!m) continue;
    const path = m[1].replace(/^\/?(?:work\/)?/, '');
    if (!versions.has(path)) continue;
    const text = m[6].replace(/\\([0-7]{3}|.)/g, (all, c) => c.length === 3 ? String.fromCharCode(parseInt(c, 8)) : c === 'n' ? '\n' : c === 't' ? '\t' : c);
    const entry = fixits.get(path) || {version: versions.get(path), list: []};
    entry.list.push({startLine: +m[2], startCol: +m[3], endLine: +m[4], endCol: +m[5], text});
    fixits.set(path, entry);
  }
}

// The options
for (const [id, key, fallback] of [['codeHelp', 'playground-codehelp', '1'], ['paramHints', 'playground-paramhints', '0'], ['refLens', 'playground-reflens', '0'], ['clangHelp', 'playground-clanghelp', '1'], ['typeHints', 'playground-typehints', '0']]) {
  try { $(id).checked = (localStorage.getItem(key) ?? fallback) === '1'; } catch (e) {}
  $(id).addEventListener('change', () => {
    try { localStorage.setItem(key, $(id).checked ? '1' : '0'); } catch (e) {}
    if (monacoState === 'ready') {
      monacoEditor.updateOptions({inlayHints: {enabled: ($('paramHints').checked || $('typeHints').checked) && $('codeHelp').checked ? 'on' : 'off'}, codeLens: $('codeHelp').checked});
      if (id === 'codeHelp') { scheduleLiveCheck(); }
    }
  });
}

// ---- Squiggles while you type ----------------------------------------------------------------------------------
// A moment after the typing stops, the project is checked in the background (the compiler's syntax check, like Check Code but with the warnings
// of the Run options) and what it finds is drawn as red squiggles for errors and yellow ones for warnings, as the Monaco editor does for issues in
// the languages it knows. It waits while a program runs or animates, and an answer that arrives after more typing is thrown away.

let editVersion = 0;
let liveVersions = null;
let liveTimer = 0;
let liveBusy = false;
const liveCheckOn = () => $('liveCheck').checked && monacoState === 'ready';
const LIVE_LIMIT = 4 * 1024 * 1024;   // a project of more than 4 MB (pictures, data) is not copied to the worker at each pause in the typing

function scheduleLiveCheck() {
  editVersion++;
  clearTimeout(liveTimer);
  if (!liveCheckOn()) return;
  liveTimer = setTimeout(liveCheck, 900);
}
async function liveCheck() {
  if (!liveCheckOn()) return;
  const sources = [...vfs].filter(([path, f]) => f.build && SOURCE_EXTS.has(extOf(path)));
  if (!sources.length) { showMarkers(''); return; }
  if ($('run').disabled || animating || liveBusy || $('lint').disabled) { liveTimer = setTimeout(liveCheck, 1500); return; }   // busy: later
  if ([...vfs].reduce((n, [, f]) => n + f.bytes.length, 0) > LIVE_LIMIT) return;
  const version = editVersion;
  liveBusy = true;
  let result;
  try {
    const files = projectFiles();
    const versions = new Map();
    for (const f of files) if (models.has(f.path)) versions.set(f.path, models.get(f.path).getVersionId());
    result = await request({id: 'project', target: 'wasi', files, exceptions: exceptionsMode(), wasm3: wasm3List(),
                            warn: liveWarnFlags(), lint: true, compilerFlags: $('compileFlags').value, fixits: true});
    liveVersions = versions;
  } finally {
    liveBusy = false;
  }
  if (!liveCheckOn()) return;                                       // switched off in the meantime
  if (version !== editVersion) { scheduleLiveCheck(); return; }   // typed in the meantime: this answer is about older text
  if ($('run').disabled) return;                                   // a run began: its own messages come
  showMarkers(result.log || '');
  readFixits(result.log || '', liveVersions);
}
$('liveCheck').addEventListener('change', () => {
  try { localStorage.setItem('playground-livecheck', $('liveCheck').checked ? '1' : '0'); } catch (e) {}
  if ($('liveCheck').checked) scheduleLiveCheck(); else { editVersion++; clearTimeout(liveTimer); showMarkers(''); }
});
try { $('liveCheck').checked = localStorage.getItem('playground-livecheck') !== '0'; } catch (e) {}
try { $('liveStrict').value = localStorage.getItem('playground-livestrict') || 'normal'; } catch (e) {}
$('liveStrict').addEventListener('change', () => { try { localStorage.setItem('playground-livestrict', $('liveStrict').value); } catch (e) {} scheduleLiveCheck(); });

// ---- Pause and breakpoints ------------------------------------------------------------------------------------
// A click in the gutter of the editor sets a breakpoint (a red dot). A program that is run with "Pause and breakpoints" on stops at the
// lines that have one, and the Pause button stops it anywhere in the project's own code, also in a loop that never ends. How it works is in
// wasmdebug.js; the worker (targets_worker.js) tells this page where the program is.

const BREAKPOINT_KEY = 'playground-breakpoints';
const breakpoints = new Map();          // path -> Set of line numbers
const unboundBreakpoints = new Set();   // "path:line": lines the last build found no code on
try { for (const [path, lines] of Object.entries(JSON.parse(localStorage.getItem(BREAKPOINT_KEY) || '{}'))) breakpoints.set(path, new Set(lines)); } catch (e) {}
let currentSpot = null;                 // {path, line}: where the program is paused
let paused = false;
let debugRun = false;                   // the program that runs now was built for pause and breakpoints
let bpMarks = null;                     // Monaco's decorations of the open file
let bpHoverLine = 0;
let pauseCount = 0;

const jspiAvailable = () => typeof WebAssembly.Suspending === 'function' && typeof WebAssembly.promising === 'function';
const debuggingOn = () => $('debugging').checked && jspiAvailable();

function saveBreakpoints() {
  const obj = {};
  for (const [path, lines] of breakpoints) if (lines.size && vfs.has(path)) obj[path] = [...lines].sort((a, b) => a - b);
  try { localStorage.setItem(BREAKPOINT_KEY, JSON.stringify(obj)); } catch (e) {}
}
function breakpointList() {
  const list = [];
  for (const [path, lines] of breakpoints) if (vfs.has(path)) for (const line of lines) list.push({path, line});
  return list;
}
function sendBreakpoints() { if (worker && debugRun) worker.postMessage({id: 'debug', op: 'breakpoints', lines: breakpointList()}); }

function renderBreakpoints() {
  if (!bpMarks || monacoState !== 'ready') return;
  const m = monacoApi;
  const marks = [];
  const model = monacoEditor.getModel();
  const lineCount = model ? model.getLineCount() : 0;
  if (active && model) {
    for (const line of breakpoints.get(active) || []) {
      if (line > lineCount) continue;
      const unbound = unboundBreakpoints.has(`${active}:${line}`);
      marks.push({range: new m.Range(line, 1, line, 1), options: {
        glyphMarginClassName: unbound ? 'bp-glyph bp-unbound' : 'bp-glyph',
        glyphMarginHoverMessage: {value: unbound ? 'No code on this line: the program cannot stop here.' : 'Breakpoint (click to remove)'},
      }});
    }
    if (bpHoverLine && bpHoverLine <= lineCount && !(breakpoints.get(active) || new Set()).has(bpHoverLine)) {
      marks.push({range: new m.Range(bpHoverLine, 1, bpHoverLine, 1), options: {glyphMarginClassName: 'bp-glyph bp-hover'}});
    }
    if (currentSpot && currentSpot.path === active && currentSpot.line <= lineCount) {
      marks.push({range: new m.Range(currentSpot.line, 1, currentSpot.line, 1), options: {isWholeLine: true, className: 'bp-current-line', glyphMarginClassName: 'bp-arrow'}});
    }
  }
  bpMarks.set(marks);
}

function toggleBreakpoint(path, line) {
  if (!path || !vfs.has(path)) return;
  let lines = breakpoints.get(path);
  if (!lines) { lines = new Set(); breakpoints.set(path, lines); }
  if (lines.has(line)) lines.delete(line); else lines.add(line);
  unboundBreakpoints.delete(`${path}:${line}`);
  saveBreakpoints();
  sendBreakpoints();
  renderBreakpoints();
}
function clearBreakpoints() {
  breakpoints.clear();
  unboundBreakpoints.clear();
  saveBreakpoints();
  sendBreakpoints();
  renderBreakpoints();
  setStatus('All breakpoints removed.');
}
// The text changed: the breakpoints below the change move with their lines.
function shiftBreakpoints(path, changes) {
  const lines = breakpoints.get(path);
  if (!lines || !lines.size) return;
  let next = new Set(lines);
  for (const change of changes) {
    const start = change.range.startLineNumber, end = change.range.endLineNumber;
    const added = change.text.split('\n').length - 1, delta = added - (end - start);
    const moved = new Set();
    for (const line of next) {
      if (line > end) moved.add(line + delta);
      else if (line === start && start === end && added > 0 && change.range.startColumn === 1 && change.range.endColumn === 1) moved.add(line + added);   // Enter at the start of the line
      else if (line > start && line <= end) { /* the line is gone */ }
      else moved.add(line);
    }
    next = moved;
  }
  breakpoints.set(path, next);
  for (const line of lines) unboundBreakpoints.delete(`${path}:${line}`);
  saveBreakpoints();
  sendBreakpoints();
  renderBreakpoints();
}

function setUpBreakpointGutter(m) {
  bpMarks = monacoEditor.createDecorationsCollection([]);
  monacoEditor.onMouseDown(e => {
    if (e.target.type === m.editor.MouseTargetType.GUTTER_GLYPH_MARGIN && e.target.position) toggleBreakpoint(active, e.target.position.lineNumber);
  });
  monacoEditor.onMouseMove(e => {
    const line = e.target.type === m.editor.MouseTargetType.GUTTER_GLYPH_MARGIN && e.target.position ? e.target.position.lineNumber : 0;
    if (line !== bpHoverLine) { bpHoverLine = line; renderBreakpoints(); }
  });
  monacoEditor.onMouseLeave(() => { if (bpHoverLine) { bpHoverLine = 0; renderBreakpoints(); } });
  monacoEditor.addCommand(m.KeyCode.F9, () => toggleBreakpointAtCursor());
}
function toggleBreakpointAtCursor() {
  if (!monacoEditor || !active || !monacoEditor.getPosition()) return;
  toggleBreakpoint(active, monacoEditor.getPosition().lineNumber);
}

// The Pause button: pause while the program runs, continue while it is paused.
function updatePauseButton() {
  const button = $('pause');
  button.hidden = !(debugRun && $('run').disabled);
  button.classList.toggle('paused', paused);
  button.title = paused ? 'Continue (F5)' : 'Pause the program (F6)';
  button.setAttribute('aria-label', paused ? 'Continue' : 'Pause');
}
function pauseProgram() {
  if (!worker || !debugRun || paused) return;
  worker.postMessage({id: 'debug', op: 'pause'});
  setStatus('Pausing…');
}
function resumeProgram() {
  if (!worker || !paused) return;
  worker.postMessage({id: 'debug', op: 'breakpoints', lines: breakpointList()});
  worker.postMessage({id: 'debug', op: 'resume'});
}
function onPaused(data) {
  paused = true;
  currentSpot = {path: data.path, line: data.line, stop: ++pauseCount};   // (the number counts the stops)
  updatePauseButton();
  if (vfs.has(data.path)) {
    if (active !== data.path) openFile(data.path);
    if (monacoState === 'ready') monacoEditor.revealLineInCenterIfOutsideViewport(data.line);
  }
  renderBreakpoints();
  setStatus(`Paused at ${data.path}:${data.line}${data.reason === 'breakpoint' ? ' (breakpoint)' : ''}. Continue with F5 or the button at the top right.`);
}
function onResumed() {
  paused = false;
  currentSpot = null;
  updatePauseButton();
  renderBreakpoints();
  setStatus('Running…');
}
function onDebugBuilt(data) {
  for (const b of data.unbound || []) unboundBreakpoints.add(`${b.path}:${b.line}`);
  renderBreakpoints();
  if (data.failed) setStatus(`Pause and breakpoints are not available for this build (${data.failed}).`);
  else if ((data.unbound || []).length) setStatus(`${data.unbound.length === 1 ? 'A breakpoint has' : data.unbound.length + ' breakpoints have'} no code on ${data.unbound.length === 1 ? 'its' : 'their'} line.`);
  else if (data.optimized) setStatus('Built without optimization (-O0) so that the breakpoints match the lines. An -O in Compiler options changes that.');
}
$('pause').addEventListener('click', () => (paused ? resumeProgram() : pauseProgram()));
try { $('debugging').checked = localStorage.getItem('playground-debugging') !== '0'; } catch (e) {}
if (!jspiAvailable()) {
  $('debugging').checked = false;
  $('debugging').disabled = true;
  $('debugLabel').title = "This browser can't pause a running WebAssembly program (it needs JavaScript Promise Integration, in Chrome and Edge 137 or later).";
}
$('debugging').addEventListener('change', () => { try { localStorage.setItem('playground-debugging', $('debugging').checked ? '1' : '0'); } catch (e) {} });

// ---- Running --------------------------------------------------------------------------------------------

async function run() {
  if (paused) { resumeProgram(); return; }   // (F5 while the program is paused: continue)
  if ($('run').disabled) return;
  flushEditor();
  debugRun = debuggingOn();
  unboundBreakpoints.clear();
  setBusy(true, 'Compiling and running…');
  animating = false;
  outputStarted = false;
  $('output').textContent = 'Compiling…';
  $('output').classList.remove('failed');
  showDiagnostics('', false);
  showTab('output');
  const result = await request({
    id: 'project', target: 'wasi', files: projectFiles(), stdin: $('stdin').value,
    exceptions: exceptionsMode(), wasm3: wasm3List(), warn: warnFlags(), ...linkerExtras(), run: true,
    debug: debugRun, breakpoints: debugRun ? breakpointList() : [],
  });
  showFeatures($('wasm3').checked ? result.features : []);
  animating = !!result.animating;
  setBusy(false);
  let diag = result.ok ? diagnostics(result.log) : (diagnostics(result.log) || result.message);
  if (!result.ok && !exnrefSupported() && /exceptions disabled/.test(diag)) {
    diag += "\nThis browser doesn't support WebAssembly exception handling (exnref), so C++ try, throw and catch can't be compiled here. " +
            'Use a current Chrome, Edge or Firefox, or return error codes instead.';
  }
  if (!result.ok) {
    $('output').textContent = 'The build failed.';
    $('output').classList.add('failed');
    showDiagnostics(diag, true);
    setStatus('Build failed.');
    return;
  }
  showDiagnostics(diag, false);
  if (!outputStarted) $('output').textContent = '(the program printed nothing)';
  if (result.runError) {
    $('output').classList.add('failed');
    setStatus(`The program failed: ${result.runError.split('\n')[0]}`);
  } else if (result.exitCode) {
    $('output').classList.add('failed');
    setStatus(`The program exited with code ${result.exitCode}.`);
  } else {
    setStatus(animating ? 'Running (it draws every frame; press Stop to end it).' : 'Done.');
  }
  $('stop').hidden = !animating;
}

// ---- Building for a target -------------------------------------------------------------------------------

function prefetchTarget() {
  const t = currentTarget();
  if (saveDataOn() || !t.sysroots) return;
  request({id: 'prefetch', target: t.id});
}
function prefetchExceptions() {
  if (saveDataOn()) return;
  request({id: 'prefetch', target: 'wasi', exceptions: true});
}

// ---- Decompile (Ghidra's decompiler, see ghidra.js) ------------------------------------------------------------
let lastExe = null, decompiled = null, imageListFor = null;   // the program of the last build; what the Decompile panel shows now
const sourceNames = () => {   // identifiers that are called or defined in the project's sources: "your" functions
  const names = new Set();
  for (const [path, f] of vfs) if (SOURCE_EXTS.has(extOf(path))) for (const m of decoder.decode(f.bytes).matchAll(/\b([A-Za-z_]\w*)\s*\(/g)) names.add(m[1]);
  return names;
};
async function refreshDecompile() {
  if (!lastExe) { $('decompNote').hidden = false; $('decompFuncLabel').hidden = true; $('decompOut').textContent = ''; $('decompWarn').hidden = true; return; }
  // The programs to choose from: what the build says to use (Cosmopolitan: the ELF files), the slices of a universal Mach-O, or the file.
  if (!lastExe.images || !lastExe.images.length) lastExe.images = Ghidra.listImages(lastExe.bytes) || [{label: lastExe.name, bytes: lastExe.bytes}];
  const imageSelect = $('decompImage');
  if (imageListFor !== lastExe) {
    imageListFor = lastExe;
    imageSelect.textContent = '';
    lastExe.images.forEach((im, i) => imageSelect.append(new Option(im.label, i)));
  }
  $('decompImageLabel').hidden = lastExe.images.length < 2;
  const image = lastExe.images[+imageSelect.value || 0];
  let info;
  try {
    info = Ghidra.parseExecutable(image.bytes);
  } catch (e) {
    $('decompNote').hidden = false; $('decompFuncLabel').hidden = true;
    $('decompNote').textContent = `${lastExe.name}: ${e.message}. The decompiler reads ELF (Linux), PE (Windows) and Mach-O (macOS) programs for x86, ARM64, ARM and RISC-V.`;
    $('decompOut').textContent = ''; $('decompWarn').hidden = true;
    return;
  }
  if (decompiled === lastExe) return;
  decompiled = lastExe;
  const mine = sourceNames();
  const seen = new Set(), user = [], other = [];
  for (const f of info.functions) {
    if (seen.has(f.name)) continue;
    seen.add(f.name);
    (mine.has(f.name) ? user : other).push(f.name);
  }
  user.sort((a, b) => (a === 'main' ? -1 : b === 'main' ? 1 : a.localeCompare(b)));
  const select = $('decompFunc');
  select.textContent = '';
  const group = (label, names) => {
    if (!names.length) return;
    const g = document.createElement('optgroup');
    g.label = label;
    for (const n of names) g.append(new Option(n, n));
    select.append(g);
  };
  group(`Functions of your program (${user.length})`, user);
  group(`Other functions, libraries included (${other.length})`, other);
  $('decompNote').hidden = false;
  $('decompNote').textContent = `${lastExe.name}${lastExe.images.length > 1 || image.label !== lastExe.name ? ` (${image.label})` : ''}: ${info.format}, ${info.arch}. C recovered by Ghidra's decompiler (a decompiler guesses names and types, so it is not your source).`;
  $('decompFuncLabel').hidden = !select.options.length;
  $('decompWarn').hidden = true;
  $('decompOut').textContent = select.options.length ? '' : 'No function names in this program (it was built without a symbol table).';
  if (select.options.length) runDecompile();
}
let decompileRun = 0;
async function runDecompile() {
  const func = $('decompFunc').value;
  if (!func || !lastExe) return;
  const run = ++decompileRun;
  $('decompOut').textContent = `Decompiling ${func}… (the first time this loads the decompiler)`;
  $('decompWarn').hidden = true;
  const image = lastExe.images[+$('decompImage').value || 0];
  const r = await request({id: 'decompile', bytes: image.bytes.slice().buffer, func});
  if (run !== decompileRun) return;
  $('decompOut').textContent = r.ok ? r.text.replace(/^\n+/, '') : `Could not decompile: ${r.message}`;
  $('decompWarn').hidden = !(r.ok && /Type propagation algorithm not settling/.test(r.text));
  $('decompWarn').textContent = 'About "Type propagation algorithm not settling": Ghidra refines the types of variables in passes and stops after 7 '
      + 'when they keep changing. The C above is still what the code does; some variables may have a less exact type (such as '
      + 'a plain integer where a pointer was meant). It is a limit of Ghidra itself, seen mostly in large library functions with SSE vector code.';
}
$('decompFunc').addEventListener('change', runDecompile);
$('decompImage').addEventListener('change', () => { decompiled = null; refreshDecompile(); });

async function build() {
  if ($('build').disabled) return;
  const target = currentTarget();
  setBusy(true, `Building for ${target.label}…`);
  showTab('build');
  if (phoneLayout() && !$('filesPanel').classList.contains('hidden')) toggleSidebar();   // a phone: close the drawer so the build output is visible
  $('files').hidden = true; $('filesAll').textContent = '';
  $('chmodHint').textContent = '';
  $('buildStatus').className = 'note';
  $('buildStatus').textContent = `Building for ${target.label}… (the first build for a system downloads its libraries)`;
  const result = await request({
    id: 'project', target: target.id, files: projectFiles(),
    exceptions: exceptionsMode(), wasm3: wasm3List(), warn: warnFlags(), sdlDynamic: sdlDynamicChosen(), ...linkerExtras(), run: false,
  });
  if (!result.ok) {
    setBusy(false, `Build for ${target.label} failed.`);
    $('files').hidden = true; $('filesAll').textContent = '';
    const text = diagnostics(result.log) || result.message;
    $('buildStatus').textContent = `Build failed:\n${text}`;
    $('buildStatus').className = 'error';
    $('buildStatus').style.whiteSpace = 'pre-wrap';
    showMarkers(result.log || '');
    return;
  }
  showMarkers('');
  setBusy(false, `Built for ${target.label}.`);
  showBuildResult(result, target);
}

// A .zip of files, stored without compression (programs barely compress, and nothing has to load), each with Unix permissions:
// programs get rwxr-xr-x, so they stay runnable when unzipped on Linux, macOS and the BSDs.
const CRC_TABLE = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
function crc32(bytes) { let c = 0xffffffff; for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }
function makeZip(files) {   // files: [{name, bytes: Uint8Array, exec}]
  const parts = [], central = [], now = new Date();
  const dosTime = (now.getHours() << 11) | (now.getMinutes() << 5) | (now.getSeconds() >> 1);
  const dosDate = ((now.getFullYear() - 1980) << 9) | ((now.getMonth() + 1) << 5) | now.getDate();
  let offset = 0;
  for (const f of files) {
    const name = new TextEncoder().encode(f.name), crc = crc32(f.bytes), size = f.bytes.length;
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true); local.setUint16(4, 10, true); local.setUint16(6, 0x0800, true);   // version 1.0, UTF-8 names
    local.setUint16(10, dosTime, true); local.setUint16(12, dosDate, true);
    local.setUint32(14, crc, true); local.setUint32(18, size, true); local.setUint32(22, size, true); local.setUint16(26, name.length, true);
    const cd = new DataView(new ArrayBuffer(46));
    cd.setUint32(0, 0x02014b50, true); cd.setUint16(4, 0x031e, true); cd.setUint16(6, 10, true); cd.setUint16(8, 0x0800, true);   // made by Unix
    cd.setUint16(12, dosTime, true); cd.setUint16(14, dosDate, true);
    cd.setUint32(16, crc, true); cd.setUint32(20, size, true); cd.setUint32(24, size, true); cd.setUint16(28, name.length, true);
    cd.setUint32(38, ((f.exec ? 0o100755 : 0o100644) << 16) >>> 0, true); cd.setUint32(42, offset, true);
    parts.push(local, name, f.bytes); central.push(cd, name);
    offset += 30 + name.length + size;
  }
  const cdSize = central.reduce((n, p) => n + p.byteLength, 0);
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true); end.setUint16(8, files.length, true); end.setUint16(10, files.length, true);
  end.setUint32(12, cdSize, true); end.setUint32(16, offset, true);
  return new Blob([...parts, ...central, end], {type: 'application/zip'});
}
// A "Download all" link: the files as one .zip named <zipName>.
function downloadAllLink(files, zipName) {
  const link = document.createElement('a');
  link.className = 'download downloadAll';
  link.textContent = `Download all (${files.length} files, .zip)`;
  link.download = zipName;
  link.href = URL.createObjectURL(makeZip(files.map(f => ({name: f.name, bytes: new Uint8Array(f.bytes),
    exec: !!f.primary || /\.(com|elf|exe|sh|command)$|^[^.]+$/i.test(f.name)}))));
  return link;
}

// Fills the Build panel with the files of a successful build (the Build button, and make when the Makefile compiles).
function showBuildResult(result, target) {
  $('buildStatus').className = 'ok';
  $('buildStatus').style.whiteSpace = 'normal';
  $('buildStatus').textContent = `Built for ${target.label}: ${result.files.length} file${result.files.length === 1 ? '' : 's'}. Download them below.`;
  const tbody = $('filesBody');
  tbody.textContent = '';
  const primary = result.files.find(f => f.primary) || result.files[result.files.length - 1];
  $('filesAll').textContent = '';
  if (result.files.length > 1) $('filesAll').append(downloadAllLink(result.files, `${primary.name.replace(/\.[^.]*$/, '') || 'program'}-${target.id}.zip`));
  for (const file of result.files) {
    const bytes = new Uint8Array(file.bytes);
    const row = tbody.insertRow();
    row.insertCell().textContent = file.name;
    row.insertCell().textContent = file.kind;
    const size = row.insertCell();
    size.className = 'size';
    size.textContent = formatSize(bytes.length);
    const cell = row.insertCell();
    const url = URL.createObjectURL(new Blob([bytes], {type: 'application/octet-stream'}));
    const link = document.createElement('a');
    link.className = 'download';
    link.href = url;
    link.download = file.name;  // Makes the browser save it as a file.
    link.textContent = 'Download';
    const keep = document.createElement('button');
    keep.textContent = 'Add to project';
    keep.className = 'keep';
    keep.title = 'Put this file in the project (not ticked for builds)';
    keep.addEventListener('click', () => {
      let name = file.name;
      while (vfs.has(name)) name = '_' + name;
      addFile(name, bytes, false);
      renderFiles();
      setStatus(`Added ${name} to the project.`);
    });
    cell.append(link, ' ', keep);
  }
  const exeFile = result.files.find(f => f.primary) || result.files[result.files.length - 1];
  const exe = exeFile.name;
  lastExe = {name: exe, bytes: new Uint8Array(exeFile.bytes), target, images: (result.images || []).map(i => ({label: i.label, bytes: new Uint8Array(i.bytes)}))};
  decompiled = null;
  if (!$('decompileWrap').hidden) refreshDecompile();
  $('chmodHint').textContent = runHint(target, exe);
  const libs = result.files.filter(f => /\.(dll|dylib)$|\.so(\.\d+)*$/i.test(f.name)).map(f => f.name);
  if (libs.length) {
    $('chmodHint').textContent += ` ${libs.length === 1 ? 'Keep ' + libs[0] + ' in the same folder as the program: it is loaded from there when the program starts.'
        : 'The SDL3 libraries (' + libs.join(', ') + ') go in the same folder as the program; it loads the one for the system it runs on.'}`;
    if (target.os === 'cosmo') {
      $('chmodHint').textContent += ' Cosmopolitan cannot load shared libraries on an Intel Mac, so there the program unpacks the native macOS build of itself (with SDL3) that is attached to the end of the file into $TMPDIR and runs that. ' +
          'On Linux the first load needs either a C compiler (cc) or the small helper this program puts in $TMPDIR/.cosmo/ when there is none.';
    }
  }
  $('files').hidden = false;
}

// ---- make: the Makefile of the project, run by make.js; compiler commands in it build the project for the system the command names ------------

const MAKE_ARCH = [[/^(x86_64|amd64)/, 'x86_64'], [/^(i[3-6]86)/, 'i386'], [/^(aarch64|arm64)/, 'aarch64'], [/^(armv?7|arm)/, 'arm'], [/^riscv64/, 'riscv64']];
function defaultCompiler(target) {
  if (target.id === 'wasi') return 'clang --target=wasm32-wasip1';
  if (target.os === 'cosmo') return 'cosmocc';
  return `clang --target=${target.triple}`;
}
function commandTarget(argv) {   // the build target a compiler command asks for (--target=..., or cosmocc), or the one chosen under Build for
  const name = argv[0].replace(/^.*\//, '');
  let triple = '';
  for (let i = 1; i < argv.length; ++i) {
    if (argv[i].startsWith('--target=')) triple = argv[i].slice(9);
    else if (argv[i] === '-target' || argv[i] === '--target') triple = argv[i + 1] || '';
  }
  const chosen = currentTarget();
  if (/cosmo/.test(name) || /cosmo/.test(triple)) return TARGETS.find(t => t.id === (chosen.os === 'cosmo' ? chosen.id : 'cosmo-fat'));
  if (!triple) return chosen;
  if (/^wasm/.test(triple)) return TARGETS.find(t => t.id === 'wasi');
  const arch = (MAKE_ARCH.find(([re]) => re.test(triple)) || [])[1];
  if (!arch) return null;
  const id = /w64|mingw|windows/.test(triple) ? `windows-${arch}`
           : /apple|darwin|macos/.test(triple) ? `macos-${arch === 'aarch64' ? 'arm64' : arch}`
           : /musl/.test(triple) ? `linux-${arch}`
           : /linux/.test(triple) ? `glibc-${arch}` : '';
  return TARGETS.find(t => t.id === id) || null;
}
const makeHost = {
  triple(argv) {
    const t = commandTarget(argv);
    if (/cosmo/.test(argv[0])) return 'x86_64-unknown-cosmo';
    const given = argv.find(a => a.startsWith('--target='));
    return given ? given.slice(9) : (t || currentTarget()).triple;
  },
  async compile(argv, ctx) {
    const target = commandTarget(argv);
    if (!target) return {status: 1, stdout: '', stderr: `${argv[0]}: the target of this command is not one this page can build for\n`};
    if (argv.some(a => /^-(S|E)$/.test(a))) return {status: 1, stdout: '', stderr: `${argv[0]}: -S and -E are not supported\n`};
    const compileOnly = argv.includes('-c');
    const at = n => { const out = []; for (const part of (ctx.cwd ? `${ctx.cwd}/${n}` : n).split('/')) { if (part === '..') out.pop(); else if (part && part !== '.') out.push(part); } return out.join('/'); };   // make -C dir: the command's paths are relative to dir
    const inputs = [];
    for (let i = 1; i < argv.length; ++i) {
      const a = argv[i];
      if (a === '-o' || a === '-MF' || a === '-MT' || a === '-MQ' || a === '-include' || a === '-isystem' || a === '-I' || a === '-L' || a === '-T' || a === '-x' || a === '-target' || a === '--target') { ++i; continue; }
      if (a.startsWith('-')) continue;
      inputs.push(a);
    }
    const sources = inputs.filter(a => SOURCE_EXTS.has(extOf(a)));
    const prebuilt = [];   // .o and .a files made by earlier steps of the Makefile (an .a is the list of objects that ar was given)
    const fsBytes = n => ctx.files.bytes ? ctx.files.bytes(n) : null;
    for (const a of inputs) {
      if (/\.o$/.test(a)) prebuilt.push(a);
      else if (/\.a$/.test(a) && !/libSDL3\.a$/.test(a)) {
        const text = ctx.files.exists(a) ? ctx.files.read(a) : '';
        if (!text.startsWith('!<wasm-clang-ar>\n')) return {status: 1, stdout: '', stderr: `${argv[0]}: error: ${a}: not an archive made by this page's ar\n`};
        prebuilt.push(...text.slice(17).split('\n').filter(Boolean));
      }
    }
    for (const s of sources) if (!vfs.has(at(s))) return {status: 1, stdout: '', stderr: `${argv[0]}: error: no such file: '${s}'\n`};
    for (const o of prebuilt) if (!ctx.files.exists(o)) return {status: 1, stdout: '', stderr: `${argv[0]}: error: no such file: '${o}'\n`};
    if (!sources.length && !prebuilt.length) return {status: 1, stdout: '', stderr: `${argv[0]}: error: no input files\n`};
    const staticLink = target.id === 'wasi' || argv.some(a => a === '-static' || /Bstatic/.test(a) || /libSDL3\.a$/.test(a));
    const oIndex = argv.indexOf('-o');
    const out = oIndex > 0 ? argv[oIndex + 1] : '';
    const listed = new Set(sources.map(at));
    const files = projectFiles().map(f => SOURCE_EXTS.has(extOf(f.path)) ? {...f, build: listed.has(f.path)} : (/\.(o|a)$/.test(f.path) ? {...f, build: false} : f));
    const known = new Set(files.map(f => f.path));
    for (const n of ctx.files.list()) {   // headers and sources a step of the Makefile wrote (a generator's output)
      const full = at(n);
      if (known.has(full) || !/\.(h|hh|hpp|hxx|inc|inl|def|c|cc|cpp|cxx|txt|dat|json)$/i.test(n)) continue;
      const b = ctx.files.bytes(n); if (!b) continue;
      files.push({path: full, bytes: (typeof b === 'string' ? new TextEncoder().encode(b) : b).slice().buffer, build: listed.has(full)});
    }
    const stage = new Map();   // objects made by make in this run, put in the project copy that is sent for the build
    for (const o of [...new Set(prebuilt)]) {
      const bytes = fsBytes(o);
      if (!bytes || typeof bytes === 'string') return {status: 1, stdout: '', stderr: `${argv[0]}: error: ${o}: not an object file made here\n`};
      const name = `.make-objects/${at(o)}`;
      stage.set(name, true);
      files.push({path: name, bytes: bytes.slice().buffer, build: true});
    }
    // -I, -D, -O, -std= and the like on the command line are added to the Compiler tab's options (-I of a folder outside the project is dropped).
    const flags = [];
    for (let i = 1; i < argv.length; ++i) {
      const a = argv[i];
      if (a === '-I' || a === '-D' || a === '-U' || a === '-include') { if (argv[i + 1] !== undefined) if (a === '-I') flags.push('-I' + at(argv[i + 1])); else flags.push(a, argv[i + 1]); ++i; continue; }
      if (/^-I\//.test(a) || /^-Wl,/.test(a) || /^-(MF|MT|MQ)$/.test(a)) { if (/^-(MF|MT|MQ)$/.test(a)) ++i; continue; }
      if (/^-(I|D|U|O|std=|W[a-z]|f[a-z]|g$)/.test(a) && a !== '-framework' && !/^-f(use-ld|lto|no-lto)/.test(a) && !/^-W[pal],/.test(a) && !/^-(MD|MMD)$/.test(a) && !/^-f(PIC|pic|PIE|pie|no-stack-protector|stack-protector(-strong|-all)?|no-common|common|visibility=.*)$/.test(a)) flags.push(/^-I./.test(a) ? '-I' + at(a.slice(2)) : a);
    }
    const extras = linkerExtras();
    setStatus(`make: ${compileOnly ? 'compiling' : 'building'} for ${target.label}…`);
    const result = await request({id: 'project', target: target.id, files, exceptions: exceptionsMode(), wasm3: wasm3List(), warn: warnFlags(), compileOnly,
                                  sdlDynamic: !staticLink, ...extras, compilerFlags: `${extras.compilerFlags || ''} ${flags.map(f => /[\s"'\\]/.test(f) ? "'" + f.replace(/'/g, `'\\''`) + "'" : f).join(' ')}`.trim(), run: false});
    if (!result.ok) return {status: 1, stdout: '', stderr: (diagnostics(result.log) || result.message) + '\n'};
    if (compileOnly) {
      // an object for each source, named as -o says (one source) or after the source
      for (const s of sources) {
        const flat = at(s).replace(/[^A-Za-z0-9_./-]/gu, c => '_u' + c.codePointAt(0).toString(16) + '_').replace(/\//g, '__');
        const made = result.files.find(f => f.name === `${flat.replace(/\.[^.]*$/, '')}.o`) || result.files.find(f => f.name === `${s.replace(/\.[^.]*$/, '').split('/').pop()}.o`);
        if (!made) return {status: 1, stdout: '', stderr: `${argv[0]}: error: no object came back for ${s}\n`};
        ctx.files.write(sources.length === 1 && out ? out : s.replace(/\.[^.]*$/, '.o'), new Uint8Array(made.bytes));
      }
      return {status: 0, stdout: '', stderr: ''};
    }
    const primary = result.files.find(f => f.primary) || result.files[result.files.length - 1];
    if (out && out !== primary.name) primary.name = out;
    for (const f of result.files) if (!/\.o$/.test(f.name)) ctx.files.write(f.name, new Uint8Array(f.bytes));
    showBuildResult(result, target);
    makeProducts.push(...result.files.filter(f => !/\.o$/.test(f.name)).map(f => ({name: f.name, bytes: new Uint8Array(f.bytes)})));
    return {status: 0, stdout: '', stderr: ''};
  },
};
makeHost.exec = async (argv, ctx) => {   // a WebAssembly program made by an earlier step of the Makefile
  const name = argv[0].replace(/^\.\//, '');
  const all = ctx.files.list();
  const files = [];
  for (const n of all) { const b = ctx.files.bytes(n); if (b && typeof b !== 'string' && n !== name) files.push({path: n, bytes: b.slice().buffer}); else if (typeof b === 'string') files.push({path: n, bytes: new TextEncoder().encode(b).buffer}); }
  const wasm = ctx.files.bytes(name).slice().buffer;
  setStatus(`make: running ${argv.join(' ')}…`);
  const result = await request({id: 'exec', wasm, args: [name.split('/').pop(), ...argv.slice(1)], files, wanted: ctx.wanted || [], stdin: ctx.stdin || ''});
  if (!result.ok) return {status: 1, stdout: '', stderr: `${argv[0]}: ${result.message}\n`};
  for (const f of result.files) if (!all.includes(f.name) || true) ctx.files.write(f.name, new Uint8Array(f.bytes));
  return {status: result.exitCode, stdout: result.output, stderr: ''};
};
let makeProducts = [];
async function runMake() {
  if ($('run').disabled) return;
  flushEditor();
  showTab('make');
  const argLine = $('makeArgs').value;
  try { localStorage.setItem('playground-makeargs', argLine); } catch (e) {}
  const args = [];
  for (const m of argLine.matchAll(/((?:[^\s"']+|"[^"]*"|'[^']*')+)/g)) args.push(m[1].replace(/"([^"]*)"|'([^']*)'/g, (_, a, b) => a !== undefined ? a : b));
  const store = new Map([...vfs].map(([path, f]) => [path, f.bytes]));
  const text = b => typeof b === 'string' ? b : new TextDecoder().decode(b);
  const files = {
    exists: n => store.has(n) || [...store.keys()].some(k => k.startsWith(n + '/')),
    read: n => text(store.get(n)), bytes: n => store.get(n), write: (n, c) => store.set(n, c), remove: n => store.delete(n), list: () => [...store.keys()],
  };
  const out = $('makeOut');
  out.textContent = ''; out.classList.remove('failed'); $('makeFiles').textContent = '';
  makeProducts = [];
  const add = s => { out.textContent += s; };
  add(`$ make ${argLine}\n`);
  setBusy(true, 'Running make…');
  let status;
  try {
    status = await Make.run({files, host: makeHost, args, out: add, err: add, defaultCC: defaultCompiler(currentTarget())});
  } catch (e) { add(`make: ${e.message}\n`); status = 2; }
  setBusy(false);
  out.classList.toggle('failed', status !== 0);
  for (const f of makeProducts) {
    const link = document.createElement('a');
    link.className = 'download'; link.textContent = f.name; link.download = f.name;
    link.href = URL.createObjectURL(new Blob([f.bytes], {type: 'application/octet-stream'}));
    $('makeFiles').append(link);
  }
  if (makeProducts.length > 1) $('makeFiles').append(downloadAllLink(makeProducts, 'make-output.zip'));
  setStatus(status === 0 ? 'make finished.' : 'make failed.');
}
$('makeRun').addEventListener('click', runMake);
$('makeArgs').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); runMake(); } });
try { $('makeArgs').value = localStorage.getItem('playground-makeargs') || ''; } catch (e) {}
document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'm') { e.preventDefault(); runMake(); } });


// ---- VS Code style chrome: menus, command palette, panels, status bar ----------------------------

const isMac = /Mac|iPhone|iPad/.test(navigator.platform || '');
const MOD = isMac ? '⌘' : 'Ctrl+';

let lastMenuPos = {x: 200, y: 200};
function showMenu(x, y, items) {
  lastMenuPos = {x, y};
  const menu = $('ctxMenu');
  menu.textContent = '';
  for (const item of items) {
    if (item === '-') { const sep = document.createElement('div'); sep.className = 'mi-sep'; menu.append(sep); continue; }
    if (item.heading) { const h = document.createElement('div'); h.className = 'mi-heading'; h.textContent = item.label; menu.append(h); continue; }
    const row = document.createElement('div');
    row.className = 'mi' + (item.disabled ? ' disabled' : '');
    row.setAttribute('role', 'menuitem');
    const label = document.createElement('span');
    label.textContent = item.label;
    row.append(label);
    if (item.key) { const k = document.createElement('span'); k.className = 'key'; k.textContent = item.key; row.append(k); }
    row.addEventListener('click', () => { hideMenu(); item.run(); });
    menu.append(row);
  }
  menu.hidden = false;
  menu.style.left = `${Math.max(0, Math.min(x, innerWidth - menu.offsetWidth - 4))}px`;
  menu.style.top = `${Math.max(0, Math.min(y, innerHeight - menu.offsetHeight - 4))}px`;
}
function hideMenu() {
  $('ctxMenu').hidden = true;
  for (const b of document.querySelectorAll('#menubar button.open')) b.classList.remove('open');
}
document.addEventListener('pointerdown', event => {
  if (!event.target.closest('#ctxMenu') && !event.target.closest('#menubar')) hideMenu();
}, true);
window.addEventListener('blur', hideMenu);

// Side bar, panel and activity bar.
function phoneLayout() { return !!window.matchMedia && matchMedia('(max-width: 760px)').matches; }
function syncBackdrop() { $('sideBackdrop').hidden = !(phoneLayout() && !$('filesPanel').classList.contains('hidden')); }
function showSidebar() {
  $('filesPanel').classList.remove('hidden');
  $('splitV').hidden = false;
  $('abExplorer').classList.add('active');
  syncBackdrop();
}
function toggleSidebar() {
  const hide = !$('filesPanel').classList.contains('hidden');
  $('filesPanel').classList.toggle('hidden', hide);
  $('splitV').hidden = hide;
  $('abExplorer').classList.toggle('active', !hide);
  syncBackdrop();
}
// On a phone the side bar starts closed (it covers the editor when open), and picking a file or tapping outside it closes it again.
if (phoneLayout()) { $('filesPanel').classList.add('hidden'); $('splitV').hidden = true; $('abExplorer').classList.remove('active'); }
$('sideBackdrop').addEventListener('click', toggleSidebar);
window.addEventListener('resize', syncBackdrop);
// The Run and Build options are in sections that can be folded; which are open is remembered.
const SECTION_KEY = 'playground-sections';
function openSectionOf(element) {
  for (let d = element && element.closest && element.closest('details.rsec'); d; d = d.parentElement && d.parentElement.closest('details.rsec')) d.open = true;
}
(function foldableSections() {
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(SECTION_KEY) || '{}'); } catch (e) {}
  for (const d of document.querySelectorAll('details.rsec')) {
    if (d.id in saved) d.open = !!saved[d.id];
    d.addEventListener('toggle', () => {
      const now = {};
      for (const x of document.querySelectorAll('details.rsec')) now[x.id] = x.open;
      try { localStorage.setItem(SECTION_KEY, JSON.stringify(now)); } catch (e) {}
    });
  }
})();
function showPanel() { $('bottom').classList.remove('hidden'); $('splitH').classList.remove('hidden'); }
function togglePanel() {
  const hide = !$('bottom').classList.contains('hidden');
  $('bottom').classList.toggle('hidden', hide);
  $('splitH').classList.toggle('hidden', hide);
}
function focusExplorer() { showSidebar(); $('fileList').focus(); }
function focusRunView() { showSidebar(); openSectionOf($('target')); $('target').focus(); }
$('abExplorer').addEventListener('click', toggleSidebar);
$('panelClose').addEventListener('click', togglePanel);
$('commandCenter').addEventListener('click', () => openPalette('files'));
$('sbProblems').addEventListener('click', () => { showPanel(); showTab('problems'); });
$('sbTarget').addEventListener('click', focusRunView);

// ---- Problems -------------------------------------------------------------------------------------

let problems = [];  // {path, line, column, severity, message}
function renderProblems() {
  const list = $('problems');
  list.textContent = '';
  const rank = {error: 0, warning: 1, note: 2};
  const sorted = [...problems].sort((a, b) => rank[a.severity] - rank[b.severity] ||
      a.path.localeCompare(b.path) || a.line - b.line);
  for (const p of sorted) {
    const li = document.createElement('li');
    li.dataset.path = p.path;
    const sev = document.createElement('span');
    sev.className = `sev ${p.severity}`;
    sev.textContent = {error: '⊗', warning: '⚠', note: 'ⓘ'}[p.severity];
    const msg = document.createElement('span');
    msg.className = 'msg';
    msg.textContent = p.message;
    const src = document.createElement('span');
    src.className = 'src';
    src.textContent = 'clang';
    const loc = document.createElement('span');
    loc.className = 'loc';
    loc.textContent = `${p.path} [Ln ${p.line}, Col ${p.column}]`;
    li.append(sev, msg, src, loc);
    li.addEventListener('click', () => revealAt(p.path, p.line, p.column));
    list.append(li);
  }
  const errors = problems.filter(p => p.severity === 'error').length;
  const warnings = problems.filter(p => p.severity === 'warning').length;
  $('noProblems').hidden = problems.length > 0;
  $('sbErrors').textContent = `⊗ ${errors}`;
  $('sbWarnings').textContent = `⚠ ${warnings}`;
  const badge = $('problemBadge');
  badge.hidden = problems.length === 0;
  badge.textContent = String(problems.length);
  badge.classList.toggle('err', errors > 0);
}
function revealAt(path, line, column) {
  if (!vfs.has(path)) return;
  if (active !== path) openFile(path);
  if (monacoState === 'ready') {
    monacoEditor.setPosition({lineNumber: line, column});
    monacoEditor.revealPositionInCenter({lineNumber: line, column});
    monacoEditor.focus();
  }
}

// ---- Status bar, breadcrumbs -----------------------------------------------------------------------

const LANG_NAMES = {c: 'C', cpp: 'C++', json: 'JSON', markdown: 'Markdown', plaintext: 'Plain Text'};
function updateCursorStatus() {
  if (!monacoEditor || !monacoEditor.getModel()) { $('sbPos').textContent = ''; return; }
  const pos = monacoEditor.getPosition();
  const sel = monacoEditor.getSelection();
  const chars = sel && !sel.isEmpty() ? monacoEditor.getModel().getValueInRange(sel).length : 0;
  $('sbPos').textContent = `Ln ${pos.lineNumber}, Col ${pos.column}${chars ? ` (${chars} selected)` : ''}`;
}
// The function the cursor is in, found by looking up for a definition at column 0.
function symbolAt(line) {
  const model = active && models.get(active);
  if (!model || monacoState !== 'ready') return '';
  if ($('codeHelp').checked && active && isCode(active)) {   // (the scanner of cppservice.js knows the functions, classes and namespaces)
    const inside = helpIndex(active).symbols.filter(x => !x.decl && x.endLine >= line && x.line <= line && [2, 4, 5, 8, 9, 11, 22].includes(x.kind));
    const deepest = inside.sort((p, q) => q.line - p.line || p.endLine - q.endLine)[0];
    return deepest ? deepest.qualified : '';
  }
  const lang = languageOf(active);
  if (lang !== 'c' && lang !== 'cpp') return '';
  for (let l = Math.min(line, model.getLineCount()), steps = 0; l >= 1 && steps < 3000; --l, ++steps) {
    const text = model.getLineContent(l);
    if (/^\}/.test(text) && l < line) return '';
    if (/^(?:struct|class|enum|namespace)\s+(\w+)/.test(text) && !text.trimEnd().endsWith(';')) return text.match(/^(?:struct|class|enum|namespace)\s+(\w+)/)[1];
    if (!/^[A-Za-z_]/.test(text) || /^(?:if|for|while|switch|return|else|do|typedef|using|extern\s+"C"\s*;)\b/.test(text)) continue;
    if (text.includes('(') && !text.trimEnd().endsWith(';')) {
      const m = text.match(/([A-Za-z_~][\w:]*)\s*\(/);
      if (m) return m[1];
    }
  }
  return '';
}
function updateBreadcrumbs() {
  const bar = $('breadcrumbs');
  bar.textContent = '';
  if (!active) return;
  const parts = active.split('/');
  const add = (text, className, handler) => {
    if (bar.childNodes.length) { const s = document.createElement('span'); s.className = 'sepc'; s.textContent = '›'; bar.append(s); }
    const el = document.createElement('span');
    el.className = `crumb ${className}`;
    el.textContent = text;
    if (handler) el.addEventListener('click', handler);
    bar.append(el);
  };
  parts.forEach((part, i) => {
    const path = parts.slice(0, i + 1).join('/');
    add(part, i === parts.length - 1 ? 'file' : 'dir', () => {
      if (i < parts.length - 1) { selected = path; collapsed.delete(path); focusExplorer(); renderFiles(); }
    });
  });
  if (monacoState === 'ready' && monacoEditor.getPosition()) {
    const symbol = symbolAt(monacoEditor.getPosition().lineNumber);
    if (symbol) add(`ƒ ${symbol}`, 'symbol', () => monacoEditor.focus());
  }
}
function updateLangStatus() {
  $('sbLang').textContent = active ? LANG_NAMES[languageOf(active)] || 'Plain Text' : '';
  $('sbLang').hidden = !active;
  $('projectName').textContent = active ? `${active} — wasm-clang` : 'Search files and commands';
}
function updateTargetStatus() {
  const t = currentTarget();
  if (t) $('sbTarget').textContent = t.triple;
}
function updateWasmStatus() {
  const parts = [];
  parts.push($('wasm3').checked ? 'Wasm 3.0' : 'Wasm (compat)');
  if ($('exceptions').checked) parts.push('exceptions');
  $('sbWasm').textContent = parts.join(' · ');
}
$('wasm3').addEventListener('change', updateWasmStatus);
$('exceptions').addEventListener('change', updateWasmStatus);

// A readable report of what this browser can do, for the Output panel.
function showCapabilities() {
  const yes = v => v ? 'yes' : 'NO';
  const lines = [
    'Browser capabilities for wasm-clang', '',
    `User agent: ${navigator.userAgent}`, '',
    'C++ exceptions (WebAssembly exception handling, exnref encoding):',
    `  module with try_table/throw validates:  ${yes(exnrefProbe.validates)}`,
    `  module instantiates:                    ${yes(exnrefProbe.instantiates)}`,
    `  throw is caught by try_table:           ${yes(exnrefProbe.catches)}`,
    ...(exnrefProbe.error ? [`  error: ${exnrefProbe.error}`] : []),
    `  => the "C++ exceptions" option is ${exnrefSupported() ? 'available' : 'hidden'}`, '',
    `WebAssembly 3.0 code features usable for programs: ${wasm3Supported.join(', ') || 'none'}`,
    `OffscreenCanvas (graphics from the worker): ${yes(!!HTMLCanvasElement.prototype.transferControlToOffscreen)}`,
    `Data Saver: ${saveDataState()}`,
  ];
  outputStarted = true;
  $('output').classList.remove('failed');
  $('output').textContent = lines.join('\n');
  showPanel();
  showTab('output');
}

// ---- Command palette ----------------------------------------------------------------------------------

function commandList() {
  const list = [
    {label: 'Run Program', key: `${MOD}Enter`, run: () => run()},
    {label: 'Stop Program', run: () => { if (!$('stop').hidden) $('stop').click(); }},
    {label: 'Pause Program', key: 'F6', run: () => pauseProgram()},
    {label: 'Continue (after a Pause or a Breakpoint)', key: 'F5', run: () => resumeProgram()},
    {label: 'Toggle Breakpoint', key: 'F9', run: () => toggleBreakpointAtCursor()},
    {label: 'Remove All Breakpoints', run: () => clearBreakpoints()},
    {label: 'Build for the Chosen System', key: `${MOD}Shift+B`, run: () => build()},
    {label: 'Run make', key: `${MOD}Shift+M`, run: () => runMake()},
    {label: 'Check Code (Lint)', run: () => lint()},
    {label: 'Format Document', key: 'Shift+Alt+F', run: () => formatActive()},
    {label: 'View: Linker Options', run: () => { showPanel(); showTab('linker'); }},
    {label: 'Convert Image to…', run: () => { const t = [selected, active].find(f => f && vfs.has(f) && IMAGE_EDITOR_EXTS.has(extOf(f).toLowerCase())); if (t) convertMenu(t, innerWidth / 2 - 100, 120); else setStatus('Select an image file in the Explorer first.'); }},
    {label: 'View: Decompile (Ghidra)', run: () => { showPanel(); showTab('decompile'); }},
    {label: 'View: Compiler Options', run: () => { showPanel(); showTab('compiler'); }},
    {label: 'New File', run: () => startNew('file')},
    {label: 'New Folder', run: () => startNew('folder')},
    {label: 'Upload Files…', run: () => $('uploadInput').click()},
    {label: 'Upload Folder…', run: () => $('uploadDirInput').click()},
    {label: 'Download All Files (.tar)', run: () => downloadBytes('project.tar', tarOf(''))},
    {label: 'Go to File…', key: `${MOD}P`, run: () => openPalette('files')},
    {label: 'Rename Selected File or Folder', key: 'F2', run: () => { const t = selected || active; if (t) { focusExplorer(); startRename(t); } }},
    {label: 'View: Toggle Side Bar', key: `${MOD}B`, run: toggleSidebar},
    {label: 'View: Toggle Panel', key: `${MOD}J`, run: togglePanel},
    {label: 'View: Show Explorer', key: `${MOD}Shift+E`, run: focusExplorer},
    {label: 'View: Show Run and Build', key: `${MOD}Shift+D`, run: focusRunView},
    {label: 'View: Problems', key: `${MOD}Shift+M`, run: () => { showPanel(); showTab('problems'); }},
    {label: 'View: Output', run: () => { showPanel(); showTab('output'); }},
    {label: 'View: Canvas', run: () => { showPanel(); showTab('canvas'); }},
    {label: 'View: Build Results', run: () => { showPanel(); showTab('build'); }},
    {label: 'Preferences: Toggle Light/Dark Theme', run: () => $('themeBtn').click()},
    {label: 'Toggle WebAssembly 3.0 Features', run: () => { if (!$('wasm3').disabled) { $('wasm3').click(); } }},
    {label: 'Show Browser Capabilities (WebAssembly features)', run: () => showCapabilities()},
  ];
  if (exnrefSupported()) list.push({label: 'Toggle C++ Exceptions', run: () => $('exceptions').click()});
  if (monacoState === 'ready') {
    list.push({label: 'Go to Line…', key: `${MOD}G`, run: () => { monacoEditor.focus(); monacoEditor.trigger('palette', 'editor.action.gotoLine'); }},
              {label: 'Find in File', key: `${MOD}F`, run: () => { monacoEditor.focus(); monacoEditor.trigger('palette', 'actions.find'); }},
              {label: 'Replace in File', key: `${MOD}H`, run: () => { monacoEditor.focus(); monacoEditor.trigger('palette', 'editor.action.startFindReplace'); }},
              {label: 'Fold All', run: () => { monacoEditor.focus(); monacoEditor.trigger('palette', 'editor.foldAll'); }},
              {label: 'Unfold All', run: () => { monacoEditor.focus(); monacoEditor.trigger('palette', 'editor.unfoldAll'); }},
              {label: 'Toggle Minimap', run: () => {
                const on = monacoEditor.getOption(monacoApi.editor.EditorOption.minimap).enabled;
                monacoEditor.updateOptions({minimap: {enabled: !on}});
              }},
              {label: 'Toggle Word Wrap', key: 'Alt+Z', run: () => {
                const on = monacoEditor.getOption(monacoApi.editor.EditorOption.wordWrap) !== 'off';
                monacoEditor.updateOptions({wordWrap: on ? 'off' : 'on'});
              }},
              {label: 'Zoom In', run: () => setFontSize('editor', fontSize('editor') + 1)},
              {label: 'Zoom Out', run: () => setFontSize('editor', fontSize('editor') - 1)});
  }
  for (const name of [...Object.keys(SAMPLES), ...Object.keys(LAZY_SAMPLES)]) {
    list.push({label: `Load Sample: ${name}`, run: () => {
      if (vfs.size && !confirm('Replace the files in your project with this sample?')) return;
      loadSample(name);
    }});
  }
  for (const t of TARGETS) {
    list.push({label: `Build Target: ${t.label}`, detail: t.triple, run: () => { $('target').value = t.id; $('target').dispatchEvent(new Event('change')); }});
  }
  return list;
}

let paletteMode = 'commands';
let paletteItems = [];
let paletteHot = 0;
// A simple fuzzy match: all letters in order; returns null or positions to highlight.
function fuzzy(query, text) {
  if (!query) return [];
  const lower = text.toLowerCase();
  const q = query.toLowerCase();
  const sub = lower.indexOf(q);
  if (sub >= 0) return Array.from({length: q.length}, (_, i) => sub + i);
  const positions = [];
  let at = 0;
  for (const ch of q) {
    const found = lower.indexOf(ch, at);
    if (found < 0) return null;
    positions.push(found);
    at = found + 1;
  }
  return positions;
}
function highlight(el, text, positions) {
  el.textContent = '';
  const set = new Set(positions);
  let run = '', marked = false;
  const flush = () => {
    if (!run) return;
    if (marked) { const m = document.createElement('mark'); m.textContent = run; el.append(m); } else el.append(run);
    run = '';
  };
  for (let i = 0; i < text.length; ++i) {
    const m = set.has(i);
    if (m !== marked) { flush(); marked = m; }
    run += text[i];
  }
  flush();
}
function renderPalette() {
  let query = $('paletteInput').value;
  let mode = paletteMode;
  if (mode === 'files' && query.startsWith('>')) { mode = 'commands'; query = query.slice(1); }
  query = query.trim();
  const source = mode === 'files'
      ? [...vfs.keys()].sort().map(path => ({label: baseName(path), detail: dirOf(path), path, run: () => { selected = path; openFile(path); }}))
      : commandList();
  paletteItems = [];
  for (const item of source) {
    const text = mode === 'files' ? item.path : item.label;
    const positions = fuzzy(query, text);
    if (positions) paletteItems.push({...item, positions, text});
  }
  // Matches in one piece ("fold" in "Fold All") come before scattered ones.
  const contiguous = item => item.positions.every((pos, i) => i === 0 || pos === item.positions[i - 1] + 1);
  if (query) paletteItems.sort((x, y) => contiguous(y) - contiguous(x));
  paletteHot = Math.min(paletteHot, Math.max(0, paletteItems.length - 1));
  const list = $('paletteList');
  list.textContent = '';
  if (!paletteItems.length) {
    const empty = document.createElement('li');
    empty.className = 'empty';
    empty.textContent = mode === 'files' ? 'No matching files' : 'No matching commands';
    list.append(empty);
    return;
  }
  paletteItems.forEach((item, i) => {
    const li = document.createElement('li');
    li.setAttribute('role', 'option');
    if (i === paletteHot) li.classList.add('hot');
    const label = document.createElement('span');
    label.className = 'label';
    if (mode === 'files') highlight(label, item.label, fuzzy(query, item.label) || []);
    else highlight(label, item.label, item.positions);
    li.append(label);
    if (item.detail) { const d = document.createElement('span'); d.className = 'detail'; d.textContent = item.detail; li.append(d); }
    if (item.key) { const k = document.createElement('span'); k.className = 'key'; k.textContent = item.key; li.append(k); }
    li.addEventListener('click', () => acceptPalette(i));
    li.addEventListener('mousemove', () => { if (paletteHot !== i) { paletteHot = i; markHot(); } });
    list.append(li);
  });
  const hot = list.querySelector('.hot');
  if (hot) hot.scrollIntoView({block: 'nearest'});
}
function markHot() {
  [...$('paletteList').children].forEach((li, i) => li.classList.toggle('hot', i === paletteHot));
  const hot = $('paletteList').querySelector('.hot');
  if (hot) hot.scrollIntoView({block: 'nearest'});
}
function openPalette(mode) {
  hideMenu();
  paletteMode = mode;
  paletteHot = 0;
  $('palette').hidden = false;
  $('paletteInput').value = '';
  $('paletteInput').placeholder = mode === 'files' ? 'Go to file (type > for commands)' : 'Type the name of a command';
  renderPalette();
  $('paletteInput').focus();
}
function closePalette() {
  if ($('palette').hidden) return;
  $('palette').hidden = true;
  if (monacoState === 'ready' && active) monacoEditor.focus();
}
function acceptPalette(i = paletteHot) {
  const item = paletteItems[i];
  closePalette();
  if (item) item.run();
}
$('paletteInput').addEventListener('input', () => { paletteHot = 0; renderPalette(); });
$('paletteInput').addEventListener('keydown', event => {
  if (event.key === 'ArrowDown') { event.preventDefault(); paletteHot = (paletteHot + 1) % Math.max(1, paletteItems.length); markHot(); }
  else if (event.key === 'ArrowUp') { event.preventDefault(); paletteHot = (paletteHot - 1 + paletteItems.length) % Math.max(1, paletteItems.length); markHot(); }
  else if (event.key === 'Enter') { event.preventDefault(); acceptPalette(); }
  else if (event.key === 'Escape') { event.preventDefault(); closePalette(); }
});
$('palette').addEventListener('pointerdown', event => { if (event.target === $('palette')) closePalette(); });

// ---- Dialogs: Help > About and Settings > Fonts --------------------------------------------------------

function showDialog(title, body) {
  $('dialogTitle').textContent = title;
  $('dialogBody').replaceChildren(...body);
  $('dialog').hidden = false;
  ([...$('dialogBody').querySelectorAll('select, input, button')].find(e => e.checkVisibility()) || $('dialogClose')).focus();
}
function closeDialog() {
  if ($('dialog').hidden) return;
  $('dialog').hidden = true;
  if (monacoState === 'ready') monacoEditor.focus();
}
$('dialogClose').addEventListener('click', closeDialog);
$('dialog').addEventListener('pointerdown', event => { if (event.target === $('dialog')) closeDialog(); });
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !$('dialog').hidden) { event.preventDefault(); event.stopPropagation(); closeDialog(); }
}, true);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };

function showAbout() {
  showDialog('About', [
    el('p', {className: 'version'}, `wasm-clang playground ${typeof SITE_VERSION === 'string' ? SITE_VERSION : '(unknown version)'}${typeof EXPERIMENTAL_TARGETS !== 'undefined' ? ' (experimental build)' : ''}`),
    el('p', {}, 'C and C++ in the browser: clang and lld compiled to WebAssembly, with programs built for WebAssembly, Linux, Windows, macOS, DOS and Cosmopolitan.'),
    el('p', {className: 'note'}, navigator.serviceWorker && navigator.serviceWorker.controller ? 'Works offline (installed by the service worker).' : 'Not cached for offline use yet.'),
  ]);
}

// Font sizes of the parts of the page, in CSS pixels. Only the sizes the user changed are stored and applied (as rules after the
// page's own), so the phone layout keeps its own larger sizes for the rest.
const FONT_PARTS = [
  {id: 'editor', label: 'Editor', def: 14, min: 6, max: 40},
  {id: 'output', label: 'Output, decompiler and command panels', def: 12.5, min: 6, max: 32,
   css: v => `pre.output, .plain, .optrow textarea, .optrow select, .makebar input { font-size: ${v}px !important; }`},
  {id: 'problems', label: 'Problems list', def: 13, min: 6, max: 32, css: v => `#problems li { font-size: ${v}px !important; }`},
  {id: 'files', label: 'Explorer (file list)', def: 13, min: 6, max: 32,
   css: v => `#fileList li { font-size: ${v}px !important; height: ${Math.round(v * 1.7)}px !important; }`},
  {id: 'side', label: 'Run and Build settings (side bar)', def: 13, min: 6, max: 32,
   css: v => `.rsec-body, .rsec-body label, .rsec-body button, .rsec-body select, .rsec-body input { font-size: ${v}px !important; }`},
  {id: 'tabs', label: 'Editor tabs and breadcrumbs', def: 13, min: 6, max: 32,
   css: v => `#tabbar .tabfile { font-size: ${v}px !important; } #breadcrumbs { font-size: ${Math.max(6, v - 1)}px !important; }`},
  {id: 'menus', label: 'Menus and command palette', def: 13, min: 6, max: 32,
   css: v => `.mi, #paletteInput, #paletteList li .label { font-size: ${v}px !important; }`},
  {id: 'status', label: 'Status bar', def: 12, min: 6, max: 24,
   css: v => `#statusbar, #statusbar .sb, #statusbar .sb-text { font-size: ${v}px !important; }`},
];
let fontSizes = {};
try { fontSizes = JSON.parse(localStorage.getItem('playground-fonts') || '{}') || {}; } catch (e) {}
function fontSize(id) { const part = FONT_PARTS.find(p => p.id === id); return Number(fontSizes[id]) || part.def; }
function applyFontSizes() {
  let style = $('userFonts');
  if (!style) { style = el('style', {id: 'userFonts'}); document.head.append(style); }
  style.textContent = FONT_PARTS.filter(p => p.css && fontSizes[p.id]).map(p => p.css(fontSizes[p.id])).join('\n') +
      (fontSizes.editor ? `\n#fallback { font-size: ${fontSizes.editor}px !important; }` : '');
  if (monacoState === 'ready' && monacoEditor.getOption(monacoApi.editor.EditorOption.fontSize) !== fontSize('editor'))
    monacoEditor.updateOptions({fontSize: fontSize('editor')});
}
function setFontSize(id, value) {
  const part = FONT_PARTS.find(p => p.id === id);
  const v = Math.min(part.max, Math.max(part.min, Math.round(Number(value) * 2) / 2));
  if (!Number.isFinite(v) || v === part.def) delete fontSizes[id]; else fontSizes[id] = v;
  try { localStorage.setItem('playground-fonts', JSON.stringify(fontSizes)); } catch (e) {}
  applyFontSizes();
}
applyFontSizes();

// The editor's font: a CSS font-family list (one of the fonts found on this computer, or the user's own list) and ligatures.
const DEFAULT_EDITOR_FONT = "Consolas, 'Courier New', Menlo, monospace";
const EDITOR_FONTS = ['Cascadia Code', 'Cascadia Mono', 'Consolas', 'Courier New', 'DejaVu Sans Mono', 'Fira Code', 'Fira Mono', 'Hack',
  'IBM Plex Mono', 'Inconsolata', 'JetBrains Mono', 'Liberation Mono', 'Menlo', 'Monaco', 'Noto Sans Mono', 'Roboto Mono', 'SF Mono',
  'Source Code Pro', 'Ubuntu Mono'];
let editorFont = {family: DEFAULT_EDITOR_FONT, ligatures: false};
try { Object.assign(editorFont, JSON.parse(localStorage.getItem('playground-editor-font') || '{}')); } catch (e) {}
// Whether a font is installed: text in it is a different width from text in both generic fallbacks.
function fontInstalled(name) {
  const ctx = (fontInstalled.canvas ||= document.createElement('canvas')).getContext('2d');
  const width = font => { ctx.font = `72px ${font}`; return ctx.measureText('mmmmmmmmmmlli10OOwW@#').width; };
  return ['monospace', 'serif', 'sans-serif'].some(generic => width(`"${name}", ${generic}`) !== width(generic));
}
function applyEditorFont() {
  let style = $('userEditorFont');
  if (!style) { style = el('style', {id: 'userEditorFont'}); document.head.append(style); }
  style.textContent = `#fallback { font-family: ${editorFont.family} !important; }`;
  if (monacoState === 'ready') {
    monacoEditor.updateOptions({fontFamily: editorFont.family, fontLigatures: editorFont.ligatures});
    if (document.fonts) document.fonts.ready.then(() => monacoApi.editor.remeasureFonts());
  }
}
function setEditorFont(change) {
  Object.assign(editorFont, change);
  if (!editorFont.family.trim()) editorFont.family = DEFAULT_EDITOR_FONT;
  try {
    if (editorFont.family === DEFAULT_EDITOR_FONT && !editorFont.ligatures) localStorage.removeItem('playground-editor-font');
    else localStorage.setItem('playground-editor-font', JSON.stringify(editorFont));
  } catch (e) {}
  applyEditorFont();
}
applyEditorFont();

function editorFontRows() {
  const fontList = name => `'${name}', monospace`;
  const found = EDITOR_FONTS.filter(fontInstalled);
  const select = el('select', {id: 'font-family'},
      el('option', {value: DEFAULT_EDITOR_FONT}, 'Default (Consolas, Courier New, Menlo)'),
      el('option', {value: 'monospace'}, "The browser's monospace font"),
      ...found.map(name => { const o = el('option', {value: fontList(name)}, name); o.style.fontFamily = fontList(name); return o; }),
      el('option', {value: 'custom'}, 'Other (type a font-family list)…'));
  const custom = el('input', {type: 'text', id: 'font-family-custom', spellcheck: false, placeholder: "'My Font', monospace", className: 'plain'});
  const known = [...select.options].some(o => o.value === editorFont.family && o.value !== 'custom');
  select.value = known ? editorFont.family : 'custom';
  custom.value = known ? '' : editorFont.family;
  custom.hidden = known;
  select.addEventListener('change', () => {
    custom.hidden = select.value !== 'custom';
    if (select.value === 'custom') { custom.value = custom.value || editorFont.family; custom.focus(); }
    else setEditorFont({family: select.value});
  });
  custom.addEventListener('input', () => setEditorFont({family: custom.value}));
  const lig = el('input', {type: 'checkbox', id: 'font-ligatures', checked: editorFont.ligatures});
  lig.addEventListener('change', () => setEditorFont({ligatures: lig.checked}));
  return [
    el('label', {className: 'fontrow wide'}, el('span', {}, 'Editor font'), select),
    custom,
    el('label', {className: 'checkrow'}, lig, el('span', {}, 'Ligatures (fonts that have them: Fira Code, JetBrains Mono, Cascadia Code)')),
    el('p', {className: 'note'}, `Only fonts installed on this computer are listed (${found.length} of ${EDITOR_FONTS.length} known coding fonts found).`),
    el('hr'),
  ];
}

function showFontSettings() {
  const rows = FONT_PARTS.map(part => {
    const input = el('input', {type: 'number', min: part.min, max: part.max, step: 0.5, value: fontSize(part.id), id: 'font-' + part.id});
    const note = el('span', {className: 'px'}, 'px');
    input.addEventListener('input', () => { if (input.value !== '') setFontSize(part.id, input.value); });
    input.addEventListener('change', () => { input.value = fontSize(part.id); });
    return el('label', {className: 'fontrow'}, el('span', {}, part.label), input, note);
  });
  const reset = el('button', {textContent: 'Reset All'});
  reset.addEventListener('click', () => {
    fontSizes = {};
    try { localStorage.removeItem('playground-fonts'); } catch (e) {}
    applyFontSizes();
    for (const part of FONT_PARTS) $('font-' + part.id).value = part.def;
    setEditorFont({family: DEFAULT_EDITOR_FONT, ligatures: false});
    $('font-family').value = DEFAULT_EDITOR_FONT; $('font-family-custom').hidden = true; $('font-ligatures').checked = false;
  });
  const done = el('button', {textContent: 'Done', className: 'primary'});
  done.addEventListener('click', closeDialog);
  showDialog('Fonts', [...editorFontRows(), ...rows, el('p', {className: 'note'}, 'Ctrl + mouse wheel in the editor also changes its size. Fonts and sizes are saved in this browser.'),
                            el('div', {className: 'dialog-actions'}, reset, done)]);
}

// ---- Menu bar -------------------------------------------------------------------------------------------

const MENUS = {
  File: () => [
    {label: 'New File…', run: () => startNew('file')},
    {label: 'New Folder…', run: () => startNew('folder')},
    '-',
    {label: 'Upload Files…', run: () => $('uploadInput').click()},
    {label: 'Upload Folder…', run: () => $('uploadDirInput').click()},
    {label: 'Download All (.tar)', run: () => downloadBytes('project.tar', tarOf(''))},
    '-',
    {label: 'Go to File…', key: `${MOD}P`, run: () => openPalette('files')},
  ],
  View: () => [
    {label: 'Command Palette…', key: `${MOD}Shift+P`, run: () => openPalette('commands')},
    '-',
    {label: 'Explorer', key: `${MOD}Shift+E`, run: focusExplorer},
    {label: 'Run and Build', key: `${MOD}Shift+D`, run: focusRunView},
    {label: 'Problems', key: `${MOD}Shift+M`, run: () => { showPanel(); showTab('problems'); }},
    '-',
    {label: 'Toggle Side Bar', key: `${MOD}B`, run: toggleSidebar},
    {label: 'Toggle Panel', key: `${MOD}J`, run: togglePanel},
    {label: 'Switch Light/Dark Theme', run: () => $('themeBtn').click()},
  ],
  Run: () => [
    {label: 'Run Program', key: `${MOD}Enter`, run: () => run()},
    {label: 'Stop', run: () => { if (!$('stop').hidden) $('stop').click(); }},
    {label: 'Pause', key: 'F6', run: () => pauseProgram()},
    {label: 'Continue', key: 'F5', run: () => resumeProgram()},
    '-',
    {label: 'Toggle Breakpoint', key: 'F9', run: () => toggleBreakpointAtCursor()},
    {label: 'Remove All Breakpoints', run: () => clearBreakpoints()},
    '-',
    {label: 'Build for the Chosen System', key: `${MOD}Shift+B`, run: () => build()},
    {label: 'Run make', key: `${MOD}Shift+M`, run: () => runMake()},
    '-',
    {label: 'Check Code (Lint)', run: () => lint()},
    {label: 'Format Document', key: 'Shift+Alt+F', run: () => formatActive()},
  ],
  Settings: () => [
    {label: 'Fonts…', run: showFontSettings},
    {label: 'Switch Light/Dark Theme', run: () => $('themeBtn').click()},
  ],
  Help: () => [
    {label: 'Keyboard Shortcuts…', run: () => openPalette('commands')},
    '-',
    {label: 'About', run: showAbout},
  ],
};
for (const name of Object.keys(MENUS)) {
  const button = document.createElement('button');
  button.textContent = name;
  const open = () => {
    hideMenu();
    const r = button.getBoundingClientRect();
    button.classList.add('open');
    showMenu(r.left, r.bottom, MENUS[name]());
    button.classList.add('open');
  };
  button.addEventListener('click', () => { if (button.classList.contains('open')) hideMenu(); else open(); });
  button.addEventListener('pointerenter', () => { if (document.querySelector('#menubar button.open') && !button.classList.contains('open')) open(); });
  $('menubar').append(button);
}
// On a phone the menu bar has no room: one ☰ button opens every menu in one list (headings File, View, Run, ...), the way phone apps do.
{
  const button = document.createElement('button');
  button.id = 'menuPhone';
  button.textContent = '\u2630';
  button.title = 'Menu';
  button.setAttribute('aria-label', 'Menu');
  button.addEventListener('click', () => {
    if (button.classList.contains('open')) { hideMenu(); return; }
    hideMenu();
    const items = Object.entries(MENUS).flatMap(([name, list], i) => [...(i ? ['-'] : []), {label: name, heading: true}, ...list()]);
    const r = button.getBoundingClientRect();
    button.classList.add('open');
    showMenu(r.left, r.bottom, items);
  });
  $('menubar').prepend(button);
}

// ---- Keyboard shortcuts (work wherever the focus is, including inside the editor) -----------------------------

let chordStart = 0;  // when Ctrl+K was pressed in the editor (VS Code chords like Ctrl+K Ctrl+0)
document.addEventListener('keydown', event => {
  const mod = event.ctrlKey || event.metaKey;
  const key = event.key.toLowerCase();
  if (mod && key === 'k' && !event.shiftKey) chordStart = Date.now();
  else if (mod && Date.now() - chordStart < 2000 && event.target.closest && event.target.closest('#editor')) {
    return;  // the second half of a chord belongs to the editor
  }
  let handled = true;
  if (event.key === 'F1' || (mod && event.shiftKey && key === 'p')) openPalette('commands');
  else if (mod && !event.shiftKey && !event.altKey && key === 'p') openPalette('files');
  else if (mod && !event.shiftKey && !event.altKey && key === 'b') toggleSidebar();
  else if (mod && !event.shiftKey && !event.altKey && key === 'j') togglePanel();
  else if (mod && event.shiftKey && key === 'e') focusExplorer();
  else if (mod && event.shiftKey && key === 'd') focusRunView();
  else if (mod && event.shiftKey && key === 'm') { showPanel(); showTab('problems'); }
  else if (mod && event.shiftKey && key === 'b') build();
  else if (event.key === 'F5' && !mod) run();
  else if (event.key === 'F6' && !mod) { if (paused) resumeProgram(); else pauseProgram(); }
  else if (event.key === 'F9' && !mod) toggleBreakpointAtCursor();
  else if (mod && !event.shiftKey && !event.altKey && key === 's') {
    // The project is kept in the browser automatically; Ctrl+S just formats when asked to.
    if ($('formatOnSave').checked && canFormat(active)) formatActive(); else setStatus('Saved (your files are kept in this browser automatically).');
  }
  else if (event.key === 'Escape' && !$('ctxMenu').hidden) hideMenu();
  else handled = false;
  if (handled) { event.preventDefault(); event.stopPropagation(); }
}, true);

const MUSL_LOADER_NAMES = {x86_64: 'ld-musl-x86_64.so.1', i386: 'ld-musl-i386.so.1', aarch64: 'ld-musl-aarch64.so.1', arm: 'ld-musl-armhf.so.1', riscv64: 'ld-musl-riscv64.so.1'};
function runHint(target, exe) {
  if (target.runHint) return target.runHint(exe);
  if (target.os === 'cosmo' && target.arch === 'fat') {
    return `One file for Intel/AMD and ARM64. Linux, macOS and BSD: chmod +x ${exe} && ./${exe}  (if the shell says it can't execute it, try: sh ./${exe}). ` +
           `Windows (Intel/AMD): run ${exe} from Command Prompt or double-click it (keep the .com name). ` +
           'On an Apple silicon Mac the first run compiles a small launcher, which needs the Xcode command line tools.';
  }
  if (target.os === 'cosmo' && target.arch === 'x86_64') {
    return `Linux, macOS and BSD: chmod +x ${exe} && ./${exe}  (if the shell says it can't execute it, try: sh ./${exe}). ` +
           `Windows: run ${exe} from Command Prompt or double-click it (keep the .com name).`;
  }
  if (target.os === 'cosmo') return `Linux ARM64 only: chmod +x ${exe} && ./${exe}`;
  if (target.os === 'linux' && sdlDynamicChosen() && target.sdlDyn) {
    return `To run it: chmod +x ${exe} && ./${exe}. It needs musl (the loader /lib/${MUSL_LOADER_NAMES[target.id.replace('linux-', '')] || 'ld-musl-<arch>.so.1'}): Alpine has it, ` +
           'on Debian/Ubuntu install the package "musl" (and "musl:arm64" etc. for other architectures).';
  }
  if (target.os === 'glibc') {
    return `To run it: chmod +x ${exe} && ./${exe}. It uses the system's glibc (2.35 or newer) and, when it uses C++, libstdc++ (package libstdc++6); ` +
           'SDL3 comes from libSDL3.so.0, the one offered here (keep it next to the program) or your system\'s own (package libsdl3-0 or similar).';
  }
  if (target.os === 'dos') {
    return `Copy ${exe} to a DOS machine, or to a folder DOSBox/DOSBox-X mounts, and run ${exe.toUpperCase()}. It is a 32-bit protected mode program with CWSDSTUB.EXE ` +
           '(CWSDPMI, a DPMI host) in front of it, so it is one file; it uses the DPMI host of the system (Windows, DOSBox-X, FreeDOS with HDPMI...) when there is one. ' +
           'Programs that use SDL3 also need a VESA 2.0 graphics card or emulator (linear framebuffer); there is no sound. The Makefile in build/dos makes the same file outside the page.';
  }
  if (target.os === 'linux' || target.os === 'macos') return `To run it: chmod +x ${exe} && ./${exe}`;
  return '';
}

// ---- Warnings, linting and formatting (clang and clang-format, both running in this page) ----------

const STRICTNESS = {errors: [], normal: ['-Wall', '-Wextra'], strict: ['-Wall', '-Wextra', '-Wpedantic', '-Wshadow', '-Wconversion', '-Wformat=2', '-Wnull-dereference', '-Wcast-qual', '-Wold-style-cast', '-Woverloaded-virtual']};
// Lifetime checks: clang's lifetime safety analysis (C++, and C with -fexperimental-lifetime-safety-c, added by the compile steps), on by default, in every build and check while ticked.
const lifetimeFlags = () => $('lifetime').checked ? ['-Wlifetime-safety'] : [];
const warnFlags = () => [...($('warnings').checked ? ['-Wall', '-Wextra'] : []), ...lifetimeFlags()];
const liveWarnFlags = () => { const s = $('liveStrict').value; return s === 'normal' ? warnFlags() : s === 'errors' ? [] : [...(STRICTNESS[s] || []), ...lifetimeFlags()]; };
const LINT_FLAGS = ['-Wall', '-Wextra', '-Wpedantic', '-Wshadow'];
try {
  $('fmtStyle').value = localStorage.getItem('playground-fmtstyle') || 'LLVM';
  $('formatOnSave').checked = localStorage.getItem('playground-fmtsave') === '1';
  $('warnings').checked = localStorage.getItem('playground-warnings') !== '0';
  $('lifetime').checked = localStorage.getItem('playground-lifetime') !== '0';
} catch (e) {}
// The editor's own indentation follows the code style, so typing and Format Document agree.
const STYLE_INDENT = {LLVM: 2, Google: 2, Chromium: 2, Mozilla: 2, WebKit: 4, Microsoft: 4, GNU: 2};
function indentWidth() {
  const cfg = vfs.get('.clang-format');
  const m = cfg && /^\s*IndentWidth:\s*(\d+)/m.exec(decoder.decode(cfg.bytes));
  return m ? +m[1] : STYLE_INDENT[$('fmtStyle').value] || 2;
}
function applyIndent() {
  const tabSize = indentWidth();
  $('sbIndent').textContent = `Spaces: ${tabSize}`;
  if (monacoState !== 'ready') return;
  monacoEditor.updateOptions({tabSize, insertSpaces: true, detectIndentation: false});
  for (const model of models.values()) model.updateOptions({tabSize, insertSpaces: true});
}
$('fmtStyle').addEventListener('change', () => {
  try { localStorage.setItem('playground-fmtstyle', $('fmtStyle').value); } catch (e) {}
  applyIndent();
});
$('formatOnSave').addEventListener('change', () => { try { localStorage.setItem('playground-fmtsave', $('formatOnSave').checked ? '1' : '0'); } catch (e) {} });
$('warnings').addEventListener('change', () => { try { localStorage.setItem('playground-warnings', $('warnings').checked ? '1' : '0'); } catch (e) {} scheduleLiveCheck(); });
$('lifetime').addEventListener('change', () => { try { localStorage.setItem('playground-lifetime', $('lifetime').checked ? '1' : '0'); } catch (e) {} scheduleLiveCheck(); });

async function lint() {
  if ($('lint').disabled) return;
  setBusy(true, 'Checking the code…');
  const result = await request({
    id: 'project', target: 'wasi', files: projectFiles(), exceptions: exceptionsMode(),
    wasm3: wasm3List(), warn: [...LINT_FLAGS, ...lifetimeFlags()], lint: true, compilerFlags: $('compileFlags').value,
  });
  setBusy(false);
  const diag = diagnostics(result.log) || (result.ok ? '' : result.message);
  showDiagnostics(diag, !result.ok);
  const errors = problems.filter(p => p.severity === 'error').length;
  const warnings = problems.filter(p => p.severity === 'warning').length;
  setStatus(!result.ok && !problems.length ? `Check failed: ${result.message}`
            : problems.length ? `Check found ${errors} error${errors === 1 ? '' : 's'} and ${warnings} warning${warnings === 1 ? '' : 's'}.`
            : 'Check found no problems.');
  showTab('problems');
}

const ANALYZER_SETS = {
  standard: 'core,cplusplus,deadcode.DeadStores,unix,security.ArrayBound,security.FloatLoopCounter,security.PointerSub,security.VAList,security.insecureAPI.gets,security.insecureAPI.mktemp,security.insecureAPI.getpw,optin.cplusplus.VirtualCall,optin.cplusplus.UninitializedObject',
  thorough: 'core,cplusplus,deadcode,unix,security,nullability,optin.core,optin.cplusplus,optin.performance,optin.portability,optin.taint',
};
// The static analyzer: clang -analyze over every source file. The results come as warnings with notes, the way Check Code's do.
async function analyze() {
  if ($('analyze').disabled) return;
  setBusy(true, 'Running the static analyzer…');
  const result = await request({
    id: 'project', target: 'wasi', files: projectFiles(), exceptions: exceptionsMode(),
    wasm3: wasm3List(), warn: [], analyze: ANALYZER_SETS[$('analyzerSet').value] || ANALYZER_SETS.standard, compilerFlags: $('compileFlags').value,
  });
  setBusy(false);
  const diag = diagnostics(result.log) || (result.ok ? '' : result.message);
  showDiagnostics(diag, !result.ok);
  const errors = problems.filter(p => p.severity === 'error').length;
  const found = problems.filter(p => p.severity === 'warning').length;
  setStatus(!result.ok && !problems.length ? `Analysis failed: ${result.message}`
            : errors ? `The analyzer stopped at ${errors} error${errors === 1 ? '' : 's'}: fix them first.`
            : found ? `The analyzer found ${found} problem${found === 1 ? '' : 's'}.` : 'The analyzer found no problems.');
  showTab('problems');
}
$('analyze').addEventListener('click', analyze);
try { $('hardening').value = localStorage.getItem('playground-hardening') || 'debug'; } catch (e) {}
$('hardening').addEventListener('change', () => { try { localStorage.setItem('playground-hardening', $('hardening').value); } catch (e) {} });
// clang-tidy: style, bug-prone code, modernization, performance (inside clang.xz with clang and lld: nothing more to fetch). A .clang-tidy file in the project
// chooses the checks instead of the text field. The fixes it can make are kept, not applied: "Apply tidy fixes" does it as one step to undo.
const DEFAULT_TIDY = '-*,bugprone-*,-bugprone-exception-escape,-bugprone-easily-swappable-parameters,clang-analyzer-*,performance-*,modernize-*,-modernize-use-trailing-return-type,-modernize-use-nodiscard,-modernize-avoid-c-arrays,readability-*,-readability-identifier-length,-readability-magic-numbers,-readability-braces-around-statements,-readability-uppercase-literal-suffix,-readability-isolate-declaration,-readability-function-cognitive-complexity,cppcoreguidelines-init-variables,cppcoreguidelines-slicing,misc-*,-misc-no-recursion,-misc-non-private-member-variables-in-classes,-misc-include-cleaner,-misc-use-internal-linkage,-misc-const-correctness,-modernize-use-std-print,-modernize-use-std-format';
let tidyFixes = [];   // [{path, bytes}] what the last run would change
function updateTidyApply() {
  $('tidyApply').hidden = !tidyFixes.length;
  $('tidyApply').textContent = `Apply tidy fixes (${tidyFixes.length} file${tidyFixes.length === 1 ? '' : 's'})`;
}
async function tidy() {
  if ($('tidy').disabled) return;
  setBusy(true, 'Running clang-tidy…');
  tidyFixes = []; updateTidyApply();
  let result;
  try {
    result = await request({
      id: 'tidy', target: 'wasi', files: projectFiles(), exceptions: exceptionsMode(), wasm3: wasm3List(), compilerFlags: $('compileFlags').value,
      checks: vfs.has('.clang-tidy') ? '' : ($('tidyChecks').value.trim() || DEFAULT_TIDY), fix: true,
    });
  } finally { setBusy(false); }
  const log = (result.log || '').replace(/(^|[\s(])\/work\//gm, '$1work/').split('\n')
    .filter(l => !/^\d+ warnings? (?:and \d+ errors? )?generated\.?$|^Suppressed \d+ warnings|^Use -header-filter|^Use -system-headers|^Error while processing/.test(l.trim())).join('\n');
  const diag = diagnostics(log) || (result.ok ? '' : result.message);
  showDiagnostics(diag, !result.ok);
  tidyFixes = result.changed || [];
  updateTidyApply();
  const errors = problems.filter(p => p.severity === 'error').length;
  const found = problems.filter(p => p.severity === 'warning').length;
  setStatus(!result.ok && !problems.length ? `clang-tidy failed: ${result.message}`
            : found || errors ? `clang-tidy found ${found} warning${found === 1 ? '' : 's'}${errors ? ` and ${errors} error${errors === 1 ? '' : 's'}` : ''}${tidyFixes.length ? '; some can be fixed (Apply tidy fixes)' : ''}.`
            : 'clang-tidy found nothing to say.');
  showTab('problems');
}
function applyTidyFixes() {
  const decoder = new TextDecoder();
  for (const {path, bytes} of tidyFixes) {
    const text = decoder.decode(bytes);
    if (monacoState === 'ready' && models.has(path)) {
      const model = models.get(path);
      model.pushEditOperations([], [{range: model.getFullModelRange(), text}], () => null);
    } else if (vfs.has(path)) {
      vfs.get(path).bytes = bytes;
    }
  }
  setStatus(`Applied clang-tidy's fixes to ${tidyFixes.length} file${tidyFixes.length === 1 ? '' : 's'} (Ctrl+Z undoes them).`);
  tidyFixes = [];
  updateTidyApply();
  showMarkers('');
  scheduleLiveCheck();
}
$('tidy').addEventListener('click', tidy);
$('tidyApply').addEventListener('click', applyTidyFixes);
$('tidyChecks').value = DEFAULT_TIDY;
try { $('tidyChecks').value = localStorage.getItem('playground-tidychecks') || DEFAULT_TIDY; } catch (e) {}
$('tidyChecks').addEventListener('change', () => { try { localStorage.setItem('playground-tidychecks', $('tidyChecks').value); } catch (e) {} });

try { $('analyzerSet').value = localStorage.getItem('playground-analyzer') || 'standard'; } catch (e) {}
$('analyzerSet').addEventListener('change', () => { try { localStorage.setItem('playground-analyzer', $('analyzerSet').value); } catch (e) {} });

const FORMATTABLE = new Set(['c', 'cc', 'cpp', 'cxx', 'c++', 'h', 'hh', 'hpp', 'hxx']);
const canFormat = path => !!path && FORMATTABLE.has(extOf(path));
async function formatText(path, text, lines) {
  const config = vfs.has('.clang-format') ? decoder.decode(vfs.get('.clang-format').bytes) : undefined;
  const result = await request({id: 'format', name: baseName(path), text, style: $('fmtStyle').value, config, lines});
  if (!result.ok) throw new Error(diagnostics(result.log) || result.message);
  return result.formatted;
}
async function formatActive() {
  if (!canFormat(active)) { setStatus('Format Document works on C and C++ files.'); return; }
  setStatus('Formatting…');
  try {
    if (monacoState === 'ready') {
      await monacoEditor.getAction('editor.action.formatDocument').run();
    } else {
      const formatted = await formatText(active, $('fallback').value);
      $('fallback').value = formatted;
      setBytes(active, formatted);
    }
    setStatus(`Formatted ${baseName(active)} (${vfs.has('.clang-format') ? '.clang-format' : $('fmtStyle').value + ' style'}).`);
  } catch (e) {
    setStatus(`Format failed: ${String(e.message).split('\n')[0]}`);
  }
}
function registerFormatters(m) {
  const pathOf = model => [...models].find(([, mod]) => mod === model)?.[0];
  const edits = async (model, range) => {
    const path = pathOf(model);
    if (!path || !canFormat(path)) return [];
    const lines = range ? `${range.startLineNumber}:${range.endLineNumber}` : undefined;
    try {
      const formatted = await formatText(path, model.getValue(), lines);
      return formatted === model.getValue() ? [] : [{range: model.getFullModelRange(), text: formatted}];
    } catch (e) {
      setStatus(`Format failed: ${String(e.message).split('\n')[0]}`);
      return [];
    }
  };
  for (const language of ['c', 'cpp']) {
    m.languages.registerDocumentFormattingEditProvider(language, {
      displayName: 'clang-format', provideDocumentFormattingEdits: model => edits(model)});
    m.languages.registerDocumentRangeFormattingEditProvider(language, {
      displayName: 'clang-format', provideDocumentRangeFormattingEdits: (model, range) => edits(model, range)});
  }
}
$('lint').addEventListener('click', lint);
$('formatBtn').addEventListener('click', formatActive);

// ---- Linker options -------------------------------------------------------------------------------------

try { $('linkFlags').value = localStorage.getItem('playground-linkflags') || ''; } catch (e) {}
let linkScriptChoice = '';
try { linkScriptChoice = localStorage.getItem('playground-linkscript') || ''; } catch (e) {}
const LINK_SCRIPT_EXTS = new Set(['ld', 'lds', 'x', 'ldscript']);
function updateLinkScripts() {
  const select = $('linkScript');
  const scripts = [...vfs.keys()].filter(p => LINK_SCRIPT_EXTS.has(extOf(p))).sort();
  const current = scripts.includes(linkScriptChoice) ? linkScriptChoice : '';
  select.textContent = '';
  select.append(new Option('None', ''));
  for (const s of scripts) select.append(new Option(s, s));
  select.value = current;
  linkScriptChoice = current;
}
// What a Run or Build sends along: the options typed in the Linker panel and the chosen script.
const linkerExtras = () => ({dosInCom: $('dosInCom').checked, linkFlags: $('linkFlags').value.replace(SDL_FLAG, ' '), linkScript: linkScriptChoice || undefined, compilerFlags: $('compileFlags').value});
function usesSdl() {
  return [...vfs].some(([path, f]) => f.build && SOURCE_EXTS.has(extOf(path)) && /#\s*include\s*[<"]SDL3\//.test(decoder.decode(f.bytes)));
}
let linkTimer = null;
function refreshLinkCommands() {
  clearTimeout(linkTimer);
  linkTimer = setTimeout(async () => {
    if ($('linkerWrap').hidden) return;
    const ask = target => request({id: 'linkpreview', target, files: [...vfs.keys()].map(path => ({path})), cxx: hasCxxSources(), sdl: usesSdl(), exceptions: exceptionsMode(),
                                   sdlDynamic: sdlDynamicChosen(), ...linkerExtras()});
    const target = currentTarget();
    $('linkBuildLabel').textContent = `Build · ${target.label}`;
    const [run, build] = await Promise.all([ask('wasi'), ask(target.id)]);
    $('linkCommandRun').textContent = run.ok ? run.command : `(could not work it out: ${run.message})`;
    $('linkCommandBuild').textContent = build.ok ? build.command : `(could not work it out: ${build.message})`;
  }, 250);
}
$('linkFlags').addEventListener('input', () => {
  try { localStorage.setItem('playground-linkflags', $('linkFlags').value); } catch (e) {}
  refreshLinkCommands();
});
$('linkScript').addEventListener('change', () => {
  linkScriptChoice = $('linkScript').value;
  try { localStorage.setItem('playground-linkscript', linkScriptChoice); } catch (e) {}
  refreshLinkCommands();
});
try { $('compileFlags').value = localStorage.getItem('playground-compileflags') || ''; } catch (e) {}
let compileTimer = null;
function refreshCompileCommands() {
  clearTimeout(compileTimer);
  compileTimer = setTimeout(async () => {
    if ($('compilerWrap').hidden) return;
    const source = [...vfs.keys()].find(p => p === active && SOURCE_EXTS.has(extOf(p))) || [...vfs.keys()].sort().find(p => SOURCE_EXTS.has(extOf(p)));
    if (!source) { $('compileCommandRun').textContent = $('compileCommandBuild').textContent = '(no source file in the project)'; return; }
    const ask = target => request({id: 'compilepreview', target, path: source, files: [...vfs.keys()].map(path => ({path})), exceptions: exceptionsMode(),
                                   wasm3: wasm3List(), warn: warnFlags(), ...linkerExtras()});
    const target = currentTarget();
    $('compileFileLabel').textContent = `Run · ${source}`;
    $('compileBuildLabel').textContent = `Build · ${target.label}`;
    const [run, build] = await Promise.all([ask('wasi'), ask(target.id)]);
    $('compileCommandRun').textContent = run.ok ? run.command : `(could not work it out: ${run.message})`;
    $('compileCommandBuild').textContent = build.ok ? build.command : `(could not work it out: ${build.message})`;
  }, 250);
}
$('compileFlags').addEventListener('input', () => {
  try { localStorage.setItem('playground-compileflags', $('compileFlags').value); } catch (e) {}
  refreshCompileCommands();
});
$('target').addEventListener('change', () => { refreshLinkCommands(); refreshCompileCommands(); });
$('exceptions').addEventListener('change', refreshLinkCommands);

// ---- Startup --------------------------------------------------------------------------------------------------

$('run').addEventListener('click', run);
$('build').addEventListener('click', build);
$('target').addEventListener('change', () => { updateTargetNote(); prefetchTarget(); });
updateTargetNote();
updateSaveDataNote();
if (connection && connection.addEventListener) {
  connection.addEventListener('change', () => { updateSaveDataNote(); prefetchTarget(); });
}

(async () => {
  const saved = await loadSaved();
  if (saved && saved.files && saved.files.length) {
    for (const f of saved.files) vfs.set(f.path, {bytes: new Uint8Array(f.bytes), build: f.build});
    for (const d of saved.folders || []) if (validPath(d)) folders.add(d);
    openFile(vfs.has(saved.active) ? saved.active : [...vfs.keys()].sort()[0]);
  } else {
    loadSample('Hello (C++)');
  }
  // With Data Saver on, don't start the worker (it downloads the base
  // libraries) until the first Run or Build.
  if (!saveDataOn()) {
    startWorker();
    prefetchTarget();
  }
  $('run').disabled = false;
  $('build').disabled = false;
  if ($('exceptions').checked && hasCxxSources()) prefetchExceptions();
  $('lint').disabled = false;
  $('analyze').disabled = false;
  $('tidy').disabled = false;
  $('formatBtn').disabled = false;
  updateWasmStatus();
  updateTargetStatus();
  renderProblems();
  setStatus('Ready. The compiler loads on first use.');
  window.playgroundReady = true;
})();
