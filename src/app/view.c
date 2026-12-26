/*
 * view.c - camera and world rendering.
 *
 * Without the sprite tables the world is drawn as Box2D debug geometry:
 * each part's shapes filled in a per-type colour (static bodies darker,
 * sleeping bodies faded, sensors outlined only), joints as lines.
 */
#include "game/cells.h"
#include "game/anim.h"
#include "game/part_slots.h"
#include "app.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void view_world_to_screen(const App *a, double wx, double wy, float *sx, float *sy)
{
    *sx = (float)((wx - a->cam.cx) * a->cam.zoom + a->view.x + a->view.w * 0.5);
    *sy = (float)((wy - a->cam.cy) * a->cam.zoom + a->view.y + a->view.h * 0.5);
}

void view_screen_to_world(const App *a, float sx, float sy, double *wx, double *wy)
{
    *wx = (sx - a->view.x - a->view.w * 0.5) / a->cam.zoom + a->cam.cx;
    *wy = (sy - a->view.y - a->view.h * 0.5) / a->cam.zoom + a->cam.cy;
}

/* set the zoom exactly (no whole-step snapping), keeping the world point
   under (sx, sy) fixed */
void view_zoom_set(App *a, float sx, float sy, double z)
{
    double wx, wy;
    view_screen_to_world(a, sx, sy, &wx, &wy);
    a->cam.zoom = z;
    a->cam.cx = wx - (sx - a->view.x - a->view.w * 0.5) / z;
    a->cam.cy = wy - (sy - a->view.y - a->view.h * 0.5) / z;
}

void view_zoom_at(App *a, float sx, float sy, double factor)
{
    double wx, wy;
    view_screen_to_world(a, sx, sy, &wx, &wy);
    double z = a->cam.zoom * factor;
    /* whole steps from 1x up, so the pixel art stays sharp */
    if (factor > 1 && a->cam.zoom >= 1) z = floor(a->cam.zoom + 1e-6) + 1;
    else if (factor < 1 && a->cam.zoom > 1) z = ceil(a->cam.zoom - 1e-6) - 1;
    if (z < 0.1) z = 0.1;
    if (z > 16) z = 16;
    a->cam.zoom = z;
    /* keep the world point under the cursor fixed */
    a->cam.cx = wx - (sx - a->view.x - a->view.w * 0.5) / z;
    a->cam.cy = wy - (sy - a->view.y - a->view.h * 0.5) / z;
}

void view_fit(App *a)
{
    double x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    bool any = false;
    if (a->haveSim) {
        for (int i = 0; i < a->sim.nparts; i++) {
            double bx0, by0, bx1, by1;
            if (!sim_part_bounds(&a->sim, i, &bx0, &by0, &bx1, &by1)) {
                const StageObj *o = &a->sim.parts[i].obj;
                bx0 = bx1 = o->x / 4096.0;
                by0 = by1 = o->y / 4096.0;
            }
            if (bx0 < x0) x0 = bx0;
            if (by0 < y0) y0 = by0;
            if (bx1 > x1) x1 = bx1;
            if (by1 > y1) y1 = by1;
            any = true;
        }
    }
    if (!any && a->haveStage) {
        x0 = 0; y0 = 0;
        x1 = STAGE_W;
        y1 = STAGE_H;
        any = true;
    }
    if (!any) { x0 = 0; y0 = 0; x1 = 256; y1 = 192; }
    x0 -= 32; y0 -= 48; x1 += 32; y1 += 32;
    double w = x1 - x0, h = y1 - y0;
    if (w < 256) { x0 -= (256 - w) / 2; w = 256; }
    if (h < 192) { y0 -= (192 - h) / 2; h = 192; }
    double zx = a->view.w / w, zy = a->view.h / h;
    a->cam.zoom = zx < zy ? zx : zy;
    if (a->cam.zoom > 4) a->cam.zoom = 4;
    /* whole-number zoom keeps the pixel art clean (nearest sampling) */
    if (a->cam.zoom >= 1) a->cam.zoom = floor(a->cam.zoom);
    a->cam.cx = x0 + w / 2;
    a->cam.cy = y0 + h / 2;
}

/* ------------------------------------------------------------------ */

static void hsv(double h, double s, double v, double *r, double *g, double *b)
{
    h = fmod(h, 1.0) * 6.0;
    int i = (int)h;
    double f = h - i, p = v * (1 - s), q = v * (1 - s * f), t = v * (1 - s * (1 - f));
    switch (i % 6) {
    case 0: *r = v; *g = t; *b = p; break;
    case 1: *r = q; *g = v; *b = p; break;
    case 2: *r = p; *g = v; *b = t; break;
    case 3: *r = p; *g = q; *b = v; break;
    case 4: *r = t; *g = p; *b = v; break;
    default: *r = v; *g = p; *b = q; break;
    }
}

uint32_t view_part_color(int type)
{
    double r, g, b;
    hsv(0.07 + type * 0.61803398875, 0.55, 0.95, &r, &g, &b);
    return ((uint32_t)(r * 255) << 24) | ((uint32_t)(g * 255) << 16) | ((uint32_t)(b * 255) << 8) | 0xff;
}

static SDL_FColor fcol(uint32_t c, float mulRGB, float alpha)
{
    SDL_FColor f;
    f.r = ((c >> 24) & 255) / 255.0f * mulRGB;
    f.g = ((c >> 16) & 255) / 255.0f * mulRGB;
    f.b = ((c >> 8) & 255) / 255.0f * mulRGB;
    f.a = alpha;
    return f;
}

#define MAXPTS 40

static void xf_px(const b2XForm *xf, b2Vec2 v, double *ox, double *oy)
{
    double c1x = xf->R.col1.x / 65536.0, c1y = xf->R.col1.y / 65536.0;
    double c2x = xf->R.col2.x / 65536.0, c2y = xf->R.col2.y / 65536.0;
    *ox = (xf->position.x + c1x * v.x + c2x * v.y) / 4096.0;
    *oy = (xf->position.y + c1y * v.x + c2y * v.y) / 4096.0;
}

static void draw_poly(App *a, const SDL_FPoint *p, int n, SDL_FColor fill, SDL_FColor line, bool filled)
{
    if (n < 2) return;
    if (filled && n >= 3) {
        SDL_Vertex v[MAXPTS];
        int idx[(MAXPTS - 2) * 3];
        for (int i = 0; i < n; i++) {
            v[i].position = p[i];
            v[i].color = fill;
            v[i].tex_coord.x = v[i].tex_coord.y = 0;
        }
        int k = 0;
        for (int i = 1; i + 1 < n; i++) { idx[k++] = 0; idx[k++] = i; idx[k++] = i + 1; }
        SDL_RenderGeometry(a->ren, NULL, v, n, idx, k);
    }
    SDL_FPoint loop[MAXPTS + 1];
    memcpy(loop, p, sizeof(SDL_FPoint) * (size_t)n);
    loop[n] = p[0];
    SDL_SetRenderDrawColorFloat(a->ren, line.r, line.g, line.b, line.a);
    SDL_RenderLines(a->ren, loop, n + 1);
}

