/*
 * label.c - lettering for the buttons and panels the port draws itself
 * (the MENU's Options button, the Options screen), in the style of the
 * game's own button art: heavy rounded letters, white, with a 1 px outline
 * and a 1 px drop shadow (down and right) in the button's dark border
 * colour.
 *
 * The game's button words are pictures, not a font; the closest free fonts
 * are Mochiy Pop One for Latin letters and Rounded M+ 1c Black for kana and
 * kanji (both SIL Open Font License 1.1; the subsets in label_fonts.c come
 * from tools/mkfonts.py). Text is rasterised with stb_truetype at the size
 * of one game pixel and drawn scaled with nearest-neighbour, so it is as
 * blocky as the art beside it.
 *
 * Buttons are the MENU button piece of the UI texture (153x28 at y 136,
 * red under the mouse at y 232) with its lettering covered by copies of
 * column 12, which has the face's full top-to-bottom shading; wider or
 * narrower buttons stretch that column between the two end caps.
 */
#include "app.h"

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"
#define STB_TRUETYPE_IMPLEMENTATION
#define STBTT_STATIC
#include "third_party/stb_truetype.h"
#pragma GCC diagnostic pop

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern const unsigned char g_fontLatin[], g_fontJapanese[];

#define TEX_UI 48
#define BTN_W 153
#define BTN_H 28
#define BTN_CAP 8          /* end caps: x 0..7 and 144..152 */
#define BTN_FACE_COL 12

static stbtt_fontinfo g_lat, g_jap;
static bool g_ready, g_failed;

typedef struct {
    char text[64];
    int px;
    uint32_t outline;
    SDL_Texture *tex;
    int w, h;            /* texture size in game px */
    int ox, oy;          /* ink box origin inside the texture */
    int inkW, inkH;
    float mid;           /* middle of the capitals' band (cap top to baseline) */
    unsigned use;
} Label;

#define CACHE 48
static Label g_cache[CACHE];
static unsigned g_clock;

static bool init(void)
{
    if (g_ready || g_failed) return g_ready;
    g_ready = stbtt_InitFont(&g_lat, g_fontLatin, 0) && stbtt_InitFont(&g_jap, g_fontJapanese, 0);
    g_failed = !g_ready;
    return g_ready;
}

static uint32_t next_cp(const char **ps)
{
    const unsigned char *s = (const unsigned char *)*ps;
    uint32_t c = *s++;
    if (c >= 0xf0 && s[0] && s[1] && s[2]) { c = (c & 7) << 18 | (s[0] & 63u) << 12 | (s[1] & 63u) << 6 | (s[2] & 63u); s += 3; }
    else if (c >= 0xe0 && s[0] && s[1]) { c = (c & 15) << 12 | (s[0] & 63u) << 6 | (s[1] & 63u); s += 2; }
    else if (c >= 0xc0 && s[0]) { c = (c & 31) << 6 | (s[0] & 63u); s += 1; }
    *ps = (const char *)s;
    return c;
}

static const stbtt_fontinfo *font_for(uint32_t c) { return c < 0x2000 ? &g_lat : &g_jap; }

/* the scale for letters `px` game px tall: the Latin font by the height
   of its capitals, the Japanese one by its em (its kana fill about 0.85
   of it, the height of the game's kana next to its capitals) */
static float scale_for(const stbtt_fontinfo *f, int px)
{
    if (f == &g_jap) return stbtt_ScaleForMappingEmToPixels(f, px * 1.4f);
    int x0, y0, x1, y1;
    if (!stbtt_GetCodepointBox(f, 'H', &x0, &y0, &x1, &y1) || y1 <= 0) return stbtt_ScaleForPixelHeight(f, (float)px * 1.4f);
    return (float)px / (float)y1;
}

/* lay the text out; with `cov` non-NULL, also add each glyph's coverage
   into it (w x h, baseline at by, pen starting at bx) */
