/* Cutscene speech-bubble outlines (see bubble_shapes.h).
 *
 * Bit-exact reimplementation of the PC exe's three outline builders. They
 * mix integer 20.12 maths with single-precision float helpers, so the float
 * helpers below keep every intermediate in a float variable: the results
 * match the exe when floats are evaluated in single precision (SSE, which
 * is the default on x86-64 and arm; on 32-bit x87 builds use -msse2
 * -mfpmath=sse, the volatile stores then are only a safety net).
 *
 * Shared conventions of the builders:
 *   - the arguments are truncated to int16 and most locals are int16;
 *   - the bubble sits on the top screen strip: its centre is at y = 41 and
 *     its x is kept so the bubble stays 24 px inside the screen sides
 *     (centre + half width <= 232, centre - half width >= 24);
 *   - the tail root follows the speaker's x but is kept away from the
 *     bubble's sides;
 *   - the speaker's "mouth" is taken 32 px above its position (spy - 32).
 */
#include "bubble_shapes.h"

#include <math.h>
#include <stdint.h>

/* ------------------------------------------------------------------ */
/* fixed point / float helpers                                         */

static int s16(int v) { return (int16_t)v; }

/* arithmetic shift right of a signed 64-bit value (the CRT's _allshr,
   0x4735d0), written so it does not rely on implementation-defined >> */
static int64_t asr64(int64_t v, int n)
{
    return v >= 0 ? v >> n : ~((~v) >> n);
}

/* cvttss2si: truncation, with the x86 "integer indefinite" for NaN and
   out-of-range values */
static int f2i(float f)
{
    if (f != f || f >= 2147483648.0f || f < -2147483648.0f) return INT32_MIN;
    return (int)f;
}

/* float -> 20.12, rounding half away from zero (the "+-0.5 then truncate"
   pattern with the constant 0.5f at 0x495a2c; 4096.0f is 0x495b2c) */
static int fx_from_float(float v)
{
    volatile float t = v * 4096.0f;
    t = v > 0.0f ? t + 0.5f : t - 0.5f;
    return f2i(t);
}

/* whole px -> 20.12; the exe goes through the same float rounding, which
   is exact for the small values used here, but keep it literal */
static int fx_int(int v)
{
    volatile float t = (float)(int32_t)((uint32_t)v << 12);
    t = v > 0 ? t + 0.5f : t - 0.5f;
    return f2i(t);
}

static float fx_to_float(int a) { volatile float f = (float)a; f = f / 4096.0f; return f; }

/* 0x40c410: a * b in 20.12 via floats */
static int fx_mul(int a, int b)
{
    float fa = fx_to_float(a), fb = fx_to_float(b);
    volatile float p = fa * fb;
    return fx_from_float(p);
}

/* 0x40c4a0: a / b in 20.12 via floats, computed as (1 / b) * a (constant
   1.0f at 0x495a3c). With plain ints it returns round(a / b * 4096). */
static int fx_div_float(int a, int b)
{
    float fa = fx_to_float(a), fb = fx_to_float(b);
    volatile float inv = 1.0f / fb;
    volatile float q = inv * fa;
    return fx_from_float(q);
}

/* 0x40c380: square root of a 20.12 value (the CRT's double sqrt on the
   float, 0x40b180, rounded back to float) */
static int fx_sqrt(int a)
{
    float fa = fx_to_float(a);
    volatile float s = (float)sqrt((double)fa);
    return fx_from_float(s);
}

/* 0x40b1a0: integer a / b in 20.12, rounded: ((a << 32) / b + 2^19) >> 20,
   all in 64 bits (_allshl, _alldiv, _allshr) */
static int fx_div_int(int a, int b)
{
    int64_t q = ((int64_t)a * 4294967296LL) / (int64_t)b;   /* truncating, as _alldiv */
    return (int)(int32_t)asr64(q + 0x80000, 20);
}

/* (a * b + 0x800) >> 12 in 64 bits, checked to fit 32 bits (0x40b1e0
   aborts otherwise; it cannot happen for the values used here) */
