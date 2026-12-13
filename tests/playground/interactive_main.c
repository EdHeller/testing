// Blocking SDL3 loop: waits for input with SDL_WaitEventTimeout / SDL_Delay and draws as it goes.
#include <SDL3/SDL.h>
#include <stdio.h>
int main(void) {
  if (!SDL_Init(SDL_INIT_VIDEO)) { printf("init failed: %s\n", SDL_GetError()); return 1; }
  SDL_Window* w = SDL_CreateWindow("blocking", 320, 200, 0);
  SDL_Surface* s = SDL_GetWindowSurface(w);
  SDL_StartTextInput(w);
  int mx = 0, my = 0, down = 0, keys = 0; char text[32] = {0}; int tl = 0;
  int running = 1, frames = 0;
  while (running) {
    SDL_Event e;
    while (SDL_WaitEventTimeout(&e, 16)) {
      if (e.type == SDL_EVENT_QUIT) running = 0;
      else if (e.type == SDL_EVENT_MOUSE_MOTION) { mx = (int)e.motion.x; my = (int)e.motion.y; }
      else if (e.type == SDL_EVENT_MOUSE_BUTTON_DOWN) { down++; printf("down %d at %d,%d\n", e.button.button, (int)e.button.x, (int)e.button.y); }
      else if (e.type == SDL_EVENT_MOUSE_BUTTON_UP) printf("up %d\n", e.button.button);
      else if (e.type == SDL_EVENT_KEY_DOWN) { keys++; printf("key %d %s\n", (int)e.key.scancode, SDL_GetKeyName(e.key.key)); if (e.key.key == SDLK_ESCAPE) running = 0; }
      else if (e.type == SDL_EVENT_TEXT_INPUT) { printf("text %s\n", e.text.text); if (tl < 30) text[tl++] = e.text.text[0]; }
      else if (e.type == SDL_EVENT_MOUSE_WHEEL) printf("wheel %.2f\n", e.wheel.y);
    }
    SDL_FillSurfaceRect(s, NULL, SDL_MapSurfaceRGB(s, 20, 20, 60));
    SDL_Rect r = {mx - 8, my - 8, 16, 16};
    SDL_FillSurfaceRect(s, &r, SDL_MapSurfaceRGB(s, down ? 255 : 80, 200, 80));
    SDL_UpdateWindowSurface(w);
    if (++frames == 30) printf("frames ok\n"); if (frames % 100 == 0) printf("tick %d\n", frames);
  }
  printf("bye keys=%d text=%s\n", keys, text);
  return 0;
}