static float layout(const char *s, int px, uint8_t *cov, int w, int h, int bx, int by)
{
    float pen = 0;
    int prev = 0;
    const stbtt_fontinfo *pf = NULL;
    while (*s) {
        uint32_t c = next_cp(&s);
        if (c == '\n') continue;
        const stbtt_fontinfo *f = font_for(c);
        float sc = scale_for(f, px);
        int g = stbtt_FindGlyphIndex(f, (int)c);
        if (pf == f && prev) pen += sc * stbtt_GetGlyphKernAdvance(f, prev, g);
        int adv, lsb;
        stbtt_GetGlyphHMetrics(f, g, &adv, &lsb);
        if (cov) {
            int x0, y0, x1, y1;
            float sub = pen - (float)(int)pen;
            stbtt_GetGlyphBitmapBoxSubpixel(f, g, sc, sc, sub, 0, &x0, &y0, &x1, &y1);
            int gw = x1 - x0, gh = y1 - y0;
            if (gw > 0 && gh > 0) {
                uint8_t *gb = (uint8_t *)malloc((size_t)gw * gh);
                if (gb) {
                    stbtt_MakeGlyphBitmapSubpixel(f, gb, gw, gh, gw, sc, sc, sub, 0, g);
                    for (int y = 0; y < gh; y++)
                        for (int x = 0; x < gw; x++) {
                            int tx = bx + (int)pen + x0 + x, ty = by + y0 + y;
                            if (tx < 0 || ty < 0 || tx >= w || ty >= h) continue;
                            int v = cov[ty * w + tx] + gb[y * gw + x];
                            cov[ty * w + tx] = (uint8_t)(v > 255 ? 255 : v);
                        }
                    free(gb);
                }
            }
        }
        pen += sc * adv;
        if (c == ' ') pen += px * 0.2f;   /* the outline eats into the gap between words */
        prev = g;
        pf = f;
    }
    return pen;
}

static void lerp_px(uint8_t *d, uint32_t rgb, int a)
{
    /* source-over of an opaque colour at coverage a onto d (RGBA) */
    int da = d[3], oa = a + da * (255 - a) / 255;
    if (oa == 0) return;
    for (int k = 0; k < 3; k++) {
        int sc = (int)(rgb >> (16 - 8 * k)) & 255;
        d[k] = (uint8_t)((sc * a + d[k] * da * (255 - a) / 255) / oa);
    }
    d[3] = (uint8_t)oa;
}

static Label *make(App *a, const char *text, int px, uint32_t outline)
{
    Label *L = NULL;
    for (int i = 0; i < CACHE; i++)
        if (g_cache[i].tex && g_cache[i].px == px && g_cache[i].outline == outline && !strcmp(g_cache[i].text, text)) {
            g_cache[i].use = ++g_clock;
            return &g_cache[i];
        }
    if (!init() || strlen(text) >= sizeof L->text) return NULL;
    for (int i = 0; i < CACHE; i++)
        if (!L || !g_cache[i].tex || (L->tex && g_cache[i].use < L->use)) L = &g_cache[i];
    if (L->tex) SDL_DestroyTexture(L->tex);
    memset(L, 0, sizeof *L);

    int pad = 3;
    float adv = layout(text, px, NULL, 0, 0, 0, 0);
    int w = (int)adv + 2 * pad + 4, h = 2 * px + 2 * pad;
    int base = pad + (int)(px * 1.4f + 0.5f);   /* room for accents above and descenders below */
    uint8_t *cov = (uint8_t *)calloc((size_t)w * h, 1);
    uint8_t *ol = (uint8_t *)calloc((size_t)w * h, 1);
    uint8_t *rgba = (uint8_t *)calloc((size_t)w * h, 4);
    if (!cov || !ol || !rgba) { free(cov); free(ol); free(rgba); return NULL; }
    layout(text, px, cov, w, h, pad, base);

    /* the outline: coverage grown by one pixel (the 3x3 maximum) */
    int ix0 = w, iy0 = h, ix1 = -1, iy1 = -1;
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            int m = 0;
            for (int dy = -1; dy <= 1; dy++)
                for (int dx = -1; dx <= 1; dx++) {
                    int xx = x + dx, yy = y + dy;
                    if (xx >= 0 && yy >= 0 && xx < w && yy < h && cov[yy * w + xx] > m) m = cov[yy * w + xx];
                }
            ol[y * w + x] = (uint8_t)m;
            if (cov[y * w + x] > 96) {
                if (x < ix0) ix0 = x;
                if (x > ix1) ix1 = x;
                if (y < iy0) iy0 = y;
                if (y > iy1) iy1 = y;
            }
        }
    uint32_t orgb = outline >> 8;
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            uint8_t *d = rgba + 4 * (y * w + x);
            if (x > 0 && y > 0) lerp_px(d, orgb, ol[(y - 1) * w + x - 1]);   /* shadow */
            lerp_px(d, orgb, ol[y * w + x]);
            lerp_px(d, 0xffffff, cov[y * w + x]);
        }
    L->tex = SDL_CreateTexture(a->ren, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STATIC, w, h);
    if (L->tex) {
        SDL_UpdateTexture(L->tex, NULL, rgba, w * 4);
        SDL_SetTextureScaleMode(L->tex, SDL_SCALEMODE_NEAREST);
        SDL_SetTextureBlendMode(L->tex, SDL_BLENDMODE_BLEND);
    }
    free(cov);
    free(ol);
    free(rgba);
    if (!L->tex) return NULL;
    snprintf(L->text, sizeof L->text, "%s", text);
    L->px = px;
    L->outline = outline;
    L->w = w;
    L->h = h;
    if (ix1 < 0) { ix0 = iy0 = 0; ix1 = iy1 = 0; }
    L->ox = ix0;
    L->oy = iy0;
    L->inkW = ix1 - ix0 + 1;
    L->inkH = iy1 - iy0 + 1;
    L->mid = (float)base - px / 2.0f;
    L->use = ++g_clock;
    return L;
}