static void draw_shape(App *a, b2Body *body, b2Shape *s, uint32_t color, bool highlight)
{
    const b2XForm *xf = b2Body_GetXForm(body);
    bool isStatic = b2Body_IsStatic(body);
    bool sleeping = b2Body_IsSleeping(body);
    bool sensor = b2Shape_IsSensor(s);
    float mul = isStatic ? 0.55f : 1.0f;
    float alpha = sleeping ? 0.45f : 0.75f;
    SDL_FColor fill = fcol(color, mul, alpha);
    SDL_FColor line = fcol(color, highlight ? 1.3f : 1.0f, 1.0f);
    if (sensor) { line.a = 0.6f; }
    if (highlight) { line.r = line.g = 1.0f; line.b = 0.4f; }

    SDL_FPoint pts[MAXPTS];
    int n = 0;
    if (b2Shape_GetType(s) == e_circleShape) {
        double cx, cy;
        xf_px(xf, b2Shape_GetLocalPosition(s), &cx, &cy);
        double r = b2Shape_GetRadius(s) / 4096.0;
        n = 24;
        for (int i = 0; i < n; i++) {
            double t = i * 2 * M_PI / n;
            view_world_to_screen(a, cx + cos(t) * r, cy + sin(t) * r, &pts[i].x, &pts[i].y);
        }
        draw_poly(a, pts, n, fill, line, !sensor);
        /* radius line shows the body's rotation */
        float sx0, sy0, sx1, sy1;
        double ax = xf->R.col1.x / 65536.0, ay = xf->R.col1.y / 65536.0;
        view_world_to_screen(a, cx, cy, &sx0, &sy0);
        view_world_to_screen(a, cx + ax * r, cy + ay * r, &sx1, &sy1);
        SDL_SetRenderDrawColorFloat(a->ren, line.r, line.g, line.b, line.a);
        SDL_RenderLine(a->ren, sx0, sy0, sx1, sy1);
    } else if (b2Shape_GetType(s) == e_polygonShape) {
        n = b2Shape_GetVertexCount(s);
        if (n > MAXPTS) n = MAXPTS;
        const b2Vec2 *v = b2Shape_GetVertices(s);
        for (int i = 0; i < n; i++) {
            double wx, wy;
            xf_px(xf, v[i], &wx, &wy);
            view_world_to_screen(a, wx, wy, &pts[i].x, &pts[i].y);
        }
        draw_poly(a, pts, n, fill, line, !sensor);
    }
}

static void draw_marker(App *a, double wx, double wy, uint32_t color, const char *label)
{
    float sx, sy;
    view_world_to_screen(a, wx, wy, &sx, &sy);
    SDL_FPoint d[5] = { { sx, sy - 6 }, { sx + 6, sy }, { sx, sy + 6 }, { sx - 6, sy }, { sx, sy - 6 } };
    ui_color(a->ren, color);
    SDL_RenderLines(a->ren, d, 5);
    if (label) ui_text(a, sx + 8, sy - 4, color, label);
}

void view_draw_part_outline(App *a, int part, uint32_t rgba)
{
    if (!a->haveSim || part < 0 || part >= a->sim.nparts) return;
    SimPart *p = &a->sim.parts[part];
    bool any = false;
    for (int bi = 0; bi < p->phys.nbodies; bi++) {
        b2Body *b = p->phys.bodies[bi];
        if (!b) continue;
        for (b2Shape *s = b2Body_GetShapeList(b); s; s = b2Shape_GetNext(s)) {
            draw_shape(a, b, s, rgba, true);
            any = true;
        }
    }
    double x0, y0, x1, y1;
    if (sim_part_bounds(&a->sim, part, &x0, &y0, &x1, &y1)) {
        float sx0, sy0, sx1, sy1;
        view_world_to_screen(a, x0, y0, &sx0, &sy0);
        view_world_to_screen(a, x1, y1, &sx1, &sy1);
        SDL_FRect r = { sx0 - 2, sy0 - 2, sx1 - sx0 + 4, sy1 - sy0 + 4 };
        ui_frame(a->ren, r, rgba);
    }
    if (!any) {
        const StageObj *o = &a->sim.parts[part].obj;
        draw_marker(a, o->x / 4096.0, o->y / 4096.0, rgba, NULL);
    }
}

static void draw_grid(App *a, int step, uint32_t color)
{
    double wx0, wy0, wx1, wy1;
    view_screen_to_world(a, a->view.x, a->view.y, &wx0, &wy0);
    view_screen_to_world(a, a->view.x + a->view.w, a->view.y + a->view.h, &wx1, &wy1);
    if ((wx1 - wx0) / step > 200) return;
    ui_color(a->ren, color);
    for (double x = floor(wx0 / step) * step; x <= wx1; x += step) {
        float sx, sy;
        view_world_to_screen(a, x, 0, &sx, &sy);
        SDL_RenderLine(a->ren, sx, a->view.y, sx, a->view.y + a->view.h);
    }
    for (double y = floor(wy0 / step) * step; y <= wy1; y += step) {
        float sx, sy;
        view_world_to_screen(a, 0, y, &sx, &sy);
        SDL_RenderLine(a->ren, a->view.x, sy, a->view.x + a->view.w, sy);
    }
}

/* ---------------- sprites (cells from the game's own textures) ---------------- */

static SDL_Texture *g_tex[CELL_NTEX];
static bool g_texTried[CELL_NTEX];

static SDL_Texture *sprite_tex(App *a, uint32_t t)
{
    if (t >= CELL_NTEX || !a->gd) return NULL;
    if (g_texTried[t]) return g_tex[t];
    g_texTried[t] = true;
    size_t n = 0;
    uint8_t *d = gd_read(a->gd, g_texNames[t], &n);
    if (!d) return NULL;
    Image im;
    if (img_decode(d, n, true, &im)) {
        SDL_Surface *sf = SDL_CreateSurfaceFrom(im.w, im.h, SDL_PIXELFORMAT_ABGR8888, im.rgba, im.w * 4);
        if (sf) {
            g_tex[t] = SDL_CreateTextureFromSurface(a->ren, sf);
            if (g_tex[t]) {
                SDL_SetTextureScaleMode(g_tex[t], SDL_SCALEMODE_NEAREST);
                SDL_SetTextureBlendMode(g_tex[t], SDL_BLENDMODE_BLEND);
            }
            SDL_DestroySurface(sf);
        }
        img_free(&im);
    }
    SDL_free(d);
    return g_tex[t];
}

/* exe 0x461380 via 0x466970: cell drawn with its pivot on (wx, wy) world px,
   rotated by `ang` (65536 = 360 degrees, clockwise on screen), x mirrored. */
static float g_spriteAlpha = 1.0f;  /* < 1 for the part being placed */

float view_sprite_alpha(float alpha)
{
    float old = g_spriteAlpha;
    g_spriteAlpha = alpha;
    return old;
}
static float g_spriteTint = 1.0f;   /* colour scale, < 1 to darken */
/* the exe's colour for a player's part that is not selected (0x469510
   flag 1: 0x495a28 on red, green and blue) */
