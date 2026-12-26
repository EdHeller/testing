/*
 * font.c - text drawing. ASCII uses SDL's built-in 8x8 debug font; any
 * other character (Japanese titles, fullwidth forms) is drawn with the
 * game's own font, read from the user's install:
 *   fontlist16.dat  65536 x u16: UTF-16 code unit -> glyph index (0 = none)
 *   font16.dat      glyphs of 12x12 pixels, 1 bit per pixel, MSB first,
 *                   18 bytes each, rows packed back to back.
 *   font8.dat       the half-width ASCII font: 128 glyphs (code = index)
 *                   of 6x12 pixels, packed the same way, 9 bytes each.
 * The game's own text (the ticker) is drawn with these two: ASCII from
 * font8 at 6 px a character, everything else from font16 at 12.
 */
#include "app.h"

#include <stdlib.h>
#include <string.h>

#define GLYPH_W 12
#define GLYPH_H 12
#define GLYPH_BYTES 18

#define HALF_W 6
#define HALF_BYTES 9

/* font8.dat -> a 768x12 strip, glyph c at x = 6c; optional */
static void load_half(App *a)
{
    size_t n = 0;
    uint8_t *b = gd_read(a->gd, "font8.dat", &n);
    if (!b || n < 128 * HALF_BYTES) { free(b); return; }
    uint32_t *px = (uint32_t *)calloc(128 * HALF_W * GLYPH_H, 4);
    if (px) {
        for (int g = 0; g < 128; g++)
            for (int i = 0; i < HALF_W * GLYPH_H; i++) {
                int bit = g * HALF_W * GLYPH_H + i;
                if (b[bit >> 3] & (0x80 >> (bit & 7)))
                    px[(i / HALF_W) * 128 * HALF_W + g * HALF_W + i % HALF_W] = 0xffffffffu;
            }
        a->font.half = SDL_CreateTexture(a->ren, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STATIC, 128 * HALF_W, GLYPH_H);
        if (a->font.half) {
            SDL_UpdateTexture(a->font.half, NULL, px, 128 * HALF_W * 4);
            SDL_SetTextureScaleMode(a->font.half, SDL_SCALEMODE_NEAREST);
            SDL_SetTextureBlendMode(a->font.half, SDL_BLENDMODE_BLEND);
        }
    }
    free(px);
    free(b);
}

bool font_load(App *a)
{
    GameFont *f = &a->font;
    memset(f, 0, sizeof *f);
    a->haveFont = false;
    if (!a->gd) return false;

    size_t mapSize = 0, glyphSize = 0;
    uint8_t *map = gd_read(a->gd, "fontlist16.dat", &mapSize);
    uint8_t *gl = gd_read(a->gd, "font16.dat", &glyphSize);
    if (!map || !gl || mapSize < 131072 || glyphSize < GLYPH_BYTES) {
        free(map); free(gl);
        return false;
    }
    f->mapStore = (uint16_t *)malloc(65536 * sizeof(uint16_t));
    if (!f->mapStore) { free(map); free(gl); return false; }
    for (int i = 0; i < 65536; i++)
        f->mapStore[i] = (uint16_t)(map[i * 2] | (map[i * 2 + 1] << 8));
    f->map = f->mapStore;
    free(map);

    f->nglyphs = (int)(glyphSize / GLYPH_BYTES);
    f->perRow = 170;
    int rows = (f->nglyphs + f->perRow - 1) / f->perRow;
    int tw = f->perRow * GLYPH_W, th = rows * GLYPH_H;
    uint32_t *px = (uint32_t *)calloc((size_t)tw * th, 4);
    if (!px) { free(gl); return false; }
    for (int g = 0; g < f->nglyphs; g++) {
        const uint8_t *src = gl + (size_t)g * GLYPH_BYTES;
        int ox = (g % f->perRow) * GLYPH_W, oy = (g / f->perRow) * GLYPH_H;
        for (int b = 0; b < GLYPH_W * GLYPH_H; b++) {
            if (src[b >> 3] & (0x80 >> (b & 7))) {
                int x = ox + b % GLYPH_W, y = oy + b / GLYPH_W;
                px[(size_t)y * tw + x] = 0xffffffffu;
            }
        }
    }
    free(gl);
    f->atlas = SDL_CreateTexture(a->ren, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STATIC, tw, th);
    if (f->atlas) {
        SDL_UpdateTexture(f->atlas, NULL, px, tw * 4);
        SDL_SetTextureScaleMode(f->atlas, SDL_SCALEMODE_NEAREST);
        SDL_SetTextureBlendMode(f->atlas, SDL_BLENDMODE_BLEND);
    }
    free(px);
    if (!f->atlas) { free(f->mapStore); memset(f, 0, sizeof *f); return false; }
    load_half(a);
    a->haveFont = true;
    return true;
}

void font_free(App *a)
{
    if (a->font.atlas) SDL_DestroyTexture(a->font.atlas);
    free(a->font.mapStore);
    if (a->font.half) SDL_DestroyTexture(a->font.half);
    memset(&a->font, 0, sizeof a->font);
    a->haveFont = false;
}