static int fx_mul64(int a, int b)
{
    return (int)(int32_t)asr64((int64_t)a * b + 0x800, 12);
}

/* ------------------------------------------------------------------ */
/* trig tables: the exe's tables are the standard ones, generated here  */

/* 0x4769e0: 4096 (sin, cos) pairs, 1.12; read by 0x406ae0 (sin) and
   0x406b00 (cos) with a 16-bit angle (65536 = full turn) >> 4.
   0x494fe0: arctan table, 129 entries for ratios 0..1 in 1/128 steps,
   angle units (0x2000 = 45 degrees). Both equal round(f(x) * scale). */
static int16_t g_sin[4096], g_cos[4096], g_atan[129];
static int g_tabs_ready;

static void init_tables(void)
{
    if (g_tabs_ready) return;
    const double pi = 3.14159265358979323846;
    for (int i = 0; i < 4096; i++) {
        g_sin[i] = (int16_t)floor(sin(2 * pi * i / 4096) * 4096 + 0.5);
        g_cos[i] = (int16_t)floor(cos(2 * pi * i / 4096) * 4096 + 0.5);
    }
    for (int i = 0; i <= 128; i++)
        g_atan[i] = (int16_t)floor(atan(i / 128.0) * 32768 / pi + 0.5);
    g_tabs_ready = 1;
}

static int sin_fx(int ang) { return g_sin[(ang & 0xffff) >> 4]; }   /* 0x406ae0 */
static int cos_fx(int ang) { return g_cos[(ang & 0xffff) >> 4]; }   /* 0x406b00 */

/* 0x46f720: atan2(y, x) as a 16-bit angle (0 = +x, 0x4000 = +y). The
   octant is found by comparing |y| and |x|; inside it the ratio
   small/large (0x40b1a0, 0..4096) >> 5 indexes the arctan table. The
   result may be negative or above 0xffff; callers mask it to 16 bits. */
static int atan_idx(int y, int x)
{
    int num, den, base, add;
    if (y > 0) {
        if (x > 0) {
            if (x > y)      { num = y; den = x; base = 0;      add = 1; }
            else if (x < y) { num = x; den = y; base = 0x4000; add = 0; }
            else return 0x2000;
        } else if (x < 0) {
            x = -x;
            if (x < y)      { num = x; den = y; base = 0x4000; add = 1; }
            else if (x > y) { num = y; den = x; base = 0x8000; add = 0; }
            else return 0x6000;
        } else return 0x4000;
    } else if (y < 0) {
        y = -y;
        if (x < 0) {
            x = -x;
            if (x > y)      { num = y; den = x; base = -0x8000; add = 1; }
            else if (x < y) { num = x; den = y; base = -0x4000; add = 0; }
            else return 0xa000;
        } else if (x > 0) {
            if (x < y)      { num = x; den = y; base = -0x4000; add = 1; }
            else if (x > y) { num = y; den = x; base = 0;       add = 0; }
            else return 0xe000;
        } else return 0xc000;
    } else {
        return x >= 0 ? 0 : 0x8000;
    }
    if (den == 0) return 0;
    int t = g_atan[fx_div_int(num, den) >> 5];
    return add ? base + t : base - t;
}

/* 0x40c540: walk from p0 through p1 and return where that ray leaves the
   circle of radius r about c (all 20.12): project c onto the line, then
   step sqrt(r^2 - d^2) further along it. */
static void ray_circle_exit(int x0, int y0, int x1, int y1, int cx, int cy, int r,
                            int *ox, int *oy)
{
    int dx = x1 - x0, dy = y1 - y0;
    int len = fx_sqrt(fx_mul(dx, dx) + fx_mul(dy, dy));
    int ux = fx_div_float(dx, len), uy = fx_div_float(dy, len);
    int d = fx_mul(cy - y0, ux) - fx_mul(cx - x0, uy);           /* distance of c from the line */
    if (d < 0) d = -d;
    int half = fx_sqrt(fx_mul(r, r) - fx_mul(d, d));             /* half chord */
    int proj = fx_mul(cx - x0, ux) + fx_mul(cy - y0, uy);        /* foot of c along the ray */
    int fx = fx_mul(proj, ux) + x0, fy = fx_mul(proj, uy) + y0;
    *ox = fx_mul(half, ux) + fx;
    *oy = fx_mul(half, uy) + fy;
}