#define PLACED_PART_TINT 0.48387095f

static void draw_cell(App *a, int set, int cell, double wx, double wy, uint16_t ang, bool mirror)
{
    if (set < 0 || set >= CELL_NSETS || cell < 0 || cell >= g_cellSets[set].count) return;
    const SpriteCell *c = &g_cellSets[set].cells[cell];
    if (c->w <= 0 || c->h <= 0) return;
    SDL_Texture *t = sprite_tex(a, c->tex);
    if (!t) return;
    float sx, sy;
    view_world_to_screen(a, wx, wy, &sx, &sy);
    sx = floorf(sx + 0.5f);
    sy = floorf(sy + 0.5f);
    float z = (float)a->cam.zoom;
    float px = (float)(mirror ? c->w - c->ox : c->ox) * z, py = (float)c->oy * z;
    SDL_FRect src = { c->u, c->v, c->w, c->h };
    SDL_FRect dst = { sx - px, sy - py, c->w * z, c->h * z };
    SDL_FPoint ctr = { px, py };
    SDL_SetTextureAlphaModFloat(t, g_spriteAlpha);
    SDL_SetTextureColorModFloat(t, g_spriteTint, g_spriteTint, g_spriteTint);
    SDL_RenderTextureRotated(a->ren, t, &src, &dst, ang * (360.0 / 65536.0), &ctr,
                             mirror ? SDL_FLIP_HORIZONTAL : SDL_FLIP_NONE);
}

/* for other screens (cutscenes): a cell at screen position, given scale */
SDL_Texture *view_tex(App *a, int idx) { return idx >= 0 ? sprite_tex(a, (uint32_t)idx) : NULL; }

void view_draw_cell_screen(App *a, int set, int cell, float sx, float sy, float z, bool mirror)
{
    if (set < 0 || set >= CELL_NSETS || cell < 0 || cell >= g_cellSets[set].count) return;
    const SpriteCell *c = &g_cellSets[set].cells[cell];
    if (c->w <= 0 || c->h <= 0) return;
    SDL_Texture *t = sprite_tex(a, c->tex);
    if (!t) return;
    float px = (float)(mirror ? c->w - c->ox : c->ox) * z, py = (float)c->oy * z;
    SDL_FRect src = { c->u, c->v, c->w, c->h };
    SDL_FRect dst = { floorf(sx + 0.5f) - px, floorf(sy + 0.5f) - py, c->w * z, c->h * z };
    SDL_SetTextureAlphaModFloat(t, g_spriteAlpha);
    SDL_SetTextureColorModFloat(t, g_spriteTint, g_spriteTint, g_spriteTint);
    SDL_RenderTextureRotated(a->ren, t, &src, &dst, 0, NULL, mirror ? SDL_FLIP_HORIZONTAL : SDL_FLIP_NONE);
}

/* draw style of the part's frame function: 0 rotate with the body (0x410100
   and the custom ones), 1 snap near right angles (0x4101f0 / 0x40f210),
   2 no rotation (0x4102f0) */
static int sprite_style(int type)
{
    switch (type) {
    case 6: case 15: case 31: case 33: case 37: case 43: case 64: return 1;
    case 4: case 5: case 12: case 16: case 48: case 49: case 50: case 51:
    case 47: case 52: case 53: case 55: case 61: case 75: return 2;
    default: return 0;
    }
}

/* the animation shown before Start (no sprite clock yet): the create
   functions start every part's main sprite (+0x58) on anim 1, which the
   start functions switch to 6 (for most parts the same picture; not for
   21, 24 cart, 39 catapult, 57 puncher, 58 unstable floor, 61 bubble).
   Himawari shows 34. */
static int default_anim(int type) { return type == 0 ? 34 : 1; }

/* Floor strips (types 11, 45, 46, 73; exe draw 0x413920 -> 0x466a10): a
   16 px high band of the type's 32x32 texture, param low 16 bits = length,
   high 16 bits = height difference (left end lower by h/2, right end higher).
   The body angle is ignored. 0x466a10 draws three quads: the middle, L - 16
   long, repeats the texture's top half (rows 0..15) every 32 px from u = 0;
   the 8 px end caps come from its bottom half (rows 16..31), the left one
   from u 8..16 and the right one from u 16..24, outer edges at u 8 and 24. */
static void strip_quad(App *a, SDL_Texture *t, double cx, double cy, double L, double H,
                       double x0, double x1, float u0, float u1, float v0)
{
    SDL_Vertex v[4];
    double xs[2] = { x0, x1 };
    float us[2] = { u0, u1 };
    for (int k = 0; k < 4; k++) {
        int side = (k == 1 || k == 2), bot = k >= 2;
        double x = xs[side];
        double y = (L > 0 ? -H * x / L : 0) + (bot ? 7.0 : -9.0);
        float sx, sy;
        view_world_to_screen(a, cx + x, cy + y, &sx, &sy);
        v[k].position = (SDL_FPoint){ sx, sy };
        v[k].color = (SDL_FColor){ g_spriteTint, g_spriteTint, g_spriteTint, g_spriteAlpha };
        v[k].tex_coord = (SDL_FPoint){ us[side] / 32.0f, (v0 + (bot ? 16.0f : 0.0f)) / 32.0f };
    }
    int idx[6] = { 0, 1, 2, 0, 2, 3 };
    SDL_RenderGeometry(a->ren, t, v, 4, idx, 6);
}

static bool draw_strip(App *a, const SimPart *p)
{
    int type = (int)p->obj.type, tx;
    switch (type) {
    case 11: tx = 37; break;
    case 45: tx = 40; break;
    case 46: tx = 41; break;
    case 73: tx = 44; break;
    default: return false;
    }
    SDL_Texture *t = sprite_tex(a, (uint32_t)tx);
    if (!t || p->phys.nbodies < 1 || !p->phys.bodies[0]) return true;
    b2Vec2 pos = b2Body_GetPosition(p->phys.bodies[0]);
    double cx = (double)((pos.x + 0x400) & ~0xfff) / 4096.0, cy = (double)((pos.y + 0x400) & ~0xfff) / 4096.0;
    double L = (double)(p->obj.param & 0xffff), H = (double)(int16_t)(p->obj.param >> 16);
    double h = L / 2, m = h - 8;            /* the middle runs -m..m */
    /* the middle, its texture repeating every 32 px (GL_REPEAT in the exe);
       SDL has no wrap mode here, so one quad per 32 px span */
    for (double x = -m; x < m; x += 32) {
        double e = x + 32 > m ? m : x + 32;
        strip_quad(a, t, cx, cy, L, H, x, e, 0, (float)(e - x), 0);
    }
    strip_quad(a, t, cx, cy, L, H, -h, -m, 8, 16, 16);     /* left cap */
    strip_quad(a, t, cx, cy, L, H, m, h, 16, 24, 16);      /* right cap */
    return true;
}