static uint32_t utf8_next(const char **ps)
{
    const unsigned char *s = (const unsigned char *)*ps;
    uint32_t c = s[0];
    int n = 0;
    if (c < 0x80) n = 0;
    else if ((c & 0xe0) == 0xc0) { c &= 0x1f; n = 1; }
    else if ((c & 0xf0) == 0xe0) { c &= 0x0f; n = 2; }
    else if ((c & 0xf8) == 0xf0) { c &= 0x07; n = 3; }
    else { *ps += 1; return '?'; }
    for (int i = 1; i <= n; i++) {
        if ((s[i] & 0xc0) != 0x80) { *ps += i; return '?'; }
        c = (c << 6) | (s[i] & 0x3f);
    }
    *ps += n + 1;
    return c;
}

static float advance_of(App *a, uint32_t c)
{
    if (c < 0x80) return 8;
    if (c == 0x3000) return GLYPH_W;
    return GLYPH_W;
}

float font_width(App *a, const char *s)
{
    float w = 0, best = 0;
    while (*s) {
        uint32_t c = utf8_next(&s);
        if (c == '\n') { if (w > best) best = w; w = 0; continue; }
        if (c == '\r') continue;
        w += advance_of(a, c);
    }
    return w > best ? w : best;
}

float font_draw(App *a, float x, float y, uint32_t rgba, const char *s)
{
    SDL_Renderer *r = a->ren;
    float x0 = x, maxx = x;
    Uint8 cr = (Uint8)(rgba >> 24), cg = (Uint8)(rgba >> 16), cb = (Uint8)(rgba >> 8), ca = (Uint8)rgba;
    SDL_SetRenderDrawColor(r, cr, cg, cb, ca);
    char one[2] = { 0, 0 };
    if (a->haveFont) {
        SDL_SetTextureColorMod(a->font.atlas, cr, cg, cb);
        SDL_SetTextureAlphaMod(a->font.atlas, ca);
    }
    while (*s) {
        uint32_t c = utf8_next(&s);
        if (c == '\n') { if (x > maxx) maxx = x; x = x0; y += FONT_LINE_H; continue; }
        if (c == '\r') continue;
        if (c < 0x80) {
            if (c > ' ') { one[0] = (char)c; SDL_RenderDebugText(r, x, y, one); }
            x += 8;
            continue;
        }
        uint16_t g = 0;
        if (a->haveFont && c < 0x10000) g = a->font.map[c];
        if (g && g < a->font.nglyphs) {
            SDL_FRect src = { (float)((g % a->font.perRow) * GLYPH_W),
                              (float)((g / a->font.perRow) * GLYPH_H), GLYPH_W, GLYPH_H };
            SDL_FRect dst = { x, y - 2, GLYPH_W, GLYPH_H };
            SDL_RenderTexture(r, a->font.atlas, &src, &dst);
        } else if (c != 0x3000) {
            SDL_FRect box = { x + 2, y, 8, 8 };
            SDL_RenderRect(r, &box);
        }
        x += GLYPH_W;
    }
    return (x > maxx ? x : maxx) - x0;
}

/* the game's text: ASCII from font8, the rest from font16 */

float font_width_game(App *a, const char *s, int halfAdv, int fullAdv)
{
    if (!a->haveFont || !a->font.half) return font_width(a, s);
    float w = 0;
    while (*s) {
        uint32_t c = utf8_next(&s);
        if (c != '\n' && c != '\r') w += c < 0x80 ? halfAdv : fullAdv;
    }
    return w;
}

/* one line in the game's fonts; a character with no glyph keeps its cell;
   a wider step than the glyph leaves the extra as a gap after it */
float font_draw_game(App *a, float x, float y, uint32_t rgba, const char *s, int halfAdv, int fullAdv)
{
    if (!a->haveFont || !a->font.half) return font_draw(a, x, y, rgba, s);
    float x0 = x;
    SDL_Texture *ts[2] = { a->font.half, a->font.atlas };
    for (int i = 0; i < 2; i++) {
        SDL_SetTextureColorMod(ts[i], (Uint8)(rgba >> 24), (Uint8)(rgba >> 16), (Uint8)(rgba >> 8));
        SDL_SetTextureAlphaMod(ts[i], (Uint8)rgba);
    }
    while (*s) {
        uint32_t c = utf8_next(&s);
        if (c == '\n' || c == '\r') continue;
        if (c < 0x80) {
            if (c > ' ')
                SDL_RenderTexture(a->ren, a->font.half, &(SDL_FRect){ (float)(c * HALF_W), 0, HALF_W, GLYPH_H },
                                  &(SDL_FRect){ x, y, HALF_W, GLYPH_H });
        } else {
            uint16_t g = c < 0x10000 ? a->font.map[c] : 0;
            if (g && g < a->font.nglyphs) {
                SDL_FRect src = { (float)((g % a->font.perRow) * GLYPH_W),
                                  (float)((g / a->font.perRow) * GLYPH_H), GLYPH_W, GLYPH_H };
                SDL_RenderTexture(a->ren, a->font.atlas, &src, &(SDL_FRect){ x, y, GLYPH_W, GLYPH_H });
            }
        }
        x += c < 0x80 ? halfAdv : fullAdv;
    }
    return x - x0;
}