float label_width(App *a, const char *text, int px)
{
    Label *L = make(a, text, px, 0x18529cff);
    return L ? (float)L->inkW : 0;
}

void label_draw(App *a, float x, float y, float unit, int px, const char *text, uint32_t outline, int align)
{
    Label *L = make(a, text, px, outline);
    if (!L) return;
    /* x: the ink box's left (align 0), centre (1) or right (2) edge;
       y: the middle of the capitals (cap top to baseline), so words with
       and without descenders sit on one line */
    float left = align == 1 ? x - L->inkW * unit / 2 : align == 2 ? x - L->inkW * unit : x;
    float tx = left - L->ox * unit, ty = y - L->mid * unit;
    /* whole units from the button, so the letters' pixels sit on the art's grid */
    tx = x + SDL_roundf((tx - x) / unit) * unit;
    ty = y + SDL_roundf((ty - y) / unit) * unit;
    SDL_RenderTexture(a->ren, L->tex, NULL, &(SDL_FRect){ tx, ty, L->w * unit, L->h * unit });
}

void game_button(App *a, SDL_FRect r, float unit, bool hot, const char *text)
{
    SDL_Texture *t = view_tex(a, TEX_UI);
    float sv = hot ? 232.0f : 136.0f;
    if (t) {
        float cap = BTN_CAP * unit, wr = r.w - 2 * cap - unit;
        SDL_RenderTexture(a->ren, t, &(SDL_FRect){ 0, sv, BTN_CAP, BTN_H }, &(SDL_FRect){ r.x, r.y, cap, r.h });
        SDL_RenderTexture(a->ren, t, &(SDL_FRect){ BTN_FACE_COL, sv, 1, BTN_H }, &(SDL_FRect){ r.x + cap, r.y, wr, r.h });
        SDL_RenderTexture(a->ren, t, &(SDL_FRect){ BTN_W - BTN_CAP - 1, sv, BTN_CAP + 1, BTN_H },
                          &(SDL_FRect){ r.x + r.w - cap - unit, r.y, cap + unit, r.h });
    } else {
        ui_fill(a->ren, r, hot ? 0xff7b63ff : 0x5ab5ffff);
    }
    if (text && *text)
        /* the art's capitals run from row 6 to the baseline at row 18 */
        label_draw(a, r.x + r.w / 2, r.y + 12.0f * (r.h / BTN_H), unit, 12, text, hot ? 0xd62108ff : 0x18529cff, 1);
}

void label_free(void)
{
    for (int i = 0; i < CACHE; i++) {
        if (g_cache[i].tex) SDL_DestroyTexture(g_cache[i].tex);
        memset(&g_cache[i], 0, sizeof g_cache[i]);
    }
}