/* oy for the layout byte 0x4b7ab5 (jump tables 0x40c368 / 0x40d1d4 /
   0x40e5e8 / 0x40e5f8 / 0x40e608) */
static void set_anchor_y(BubblePoly *p, int y, int layout)
{
    switch (layout) {
    case 0: p->oy = fx_int(y); break;
    case 1: p->oy = fx_int(y + 96); break;
    case 2: p->oy = fx_int(192 - y); break;
    case 3: p->oy = fx_int(y + 24); break;
    default: break;   /* exe: left unwritten */
    }
}

#define BUBBLE_TOP 41   /* y of the bubble centre on the top strip */

/* keeps a bubble of half width hw inside x 24..232 */
static int clamp_centre(int cx, int hw)
{
    if (cx + hw > 232) cx = s16(cx - (cx + hw - 232));
    if (cx - hw < 24) cx = s16(cx + (24 - (cx - hw)));
    return cx;
}

/* tail root x: the speaker's x, but if it comes within `edge` px of a side
   of the bubble it is put `edge2` px in from that side */
static int clamp_root(int spx, int cx, int hw, int edge, int edge2)
{
    int tx = spx;
    if (tx > cx + hw - edge) tx = s16(cx + hw - edge2);
    if (tx < cx - hw + edge) tx = s16(cx - hw + edge2);
    return tx;
}

/* ------------------------------------------------------------------ */
/* style 0: box with a tail (0x40b670)                                 */

void bubble_build_box(int spx, int spy, int w, int h, int layout, BubblePoly *out)
{
    init_tables();
    spx = s16(spx); spy = s16(spy); w = s16(w); h = s16(h);

    /* half sizes: text plus a 12 / 8 px margin, never narrower than tall */
    int hw = s16((w + 24) >> 1), hh = s16((h + 16) >> 1);
    if (hh > hw) hw = hh;

    int cx = clamp_centre(spx, hw);
    int root = s16(clamp_root(spx, cx, hw, 15, 20) - cx);   /* tail root, box-relative */

    /* direction from the speaker's mouth to the tail root, 24 px long:
       the tail tip is the root minus it, the fill centre the root plus it */
    int ang = atan_idx((hh + BUBBLE_TOP) - (spy - 32), (root + cx) - spx) & 0xffff;
    int dx = s16(cos_fx(ang) >> 8), dy = s16(sin_fx(ang) >> 8);   /* 16 px */
    dx = s16(dx + (dx >> 1)); dy = s16(dy + (dy >> 1));           /* 24 px */

    out->n = 10;
    out->ox = fx_int(root + cx);
    set_anchor_y(out, hh + BUBBLE_TOP, layout);
    out->hdr[0] = fx_int(root);          /* pivot = tail root at the bottom edge */
    out->hdr[1] = fx_int(hh);
    out->hdr[2] = fx_int(root + dx);     /* fill centre, inside the box */
    out->hdr[3] = fx_int(hh + dy);
    out->text_x = s16(cx - (w >> 1) - 24);
    out->text_y = s16(BUBBLE_TOP - (h >> 1) - 9);

    /* point 0 is the tail tip; then a slightly irregular box drawn
       counter-clockwise from the right foot of the tail: bottom-left,
       a bulge out to the left, top-left, a dip up in the top edge,
       top-right, a nudge out, a bulge right, bottom-right, and back to
       the tail's other foot. */
    const int P[11][2] = {
        { root - dx,        hh - dy },
        { root - 5,         hh + 5 },
        { -hw + 6,          hh + 4 },
        { -hw - 10,         0 },
        { -hw,              -hh },
        { -(hw >> 1),       -hh - 5 },
        { hw - 4,           -hh },
        { hw + 3,           -hh + 3 },
        { hw + 10,          hh >> 1 },
        { hw - 5,           hh + 3 },
        { root + 5,         hh + 5 },
    };
    out->npts = 11;
    for (int i = 0; i < 11; i++) {
        out->x[i] = fx_int(P[i][0]);
        out->y[i] = fx_int(P[i][1]);
    }
}

