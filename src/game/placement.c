/*
 * placement.c - the original game's test for where a part may be put down
 * (see placement.h). Each routine follows the exe function named beside it,
 * step for step, in the same fixed-point arithmetic.
 */
#include "placement.h"
#include "parts_internal.h"

#include <stddef.h>

typedef struct Pt { int32_t x, y; } Pt;

/* 16.16 multiply, rounded (0x406b80) */
static int32_t mul(int32_t a, int32_t b)
{
    int64_t p = (int64_t)a * b + 0x8000;
    return (int32_t)(p >> 16);
}

/* 16.16 divide, truncated (0x406bc0) */
static int32_t divide(int32_t a, int32_t b)
{
    return (int32_t)(((int64_t)a * 65536) / b);
}

/* 16.16 square root, rounded down (0x406bf0: the DS square root unit) */
static int32_t root(int32_t a)
{
    uint64_t v = (uint64_t)((int64_t)a * 65536), r = 0, bit = 1ull << 62;
    while (bit > v) bit >>= 2;
    while (bit) {
        if (v >= r + bit) { v -= r + bit; r = (r >> 1) + bit; }
        else r >>= 1;
        bit >>= 2;
    }
    return (int32_t)r;
}

/* a point of a shape, in the world (0x407d70): mirrored shapes flip x first */
static Pt to_world(Pt pos, const int32_t *local, int32_t s, int32_t c, bool mirror)
{
    int32_t lx = mirror ? -local[0] : local[0], ly = local[1];
    Pt w = { mul(lx, c) - mul(ly, s) + pos.x, mul(lx, s) + mul(ly, c) + pos.y };
    return w;
}

/* A world offset d from an object at angle a, into that object's own frame
   (the inverse turn, then the mirror). */
static Pt to_local(Pt d, uint16_t a, bool mirror)
{
    uint16_t back = (uint16_t)-a;
    int32_t s = P_S16(back), c = P_C16(back);
    Pt p = { mul(d.x, c) - mul(d.y, s), mul(d.x, s) + mul(d.y, c) };
    if (mirror) p.x = -p.x;
    return p;
}

/* Is point p inside polygon {n, x0, y0, ...}? Counts the edges crossing
   the ray to its right, with their direction (0x407bb0). */
static bool inside(Pt p, const int32_t *poly)
{
    int n = poly[0], count = 0;
    const int32_t *v = poly + 1, *prev = v;
    bool prevLeft = p.x <= prev[0], prevAbove = p.y <= prev[1];
    for (int i = 1; i < n + 1; i++) {
        const int32_t *cur = v + 2 * (i % n);
        bool left = p.x <= cur[0], above = p.y <= cur[1];
        if (prevAbove != above) {
            int step = prevAbove ? -1 : 1;
            if (prevLeft == left) {
                if (prevLeft) count += step;
            } else {
                int32_t cross = divide(mul(cur[0] - prev[0], p.y - prev[1]), cur[1] - prev[1]) + prev[0];
                if (p.x <= cross) count += step;
            }
        }
        prev = cur;
        prevLeft = left;
        prevAbove = above;
    }
    return count != 0;
}

/* Do segments a-b and c-d meet? (0x4078b0) */
static bool segments_meet(Pt a, Pt b, Pt c, Pt d)
{
    int32_t den = mul(c.x - a.x, d.y - a.y) - mul(c.y - a.y, d.x - a.x);
    if (den != 0) {
        int32_t e1 = mul(d.y - a.y, b.x - a.x) - mul(d.x - a.x, b.y - a.y);
        int32_t e2 = mul(c.x - a.x, b.y - a.y) - mul(c.y - a.y, b.x - a.x);
        if (den < 0) return e1 <= 0 && e2 <= 0 && divide(e1 + e2, den) >= 0x10000;
        return e1 >= 0 && e2 >= 0 && divide(e1 + e2, den) >= 0x10000;
    }
    /* a, c and d on one line: touching if a lies between c and d, b lies
       between c and d, or c lies between a and b */
    if (mul(c.x - a.x, d.x - a.x) + mul(c.y - a.y, d.y - a.y) <= 0) return true;
    if (mul(c.x - b.x, d.x - b.x) + mul(c.y - b.y, d.y - b.y) <= 0) return true;
    if (mul(a.x - c.x, b.x - c.x) + mul(a.y - c.y, b.y - c.y) <= 0) return true;
    return false;
}

