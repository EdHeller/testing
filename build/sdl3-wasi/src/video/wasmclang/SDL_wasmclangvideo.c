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

// A video driver for wasm-clang: windows are software framebuffers that are
// copied to the page's canvas through the host functions in libcanvas.imports.
// Based on the dummy driver.

#include "../SDL_sysvideo.h"
#include "../SDL_pixels_c.h"
#include "../../events/SDL_events_c.h"
#include "../../SDL_properties_c.h"

#define WASMCLANG_DRIVER_NAME "canvas"
#define WASMCLANG_SURFACE "SDL.internal.window.surface"
#define WASMCLANG_IMAGE "SDL.internal.window.canvas_image"

// Provided by the wasm-clang host (see shared.js).
extern int canvas_createImageData(int w, int h);
extern void canvas_destroyHandle(int handle);
extern void canvas_imageDataSetData(int handle, const void *buffer, int offset, int size);
extern void canvas_putImageData(int handle, double x, double y);
extern void canvas_setWidth(int w);
extern void canvas_setHeight(int h);

static bool WASMCLANG_CreateWindowFramebuffer(SDL_VideoDevice *_this, SDL_Window *window, SDL_PixelFormat *format, void **pixels, int *pitch)
{
    // Bytes in memory are R, G, B, A: what ImageData wants.
    const SDL_PixelFormat surface_format = SDL_PIXELFORMAT_ABGR8888;
    int w, h;

    SDL_GetWindowSizeInPixels(window, &w, &h);
    SDL_Surface *surface = SDL_CreateSurface(w, h, surface_format);
    if (!surface) {
        return false;
    }
    SDL_SetSurfaceProperty(SDL_GetWindowProperties(window), WASMCLANG_SURFACE, surface);
    SDL_SetNumberProperty(SDL_GetWindowProperties(window), WASMCLANG_IMAGE, canvas_createImageData(w, h));
    canvas_setWidth(w);
    canvas_setHeight(h);

    *format = surface_format;
    *pixels = surface->pixels;
    *pitch = surface->pitch;
    return true;
}

static bool WASMCLANG_UpdateWindowFramebuffer(SDL_VideoDevice *_this, SDL_Window *window, const SDL_Rect *rects, int numrects)
{
    SDL_Surface *surface = (SDL_Surface *)SDL_GetPointerProperty(SDL_GetWindowProperties(window), WASMCLANG_SURFACE, NULL);
    if (!surface) {
        return SDL_SetError("Couldn't find the surface for the window");
    }
    const int image = (int)SDL_GetNumberProperty(SDL_GetWindowProperties(window), WASMCLANG_IMAGE, -1);
    const int w = surface->w;
    const int h = surface->h;

    // Rows may be padded; the canvas wants them tightly packed, and opaque.
    Uint32 *packed = (Uint32 *)SDL_malloc((size_t)w * h * 4);
    if (!packed) {
        return false;
    }
    for (int y = 0; y < h; ++y) {
        const Uint32 *row = (const Uint32 *)((const Uint8 *)surface->pixels + (size_t)y * surface->pitch);
        Uint32 *out = packed + (size_t)y * w;
        for (int x = 0; x < w; ++x) {
            out[x] = row[x] | 0xFF000000u;
        }
    }
    canvas_imageDataSetData(image, packed, 0, w * h * 4);
    canvas_putImageData(image, 0, 0);
    SDL_free(packed);
    return true;
}

static void WASMCLANG_DestroyWindowFramebuffer(SDL_VideoDevice *_this, SDL_Window *window)
{
    const int image = (int)SDL_GetNumberProperty(SDL_GetWindowProperties(window), WASMCLANG_IMAGE, -1);
    if (image >= 0) {
        canvas_destroyHandle(image);
    }
    SDL_ClearProperty(SDL_GetWindowProperties(window), WASMCLANG_IMAGE);
    SDL_ClearProperty(SDL_GetWindowProperties(window), WASMCLANG_SURFACE);
}