/* ------------------------------------------------------------------ */
/* shared sizing for the oval bubbles                                  */

/* The ovals hug the text with a padding that shrinks as the text block
   gets taller relative to its width: pad = 32 - 32 * max(0, ratio - 1/4)
   where ratio = th / tw (20.12, floored to whole px). */
static int oval_pad(int ratio)
{
    int t = ratio - 0x400;
    if (t < 0) t = 0;
    int v = fx_mul64(t, 0x20000);         /* t * 32 */
    return s16(32 - s16(v >> 12));
}

/* ------------------------------------------------------------------ */
/* style 1: spiky shout bubble (0x40c6b0)                              */

void bubble_build_shout(int spx, int spy, int w, int h, int layout, BubblePoly *out)
{
    init_tables();
    spx = s16(spx); spy = s16(spy); w = s16(w); h = s16(h);

    /* text box, at least 24 tall and 8 wider than tall */
    int tw = w, th = h;
    if (th < 24) th = 24;
    if (th + 8 > tw) tw = s16(th + 8);
    int pad = oval_pad(fx_div_float(th, tw));
    int rx = s16((tw + pad) >> 1), ry = s16((th + pad) >> 1);   /* ellipse radii */
    int aspect = fx_div_float(ry, rx);                          /* ry / rx, 20.12 */

    int cx = clamp_centre(spx, rx);
    int root = s16(clamp_root(spx, cx, rx, 10, 20) - cx);
    root = s16(root >> 1);              /* halfway to the centre: the tail starts inside */

    /* spike count: one pair per 10 px of w + h, 10..20 pairs */
    int pairs = s16((w + h) / 10);
    if (pairs > 20) pairs = 20;
    if (pairs < 10) pairs = 10;
    int npts = s16(pairs << 1);

    out->n = npts - 1;
    out->ox = fx_int(root + cx);
    set_anchor_y(out, ry + BUBBLE_TOP, layout);
    out->hdr[0] = fx_int(root);         /* pivot: tail root on the bottom of the ellipse */
    out->hdr[1] = fx_int(ry);
    out->hdr[2] = fx_int(root);         /* fill centre: (root, 0), on the centre line */
    out->hdr[3] = 0;
    out->text_x = s16(cx - (w >> 1) - 24);
    out->text_y = s16(BUBBLE_TOP - (h >> 1) - 9);

    /* The outline is built on a circle and squashed vertically by the
       aspect ratio afterwards. Rays fan out from the fill centre (root, 0);
       each stops where it leaves a circle about the bubble centre whose
       radius alternates: even points (the spike tips) use r_spike, odd
       points (the notches between spikes) r_notch = the corner radius
       sqrt(rx^2 + ry^2) + 4 px. r_spike = r_notch + 24 - 12 * aspect px,
       so after the squash the spikes stick out about 12 px top and bottom
       and up to 24 px at the sides. The fan starts half a step before the
       speaker's direction (taken in the un-squashed frame) and covers
       0xf830/0x10000 of a turn in npts - 2 steps (the last point wraps
       slightly past the first; both end up as the tail's feet). */
    int sy = fx_div_float(fx_int(spy), aspect) - fx_int(ry + BUBBLE_TOP);
    int sx = fx_int(spx - (root + cx));
    int a0 = atan_idx(sy, sx) & 0xffff;
    uint32_t acc = (uint32_t)((a0 - 0x8000 / npts) & 0xffff) << 16;   /* 16.16 angle */
    uint32_t step = (uint32_t)(0xf8300000LL / (npts - 2));

    int r_notch = fx_sqrt(fx_int(rx * rx) + fx_int(ry * ry)) + 0x4000;   /* corner radius + 4 px */
    int r_spike = r_notch + 0x18000 - fx_mul64(aspect, 0xc000);
    int fan_x = fx_int(root);

    for (int i = 0; i < npts; i++) {
        int ang = (int)(acc >> 16);
        int px = cos_fx(ang) * 512 + fan_x, py = sin_fx(ang) * 512;   /* 128 px out */
        int r = (i & 1) ? r_notch : r_spike;
        int x, y;
        ray_circle_exit(fan_x, 0, px, py, 0, 0, r, &x, &y);
        out->x[i] = x;
        out->y[i] = fx_mul64(y, aspect);
        acc += step;
    }
    out->npts = npts;

    /* point 0 becomes the tail tip: 55 px (70 when the speaker is far off
       screen, x clamped to -24..280) from the root towards the mouth,
       measured from the bubble's top-strip centre line (y 41). */
    int tsx = spx, tlen = 55;
    if (tsx < -24) { tlen = 70; tsx = -24; }
    if (tsx > 280) { tlen = 70; tsx = 280; }
    int ta = atan_idx((spy - 32) - BUBBLE_TOP, tsx - (cx + root)) & 0xffff;
    out->x[0] = cos_fx(ta) * tlen + fx_int(root);
    out->y[0] = sin_fx(ta) * tlen;

    /* the tail's feet: the spikes either side of it are pulled to their
       mean x, 3 px either side */
    int last = npts - 1;
    int mid = (out->x[1] + out->x[last]) >> 1;
    out->x[1] = mid - 0x3000;
    out->x[last] = mid + 0x3000;
}