/* An axis-aligned piece of a texture on the stage, as the exe's GL quads
   (0x467240, 0x4675b0, 0x467d10): stage rect x0..x1, y0..y1 (px) shows
   texture px u0..u1, v0..v1, the texture repeating (GL_REPEAT) where the
   range runs past its size. SDL has no wrap mode, so the rect is cut at
   every texture repeat into plain quads. */
static void tex_rect(App *a, SDL_Texture *t, double x0, double y0, double x1, double y1,
                     double u0, double v0, double u1, double v1)
{
    float tw, th;
    if (!t || x1 <= x0 || y1 <= y0 || !SDL_GetTextureSize(t, &tw, &th)) return;
    double du = (u1 - u0) / (x1 - x0), dv = (v1 - v0) / (y1 - y0);
    for (double ua = u0; ua < u1 - 1e-9;) {
        double ub = (floor(ua / tw + 1e-9) + 1) * tw;
        if (ub > u1) ub = u1;
        double xa = x0 + (ua - u0) / du, xb = x0 + (ub - u0) / du;
        double ku = floor(ua / tw + 1e-9) * tw;
        for (double va = v0; va < v1 - 1e-9;) {
            double vb = (floor(va / th + 1e-9) + 1) * th;
            if (vb > v1) vb = v1;
            double ya = y0 + (va - v0) / dv, yb = y0 + (vb - v0) / dv;
            double kv = floor(va / th + 1e-9) * th;
            SDL_Vertex v[4];
            double px[4] = { xa, xb, xb, xa }, py[4] = { ya, ya, yb, yb };
            double pu[4] = { ua, ub, ub, ua }, pv[4] = { va, va, vb, vb };
            for (int k = 0; k < 4; k++) {
                float sx, sy;
                view_world_to_screen(a, px[k], py[k], &sx, &sy);
                v[k].position = (SDL_FPoint){ sx, sy };
                v[k].color = (SDL_FColor){ g_spriteTint, g_spriteTint, g_spriteTint, g_spriteAlpha };
                v[k].tex_coord = (SDL_FPoint){ (float)((pu[k] - ku) / tw), (float)((pv[k] - kv) / th) };
            }
            int idx[6] = { 0, 1, 2, 0, 2, 3 };
            SDL_RenderGeometry(a->ren, t, v, 4, idx, 6);
            va = vb;
        }
        ua = ub;
    }
}

/* whole-pixel position of a part's main body, as 0x40f0a0 / 0x40f170 */
static bool part_px(const SimPart *p, double *x, double *y)
{
    if (p->phys.nbodies < 1 || !p->phys.bodies[0]) return false;
    b2Vec2 pos = b2Body_GetPosition(p->phys.bodies[0]);
    *x = (double)((pos.x + 0x400) & ~0xfff) / 4096.0;
    *y = (double)((pos.y + 0x400) & ~0xfff) / 4096.0;
    return true;
}

/* Walls, poles and columns: drawn from textures, never rotated, length L
   = param low 16 bits (and height H = high 16 bits for the walls).
   44 Concrete Wall (0x420e80 -> 0x4675b0): an L x H block, the middle of
      texture 38 (Block_0) repeating, 8 px end caps from texture 39
      (Block_1) u 8..16 and 16..24.
   74 Wall (0x420e80 -> 0x467d10): a framed L x H panel: inside texture 47
      (Wall_2) inset 8 px, its rows 0..H squeezed into the H - 16 px; 8 px
      corners from the parts sheet (7) v 80..88 at u 176 (top left), 192
      (top right), 128 (bottom left), 144 (bottom right); top and bottom
      edges texture 46 (Wall_1) v 0..8 / 8..16; left and right edges
      texture 45 (Wall_0) u 0..8 / 8..16.
   67 Telephone Pole (0x4294d0) / 68 Column (0x429d30): a 16 px shaft of
      texture 42 (Pole) / 43 (Pillar), L - 8 long, centred; a 16 x 32 foot
      at the bottom and an 8 px cap at the top from the parts sheet (7),
      v 80, foot u 0 / 64, cap u 32 / 96. */
static bool draw_textured_part(App *a, const SimPart *p)
{
    int type = (int)p->obj.type;
    if (type != 44 && type != 74 && type != 67 && type != 68) return false;
    double cx, cy;
    if (!part_px(p, &cx, &cy)) return true;
    double L = (double)(p->obj.param & 0xffff), H = (double)(int16_t)(p->obj.param >> 16);
    SDL_Texture *sheet = sprite_tex(a, 7);
    if (type == 67 || type == 68) {
        SDL_Texture *shaft = sprite_tex(a, type == 67 ? 42 : 43);
        double fu = type == 67 ? 0 : 64, cu = type == 67 ? 32 : 96;
        tex_rect(a, shaft, cx - 8, cy - (L - 8) / 2, cx + 8, cy + (L - 8) / 2, 0, 0, 16, L - 8);
        double fy = cy + L / 2 - 16;               /* the foot's centre */
        tex_rect(a, sheet, cx - 8, fy - 16, cx + 8, fy + 16, fu, 80, fu + 16, 112);
        double ty = cy - L / 2 + 4;                /* the cap's centre */
        tex_rect(a, sheet, cx - 8, ty - 4, cx + 8, ty + 4, cu, 80, cu + 16, 88);
        return true;
    }
    double x0 = cx - L / 2, y0 = cy - H / 2, x1 = x0 + L, y1 = y0 + H;
    if (type == 44) {
        SDL_Texture *mid = sprite_tex(a, 38), *cap = sprite_tex(a, 39);
        tex_rect(a, mid, x0 + 8, y0, x1 - 8, y1, 0, 0, L - 16, H);
        tex_rect(a, cap, x0, y0, x0 + 8, y1, 8, 0, 16, H);
        tex_rect(a, cap, x1 - 8, y0, x1, y1, 16, 0, 24, H);
        return true;
    }
    SDL_Texture *in = sprite_tex(a, 47), *tb = sprite_tex(a, 46), *lr = sprite_tex(a, 45);
    tex_rect(a, in, x0 + 8, y0 + 8, x1 - 8, y1 - 8, 0, 0, L - 16, H);
    tex_rect(a, sheet, x0, y0, x0 + 8, y0 + 8, 176, 80, 184, 88);
    tex_rect(a, sheet, x1 - 8, y0, x1, y0 + 8, 192, 80, 200, 88);
    tex_rect(a, sheet, x0, y1 - 8, x0 + 8, y1, 128, 80, 136, 88);
    tex_rect(a, sheet, x1 - 8, y1 - 8, x1, y1, 144, 80, 152, 88);
    tex_rect(a, tb, x0 + 8, y0, x1 - 8, y0 + 8, 0, 0, L - 16, 8);
    tex_rect(a, tb, x0 + 8, y1 - 8, x1 - 8, y1, 0, 8, L - 16, 16);
    tex_rect(a, lr, x0, y0 + 8, x0 + 8, y1 - 8, 0, 0, 8, H - 16);
    tex_rect(a, lr, x1 - 8, y0 + 8, x1, y1 - 8, 8, 0, 16, H - 16);
    return true;
}

