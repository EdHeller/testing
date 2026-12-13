#!/usr/bin/env python3
"""Adds the wasm-clang (wasm32-wasip1 + canvas) port to an SDL 3.4.x or 3.5 checkout.
Usage: apply.py <SDL checkout>
(These files are for this site's own build; they are not a contribution to SDL.)"""
import os, shutil, sys

sdl = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
for rel in ['src/video/wasmclang/SDL_wasmclangvideo.c', 'src/main/wasmclang/SDL_sysmain_callbacks.c']:
    os.makedirs(os.path.join(sdl, os.path.dirname(rel)), exist_ok=True)
    shutil.copy(os.path.join(here, rel), os.path.join(sdl, rel))

# The branch for Unix systems in SDL's CMakeLists.txt, which the ports below go in front of (SDL 3.4 and SDL 3.5 spell it differently).
_cmake = open(os.path.join(sdl, 'CMakeLists.txt')).read()
UNIX = next(a for a in ['elseif(UNIX AND NOT (APPLE OR RISCOS OR HAIKU OR CYGWIN))\n', 'elseif(UNIX AND NOT APPLE AND NOT RISCOS AND NOT HAIKU)\n']
            if a in _cmake)

def sub(path, old, new, marker=None):
    p = os.path.join(sdl, path)
    s = open(p).read()
    if new in s or (marker and marker in s):
        return
    assert s.count(old) >= 1, (path, old)
    open(p, 'w').write(s.replace(old, new, 1))

sub('src/video/SDL_video.c', '#ifdef SDL_VIDEO_DRIVER_OFFSCREEN\n    &OFFSCREEN_bootstrap,',
    '#ifdef SDL_VIDEO_DRIVER_WASMCLANG\n    &WASMCLANG_bootstrap,\n#endif\n#ifdef SDL_VIDEO_DRIVER_OFFSCREEN\n    &OFFSCREEN_bootstrap,')
sub('src/video/SDL_sysvideo.h', 'extern VideoBootStrap DUMMY_bootstrap;',
    'extern VideoBootStrap WASMCLANG_bootstrap;\nextern VideoBootStrap DUMMY_bootstrap;')
sub('include/build_config/SDL_build_config.h.cmake', '#cmakedefine SDL_VIDEO_DRIVER_DUMMY 1',
    '#cmakedefine SDL_VIDEO_DRIVER_DUMMY 1\n#cmakedefine SDL_VIDEO_DRIVER_WASMCLANG 1')
sub('src/dynapi/SDL_dynapi.h', '#elif defined(SDL_PLATFORM_EMSCRIPTEN) // probably not useful on Emscripten.\n#define SDL_DYNAMIC_API 0\n',
    '#elif defined(SDL_PLATFORM_EMSCRIPTEN) // probably not useful on Emscripten.\n#define SDL_DYNAMIC_API 0\n#elif defined(__wasi__) // wasm-clang: static only\n#define SDL_DYNAMIC_API 0\n')