/* ------------------------------------------------------------------ */
/* style 2: thought bubble (0x40d1f0)                                  */

int bubble_build_thought(int spx, int spy, int w, int h, int layout, BubblePoly out[3])
{
    init_tables();
    spx = s16(spx); spy = s16(spy); w = s16(w); h = s16(h);

    int tw = w, th = h;
    if (th > tw) tw = th;
    int pad = oval_pad(fx_div_int(th, tw));
    int rx = s16((tw + pad) >> 1), ry = s16((th + pad) >> 1);
    int aspect = fx_div_int(ry, rx);

    int cx = clamp_centre(spx, rx);
    int root = s16(clamp_root(spx, cx, rx, 10, 20) - cx);
    root = s16(root >> 1);

    /* one point per 10 px of w + h, 10..20 points */
    int half = s16((w + h) / 20);
    if (half > 10) half = 10;
    if (half < 5) half = 5;
    int npts = s16(half << 1);

    BubblePoly *m = &out[0];
    m->n = npts - 1;
    m->ox = fx_int(root + cx);
    set_anchor_y(m, ry + BUBBLE_TOP, layout);
    m->hdr[0] = fx_int(root);
    m->hdr[1] = fx_int(ry);
    m->hdr[2] = fx_int(root);
    m->hdr[3] = 0;
    m->text_x = s16(cx - (w >> 1) - 24);
    m->text_y = s16(BUBBLE_TOP - (h >> 1) - 9);

    /* main oval: like the shout's fan but with one radius (corner radius
       + 6 px), starting straight at the speaker and stepping 0xfc18/(n-1)
       so the last point stops just short of the first. The drawing turns
       these points into the cloud's bumps. */
    int sy = fx_div_int(fx_int(spy), aspect) - fx_int(ry + BUBBLE_TOP);
    int sx = fx_int(spx - (root + cx));
    int ang = atan_idx(sy, sx) & 0xffff;
    int r = fx_sqrt(fx_int(rx * rx) + fx_int(ry * ry)) + 0x6000;
    int fan_x = fx_int(root);
    int step = (uint16_t)(0xfc18 / (npts - 1));
    for (int i = 0; i < npts; i++) {
        int px = cos_fx(ang) * 512 + fan_x, py = sin_fx(ang) * 512;
        int x, y;
        ray_circle_exit(fan_x, 0, px, py, 0, 0, r, &x, &y);
        m->x[i] = x;
        m->y[i] = fx_mul64(y, aspect);
        ang = (ang + step) & 0xffff;
    }
    m->npts = npts;

    /* first puff: a heptagon of radius 8 placed a quarter of the way from
       the tail root towards the speaker (x clamped to -8..264) and a
       quarter of the way down to y 90 on the screen. If that point is
       50 px or more from the root it is put 8 px off the quarter point
       measured from the speaker instead. Eight points are written at
       i * 0x2492 (1/7 turn); the drawing uses points 0..n = 0..6 and
       closes back to point 0, so the eighth (0xfffe) is unused. */
    int psx = spx;
    if (psx < -8) psx = -8;
    if (psx > 264) psx = 264;
    psx = s16(psx - cx);
    int pty = s16(90 - BUBBLE_TOP);      /* 49: y 90 relative to the bubble centre */

    BubblePoly *p1 = &out[1];
    p1->n = 6;
    p1->ox = m->ox;
    set_anchor_y(p1, ry + BUBBLE_TOP, layout);
    p1->hdr[0] = fx_int(root);
    p1->hdr[1] = fx_int(ry);
    int q = psx + ((root - psx) >> 2);
    int dq = root - q;
    if (dq < 0) dq = -dq;
    if (dq < 50) p1->hdr[2] = fx_int(root + ((psx - root) >> 2));
    else if (root < q) p1->hdr[2] = fx_int(psx + ((root - psx) >> 2) - 8);
    else p1->hdr[2] = fx_int(psx + ((root - psx) >> 2) + 8);
    p1->hdr[3] = fx_int(ry + ((pty - ry) >> 2));
    p1->text_x = m->text_x; p1->text_y = m->text_y;
    p1->npts = 8;
    for (int i = 0; i < 8; i++) {
        int a = i * 0x2492;
        p1->x[i] = p1->hdr[2] + cos_fx(a) * 8;
        p1->y[i] = p1->hdr[3] + sin_fx(a) * 8;
    }

    /* second puff: radius 6, 15 px on from the first towards the mouth.
       The direction is taken from the first puff's (ox - cx, oy - cy) as
       the exe does (speaker x clamped to -24..280). Six points are
       written at i * 0x3333 (1/5 turn) but n = 4: the drawing uses points
       0..4 and closes, a pentagon; point 5 (0xffff) is unused. */
    int qsx = spx;
    if (qsx < -24) qsx = -24;
    if (qsx > 280) qsx = 280;
    BubblePoly *p2 = &out[2];
    p2->n = 4;
    p2->ox = m->ox;
    set_anchor_y(p2, ry + BUBBLE_TOP, layout);
    p2->hdr[0] = fx_int(root);
    p2->hdr[1] = fx_int(ry);
    int pa = atan_idx((spy - 32) - ((p1->oy - p1->hdr[3]) >> 12),
                      qsx - ((p1->ox - p1->hdr[2]) >> 12)) & 0xffff;
    p2->hdr[2] = cos_fx(pa) * 15 + p1->hdr[2];
    p2->hdr[3] = sin_fx(pa) * 15 + p1->hdr[3];
    p2->text_x = m->text_x; p2->text_y = m->text_y;
    p2->npts = 6;
    for (int i = 0; i < 6; i++) {
        int a = i * 0x3333;
        p2->x[i] = p2->hdr[2] + cos_fx(a) * 6;
        p2->y[i] = p2->hdr[3] + sin_fx(a) * 6;
    }
    return 3;
}