/* one rope or string: white, one game pixel wide */
static void draw_cord(App *a, const double *xs, const double *ys, int n)
{
    float w = a->cam.zoom > 0 ? (float)a->cam.zoom : 1;
    ui_color(a->ren, 0xffffffff);
    for (int k = 0; k + 1 < n; k++) {
        float x1, y1, x2, y2;
        view_world_to_screen(a, xs[k], ys[k], &x1, &y1);
        view_world_to_screen(a, xs[k + 1], ys[k + 1], &x2, &y2);
        for (float o = -w / 2; o < w / 2; o += 1) {   /* thickness */
            SDL_RenderLine(a->ren, x1 + o, y1, x2 + o, y2);
            SDL_RenderLine(a->ren, x1, y1 + o, x2, y2 + o);
        }
    }
}

/* a body's position in whole pixels and its 16-bit angle, as the exe's
   draws take them (0x405bf0 + 0x40f0a0, 0x40fc50) */
static void body_px(b2Body *b, double *x, double *y)
{
    b2Vec2 pos = b2Body_GetPosition(b);
    *x = (double)((pos.x + 0x400) & ~0xfff) / 4096.0;
    *y = (double)((pos.y + 0x400) & ~0xfff) / 4096.0;
}

static uint16_t body_ang16(b2Body *b)
{
    return (uint16_t)(((int64_t)b2Body_GetAngle(b) * 0x28be60c0LL + 0x80000000LL) >> 32);
}

/* the first cell of animation `an` of the type's set (for the extra sprites
   that only ever show one picture) */
static int first_cell(int set, int an)
{
    if (set < 0 || set >= ANIM_NSETS || an >= g_animSets[set].count || g_animSets[set].seq[an].count < 1) return -1;
    return g_animSets[set].seq[an].frames[0][0];
}

/* draw_cell with separate x / y scale (0x466970's last two arguments),
   upright */
static void draw_cell_scaled(App *a, int set, int cell, double wx, double wy, double scx, double scy)
{
    if (set < 0 || set >= CELL_NSETS || cell < 0 || cell >= g_cellSets[set].count) return;
    const SpriteCell *c = &g_cellSets[set].cells[cell];
    if (c->w <= 0 || c->h <= 0) return;
    SDL_Texture *t = sprite_tex(a, c->tex);
    if (!t) return;
    float sx, sy;
    view_world_to_screen(a, wx, wy, &sx, &sy);
    sx = floorf(sx + 0.5f);
    sy = floorf(sy + 0.5f);
    float zx = (float)(a->cam.zoom * scx), zy = (float)(a->cam.zoom * scy);
    SDL_FRect src = { c->u, c->v, c->w, c->h };
    SDL_FRect dst = { sx - c->ox * zx, sy - c->oy * zy, c->w * zx, c->h * zy };
    SDL_SetTextureAlphaModFloat(t, g_spriteAlpha);
    SDL_SetTextureColorModFloat(t, g_spriteTint, g_spriteTint, g_spriteTint);
    SDL_RenderTexture(a->ren, t, &src, &dst);
}

static int cur_cell(const Anim *an, int set, int dflt)
{
    return an->on ? anim_cell(an) : first_cell(set, dflt);
}

/* 0x4691d0: a translucent quad along a line, half-widths w1 / w2 screen
   px at its ends (end points rounded to whole stage px, 0x40f0a0) */
static void draw_band(App *a, const int32_t *seg, double w1, double w2)
{
    float x1, y1, x2, y2;
    view_world_to_screen(a, ((seg[0] + 0x400) & ~0xfff) / 4096.0, ((seg[1] + 0x400) & ~0xfff) / 4096.0, &x1, &y1);
    view_world_to_screen(a, ((seg[2] + 0x400) & ~0xfff) / 4096.0, ((seg[3] + 0x400) & ~0xfff) / 4096.0, &x2, &y2);
    double dx = x2 - x1, dy = y2 - y1, l = sqrt(dx * dx + dy * dy);
    if (l <= 0) return;
    double nx = -dy / l, ny = dx / l;
    SDL_FColor c = { 1.0f, 1.0f, 0.0f, 16.0f / 31.0f * g_spriteAlpha };
    SDL_Vertex v[4] = {
        { { (float)(x1 + nx * w1), (float)(y1 + ny * w1) }, c, { 0, 0 } },
        { { (float)(x2 + nx * w2), (float)(y2 + ny * w2) }, c, { 0, 0 } },
        { { (float)(x2 - nx * w2), (float)(y2 - ny * w2) }, c, { 0, 0 } },
        { { (float)(x1 - nx * w1), (float)(y1 - ny * w1) }, c, { 0, 0 } },
    };
    static const int idx[6] = { 0, 1, 2, 0, 2, 3 };
    SDL_SetRenderDrawBlendMode(a->ren, SDL_BLENDMODE_BLEND);
    SDL_RenderGeometry(a->ren, NULL, v, 4, idx, 6);
}

/* Parts drawn from more than one sprite (their own draw functions):
   20 Seesaw     before Start 0x416500: base (anim 7) upright, then the board
                 tipped (angle 0x105b, or 0xefa5 when mirrored), at the record
                 position, neither mirrored; running 0x416630:
                 base at its body (+0x78, bodies[0]) upright, the board at
                 its body (+0x68, bodies[1]) at the board's angle.
   24 Cart       running 0x418480: body (+0x68) and both wheels (+0x7c,
                 +0x80; anim 6) each at their own body and angle, not
                 mirrored. Before Start the generic draw shows anim 1, the
                 whole cart.
   29 Candle     running 0x41a380: the candle, then once lit (+0x78) the
                 flame sprite (+0x84) at the flame body (+0x74), both at their
                 body's angle and mirrored.
   32 Hot-air balloon  0x41b4f0 / 0x41b710: the balloon and the basket
                 sprite (+0x74, anim 7) at the same place, angle and
                 mirroring, then two white cords from body points (48, 0) to
                 (22, 130) and (-47, 0) to (-22, 130) (record offsets,
                 unrotated, before Start).
   56 Jack-in-the-box  running 0x423da0: once sprung, the spring (+0x74,
                 anim 7) at the head, stretched by head travel / 20 px when
                 the head is more than 1 px out, and the head (+0x78, anim 8);
                 then the box upright, not mirrored.
   62 Bubble machine  running 0x427dc0: the machine upright and mirrored, then
                 while the nozzle plays (+0x8c) its sprite (+0x88, anim 8) at
                 the machine +-22 px (the blowing side), -8 px, not mirrored. */