/* Does segment a-b touch the circle at c with radius r? (0x407570) */
static bool segment_touches_circle(Pt c, int32_t r, Pt a, Pt b)
{
    int32_t rr = mul(r, r);
    int32_t ex = b.x - a.x, ey = b.y - a.y;
    if (mul(ex, c.x - a.x) + mul(ey, c.y - a.y) <= 0)        /* nearest to a */
        return rr >= mul(c.x - a.x, c.x - a.x) + mul(c.y - a.y, c.y - a.y);
    if (mul(-ex, c.x - b.x) + mul(-ey, c.y - b.y) <= 0)      /* nearest to b */
        return rr >= mul(c.x - b.x, c.x - b.x) + mul(c.y - b.y, c.y - b.y);
    int32_t len = root(mul(ex, ex) + mul(ey, ey));          /* nearest inside */
    int32_t dd = mul(c.x - a.x, c.x - a.x) + mul(c.y - a.y, c.y - a.y);
    int32_t along = mul(c.x - a.x, divide(ex, len)) + mul(c.y - a.y, divide(ey, len));
    return rr >= dd - mul(along, along);
}

typedef struct Placed { Pt pos; uint16_t angle; bool mirror; } Placed;

static Placed placed(const StageObj *o)
{
    Placed p = { { o->x, o->y }, o->angle, (o->flags & 1u) != 0 };
    return p;
}

/* polygon against polygon (0x406d50): any edges crossing, or either
   polygon's first corner inside the other */
static bool polygons_overlap(Placed A, const int32_t *pa, Placed B, const int32_t *pb)
{
    int32_t sa = P_S16(A.angle), ca = P_C16(A.angle), sb = P_S16(B.angle), cb = P_C16(B.angle);
    int na = pa[0], nb = pb[0];
    Pt prevA = to_world(A.pos, pa + 1, sa, ca, A.mirror);
    for (int i = 1; i < na + 1; i++) {
        Pt curA = to_world(A.pos, pa + 1 + 2 * (i % na), sa, ca, A.mirror);
        Pt prevB = to_world(B.pos, pb + 1, sb, cb, B.mirror);
        for (int j = 1; j < nb + 1; j++) {
            Pt curB = to_world(B.pos, pb + 1 + 2 * (j % nb), sb, cb, B.mirror);
            if (segments_meet(prevA, curA, prevB, curB)) return true;
            prevB = curB;
        }
        prevA = curA;
    }
    Pt d = { B.pos.x - A.pos.x, B.pos.y - A.pos.y };
    if (inside(to_local(to_world(d, pb + 1, sb, cb, B.mirror), A.angle, A.mirror), pa)) return true;
    Pt e = { A.pos.x - B.pos.x, A.pos.y - B.pos.y };
    return inside(to_local(to_world(e, pa + 1, sa, ca, A.mirror), B.angle, B.mirror), pb);
}

/* polygon against circle {cx, cy, r} (0x407130): any edge touching the
   circle, or its centre inside the polygon */
static bool polygon_circle_overlap(Placed A, const int32_t *pa, Placed B, const int32_t *cb)
{
    int32_t sa = P_S16(A.angle), ca = P_C16(A.angle), sb = P_S16(B.angle), cob = P_C16(B.angle);
    int na = pa[0];
    Pt prev = to_world(A.pos, pa + 1, sa, ca, A.mirror);
    Pt centre = to_world(B.pos, cb, sb, cob, B.mirror);
    for (int i = 1; i < na + 1; i++) {
        Pt cur = to_world(A.pos, pa + 1 + 2 * (i % na), sa, ca, A.mirror);
        if (segment_touches_circle(centre, cb[2], prev, cur)) return true;
        prev = cur;
    }
    Pt d = { B.pos.x - A.pos.x, B.pos.y - A.pos.y };
    return inside(to_local(to_world(d, cb, sb, cob, B.mirror), A.angle, A.mirror), pa);
}