/* ------------------------------------------------------------------ */
/* drawing                                                             */
/*
 * The draw routines (called from 0x40e620 with the pop-in scale 0x4bbf6c as
 * scale x and as scale y, negated for layout 2, and the screen offset
 * 0x4b1680 / 0x4b167c as x, y) all work the same way:
 *
 *   glPushMatrix; glLineWidth(max(1, float at 0x4bb210)); glEnable(BLEND);
 *   glTranslatef(x, y); glTranslatef(ox, oy); glScalef(sx, sy, 1);
 *   glDisable(TEXTURE_2D)
 *   each vertex v (20.12) is taken as int16 (v >> 8) in 1/16 px, and drawn
 *   at ((v >> 8) + offset - (pivot >> 8)) / 16 px, offset in 1/16 px;
 *   points are "jittered" before the >> 8: x += rand() & mask, then
 *   y += rand() & mask, mask 0x3000 (0..3 whole px) unless noted;
 *   the fill centre (hdr[2], hdr[3]) is never jittered;
 *   colours: shadow (1/31, 1/31, 1/31, 15/31) offset (+64, +64) 1/16 px
 *   (4 px; the y offset is -64 when scale y < 0), fill white (1,1,1,1),
 *   outline (10/31, 8/31, 4/31, 1) as GL_LINES of 2 vertices;
 *   each triangle / strip is its own glDrawElements call;
 *   ends with glEnable(TEXTURE_2D), glDisable(BLEND), colour white,
 *   glLineWidth(1), glPopMatrix.
 *
 * rand is the LFSR 0x4696d0 on 0x4afd6c. Each frame 0x469740 (from the
 * cutscene update, 0x40e7f6) bumps a counter 0x4babbf; on reaching 3 it
 * resets it and stores the current seed as the base 0x4afdbc, otherwise it
 * reloads the seed from the base. So the outline "boils" every 3 frames.
 * Seed and base both start at 0x23456789.
 *
 * 0x469780 box and 0x46a2d0 shout: one call draws both passes (pass 0 the
 *   shadow, pass 1 white fill plus outline). The seed is saved on entry
 *   and reloaded at the start of each pass, so both passes jitter alike
 *   (the global ends up advanced by one pass's worth).
 * 0x46ad50 thought (poly, sx, sy, puff, shadow, x, y): one pass per call;
 *   0x40e620 calls it six times: shadow of main, puff1, puff2, then fill
 *   of main, puff1, puff2. puff != 0 sets the jitter mask to 0x1000. Each
 *   call jitters from the current seed and leaves it advanced by
 *   2 * (n + 1) rands, so the shadows do NOT line up with the fills' jitter.
 *
 * bubble_mesh() below reproduces one pass as triangles and line segments in
 * px about the pivot: screen = (x, y) + (ox, oy) / 4096 + scale * v.
 */