sub('CMakeLists.txt', UNIX, marker='elseif(CMAKE_SYSTEM_NAME STREQUAL "WASI")', new='''elseif(CMAKE_SYSTEM_NAME STREQUAL "WASI")
  # wasm-clang: wasm32-wasip1 with a canvas video driver and a main loop driven
  # by requestAnimationFrame (no threads).
  set(SDL_THREADS_DISABLED 1)
  set(SDL_VIDEO_DRIVER_WASMCLANG 1)
  sdl_glob_sources(
    "${SDL3_SOURCE_DIR}/src/video/wasmclang/*.c"
    "${SDL3_SOURCE_DIR}/src/thread/generic/*.c"
    "${SDL3_SOURCE_DIR}/src/thread/generic/*.h"
    "${SDL3_SOURCE_DIR}/src/main/wasmclang/*.c"
  )
  set(HAVE_SDL_VIDEO TRUE)
  set(HAVE_SDL_MAIN_CALLBACKS TRUE)
  set(HAVE_SDL_THREADS TRUE)

  set(SDL_TIME_UNIX 1)
  sdl_glob_sources(
    "${SDL3_SOURCE_DIR}/src/time/unix/*.c"
    "${SDL3_SOURCE_DIR}/src/time/unix/*.h"
  )
  set(HAVE_SDL_TIME TRUE)

  set(SDL_TIMER_UNIX 1)
  sdl_glob_sources(
    "${SDL3_SOURCE_DIR}/src/timer/unix/*.c"
    "${SDL3_SOURCE_DIR}/src/timer/unix/*.h"
  )
  set(HAVE_SDL_TIMERS TRUE)

''' + UNIX)
# Headless builds (macOS without Cocoa, Linux without X11): with WASMCLANG_HEADLESS_DEFAULT the
# dummy video driver is used when nothing else is available, instead of failing with
# "No available video device" unless SDL_VIDEODRIVER=dummy is set.
sub('src/video/dummy/SDL_nullvideo.c', 'static bool DUMMY_Available(const char *drivername)\n{\n',
    'static bool DUMMY_Available(const char *drivername)\n{\n#ifdef WASMCLANG_HEADLESS_DEFAULT\n'
    '    if (SDL_strcmp(drivername, "dummy") == 0) {\n        const char *other = SDL_GetHint(SDL_HINT_VIDEO_DRIVER);\n'
    '        return !other || !*other || SDL_strstr(other, drivername) != NULL;\n    }\n#endif\n')

# macOS without Cocoa (see make_sdl3_macos.sh).
sub('CMakeLists.txt', UNIX, marker='elseif(WASMCLANG_MACOS_HEADLESS)', new='''elseif(WASMCLANG_MACOS_HEADLESS)
  # wasm-clang: macOS without Cocoa. Only the offscreen and dummy video drivers
  # (software surfaces); no window on screen, no audio/input/OpenGL. Built
  # without Apple's frameworks, which are not available to the browser toolchain.
  set(DARWIN TRUE)
  CheckPTHREAD()
  set(HAVE_CLOCK_GETTIME 1)
  set(SDL_VIDEO_DRIVER_DUMMY 1)
  sdl_glob_sources(
    "${SDL3_SOURCE_DIR}/src/video/dummy/*.c"
    "${SDL3_SOURCE_DIR}/src/video/dummy/*.h"
  )
  set(HAVE_SDL_VIDEO TRUE)
  set(SDL_TIME_UNIX 1)
  sdl_glob_sources(
    "${SDL3_SOURCE_DIR}/src/time/unix/*.c"
    "${SDL3_SOURCE_DIR}/src/time/unix/*.h"
  )
  set(HAVE_SDL_TIME TRUE)
  set(SDL_TIMER_UNIX 1)
  sdl_glob_sources(
    "${SDL3_SOURCE_DIR}/src/timer/unix/*.c"
    "${SDL3_SOURCE_DIR}/src/timer/unix/*.h"
  )
  set(HAVE_SDL_TIMERS TRUE)
  set(SDL_LOADSO_DLOPEN 1)
  sdl_glob_sources(
    "${SDL3_SOURCE_DIR}/src/loadso/dlopen/*.c"
    "${SDL3_SOURCE_DIR}/src/loadso/dlopen/*.h"
  )
  set(HAVE_SDL_LOADSO TRUE)
  set(SDL_FSOPS_POSIX 1)
  set(SDL_FILESYSTEM_UNIX 1)
  sdl_glob_sources(
    "${SDL3_SOURCE_DIR}/src/filesystem/posix/*.c"
    "${SDL3_SOURCE_DIR}/src/filesystem/unix/*.c"
    "${SDL3_SOURCE_DIR}/src/filesystem/unix/*.h"
  )
  set(HAVE_SDL_FILESYSTEM TRUE)

''' + UNIX)
print('ok')
