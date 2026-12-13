#include <SDL3_image/SDL_image.h>
#include <png.h>
#include <string.h>
#include <stdlib.h>
static void rd(png_structp p, png_bytep d, png_size_t n){ if (SDL_ReadIO((SDL_IOStream*)png_get_io_ptr(p), d, n) != n) png_error(p, "read"); }
static void wr(png_structp p, png_bytep d, png_size_t n){ if (SDL_WriteIO((SDL_IOStream*)png_get_io_ptr(p), d, n) != n) png_error(p, "write"); }
static void fl(png_structp p){}
SDL_Surface* IMG_Load_IO(SDL_IOStream* src, bool closeio) {
  SDL_Surface* s = NULL; png_bytep* rows = NULL;
  png_structp p = png_create_read_struct(PNG_LIBPNG_VER_STRING, NULL, NULL, NULL);
  png_infop info = p ? png_create_info_struct(p) : NULL;
  if (!p || !info) goto done;
  if (setjmp(png_jmpbuf(p))) { if (s) SDL_DestroySurface(s); s = NULL; goto done; }
  png_set_read_fn(p, src, rd);
  png_read_info(p, info);
  png_set_expand(p); png_set_strip_16(p); png_set_gray_to_rgb(p); png_set_packing(p);
  png_set_filler(p, 0xff, PNG_FILLER_AFTER);
  png_read_update_info(p, info);
  int w = png_get_image_width(p, info), h = png_get_image_height(p, info);
  if (!(png_get_color_type(p, info) & PNG_COLOR_MASK_ALPHA)) { /* filler adds opaque alpha */ }
  s = SDL_CreateSurface(w, h, SDL_PIXELFORMAT_RGBA32);
  if (!s) goto done;
  rows = malloc(sizeof(png_bytep) * h);
  for (int y = 0; y < h; ++y) rows[y] = (png_bytep)s->pixels + y * s->pitch;
  png_read_image(p, rows);
done:
  free(rows);
  if (p) png_destroy_read_struct(&p, info ? &info : NULL, NULL);
  if (closeio) SDL_CloseIO(src);
  return s;
}
SDL_Surface* IMG_Load(const char* file) {
  SDL_IOStream* io = SDL_IOFromFile(file, "rb");
  return io ? IMG_Load_IO(io, true) : NULL;
}
bool IMG_SavePNG_IO(SDL_Surface* surface, SDL_IOStream* dst, bool closeio) {
  bool ok = false;
  SDL_Surface* c = SDL_ConvertSurface(surface, SDL_PIXELFORMAT_RGBA32);
  if (!c) { if (closeio) SDL_CloseIO(dst); return false; }
  png_structp p = png_create_write_struct(PNG_LIBPNG_VER_STRING, NULL, NULL, NULL);
  png_infop info = p ? png_create_info_struct(p) : NULL;
  if (p && info) {
    if (!setjmp(png_jmpbuf(p))) {
      png_set_write_fn(p, dst, wr, fl);
      png_set_IHDR(p, info, c->w, c->h, 8, PNG_COLOR_TYPE_RGBA, PNG_INTERLACE_NONE, PNG_COMPRESSION_TYPE_DEFAULT, PNG_FILTER_TYPE_DEFAULT);
      png_write_info(p, info);
      for (int y = 0; y < c->h; ++y) png_write_row(p, (png_bytep)c->pixels + y * c->pitch);
      png_write_end(p, info);
      ok = true;
    }
  }
  if (p) png_destroy_write_struct(&p, info ? &info : NULL);
  SDL_DestroySurface(c);
  if (closeio) SDL_CloseIO(dst);
  return ok;
}
bool IMG_SavePNG(SDL_Surface* surface, const char* file) {
  SDL_IOStream* io = SDL_IOFromFile(file, "wb");
  return io && IMG_SavePNG_IO(surface, io, true);
}