/* 0x4696d0: LFSR on the global 0x4afd6c: s = (s << 1) | (bit 2 xor bit 15) */
uint32_t bubble_rand(BubbleRand *r)
{
    uint32_t s = r->s;
    uint32_t b = ((s >> 2) & 1) ^ ((s >> 15) & 1);
    r->s = (s << 1) | b;
    return r->s;
}

typedef struct { int x, y; } V16;   /* 1/16 px */

static V16 jit(const BubblePoly *p, int i, BubbleRand *r, uint32_t mask)
{
    V16 v;
    v.x = s16((int)((uint32_t)p->x[i] + (bubble_rand(r) & mask)) >> 8);
    v.y = s16((int)((uint32_t)p->y[i] + (bubble_rand(r) & mask)) >> 8);
    return v;
}

static V16 raw(int x, int y) { V16 v = { s16(x >> 8), s16(y >> 8) }; return v; }

typedef struct { int ox, oy; int px, py; } Xf;   /* offset and pivot, 1/16 px */

static void put(const Xf *t, V16 v, int offy, float *out)
{
    out[0] = (float)(v.x + t->ox - t->px) / 16.0f;
    out[1] = (float)(v.y + offy - t->py) / 16.0f;
}

static void tri(BubbleMesh *m, const Xf *t, V16 a, V16 b, V16 c, int offy)
{
    if (m->ntri >= BUBBLE_MESH_MAX) return;
    float *o = m->tri[m->ntri++];
    put(t, a, offy, o); put(t, b, offy, o + 2); put(t, c, offy, o + 4);
}

