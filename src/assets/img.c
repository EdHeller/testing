/*
 * img.c - LUK_TIMG texture decoder.
 *
 *   0x00 "LUK_TIMG"
 *   0x08 u32 0
 *   0x0c u32 width
 *   0x10 u32 height
 *   0x14 u32 format     1 = paletted, 4 = direct RGBA8888
 *   0x18 u32 ncolors    palette entries in use (0 for format 4)
 *   0x1c u32 datasize   bytes following the 32-byte header
 *   0x20 format 1: palette (16 entries if ncolors <= 16 else 256) of R,G,B,A
 *                  bytes, then w*h pixels, 4 bpp (high nibble = even pixel)
 *                  or 8 bpp
 *        format 4: w*h R,G,B,A pixels
 * Rows are stored bottom-up (OpenGL texture order).
 */
#include "assets.h"
#include <stdlib.h>
#include <string.h>

static uint32_t rd32(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }

bool img_decode(const uint8_t *data, size_t size, bool flip_y, Image *out)
{
    memset(out, 0, sizeof *out);
    if (!data || size < 32 || memcmp(data, "LUK_TIMG", 8) != 0) return false;
    uint32_t w = rd32(data + 0x0c), h = rd32(data + 0x10);
    uint32_t fmt = rd32(data + 0x14), ncol = rd32(data + 0x18), dsz = rd32(data + 0x1c);
    if (w == 0 || h == 0 || w > 8192 || h > 8192) return false;
    if ((size_t)dsz > size - 32) return false;
    const uint8_t *body = data + 32;
    size_t npix = (size_t)w * h;

    const uint8_t *pal = NULL, *px;
    int bpp;
    if (fmt == 4) {
        bpp = 32;
        if (dsz < npix * 4) return false;
        px = body;
    } else if (fmt == 1) {
        size_t need4 = 64 + (npix + 1) / 2, need8 = 1024 + npix;
        bpp = ncol <= 16 ? 4 : 8;
        /* trust the size if ncolors disagrees with it */
        if (bpp == 4 && dsz != need4 && dsz == need8) bpp = 8;
        else if (bpp == 8 && dsz != need8 && dsz == need4) bpp = 4;
        if (dsz < (bpp == 4 ? need4 : need8)) return false;
        pal = body;
        px = body + (bpp == 4 ? 64 : 1024);
    } else {
        return false;
    }

    uint32_t *rgba = malloc(npix * 4);
    if (!rgba) return false;
    for (uint32_t y = 0; y < h; y++) {
        uint32_t dy = flip_y ? h - 1 - y : y;
        uint32_t *row = rgba + (size_t)dy * w;
        for (uint32_t x = 0; x < w; x++) {
            size_t i = (size_t)y * w + x;
            const uint8_t *c;
            if (bpp == 32) c = px + i * 4;
            else if (bpp == 8) c = pal + px[i] * 4;
            else c = pal + ((i & 1) ? (px[i >> 1] & 15) : (px[i >> 1] >> 4)) * 4;
            memcpy(&row[x], c, 4);
        }
    }
    out->w = (int)w;
    out->h = (int)h;
    out->rgba = rgba;
    out->ncolors = (int)ncol;
    out->bpp = bpp;
    return true;
}

void img_free(Image *img)
{
    if (!img) return;
    free(img->rgba);
    img->rgba = NULL;
    img->w = img->h = 0;
}