static bool draw_multi(App *a, const SimPart *p)
{
    int type = (int)p->obj.type;
    bool running = sim_game_running(&a->sim);
    if ((type == PT_BALLOON || type == PT_BIGBALLOON) && !running) {
        /* 0x417040 / 0x4267c0: the balloon at its record place and angle,
           mirrored, and its string hanging straight from (0, 12) to (8, 42)
           px below it (big balloon (0, 14) to (8, 44)), unrotated */
        double x = (double)((p->obj.x + 0x400) & ~0xfff) / 4096.0;
        double y = (double)((p->obj.y + 0x400) & ~0xfff) / 4096.0;
        draw_cell(a, type, first_cell(type, 1), x, y, p->obj.angle, (p->obj.flags & 1u) != 0);
        double d = type == PT_BIGBALLOON ? 2 : 0;
        double xs[2] = { x, x + 8 }, ys[2] = { y + 12 + d, y + 42 + d };
        draw_cord(a, xs, ys, 2);
        return true;
    }
    if (type == PT_FLASHLIGHT && running && p->phys.nbodies > 0 && p->phys.bodies[0]) {
        /* 0x418af0: the light first, a band 7 px wide (3.5 px each side,
           scaled with the zoom) along each beam segment, and when a lens
           focuses it a band from the lens (0.5 screen px) to the focus;
           (31, 31, 0) / 31 at alpha 16 / 31 (0x4691d0); then the torch at
           its body's angle, never mirrored */
        int n = (int)(FLASH_BEAM_SEGS(p) & 0xff);
        double z = a->cam.zoom;
        for (int i = 0; i < n && i < 10; i++)
            draw_band(a, p->beam[i], 3.5 * z, 3.5 * z);
        if (FLASH_FOCUSED(p)) draw_band(a, p->focus, 0.5, 3.5 * z);
        double x, y;
        body_px(p->phys.bodies[0], &x, &y);
        draw_cell(a, type, cur_cell(&p->anim, type, 6), x, y, body_ang16(p->phys.bodies[0]), false);
        return true;
    }
    if (type != 20 && type != 24 && type != 29 && type != 32 && type != 56 && type != 62) return false;
    int nb = p->phys.nbodies;
    if (!running) {
        if (type != 20 && type != 32) return false;            /* generic draw */
        double x = (double)((p->obj.x + 0x400) & ~0xfff) / 4096.0;
        double y = (double)((p->obj.y + 0x400) & ~0xfff) / 4096.0;
        if (type == 20) {
            draw_cell(a, 20, first_cell(20, 7), x, y, 0, false);
            /* the board shown tipped: 0x105b (about 23 degrees), 0xefa5 mirrored */
            draw_cell(a, 20, first_cell(20, 1), x, y, (p->obj.flags & 1u) ? 0xefa5 : 0x105b, false);
            return true;
        }
        bool m = (p->obj.flags & 1u) != 0;
        draw_cell(a, 32, first_cell(32, 1), x, y, p->obj.angle, m);
        draw_cell(a, 32, first_cell(32, 7), x, y, p->obj.angle, m);
        double xs[2], ys[2];
        xs[0] = x + 48; ys[0] = y; xs[1] = x + 22; ys[1] = y + 130;
        draw_cord(a, xs, ys, 2);
        xs[0] = x - 47; xs[1] = x - 22;
        draw_cord(a, xs, ys, 2);
        return true;
    }
    if (nb < 1 || !p->phys.bodies[0]) return true;
    b2Body *b0 = p->phys.bodies[0], *b1 = nb > 1 ? p->phys.bodies[1] : NULL;
    bool m = (p->flags & 1u) != 0;
    double x, y;
    body_px(b0, &x, &y);
    switch (type) {
    case 20:
        draw_cell(a, 20, first_cell(20, 7), x, y, 0, false);
        if (b1) {
            body_px(b1, &x, &y);
            draw_cell(a, 20, cur_cell(&p->anim, 20, 6), x, y, body_ang16(b1), false);
        }
        break;
    case 24:
        draw_cell(a, 24, cur_cell(&p->anim, 24, 7), x, y, body_ang16(b0), false);
        for (int k = 1; k < 3 && k < nb; k++) {
            if (!p->phys.bodies[k]) continue;
            body_px(p->phys.bodies[k], &x, &y);
            draw_cell(a, 24, first_cell(24, 6), x, y, body_ang16(p->phys.bodies[k]), false);
        }
        break;
    case 29:
        draw_cell(a, 29, cur_cell(&p->anim, 29, 6), x, y, body_ang16(b0), m);
        if (b1 && p->shape[1] && p->anim2.on) {
            body_px(b1, &x, &y);
            draw_cell(a, p->anim2.set, anim_cell(&p->anim2), x, y, body_ang16(b1), m);
        }
        break;
    case 32: {
        uint16_t an = body_ang16(b0);
        draw_cell(a, 32, cur_cell(&p->anim, 32, 6), x, y, an, m);
        draw_cell(a, 32, cur_cell(&p->anim2, 32, 7), x, y, an, m);
        static const int32_t pts[2][4] = { { 0x30000, 0, 0x16000, 0x82000 }, { -0x2f000, 0, -0x16000, 0x82000 } };
        for (int k = 0; k < 2; k++) {
            double xs[2], ys[2];
            for (int e = 0; e < 2; e++) {
                b2Vec2 w = b2Body_GetWorldPoint(b0, b2V(pts[k][2 * e], pts[k][2 * e + 1]));
                xs[e] = (double)((w.x + 0x400) & ~0xfff) / 4096.0;
                ys[e] = (double)((w.y + 0x400) & ~0xfff) / 4096.0;
            }
            draw_cord(a, xs, ys, 2);
        }
        break;
    }
    case 56:
        if (p->b73 > 0 && b1) {
            double hx, hy;
            body_px(b1, &hx, &hy);
            int32_t t = (int32_t)JACK_HEAD_TRANSLATION(p);
            if (t < -0x10000) {
                /* 0x406bc0(t, -20.0): (t << 16) / -0x140000, then as a 20.12 scale */
                int32_t r = (int32_t)(((int64_t)t << 16) / -0x140000);
                draw_cell_scaled(a, 56, first_cell(56, 7), hx, hy, 1.0, r / 4096.0);
            }
            draw_cell(a, 56, first_cell(56, 8), hx, hy, 0, false);
        }
        draw_cell(a, 56, cur_cell(&p->anim, 56, 6), x, y, 0, false);
        break;
    case 62: {
        draw_cell(a, 62, cur_cell(&p->anim, 62, 6), x, y, 0, m);
        if (BUBBLER_NOZZLE_ANIM(p) == 1 && p->anim2.on) {
            b2Vec2 pos = b2Body_GetPosition(b0);
            int32_t nx = pos.x + (m ? 0x16000 : -0x16000), ny = pos.y - 0x8000;
            draw_cell(a, p->anim2.set, anim_cell(&p->anim2), (double)((nx + 0x400) & ~0xfff) / 4096.0,
                      (double)((ny + 0x400) & ~0xfff) / 4096.0, 0, false);
        }
        break;
    }
    }
    return true;
}