static void seg(BubbleMesh *m, const Xf *t, V16 a, V16 b)
{
    if (m->nseg >= BUBBLE_MESH_MAX) return;
    float *o = m->seg[m->nseg++];
    put(t, a, t->oy, o); put(t, b, t->oy, o + 2);
}

void bubble_mesh(const BubblePoly *p, int style, int shadow, int flip_y, int puff,
                 BubbleRand *rng, BubbleMesh *m)
{
    Xf t = { shadow ? 64 : 0, shadow ? (flip_y ? -64 : 64) : 0,
             s16(p->hdr[0] >> 8), s16(p->hdr[1] >> 8) };
    V16 cen = raw(p->hdr[2], p->hdr[3]);
    int n = p->n;
    m->ntri = m->nseg = 0;

    if (style == 0) {
        /* 0x469780: point 0 is the tail tip (not jittered). Fan triangles
           (prev, cur, centre) round the ring 1..n, then a strip
           (tip, 1, n, centre) closes it through the tail. Outline: each
           ring edge right after its triangle, then n -> tip, tip -> 1. */
        V16 tip = raw(p->x[0], p->y[0]);
        V16 first = jit(p, 1, rng, 0x3000), cur = first, prev;
        for (int i = 1; i <= n - 1; i++) {
            prev = cur;
            cur = jit(p, i + 1, rng, 0x3000);
            if (i & 1) tri(m, &t, prev, cur, cen, t.oy);
            else       tri(m, &t, cur, prev, cen, t.oy);
            if (!shadow) seg(m, &t, prev, cur);
        }
        tri(m, &t, tip, first, cur, t.oy);   /* GL_TRIANGLE_STRIP tip, first, last, centre */
        tri(m, &t, first, cur, cen, t.oy);
        if (!shadow) { seg(m, &t, cur, tip); seg(m, &t, tip, first); }
    } else if (style == 1) {
        /* 0x46a2d0: n is odd; even points are spike tips (point 0 the
           tail), odd points the notches. The last point n is jittered
           first, then for k = 0..n/2 the spike 2k sits between the notches
           2k-1 (n for k = 0) and 2k+1 (n for the last k); point 0 is not
           jittered. Each spike is a strip (spike, prev, cur, centre) and
           outlined prev -> spike -> cur. */
        V16 last = jit(p, n, rng, 0x3000), cur = last, prev, mid;
        int idx = 0;
        for (int k = 0; k <= n >> 1; k++) {
            prev = cur;
            if (k == 0) {
                mid = raw(p->x[0], p->y[0]);
                cur = jit(p, 1, rng, 0x3000);
                idx = 2;
            } else if (k != n >> 1) {
                mid = jit(p, idx, rng, 0x3000);
                cur = jit(p, idx + 1, rng, 0x3000);
                idx += 2;
            } else {
                mid = jit(p, idx, rng, 0x3000);
                cur = last;
            }
            if (k & 1) { tri(m, &t, mid, prev, cur, t.oy); tri(m, &t, prev, cur, cen, t.oy); }
            else       { tri(m, &t, mid, cur, prev, t.oy); tri(m, &t, cur, prev, cen, t.oy); }
            if (!shadow) { seg(m, &t, prev, mid); seg(m, &t, mid, cur); }
        }
    } else {
        /* 0x46ad50: a closed fan over points 0..n (all jittered, mask
           0x1000 for the puffs), triangle (prev, cur, centre) per edge,
           the last edge n -> 0. The fill pass outlines each edge right
           after its triangle. Exe quirk: in the shadow pass the triangles
           of even edges always use +64 for y, ignoring flip_y. */
        uint32_t mask = puff ? 0x1000 : 0x3000;
        V16 first = jit(p, 0, rng, mask), cur = first, prev;
        for (int k = 0; k <= n; k++) {
            prev = cur;
            cur = k != n ? jit(p, k + 1, rng, mask) : first;
            if (k & 1) tri(m, &t, prev, cur, cen, t.oy);
            else       tri(m, &t, cur, prev, cen, shadow ? 64 : 0);
            if (!shadow) seg(m, &t, prev, cur);
        }
    }
}