static bool WASMCLANG_VideoInit(SDL_VideoDevice *_this)
{
    SDL_DisplayMode mode;
    SDL_zero(mode);
    mode.format = SDL_PIXELFORMAT_XRGB8888;
    mode.w = 1024;
    mode.h = 768;
    return SDL_AddBasicVideoDisplay(&mode) != 0;
}

static void WASMCLANG_VideoQuit(SDL_VideoDevice *_this)
{
}

// Input from the page: the host queues mouse and keyboard events and hands them over one at a
// time (see App.canvas_pollEvent in shared.js). Each event is 8 int32s: type, a, b, c, then
// (for text) up to 15 UTF-8 bytes from offset 16.
//   1 mouse motion (x, y)   2 mouse button down (x, y, button)   3 button up
//   4 wheel (dx, dy in hundredths of a line)   5 key down (SDL scancode)   6 key up   7 text
//   8 the page wants the window to have this size (w, h)
extern int canvas_pollEvent(void *event);

static void WASMCLANG_PumpEvents(SDL_VideoDevice *_this)
{
    SDL_Window *window = _this->windows;
    Sint32 e[8];
    if (window) {
        if (!SDL_GetKeyboardFocus()) {
            SDL_SetKeyboardFocus(window);
        }
        if (!SDL_GetMouseFocus()) {
            SDL_SetMouseFocus(window);
        }
    }
    while (canvas_pollEvent(e)) {
        switch (e[0]) {
        case 1:
            SDL_SendMouseMotion(0, window, (SDL_MouseID)0, false, (float)e[1], (float)e[2]);
            break;
        case 2:
        case 3:
            SDL_SendMouseMotion(0, window, (SDL_MouseID)0, false, (float)e[1], (float)e[2]);
            SDL_SendMouseButton(0, window, (SDL_MouseID)0, (Uint8)e[3], e[0] == 2);
            break;
        case 4:
            SDL_SendMouseWheel(0, window, (SDL_MouseID)0, e[1] / 100.0f, e[2] / 100.0f, SDL_MOUSEWHEEL_NORMAL);
            break;
        case 5:
        case 6:
            SDL_SendKeyboardKey(0, (SDL_KeyboardID)0, 0, (SDL_Scancode)e[1], e[0] == 5);
            break;
        case 7:
            SDL_SendKeyboardText((const char *)&e[4]);
            break;
        case 8:
            if (window && e[1] > 0 && e[2] > 0 && (window->w != e[1] || window->h != e[2])) {
                SDL_SetWindowSize(window, e[1], e[2]);
            }
            break;
        }
    }
}

static void WASMCLANG_SetWindowSize(SDL_VideoDevice *_this, SDL_Window *window)
{
    SDL_SendWindowEvent(window, SDL_EVENT_WINDOW_RESIZED, window->pending.w, window->pending.h);
}

static void WASMCLANG_DeleteDevice(SDL_VideoDevice *device)
{
    SDL_free(device);
}

static SDL_VideoDevice *WASMCLANG_CreateDevice(void)
{
    SDL_VideoDevice *device = (SDL_VideoDevice *)SDL_calloc(1, sizeof(SDL_VideoDevice));
    if (!device) {
        return NULL;
    }
    device->VideoInit = WASMCLANG_VideoInit;
    device->VideoQuit = WASMCLANG_VideoQuit;
    device->PumpEvents = WASMCLANG_PumpEvents;
    device->SetWindowSize = WASMCLANG_SetWindowSize;
    device->CreateWindowFramebuffer = WASMCLANG_CreateWindowFramebuffer;
    device->UpdateWindowFramebuffer = WASMCLANG_UpdateWindowFramebuffer;
    device->DestroyWindowFramebuffer = WASMCLANG_DestroyWindowFramebuffer;
    device->free = WASMCLANG_DeleteDevice;
    return device;
}

VideoBootStrap WASMCLANG_bootstrap = {
    WASMCLANG_DRIVER_NAME, "wasm-clang canvas video driver",
    WASMCLANG_CreateDevice,
    NULL, // no ShowMessageBox implementation
    false
};

#endif // SDL_VIDEO_DRIVER_WASMCLANG
