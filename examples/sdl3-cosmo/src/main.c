// Bouncing squares with SDL3. Space or a click adds one, Escape quits.
// With no display (a server, WSL without a window system) SDL falls back to its dummy
// video driver: the program then draws 120 frames, saves the last one as frame.bmp and exits.
#define SDL_MAIN_USE_CALLBACKS 1
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#include <stdio.h>
#include "ball.h"

#define WIDTH 640
#define HEIGHT 400
#define MAX_BALLS 64

static SDL_Window *window;
static SDL_Surface *surface;
static Ball balls[MAX_BALLS];
static int count = 4;
static int frame;
static bool headless;

static void add_ball(void) {
  if (count < MAX_BALLS) { ball_init(&balls[count], count, WIDTH, HEIGHT); ++count; }
}

SDL_AppResult SDL_AppInit(void **state, int argc, char **argv) {
  if (!SDL_Init(SDL_INIT_VIDEO)) {
    fprintf(stderr, "SDL_Init failed: %s\n", SDL_GetError());
    return SDL_APP_FAILURE;
  }
  window = SDL_CreateWindow("SDL3 project", WIDTH, HEIGHT, 0);
  surface = window ? SDL_GetWindowSurface(window) : NULL;
  if (!surface) {
    fprintf(stderr, "no window: %s\n", SDL_GetError());
    return SDL_APP_FAILURE;
  }
  const char *driver = SDL_GetCurrentVideoDriver();
  headless = driver && (SDL_strcmp(driver, "dummy") == 0 || SDL_strcmp(driver, "offscreen") == 0);
  printf("SDL %d.%d.%d, video driver \"%s\"%s\n", SDL_VERSIONNUM_MAJOR(SDL_GetVersion()), SDL_VERSIONNUM_MINOR(SDL_GetVersion()),
         SDL_VERSIONNUM_MICRO(SDL_GetVersion()), driver ? driver : "?", headless ? " (headless)" : "");
  fflush(stdout);
  for (int i = 0; i < count; ++i) ball_init(&balls[i], i, WIDTH, HEIGHT);
  return SDL_APP_CONTINUE;
}

SDL_AppResult SDL_AppEvent(void *state, SDL_Event *event) {
  switch (event->type) {
    case SDL_EVENT_QUIT: return SDL_APP_SUCCESS;
    case SDL_EVENT_KEY_DOWN:
      if (event->key.key == SDLK_ESCAPE) return SDL_APP_SUCCESS;
      if (event->key.key == SDLK_SPACE) add_ball();
      break;
    case SDL_EVENT_MOUSE_BUTTON_DOWN: add_ball(); break;
  }
  return SDL_APP_CONTINUE;
}

SDL_AppResult SDL_AppIterate(void *state) {
  SDL_FillSurfaceRect(surface, NULL, SDL_MapSurfaceRGB(surface, 16, 16, 40));
  for (int i = 0; i < count; ++i) {
    ball_step(&balls[i], WIDTH, HEIGHT);
    SDL_Rect box = {(int)balls[i].x, (int)balls[i].y, balls[i].size, balls[i].size};
    SDL_FillSurfaceRect(surface, &box, SDL_MapSurfaceRGB(surface, balls[i].r, balls[i].g, balls[i].b));
  }
  SDL_UpdateWindowSurface(window);
  if (headless && ++frame == 120) {
    if (!SDL_SaveBMP(surface, "frame.bmp")) fprintf(stderr, "SDL_SaveBMP failed: %s\n", SDL_GetError());
    printf("Drew %d frames with %d balls, saved frame.bmp\n", frame, count);
    return SDL_APP_SUCCESS;
  }
  SDL_Delay(16);
  return SDL_APP_CONTINUE;
}

void SDL_AppQuit(void *state, SDL_AppResult result) {
  if (window) SDL_DestroyWindow(window);
}
