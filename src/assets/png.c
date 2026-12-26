/*
 * png.c - PNG <-> LUK_TIMG, for the editable assets folder.
 *
 * Textures are exported as ordinary top-down RGBA PNGs. When the port reads
 * from an assets folder, a PNG is turned back into a format-4 (direct
 * RGBA) LUK_TIMG with bottom-up rows, so every texture user sees the same
 * bytes it would get from a pack. Paletted originals come back as direct
 * colour; nothing in the port depends on the palette.
 *
 * Uses stb_image / stb_image_write (public domain, src/third_party).
 */
#include "assets.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if defined(__GNUC__)
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"
#pragma GCC diagnostic ignored "-Wsign-compare"
#pragma GCC diagnostic ignored "-Wmissing-field-initializers"
#pragma GCC diagnostic ignored "-Wmaybe-uninitialized"
#endif
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#define STBI_NO_STDIO
#define STBI_FAILURE_USERMSG
#include "third_party/stb_image.h"
#define STB_IMAGE_WRITE_IMPLEMENTATION
#define STBI_WRITE_NO_STDIO_FAILURE_MSG
#include "third_party/stb_image_write.h"
#if defined(__GNUC__)
#pragma GCC diagnostic pop
#endif

static void wr32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24);
}

uint8_t *img_from_png(const uint8_t *png, size_t n, size_t *outsize)
{
    int w, h, comp;
    if (!png || n > 0x7fffffff) return NULL;
    stbi_uc *px = stbi_load_from_memory(png, (int)n, &w, &h, &comp, 4);
    if (!px) return NULL;
    if (w <= 0 || h <= 0 || w > 8192 || h > 8192) { stbi_image_free(px); return NULL; }
    size_t row = (size_t)w * 4, body = row * (size_t)h;
    uint8_t *out = malloc(32 + body + 1);
    if (!out) { stbi_image_free(px); return NULL; }
    memcpy(out, "LUK_TIMG", 8);
    wr32(out + 0x08, 0);
    wr32(out + 0x0c, (uint32_t)w);
    wr32(out + 0x10, (uint32_t)h);
    wr32(out + 0x14, 4);
    wr32(out + 0x18, 0);
    wr32(out + 0x1c, (uint32_t)body);
    for (int y = 0; y < h; y++)   /* PNG rows are top-down, LUK_TIMG bottom-up */
        memcpy(out + 32 + (size_t)(h - 1 - y) * row, px + (size_t)y * row, row);
    out[32 + body] = 0;
    stbi_image_free(px);
    if (outsize) *outsize = 32 + body;
    return out;
}

bool img_write_png(const char *path, const Image *im)
{
    if (!im || !im->rgba) return false;
    int len = 0;
    unsigned char *png = stbi_write_png_to_mem((const unsigned char *)im->rgba, im->w * 4, im->w, im->h, 4, &len);
    if (!png) return false;
    FILE *f = fopen(path, "wb");
    bool ok = f && fwrite(png, 1, (size_t)len, f) == (size_t)len;
    if (f && fclose(f) != 0) ok = false;
    STBIW_FREE(png);
    return ok;
}
