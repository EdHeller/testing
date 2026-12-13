// Minimal SDL3_image replacement for the WASI build: PNG (libpng) load/save only.
#pragma once
#include <SDL3/SDL.h>
#ifdef __cplusplus
extern "C" {
#endif
SDL_Surface* IMG_Load(const char* file);
SDL_Surface* IMG_Load_IO(SDL_IOStream* src, bool closeio);
bool IMG_SavePNG_IO(SDL_Surface* surface, SDL_IOStream* dst, bool closeio);
bool IMG_SavePNG(SDL_Surface* surface, const char* file);
#ifdef __cplusplus
}
#endif