static void draw_part_sprite(App *a, const SimPart *p)
{
    if (draw_strip(a, p) || draw_textured_part(a, p) || draw_multi(a, p)) return;
    int type = (int)p->obj.type;
    /* the pin a cut string leaves has no picture: its draw (0x422d10) only draws the
       string piece it holds (drawn with the ropes) */
    if (type == PT_PIN) return;
    /* 47 iron ball and 59 board & string draw like any other part, at the
       hanging body (bodies[0]); their string is drawn with the ropes */
    if (p->phys.nbodies < 1 || !p->phys.bodies[0]) return;
    int set, cell;
    if (p->anim.on) {
        set = p->anim.set;
        cell = anim_cell(&p->anim);
    } else {
        set = type;
        int an = default_anim(type);
        if (set >= ANIM_NSETS || an >= g_animSets[set].count) return;
        cell = g_animSets[set].seq[an].frames[0][0];
    }
    b2Body *b = p->phys.bodies[0];
    b2Vec2 pos = b2Body_GetPosition(b);
    /* radians (16.16) -> 16-bit angle, as the exe: (a * 0x28be60c0 + 2^31) >> 32 */
    uint16_t ang = (uint16_t)(((int64_t)b2Body_GetAngle(b) * 0x28be60c0LL + 0x80000000LL) >> 32);
    int st = sprite_style(type);
    if (type == 0) {
        /* Himawari's draw 0x42c560: small tilts are drawn upright (|a| <= 1000,
           about 5.5 degrees), 1000..2000 ramps back in as 2|a| - 2000, larger
           angles are kept, so her walking sway doesn't show */
        int16_t d = (int16_t)ang;
        int m = d < 0 ? -d : d;
        if (m <= 0x3e8) ang = 0;
        else if (m < 0x7d0) ang = (uint16_t)(int16_t)(d < 0 ? -(2 * m - 0x7d0) : 2 * m - 0x7d0);
    }
    if (st == 2) ang = 0;
    else if (st == 1) {
        for (int q = 0; q < 4; q++) {
            int16_t d = (int16_t)(uint16_t)(ang - q * 0x4000);
            if (d >= -0x96 && d <= 0x96) { ang = (uint16_t)(q * 0x4000); break; }
        }
    }
    bool mirror = ((sim_game_running(&a->sim) ? p->flags : p->obj.flags) & 1u) != 0;
    /* (pos + 0x400) & ~0xfff: whole pixels, as 0x40f0a0 */
    double wx = (double)((pos.x + 0x400) & ~0xfff) / 4096.0, wy = (double)((pos.y + 0x400) & ~0xfff) / 4096.0;
    draw_cell(a, set, cell, wx, wy, ang, mirror);
    /* Himawari's carried item (anim2, exe obj+0x7c): 0x42c560 draws it right
       after her, with her position, angle and mirroring; the item's own
       carry animation cells put it in her hands. (The two extra words the
       exe pushes for it are not read by the sprite call 0x466970.) */
    if (type == 0 && p->anim2.on && p->anim2.set >= 0)
        draw_cell(a, p->anim2.set, anim_cell(&p->anim2), wx, wy, ang, mirror);
}

/* Stage background (stagedata_u.csv column "background", names in the exe's
   order -> tex/BgMain_bgNNN.img, a 464x384 picture). Drawn fixed to the
   screen, filling the view and anchored to its bottom edge. */
static int stage_bg_index(const App *a)
{
    static const char *const names[16] = {
        "TOWN", "SUPER", "STORE", "PARK", "COLLEGE", "BEACH", "RIVER", "STATION",
        "TOWN_EVE", "SUPER_EVE", "STORE_EVE", "PARK_EVE", "COLLEGE_EVE", "BEACH_EVE",
        "RIVER_EVE", "STATION_EVE" };
    if (!a->info || a->stageId <= 0 || a->stageId >= a->ninfo) return 0;
    const char *b = a->info[a->stageId].background;
    for (int i = 0; b && i < 16; i++) if (!strcmp(b, names[i])) return i;
    return 0;
}

static void draw_background(App *a)
{
    /* the logo tile (BgSub_Ti_001, 128x128) fills the view, fixed to the
       screen; the stage's own 464x384 picture is laid over it at world
       (0,0)..(464,384), the stage's top-left corner and moving with the camera, so the
       tile shows wherever the picture ends */
    SDL_Texture *tile = sprite_tex(a, 51);
    if (tile) {
        float ts = 128 * (a->cam.zoom > 0 ? (float)a->cam.zoom : 1);
        /* each tile a little oversize so rounding to output pixels
           leaves no gap between neighbours */
        for (float y = a->view.y; y < a->view.y + a->view.h; y += ts)
            for (float x = a->view.x; x < a->view.x + a->view.w; x += ts)
                SDL_RenderTexture(a->ren, tile, &(SDL_FRect){ 0, 0, 128, 128 }, &(SDL_FRect){ x, y, ts + 1, ts + 1 });
    }
    SDL_Texture *t = sprite_tex(a, (uint32_t)(52 + stage_bg_index(a)));
    if (!t) return;
    float x0, y0, x1, y1;
    view_world_to_screen(a, 0, 0, &x0, &y0);
    view_world_to_screen(a, 464, 384, &x1, &y1);
    SDL_RenderTexture(a->ren, t, &(SDL_FRect){ 0, 0, 464, 384 }, &(SDL_FRect){ x0, y0, x1 - x0, y1 - y0 });
}

#define SELECTED_PART_LAYER 11
/* draw layer of a part type: descriptor byte +0x14, 0..15 (0x45b950 clamps) */
static int part_draw_layer(uint32_t type)
{
    int l = type < PART_COUNT ? (int)(g_partInfo[type].desc[5] & 0xff) : 8;
    return l > 15 ? 15 : l;
}