/* circle against circle (0x406c10): centres closer than the radii added */
static bool circles_overlap(Placed A, const int32_t *ca, Placed B, const int32_t *cb)
{
    Pt a = to_world(A.pos, ca, P_S16(A.angle), P_C16(A.angle), A.mirror);
    Pt b = to_world(B.pos, cb, P_S16(B.angle), P_C16(B.angle), B.mirror);
    int32_t dx = b.x - a.x, dy = b.y - a.y, r = ca[2] + cb[2];
    return mul(dx, dx) + mul(dy, dy) < mul(r, r);
}

/* half of a size in pixels, in 1/4096 px (the game's ((v>>1)<<16) >> 4) */
static int32_t half_px(int32_t v) { return (v >> 1) * 4096; }

static const int32_t *box(int32_t buf[11], int32_t x0, int32_t y0, int32_t x1, int32_t y1,
                          int32_t x2, int32_t y2, int32_t x3, int32_t y3)
{
    const int32_t v[11] = { 1, 0, 4, x0, y0, x1, y1, x2, y2, x3, y3 };
    for (int i = 0; i < 11; i++) buf[i] = v[i];
    return buf;
}

const int32_t *place_shape_list(const StageObj *o, int32_t buf[11])
{
    if (o->type >= PART_COUNT) return NULL;
    int32_t w = (int32_t)(o->param & 0xffff), h = (int32_t)(int16_t)(o->param >> 16);
    int32_t W = half_px(w), H = half_px(h);
    switch (o->type) {
    case PT_ASPHALT: case PT_LINOLEUM: case PT_TATAMI: case PT_SAND:
        /* a strip w long whose right end is h higher, 7.4 px above its
           line and 5.4 px below, 0.5 px short at each end (0x4134a0) */
        return box(buf, -W + 0x800, H - 0x7667, W - 0x800, -H - 0x7667,
                   W - 0x800, 0x5666 - H, -W + 0x800, H + 0x5666);
    case PT_CONCRETEWALL: case PT_WALL:
        /* w x h, 0.6 px in from each side (0x420a10) */
        return box(buf, -W + 0x999, H - 0x999, W - 0x999, H - 0x999,
                   W - 0x999, -H + 0x999, -W + 0x999, -H + 0x999);
    case PT_TELPOLE: case PT_COLUMN:
        /* 12.8 px wide, w long, 0.6 px short at each end (0x4290a0) */
        return box(buf, -0x6666, W - 0x999, 0x6666, W - 0x999,
                   0x6666, -W + 0x999, -0x6666, -W + 0x999);
    default:
        return g_placeShapes[o->type];
    }
}

/* size of one shape in a list: a polygon's corners, or a circle */
static int shape_words(const int32_t *s) { return s[0] == 0 ? s[1] * 2 + 2 : 4; }

bool place_objects_overlap(const StageObj *a, const StageObj *b)
{
    int32_t bufA[11], bufB[11];
    const int32_t *la = place_shape_list(a, bufA), *lb = place_shape_list(b, bufB);
    if (!la || !lb) return false;
    part_tables_init();
    Placed A = placed(a), B = placed(b);
    const int32_t *sa = la + 1;
    for (int i = 0; i < la[0]; i++, sa += shape_words(sa)) {
        const int32_t *sb = lb + 1;
        for (int j = 0; j < lb[0]; j++, sb += shape_words(sb)) {
            bool hit;
            if (sa[0] == 0 && sb[0] == 0) hit = polygons_overlap(A, sa + 1, B, sb + 1);
            else if (sa[0] == 0 && sb[0] == 1) hit = polygon_circle_overlap(A, sa + 1, B, sb + 1);
            else if (sa[0] == 1 && sb[0] == 0) hit = polygon_circle_overlap(B, sb + 1, A, sa + 1);
            else hit = circles_overlap(A, sa + 1, B, sb + 1);
            if (hit) return true;
        }
    }
    return false;
}

bool place_blocked(const StageObj *objs, int n, int k)
{
    for (int i = 0; i < n; i++)
        if (i != k && place_objects_overlap(&objs[k], &objs[i])) return true;
    return false;
}
