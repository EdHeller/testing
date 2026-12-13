/*
  Simple DirectMedia Layer
  Copyright (C) 1997-2026 Sam Lantinga <slouken@libsdl.org>

  This software is provided 'as-is', without any express or implied
  warranty.  In no event will the authors be held liable for any damages
  arising from the use of this software.

  Permission is granted to anyone to use this software for any purpose,
  including commercial applications, and to alter it and redistribute it
  freely, subject to the following restrictions:

  1. The origin of this software must not be misrepresented; you must not
     claim that you wrote the original software. If you use this software
     in a product, an acknowledgment in the product documentation would be
     appreciated but is not required.
  2. Altered source versions must be plainly marked as such, and must not be
     misrepresented as being the original software.
  3. This notice may not be removed or altered from any source distribution.
*/
#include "SDL_internal.h"

#ifdef SDL_VIDEO_DRIVER_WASMCLANG

#include "../SDL_main_callbacks.h"

// wasm-clang: main callbacks driven by the page's requestAnimationFrame.
//
// A WebAssembly program can't sit in a loop and have its canvas update: the
// browser only shows the canvas after the program returns control. So
// SDL_AppInit runs, main() returns a special exit code that tells the host to
// keep the program alive, and the host then calls canvas_loop() once per frame
// (the same arrangement as canvas_main.h in wasm-clang).

extern void canvas_requestAnimationFrame(void);

#define RAF_PROC_EXIT_CODE 0xC0C0A

static bool running;

// SDL 3.5's SDL_main_callbacks.c calls this when it dispatches SDL_EVENT_TERMINATING. As with Emscripten, control does
// not come back to a loop of ours that would quit later, so quit here (and stop answering animation frames).
void SDL_MainCallbacksSawEventTerminating(SDL_AtomicInt *apprc)
{
    const SDL_AppResult result = (SDL_AppResult)SDL_GetAtomicInt(apprc);
    if (running) {
        running = false;
        SDL_QuitMainCallbacks(result);
    }
}

int SDL_EnterAppMainCallbacks(int argc, char *argv[], SDL_AppInit_func appinit, SDL_AppIterate_func appiter, SDL_AppEvent_func appevent, SDL_AppQuit_func appquit)
{
    SDL_AppResult rc = SDL_InitMainCallbacks(argc, argv, appinit, appiter, appevent, appquit);
    if (rc == SDL_APP_CONTINUE) {
        running = true;
        canvas_requestAnimationFrame();
        return RAF_PROC_EXIT_CODE;
    }
    SDL_QuitMainCallbacks(rc);
    return (rc == SDL_APP_FAILURE) ? 1 : 0;
}

// Called by the host for each animation frame.
__attribute__((export_name("canvas_loop"), used))
void canvas_loop(double milliseconds)
{
    (void)milliseconds;
    if (!running) {
        return;
    }
    canvas_requestAnimationFrame();  // The next frame, unless the app is done.
    const SDL_AppResult rc = SDL_IterateMainCallbacks(true);
    if (rc != SDL_APP_CONTINUE) {
        running = false;
        SDL_QuitMainCallbacks(rc);
    }
}

#endif // SDL_VIDEO_DRIVER_WASMCLANG