void view_draw_world(App *a, bool editing)
{
    SDL_Rect clip = { (int)a->view.x, (int)a->view.y, (int)a->view.w, (int)a->view.h };
    SDL_SetRenderClipRect(a->ren, &clip);
    ui_fill(a->ren, a->view, 0x1c2433ff);
    if (a->texturesOn && !editing) draw_background(a);

    /* stage area */
    if (a->haveStage) {
        double w = STAGE_W, h = STAGE_H;
        float sx0, sy0, sx1, sy1;
        view_world_to_screen(a, 0, 0, &sx0, &sy0);
        view_world_to_screen(a, w, h, &sx1, &sy1);
        SDL_FRect r = { sx0, sy0, sx1 - sx0, sy1 - sy0 };
        if (!a->texturesOn || editing) ui_fill(a->ren, r, 0x26344aff);
        if (editing) {
            draw_grid(a, a->ed.grid >= 4 ? a->ed.grid * (a->cam.zoom < 1.5 ? 4 : 1) : 16, 0x2e3e58ff);
        }
        /* the stage's edge: only without the game's pictures (the game
           draws no outline) */
        if (!a->texturesOn || editing) ui_frame(a->ren, r, 0x5a7090ff);
    }
    /* Box2D world bounds (-28..56 m) - bodies leaving it freeze */
    if (editing || a->debugDraw || !a->texturesOn) {
        float sx0, sy0, sx1, sy1;
        view_world_to_screen(a, -28 * 16.0, -28 * 16.0, &sx0, &sy0);
        view_world_to_screen(a, 56 * 16.0, 56 * 16.0, &sx1, &sy1);
        SDL_FRect r = { sx0, sy0, sx1 - sx0, sy1 - sy0 };
        ui_frame(a->ren, r, 0x804040ff);
    }

    /* with the game's pictures, nothing shows outside the 464 x 384 stage
       (Himawari falling off the bottom disappears, as in the game) */
    if (a->haveStage && a->texturesOn && !editing && !a->debugDraw) {
        float sx0, sy0, sx1, sy1;
        view_world_to_screen(a, 0, 0, &sx0, &sy0);
        view_world_to_screen(a, STAGE_W, STAGE_H, &sx1, &sy1);
        int cx0 = (int)fmaxf(sx0, a->view.x), cy0 = (int)fmaxf(sy0, a->view.y);
        int cx1 = (int)fminf(sx1, a->view.x + a->view.w), cy1 = (int)fminf(sy1, a->view.y + a->view.h);
        SDL_Rect sc = { cx0, cy0, cx1 > cx0 ? cx1 - cx0 : 0, cy1 > cy0 ? cy1 - cy0 : 0 };
        SDL_SetRenderClipRect(a->ren, &sc);
    }
    if (a->haveSim) {
        for (int i = 0; i < a->sim.nparts; i++) {
            SimPart *p = &a->sim.parts[i];
            if (p->gone) continue;   /* removed by the game logic */
            uint32_t col = view_part_color((int)p->obj.type);
            bool any = false;
            bool hasSprite = a->texturesOn && p->obj.type < PART_COUNT && p->phys.nbodies > 0;
            if (hasSprite && !a->debugDraw && !editing) continue;
            for (int bi = 0; bi < p->phys.nbodies; bi++) {
                b2Body *b = p->phys.bodies[bi];
                if (!b) continue;
                for (b2Shape *s = b2Body_GetShapeList(b); s; s = b2Shape_GetNext(s)) {
                    draw_shape(a, b, s, col, false);
                    any = true;
                }
            }
            /* a part whose bodies are all gone (the pin after the
               scissors cut its string) draws nothing extra in the game: mark it only in
               the debug and editor views */
            if (!any && (!a->texturesOn || a->debugDraw || editing)) {
                const char *nm = p->obj.type < PART_COUNT ? g_partInfo[p->obj.type].name_en : NULL;
                if (!nm || !*nm) nm = p->obj.type < PART_COUNT && g_partInfo[p->obj.type].id ? g_partInfo[p->obj.type].id : "?";
                draw_marker(a, p->obj.x / 4096.0, p->obj.y / 4096.0, col, editing ? nm : NULL);
            }
        }
        if (a->texturesOn) {
            int lift = a->liftPart1 > 0 && a->liftPart1 <= a->sim.nparts ? a->liftPart1 - 1 : -1;
            /* each part queues its sprite on draw list 1 at the layer its
               type descriptor gives (byte +0x14, set at e.g. 0x410563),
               lower layers first, same layer in part order */
            /* while placing (0x40ff40 / 0x40ff90) the selected part goes to
               layer 11 in full colour and the player's other parts are
               darkened */
            int sel = a->selPart1 - 1;
            for (int layer = 0; layer <= 15; layer++)
                for (int i = 0; i < a->sim.nparts; i++) {
                    if (a->sim.parts[i].gone || i == lift) continue;
                    int l = i == sel ? SELECTED_PART_LAYER : part_draw_layer(a->sim.parts[i].obj.type);
                    if (l != layer) continue;
                    g_spriteTint = i != sel && i >= a->dimFrom && i < a->dimTo ? PLACED_PART_TINT : 1.0f;
                    draw_part_sprite(a, &a->sim.parts[i]);
                }
            g_spriteTint = 1.0f;
            /* the part being placed: on top of everything, see-through */
            if (lift >= 0 && !a->sim.parts[lift].gone) {
                g_spriteAlpha = a->liftAlpha;
                draw_part_sprite(a, &a->sim.parts[lift]);
                g_spriteAlpha = 1.0f;
            }
        }
        /* ropes and strings: a white line through the rope's points, one
           game pixel wide, as the PC build draws them. While the game runs
           the rope sim holds the points; before Start (no ropes yet) the
           strings of 47 / 59 are drawn straight from the hanging body's
           top to the anchor, as the game shows them in the editor. */
        for (int r = 0; r < sim_rope_count(&a->sim); r++) {
            double xs[128], ys[128];
            int n = sim_rope_points(&a->sim, r, xs, ys, 128);
            draw_cord(a, xs, ys, n);
        }
        if (!sim_game_running(&a->sim))
            for (int i = 0; i < a->sim.nparts; i++) {
                const SimPart *p = &a->sim.parts[i];
                if (p->gone || (p->obj.type != PT_IRONBALL && p->obj.type != PT_BOARDSTRING)) continue;
                if (p->phys.nbodies < 2 || !p->phys.bodies[0] || !p->phys.bodies[1]) continue;
                /* the string's end: the ball's top (0, -0xa800) or the board's (0, -0x4000) */
                b2Vec2 t = b2Body_GetWorldPoint(p->phys.bodies[0],
                    b2V(0, p->obj.type == PT_BOARDSTRING ? -0x4000 : -0xa800));
                b2Vec2 an = b2Body_GetPosition(p->phys.bodies[1]);
                double xs[2] = { t.x / 4096.0, an.x / 4096.0 }, ys[2] = { t.y / 4096.0, an.y / 4096.0 };
                draw_cord(a, xs, ys, 2);
            }
        /* joints: only in debug draw or without textures (the game draws
           none; ropes and strings are drawn above) */
        if (a->sim.world && (a->debugDraw || editing || !a->texturesOn)) {
            for (b2Joint *j = b2World_GetJointList(a->sim.world); j; j = b2Joint_GetNext(j)) {
                b2Vec2 p1 = b2Joint_GetAnchor1(j), p2 = b2Joint_GetAnchor2(j);
                float x1, y1, x2, y2;
                view_world_to_screen(a, p1.x / 4096.0, p1.y / 4096.0, &x1, &y1);
                view_world_to_screen(a, p2.x / 4096.0, p2.y / 4096.0, &x2, &y2);
                ui_color(a->ren, 0xe0e0e0c0);
                SDL_RenderLine(a->ren, x1, y1, x2, y2);
                SDL_FRect d1 = { x1 - 1.5f, y1 - 1.5f, 3, 3 }, d2 = { x2 - 1.5f, y2 - 1.5f, 3, 3 };
                SDL_RenderFillRect(a->ren, &d1);
                SDL_RenderFillRect(a->ren, &d2);
            }
        }
    }
    SDL_SetRenderClipRect(a->ren, NULL);
}

void view_textures_free(App *a)
{
    (void)a;
    for (int i = 0; i < CELL_NTEX; i++) {
        if (g_tex[i]) SDL_DestroyTexture(g_tex[i]);
        g_tex[i] = NULL;
        g_texTried[i] = false;
    }
}
