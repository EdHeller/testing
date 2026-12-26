/*
 * behaviour.c - per-part frame functions (task obj+0x34 while running) and
 * contact handlers (obj+0x60 persisting points, obj+0x64 results), plus the
 * table that dispatches them. Himawari lives in himawari.c.
 *
 * Parts whose running frame function only advances the sprite and draws
 * (exe 0x410090 and 0x4138f0) have no entry: game.c then advances the
 * sprite clock. Exe addresses of every type's functions are listed in
 * docs/GAMEPLAY.md.
 */
#include "game.h"

#include <math.h>
#include <string.h>
#include "parts_internal.h"

/* ---------------- banana (type 1), frame 0x410800 ---------------- */

/* create callback 0x410510: +0x74 box, +0x78 / +0x7c end circles */
static void banana_init(Game *g, SimPart *p)
{
    (void)g;
    b2Body *b = p->phys.nbodies > 0 ? p->phys.bodies[0] : NULL;
    b2Shape *s = b ? b2Body_GetShapeList(b) : NULL;   /* newest first */
    b2Shape *list[3] = { NULL, NULL, NULL };
    for (int k = 0; k < 3 && s; k++, s = b2Shape_GetNext(s)) list[k] = s;
    p->shape[0] = list[2];
    p->shape[1] = list[1];
    p->shape[2] = list[0];
    BANANA_STATE(p) = 0;          /* +0x80: 0 lying, 1 stepped on, 2 flying off */
}

/* Once Himawari stepped on it (her handler sets +0x80 = 1), the banana
   swaps its shapes for a small diamond that collides with nothing, so it
   flies off the stage and the manager removes it. */
static void banana_frame(Game *g, SimPart *p)
{
    (void)g;
    anim_advance(&p->anim, ANIM_DT);
    if (BANANA_STATE(p) != 1) return;
    b2Body *b = p->phys.bodies[0];
    for (int k = 0; k < 3; k++) {
        if (b && p->shape[k]) b2Body_DestroyShape(b, p->shape[k]);
        p->shape[k] = NULL;
    }
    b2ShapeDef d;
    b2PolygonDef_Init(&d);
    d.vertexCount = 4;
    d.vertices[0] = b2V(0, -0x3800);
    d.vertices[1] = b2V(FXF(0.5), 0);
    d.vertices[2] = b2V(0, 0x3800);
    d.vertices[3] = b2V(-FXF(0.5), 0);
    d.friction = FXF(1.0);
    d.density = FXF(2.0);
    d.restitution = 0;
    d.filter.categoryBits = 0;
    d.filter.maskBits = 0;
    p->shape[0] = b2Body_CreateShape(b, &d);
    b2Body_SetMassFromShapes(b);
    BANANA_STATE(p) = 2;
}

/* ---------------- helpers ---------------- */

static b2Body *main_body(const SimPart *p)
{
    return p->phys.nbodies > 0 ? p->phys.bodies[0] : NULL;
}

/* the i-th shape the create callback made on body b (creation order) */
static b2Shape *nth_shape(b2Body *b, int i)
{
    int n = 0;
    for (b2Shape *s = b ? b2Body_GetShapeList(b) : NULL; s; s = b2Shape_GetNext(s)) n++;
    int k = n - 1 - i;
    for (b2Shape *s = b ? b2Body_GetShapeList(b) : NULL; s; s = b2Shape_GetNext(s), k--)
        if (k == 0) return s;
    return NULL;
}

static b2Body *body_of(b2Shape *s) { return b2Shape_GetBody(s); }

/* 0x40f3a0: mirror a polygon def (reverse the order, negate x) */
static void mirror_poly(b2ShapeDef *d)
{
    b2Vec2 v[B2_MAX_POLYGON_VERTICES];
    int n = d->vertexCount;
    for (int i = 0; i < n; i++) v[i] = b2V(-d->vertices[n - 1 - i].x, d->vertices[n - 1 - i].y);
    for (int i = 0; i < n; i++) d->vertices[i] = v[i];
}

/* 0x40f650: mass of a part (Himawari, Fuji-2 and carts count their wheels) */
static fx16 part_mass(const SimPart *o)
{
    fx16 m = 0;
    int nb = o->phys.nbodies;
    switch (o->obj.type) {
    case PT_HIMAWARI: case PT_FUJI2: case PT_CART:
        for (int i = 0; i < nb && i < 3; i++) if (o->phys.bodies[i]) m += b2Body_GetMass(o->phys.bodies[i]);
        return m;
    default:
        return main_body(o) ? b2Body_GetMass(main_body(o)) : 0;
    }
}

/* 0x406ae0 / 0x406b00: sin / cos table of a DS angle, widened (<< 4) */
static fx16 tsin(uint16_t a) { return P_S16(a); }
static fx16 tcos(uint16_t a) { return P_C16(a); }

/* ---------------- bucket / basket (42, 43), frame 0x41fe60 ---------------- */

/* the inner body (+0x74) follows the outer one every frame */
static void bucket_frame(Game *g, SimPart *p)
{
    (void)g;
    b2Body *a = main_body(p), *b = p->phys.nbodies > 1 ? p->phys.bodies[1] : NULL;
    if (a && b) b2Body_SetXForm(b, b2Body_GetWorldPoint(a, b2V(0, 0)), b2Body_GetAngle(a));
    anim_advance(&p->anim, ANIM_DT);
}

/* ---------------- hot-air balloon (32), frame 0x41b440 ---------------- */

static void hotair_init(Game *g, SimPart *p)
{
    (void)g;
    anim_create(&p->anim2, (int)g_partInfo[PT_HOTAIRBALLOON].desc[4], 7);   /* +0x74 basket (0x41b145, 0x41b3fd) */
}

static void hotair_frame(Game *g, SimPart *p)
{
    (void)g;
    anim_advance(&p->anim, ANIM_DT);
    anim_advance(&p->anim2, ANIM_DT);
    b2Body *b = main_body(p);
    if (b) b2Body_ApplyImpulse(b, b2V(0, -FXF(51.0)), b2Body_GetPosition(b));
}

/* ---------------- spring (40), frame 0x41e750, persist 0x41e860 ---------------- */
/* +0x74 plate shape, +0x78.. 8 recently launched parts with byte cooldowns
   at +0x98, +0xa0 "launched this frame", +0xa4/+0xa8 launch force per unit
   mass (25 along the spring's up), +0xac launch count (stops at 100) */
#define SPRING_OBJ(p, k) ((p)->v[1 + (k)])          /* stores part index + 1 */

static void spring_init(Game *g, SimPart *p)
{
    (void)g;
    uint16_t a = p->obj.angle;
    p->shape[0] = nth_shape(main_body(p), 1);
    SPRING_PUSH_X(p) = -game_mul(tsin(a), (fx16)0xfe700000);  /* +0xa4 */
    SPRING_PUSH_Y(p) = game_mul(tcos(a), (fx16)0xfe700000);   /* +0xa8 */
    SPRING_FIRED(p) = 0;                                     /* +0xa0 */
    SPRING_FIRE_COUNT(p) = 0;                                     /* +0xac */
    memset(&SPRING_COOLDOWN(p), 0, 8);                           /* +0x98 cooldown bytes */
    anim_set(&p->anim, 6);
}

static uint8_t *spring_cd(SimPart *p) { return (uint8_t *)&SPRING_COOLDOWN(p); }

static void spring_frame(Game *g, SimPart *p)
{
    if (SPRING_FIRED(p) == 1) {
        anim_restart(&p->anim, 7);
        SPRING_FIRE_COUNT(p) = (int16_t)(SPRING_FIRE_COUNT(p) + 1);
        game_sound(g, SE_SPRING);                    /* 0x41e7bd */
    }
    SPRING_FIRED(p) = 0;
    anim_advance(&p->anim, ANIM_DT);
    uint8_t *cd = spring_cd(p);
    for (int k = 0; k < 8; k++) if (cd[k]) cd[k]--;
}

static void spring_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    SimPart *o = game_part_of_shape(g, c->shape2);
    if ((int16_t)SPRING_FIRE_COUNT(p) >= 100) return;
    if (b2Shape_IsSensor(c->shape2)) return;
    if (c->shape1 != p->shape[0] || !o) return;
    if (o->obj.type == PT_BUBBLE && o->b73 == 0) { o->b73 = 1; SPRING_FIRED(p) = 1; return; }
    if (o->obj.type == PT_EGG && (EGG_STATE(o) & 0xff) == 0) { EGG_STATE(o) |= 1; SPRING_FIRED(p) = 1; return; }
    if (o->obj.type == PT_WATERMELON && (MELON_STATE(o) & 0xff) == 0) { MELON_STATE(o) |= 1; SPRING_FIRED(p) = 1; return; }
    uint8_t *cd = spring_cd(p);
    int oi = (int)(o - g->sim->parts) + 1;
    int free_slot = -1;
    for (int k = 0; k < 8; k++) {
        if (SPRING_OBJ(p, k) == oi && cd[k] > 0) return;
        if (cd[k] == 0) free_slot = k;
    }
    if (free_slot < 0) return;
    if (o->obj.type == PT_HIMAWARI && g->haveHima) g->hima.maxImpulse = 0xc0001;   /* 0x42faa0 */
    if (o->obj.type == PT_FUJI2) FUJI_HIT(o) = 0x50001;
    fx16 m = part_mass(o);
    if (m > 0x20000) m = 0x20000;
    b2Vec2 f = b2V(game_mul(SPRING_PUSH_X(p), m), game_mul(SPRING_PUSH_Y(p), m));
    b2Body *ob = main_body(o);
    if (ob) {
        b2Vec2 v = b2Body_GetLinearVelocity(ob);
        v.y = 0;            /* (the exe also rotates v into the spring frame and drops it) */
        b2Body_SetLinearVelocity(ob, v);
        b2Body_ApplyForce(ob, f, c->position);
    }
    SPRING_OBJ(p, free_slot) = oi;
    cd[free_slot] = 5;
    SPRING_FIRED(p) = 1;
}

/* ---------------- fan (2), frame 0x410f90, persist 0x411220, result 0x4111d0 ---------------- */
/* +0x74 wind sensor (made when switched on), +0x78 on, +0x7c just switched */

static void fan_frame(Game *g, SimPart *p)
{
    anim_advance(&p->anim, ANIM_DT);
    b2Body *b = main_body(p);
    if (FAN_ON(p) == 1 && p->shape[0] == NULL) {
        anim_set(&p->anim, 7);
        b2ShapeDef d;
        b2PolygonDef_Init(&d);
        d.vertexCount = 4;
        d.vertices[0] = b2V(-FXF(4.25), FXF(1.25));
        d.vertices[1] = b2V(-FXF(4.25), -FXF(1.6875));
        d.vertices[2] = b2V(-FXF(0.25), -FXF(1.0625));
        d.vertices[3] = b2V(-FXF(0.25), FXF(0.625));
        if (p->flags & 1u) mirror_poly(&d);
        d.friction = 0;
        d.density = 0;
        d.restitution = 0;
        d.isSensor = true;
        d.filter.categoryBits = 1;
        d.filter.maskBits = 0x40;
        p->shape[0] = b2Body_CreateShape(b, &d);
        b2Body_SetMassFromShapes(b);
        game_sound(g, SE_SWITCH);                    /* 0x41110f */
    }
    if (FAN_ON(p) == 0 && p->shape[0]) {
        anim_set(&p->anim, 6);
        if (b) b2Body_DestroyShape(b, p->shape[0]);
        p->shape[0] = NULL;
    }
}

static void fan_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    if (p->shape[0] && c->shape1 == p->shape[0]) {
        b2Vec2 fc = b2Body_GetWorldCenter(body_of(c->shape1));
        b2Body *ob = body_of(c->shape2);
        b2Vec2 oc = b2Body_GetWorldCenter(ob);
        b2Vec2 d = b2V(oc.x - fc.x, oc.y - fc.y);
        fx16 l2 = game_len2(d);
        fx16 f = (fx16)((uint32_t)(0x14d1000 - l2) << 1);
        if (f > 0x110000) f = 0x110000;
        if (l2 >= 0 && f > 0) {
            b2Vec2_Normalize(&d);
            b2Body_ApplyForce(ob, b2V(game_mul(f, d.x), game_mul(f, d.y)), b2Body_GetWorldCenter(ob));
        }
    }
    if (g->haveHima && c->shape2 == g->hima.sSwitch && FAN_ON(p) == 0) { FAN_ON(p) = 1; FAN_JUST_SWITCHED(p) = 1; }
}

static void fan_result(Game *g, SimPart *p, const b2ContactResult *r)
{
    (void)g;
    if (r->normalImpulse > 0x78000 && FAN_ON(p) == 0) { FAN_ON(p) = 1; FAN_JUST_SWITCHED(p) = 1; }
}

/* ---------------- magnet (3), persist 0x4117f0 ---------------- */

static void magnet_init(Game *g, SimPart *p)
{
    (void)g;
    p->shape[0] = nth_shape(main_body(p), 3);
}

static void magnet_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    (void)g;
    if (c->shape1 != p->shape[0]) return;
    b2Vec2 mp = b2Body_GetPosition(body_of(c->shape1));
    b2Body *ob = body_of(c->shape2);
    b2Vec2 oc = b2Body_GetWorldCenter(ob);
    b2Vec2 d = b2V(oc.x - mp.x, oc.y - mp.y);
    fx16 l2 = game_len2(d);
    fx16 f = (0x9c4000 - l2) >> 2;
    if (f > 0x960000) f = 0x960000;
    if (l2 < 0 || f <= 0) return;
    b2Vec2_Normalize(&d);
    b2Body_ApplyForce(ob, b2V(game_mul(-f, d.x), game_mul(-f, d.y)), b2Body_GetWorldCenter(ob));
}

/* ---------------- flashlight (25): frame 0x418d10, handlers 0x4193e0 / 0x419390 ----------------
   +0x74 (v[0]) = on, +0x78 (v[1]) = pressed, byte +0x7c (v[2]) = beam
   segment count, +0x80 (v[3]) = focused by a lens this frame, +0x84
   (shape[4]) = the focus sensor (a fire shape, see 0x40f550). Himawari's
   switch sensor or a hard enough hit turns the light on. The beam segment
   arrays (+0x88..+0x127) and the focus points (+0x128..+0x137) are only
   drawn, so they are not kept. */

static void flash_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    if (g->haveHima && c->shape2 == g->hima.sSwitch && FLASH_ON(p) == 0) { FLASH_ON(p) = 1; FLASH_PRESSED(p) = 1; game_sound(g, SE_SWITCH); }   /* 0x419436 */
}

static void flash_result(Game *g, SimPart *p, const b2ContactResult *r)
{
    (void)g;
    if (r->normalImpulse > 0x78000 && FLASH_ON(p) == 0) { FLASH_ON(p) = 1; FLASH_PRESSED(p) = 1; game_sound(g, SE_SWITCH); }   /* 0x4193d3 */
}

/* the 129-entry arctangent table at 0x494fe0: atan(i/128) as a DS angle,
   rounded to nearest (checked against the exe for every entry) */
static uint16_t rad_to_ds(fx16 a);

static int16_t atan_tbl(int i)
{
    static int16_t t[129];
    static bool ready;
    if (!ready) {
        for (int k = 0; k <= 128; k++)
            t[k] = (int16_t)floor(atan(k / 128.0) * 32768.0 / M_PI + 0.5);
        ready = true;
    }
    return t[i];
}

/* 0x40b1a0: num/den as a 20.12 ratio, rounded */
static int32_t ratio12(int32_t num, int32_t den)
{
    int64_t q = (int64_t)(((uint64_t)(int64_t)num) << 32) / den;
    return (int32_t)((q + 0x80000) >> 20);
}

/* 0x46f720: DS-style atan2 of (y, x) as a 16-bit angle. Each octant picks
   the smaller coordinate over the larger one, looks the ratio up in the
   table and adds it to / subtracts it from the octant's base angle. */
static int32_t atan2_idx(int32_t y, int32_t x)
{
    int32_t num, den, base;
    bool add;
    if (y > 0) {
        if (x > 0) {
            if (x > y)      { num = y; den = x; base = 0;      add = true; }
            else if (x < y) { num = x; den = y; base = 0x4000; add = false; }
            else return 0x2000;
        } else if (x < 0) {
            x = -x;
            if (x < y)      { num = x; den = y; base = 0x4000; add = true; }
            else if (x > y) { num = y; den = x; base = 0x8000; add = false; }
            else return 0x6000;
        } else return 0x4000;
    } else if (y < 0) {
        y = -y;
        if (x < 0) {
            x = -x;
            if (x > y)      { num = y; den = x; base = -0x8000; add = true; }
            else if (x < y) { num = x; den = y; base = -0x4000; add = false; }
            else return 0xa000;
        } else if (x > 0) {
            if (x < y)      { num = x; den = y; base = -0x4000; add = true; }
            else if (x > y) { num = y; den = x; base = 0;       add = false; }
            else return 0xe000;
        } else return 0xc000;
    } else {
        return x < 0 ? 0x8000 : 0;
    }
    if (den == 0) return 0;
    int32_t t = atan_tbl(ratio12(num, den) >> 5);
    return add ? base + t : base - t;
}

/* 0x4065b0: the beam's ray cast. Walks every shape of every body but
   `skip`, ignoring sensors and shapes with no category bits; an AABB test,
   then TestSegment up to lambda 1. The nearest hit (smallest lambda, first
   found on a tie) moves *p2 onto the hit point. */
static b2Shape *beam_cast(Game *g, b2Body *skip, b2Vec2 p1, b2Vec2 *p2)
{
    b2AABB seg;
    seg.lowerBound = b2V(p1.x < p2->x ? p1.x : p2->x, p1.y < p2->y ? p1.y : p2->y);
    seg.upperBound = b2V(p1.x < p2->x ? p2->x : p1.x, p1.y < p2->y ? p2->y : p1.y);
    fx16 best = 0xa0000;
    b2Shape *hit = NULL;
    for (b2Body *b = b2World_GetBodyList(g->sim->world); b; b = b2Body_GetNext(b)) {
        if (b == skip) continue;
        const b2XForm *xf = b2Body_GetXForm(b);
        for (b2Shape *s = b2Body_GetShapeList(b); s; s = b2Shape_GetNext(s)) {
            if (b2Shape_IsSensor(s)) continue;
            if (b2Shape_GetFilterData(s).categoryBits == 0) continue;
            b2AABB ab;
            b2Shape_ComputeAABB(s, xf, &ab);
            if (!b2AABB_TestOverlap(&seg, &ab)) continue;
            fx16 l;
            b2Vec2 n;
            if (!b2Shape_TestSegment(s, xf, p1, *p2, 0x10000, &l, &n)) continue;
            if (l < best) { best = l; hit = s; }
        }
    }
    if (hit) {
        fx16 r = 0x10000 - best;
        *p2 = b2V(game_mul(best, p2->x) + game_mul(r, p1.x), game_mul(best, p2->y) + game_mul(r, p1.y));
    }
    return hit;
}

static void flash_drop_focus(SimPart *p)
{
    b2Body *b = main_body(p);
    if (b && p->shape[4]) b2Body_DestroyShape(b, p->shape[4]);
    p->shape[4] = NULL;
}

/* frame 0x418d10: up to 10 beam segments (0x40f480 each, length 32 units
   along the light's angle). Mirrors (26) reflect the beam, disco balls (27)
   scatter it to a 1/64-turn step, a lens (28) hit side-on focuses it: the
   focus sensor is rebuilt every frame two units past the hit point. */
static void flash_frame(Game *g, SimPart *p)
{
    b2Body *fb = main_body(p);
    FLASH_BEAM_SEGS(p) = 0;
    FLASH_FOCUSED(p) = 0;
    if (FLASH_ON(p) == 1 && fb) {
        FLASH_BEAM_SEGS(p) = 1;
        b2Vec2 fpos = b2Body_GetPosition(fb);
        b2Body *skip = fb;
        b2Vec2 st = fpos;
        uint16_t a = rad_to_ds(b2Body_GetAngle(fb));
        for (int i = 0; i < 10; i++) {
            b2Vec2 en = b2V(st.x + (tsin(a) << 5), st.y - (tcos(a) << 5));   /* 0x40f480 */
            b2Shape *hs = beam_cast(g, skip, st, &en);
            p->beam[i][0] = st.x; p->beam[i][1] = st.y; p->beam[i][2] = en.x; p->beam[i][3] = en.y;
            if (!hs) continue;
            b2Body *hb = body_of(hs);
            SimPart *ho = (SimPart *)b2Body_GetUserData(hb);
            if ((FLASH_BEAM_SEGS(p) & 0xff) == 10 || !ho) break;
            if (ho->obj.type == PT_MIRROR) {
                uint16_t m = rad_to_ds(b2Body_GetAngle(hb));
                if (((m - 0x4000 - a) & 0xffff) > 0x8000) break;
                a = (uint16_t)(2 * m - 0x8000 - a);
            } else if (ho->obj.type == PT_DISCOBALL) {
                b2Vec2 c = b2Body_GetPosition(hb);
                uint16_t n = (uint16_t)atan2_idx((c.y - en.y) >> 4, (c.x - en.x) >> 4) & 0xfc00;
                a = (uint16_t)(((n << 1) - (a & 0xfc00)) & 0xfc00);
            } else if (ho->obj.type == PT_LENS) {
                if (hs != ho->shape[0]) break;
                uint16_t L = rad_to_ds(b2Body_GetAngle(hb));
                uint16_t d = (uint16_t)(a - L);
                if (d > 0x1000 && d < 0x7000) { FLASH_FOCUSED(p) = 1; L = (uint16_t)(L + 0x4000); }
                if (d > 0x9000 && d < 0xf000) { FLASH_FOCUSED(p) = 1; L = (uint16_t)(L - 0x4000); }
                if (!FLASH_FOCUSED(p)) break;
                b2Vec2 f2 = b2V(en.x + 2 * tsin(L), en.y - 2 * tcos(L));
                p->focus[0] = en.x; p->focus[1] = en.y; p->focus[2] = f2.x; p->focus[3] = f2.y;
                flash_drop_focus(p);
                b2ShapeDef d2;
                b2CircleDef_Init(&d2);
                d2.radius = FXF(0.25);
                d2.localPosition = b2RotateVec(-b2Body_GetAngle(fb), b2V(f2.x - fpos.x, f2.y - fpos.y));
                d2.friction = 0;
                d2.density = FXF(0.5);
                d2.restitution = 0;
                d2.filter.categoryBits = 0x800;
                d2.isSensor = true;
                p->shape[4] = b2Body_CreateShape(fb, &d2);
                b2Body_WakeUp(fb);
                break;
            } else {
                break;
            }
            FLASH_BEAM_SEGS(p) = (FLASH_BEAM_SEGS(p) + 1) & 0xff;
            skip = hb;
            st = en;
        }
    }
    if (!FLASH_FOCUSED(p)) flash_drop_focus(p);
}

static void lens_init(Game *g, SimPart *p)
{
    (void)g;
    p->shape[0] = nth_shape(main_body(p), 0);   /* +0x74: the lens glass (0x4199b0) */
}

/* ---------------- butterfly (5): create 0x411c10, frame 0x411e70, persist 0x412060 ----------------
   shape[0] (+0x74) = the wide sensor-less wing box Himawari reaches for,
   v[1] (+0x78) = frames since the last turn, v[2] (+0x7c) = touched
   something solid this frame. It flutters: a kick up when falling fast,
   a push along its facing (flag bit 0) with a speed cap, and it turns
   round when it bumps into something after 30 frames. */

static void butterfly_init(Game *g, SimPart *p)
{
    (void)g;
    p->shape[0] = nth_shape(main_body(p), 1);
    BUTTERFLY_SINCE_TURN(p) = 0;
    BUTTERFLY_TOUCHED(p) = 0;
}

static void butterfly_frame(Game *g, SimPart *p)
{
    (void)g;
    b2Body *b = main_body(p);
    if (!b) return;
    b2Vec2 v = b2Body_GetLinearVelocity(b);
    if (v.y > 0x20000) b2Body_ApplyImpulse(b, b2V(0, -FXF(1.0)), b2Body_GetWorldCenter(b));
    fx16 push;
    if (p->flags & 1) push = v.x > 0x2cccd ? -0x147b : 0x147b;
    else push = v.x < -0x2cccd ? 0x147b : -0x147b;
    b2Body_ApplyImpulse(b, b2V(push, 0), b2Body_GetWorldCenter(b));
    if (BUTTERFLY_TOUCHED(p) == 1 && BUTTERFLY_SINCE_TURN(p) > 30) {
        BUTTERFLY_SINCE_TURN(p) = 0;
        p->flags ^= 1;
    }
    b2Body_SetAngularVelocity(b, -b2Body_GetAngle(b) << 5);
    BUTTERFLY_TOUCHED(p) = 0;
    BUTTERFLY_SINCE_TURN(p)++;
}

static void butterfly_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    (void)g;
    if (c->shape1 != p->shape[0] && !b2Shape_IsSensor(c->shape2)) BUTTERFLY_TOUCHED(p) = 1;
}

/* ---------------- unstable floor (58): frame 0x424af0, persist 0x425540 ----------------
   b73: 0 idle, 1 shaking, 2 broken. v[0] (+0x74) counts the shake frames,
   shape[4] (+0x84) is the floor box, v[3] (+0x80) the shake offset (drawing only,
   not ported). After 60 frames the floor breaks: the box becomes a small
   non-colliding circle that spins away with two more pieces (+0x78, +0x7c). */

static void ufloor_init(Game *g, SimPart *p)
{
    (void)g;
    p->shape[4] = nth_shape(main_body(p), 0);
}

static b2Shape *ufloor_piece(b2Body *b)
{
    b2ShapeDef d;
    b2CircleDef_Init(&d);
    d.radius = FXF(0.0625);
    d.localPosition = b2V(0, FXF(0.125));
    d.friction = 0xcccd;
    d.restitution = 0;
    d.density = FXF(1.0);
    d.filter.maskBits = 0;
    d.filter.groupIndex = 0;
    b2Shape *s = b2Body_CreateShape(b, &d);
    b2Body_SetMassFromShapes(b);
    return s;
}

static b2Body *ufloor_body(Game *g, SimPart *p, b2Vec2 pos, fx16 ang, b2Vec2 vel, fx16 w)
{
    b2BodyDef bd;
    b2BodyDef_Init(&bd);
    bd.position = pos;
    b2Body *b = b2World_CreateBody(g->sim->world, &bd);
    if (!b) return NULL;
    ufloor_piece(b);
    b2Body_SetXForm(b, pos, ang);
    b2Body_SetMassFromShapes(b);
    b2Body_SetLinearVelocity(b, vel);
    b2Body_SetAngularVelocity(b, w);
    if (p->phys.nbodies < PART_MAX_BODIES) p->phys.bodies[p->phys.nbodies++] = b;
    return b;
}

static void ufloor_frame(Game *g, SimPart *p)
{
    if (p->b73 == 1 && ++FLOOR_SHAKE_FRAMES(p) == 0x3c) {
        p->b73 = 2;
        FLOOR_SHAKE_FRAMES(p) = 0;
        game_sound(g, SE_FLOOR_BREAK);               /* 0x424c32 */
        b2Body *b = main_body(p);
        if (b && p->shape[4]) b2Body_DestroyShape(b, p->shape[4]);
        p->shape[4] = NULL;
        if (b) {
            ufloor_piece(b);
            b2Body_SetLinearVelocity(b, b2V(0, 0));
            b2Body_SetAngularVelocity(b, (fx16)0xffff0000);
            b2Vec2 pos = b2Body_GetPosition(b);
            fx16 ang = b2Body_GetAngle(b);
            ufloor_body(g, p, b2V(pos.x - FXF(0.875), pos.y), ang, b2V((fx16)0xffff0000, FXF(0.5)), (fx16)0xfffe0000);
            ufloor_body(g, p, b2V(pos.x + FXF(0.875), pos.y), ang, b2V(FXF(1.0), FXF(1.5)), 0x20000);
        }
    }
    anim_advance(&p->anim, ANIM_DT);
}

static void ufloor_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    (void)g;
    if (!b2Shape_IsSensor(c->shape2) && p->b73 == 0) p->b73 = 1;
}

/* ---------------- star marker (63): frame 0x4281b0, persist 0x4282a0 ----------------
   v[1] (+0x78) = collected, v[2] (+0x7c, word) = frames since. Any non-sensor
   shape touching it collects it; 15 frames later it counts (GC_STAR). */

static void star_frame(Game *g, SimPart *p)
{
    if (STAR_COLLECTED(p) != 0 && (int16_t)STAR_SINCE(p) < 0x1e) {
        STAR_SINCE(p) = (int16_t)(STAR_SINCE(p) + 1);
        if (STAR_SINCE(p) == 2) game_sound(g, SE_STAR);   /* 0x428219 */
        if (STAR_SINCE(p) == 0xf) game_count(g, GC_STAR);
    }
    if (!anim_playing(&p->anim, 7)) anim_set(&p->anim, 8);
    anim_advance(&p->anim, ANIM_DT);
}

static void star_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    (void)g;
    if (!b2Shape_IsSensor(c->shape2) && STAR_COLLECTED(p) == 0) {
        STAR_COLLECTED(p) = 1;
        anim_set(&p->anim, 7);
    }
}


/* ---------------- balloon (22): create 0x4172c0, frame 0x4175d0, persist 0x417910 ----------------
   shape[0] (+0x74) float circle, shape[1] (+0x78) knot box, shape[2] (+0x7c)
   burst sensor, v[4] (+0x84) hit by a dart, v[5] (+0x88) state 0 float /
   1 burst / 2 gone, v[6] (+0x8c, word) frames since the burst. (+0x80 is the
   string, drawing only.) */

static void balloon_init(Game *g, SimPart *p)
{
    (void)g;
    p->shape[0] = nth_shape(main_body(p), 0);
    p->shape[1] = nth_shape(main_body(p), 1);
}

/* the shapes a burst balloon keeps: a tiny circle that collides with nothing
   and, for one frame, a sensor that bursts neighbours (category 0x400) */
static void balloon_burst(SimPart *p, fx16 sensorRadius)
{
    b2Body *b = main_body(p);
    if (b && p->shape[0]) b2Body_DestroyShape(b, p->shape[0]);
    p->shape[0] = NULL;
    if (b && p->shape[1]) b2Body_DestroyShape(b, p->shape[1]);
    p->shape[1] = NULL;
    b2ShapeDef d;
    b2CircleDef_Init(&d);
    d.radius = FXF(0.0625);
    d.friction = 0;
    d.density = FXF(1.0);
    d.restitution = 0;
    d.filter.categoryBits = 0;
    d.filter.maskBits = 0;
    p->shape[0] = b2Body_CreateShape(b, &d);
    b2CircleDef_Init(&d);
    d.radius = sensorRadius;
    d.isSensor = true;
    d.friction = 0;
    d.restitution = 0;
    d.density = 0;
    d.filter.categoryBits = 0x400;
    d.filter.maskBits = 0x400;
    p->shape[2] = b2Body_CreateShape(b, &d);
    b2Body_WakeUp(b);                       /* 0x40fd10 */
}

/* frame 0x4175d0 (balloon) / 0x426c50 (big balloon): they differ in the
   lift, the burst radius and the counter */
static void balloon_common(Game *g, SimPart *p, fx16 lift, fx16 burst, int counter)
{
    anim_advance(&p->anim, ANIM_DT);
    b2Body *b = main_body(p);
    switch (BALLOON_STATE(p)) {
    case 0:
        b2Body_ApplyImpulse(b, b2V(0, lift), b2Body_GetWorldCenter(b));
        b2Body_SetAngularVelocity(b, (-b2Body_GetAngle(b)) >> 5);
        if (BALLOON_DART_HIT(p) == 1) {
            balloon_burst(p, burst);
            anim_set(&p->anim, 7);
            BALLOON_STATE(p) = 1;
            game_sound(g, SE_BALLOON);               /* 0x41780c, 0x426e8c */
        }
        break;
    case 1:
        if (b && p->shape[2]) b2Body_DestroyShape(b, p->shape[2]);
        p->shape[2] = NULL;
        BALLOON_STATE(p) = 2;
        /* fall through */
    case 2:
        if ((int16_t)BALLOON_SINCE_BURST(p) < 0x14) BALLOON_SINCE_BURST(p) = (int16_t)(BALLOON_SINCE_BURST(p) + 1);
        if (BALLOON_SINCE_BURST(p) == 0xf) game_count(g, counter);
        break;
    default:
        break;
    }
}

static void balloon_frame(Game *g, SimPart *p)
{
    balloon_common(g, p, (fx16)0xffff2e14, 0x30000, GC_BALLOON_POP);
}

/* big balloon (60): create 0x426940, same fields as the balloon */
static void bigballoon_frame(Game *g, SimPart *p)
{
    balloon_common(g, p, (fx16)0xfffe8ccd, 0x35000, 12);
}

/* a dart's point (its sensor) bursts it */
static void balloon_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    SimPart *o = game_part_of_shape(g, c->shape2);
    if (o && o->obj.type == PT_DART && b2Shape_IsSensor(c->shape2)) BALLOON_DART_HIT(p) = 1;
}


/* ---------------- Fuji-2 (13): create 0x413e60, frame 0x414850 ----------------
   persist 0x414e90, result 0x414e50. Bodies: +0x68 chassis (bodies[0]),
   +0x7c / +0x84 wheels (bodies[1], [2]); joints +0x90 / +0x94 wheel motors.
   shape[0] (+0x74) chassis polygon, shape[1] (+0x78) cab circle, shape[3]
   (+0x80) / shape[5] (+0x88) wheel circles, shape[6] (+0x8c) Himawari's
   boarding sensor (pose 0 only).
   v[9]  (+0x98) strongest hit this frame (0x50001 for a blast)
   v[10] (+0x9c, word) frames in the current state (stops at 10000)
   v[11] (+0xa0) state: 0 parked, 1 driving, 2 braking, 4 turning, 3 turned
   v[12] (+0xa4) frames since a wheel touched something solid
   v[13] (+0xa8, word) Himawari boarding timer; byte +0xaa (bits 16..23)
         side of the last blast: 1 from the right (drive left) / 2
   v[14] (+0xac, word) engine sound timer */
#define FUJI_BOARD_TIMER(p) (FUJI_BOARDING(p) & 0xffff)          /* word +0xa8 */
#define FUJI_BOARD_SIDE(p) ((FUJI_BOARDING(p) >> 16) & 0xff)     /* byte +0xaa */

static void fuji2_init(Game *g, SimPart *p)
{
    (void)g;
    b2Body *b = main_body(p);
    p->shape[6] = nth_shape(b, 0);
    p->shape[0] = nth_shape(b, 1);
    p->shape[1] = nth_shape(b, 2);
    p->shape[3] = p->phys.nbodies > 1 ? nth_shape(p->phys.bodies[1], 0) : NULL;
    p->shape[5] = p->phys.nbodies > 2 ? nth_shape(p->phys.bodies[2], 0) : NULL;
}

/* 0x414230: replace every shape for pose 0 (parked, with the boarding
   sensor) or pose 1 (driving, body raised) */
static void fuji2_rebuild(SimPart *p, int pose)
{
    static const fx16 vx[2][7] = {
        { 0xb000, 0x4000, -0x3000, -0x7000, -0x9000, 0x6000, 0xb000 },
        { 0x7000, 0x3000, -0x3000, -0x7000, -0x9000, 0x5000, 0x7000 } };
    static const fx16 vy[2][7] = {
        { -0x2b34, -0x1000, -0x1000, -0x5000, -0xc000, -0xc000, -0x7000 },
        { -0x5000, -0x1334, -0x1334, -0x5000, -0x10000, -0x10000, -0xe000 } };
    static const b2Vec2 cab[2] = { { -0x6800, -0x9000 }, { -0x7000, -0x11000 } };
    b2Body *b = main_body(p);
    b2Body *w1 = p->phys.nbodies > 1 ? p->phys.bodies[1] : NULL;
    b2Body *w2 = p->phys.nbodies > 2 ? p->phys.bodies[2] : NULL;
    bool m = (p->flags & 1u) != 0;
    if (!b || !w1 || !w2) return;
    if (p->shape[0]) b2Body_DestroyShape(b, p->shape[0]);
    p->shape[0] = NULL;
    if (p->shape[1]) b2Body_DestroyShape(b, p->shape[1]);
    p->shape[1] = NULL;
    if (p->shape[6]) b2Body_DestroyShape(b, p->shape[6]);
    p->shape[6] = NULL;
    if (p->shape[3]) b2Body_DestroyShape(w1, p->shape[3]);
    p->shape[3] = NULL;
    if (p->shape[5]) b2Body_DestroyShape(w2, p->shape[5]);
    p->shape[5] = NULL;

    b2ShapeDef d;
    if (pose == 0) {
        b2PolygonDef_Init(&d);
        b2PolygonDef_SetAsOrientedBox(&d, FXF(0.75), FXF(0.125), b2V(-FXF(0.1875), -FXF(0.5)), 0);
        d.friction = 0;
        d.density = 0;
        d.restitution = 0;
        d.isSensor = true;
        d.filter.categoryBits = 8;
        d.filter.maskBits = 0x10;
        if (m) mirror_poly(&d);
        p->shape[6] = b2Body_CreateShape(b, &d);
    }
    b2PolygonDef_Init(&d);
    d.vertexCount = 7;
    for (int i = 0; i < 7; i++) d.vertices[i] = b2V(vx[pose][i], vy[pose][i]);
    if (m) mirror_poly(&d);
    d.friction = FXF(1.0);
    d.density = FXF(2.0);
    d.restitution = 0;
    d.filter.categoryBits = 0x440;
    p->shape[0] = b2Body_CreateShape(b, &d);

    b2CircleDef_Init(&d);
    d.radius = FXF(0.5);
    d.localPosition = cab[pose];
    if (m) d.localPosition.x = -d.localPosition.x;     /* 0x40f460 */
    d.friction = FXF(1.0);
    d.density = 0x199a;
    d.restitution = 0;
    d.filter.categoryBits = 1;
    p->shape[1] = b2Body_CreateShape(b, &d);

    b2CircleDef_Init(&d);
    d.radius = 0x4800;
    d.density = 0xcccd;
    d.friction = FXF(1.0);
    d.restitution = 0;
    d.localPosition = b2V(0, 0);
    d.filter.categoryBits = 1;
    p->shape[3] = b2Body_CreateShape(w1, &d);

    b2CircleDef_Init(&d);
    d.radius = 0x4800;
    d.density = FXF(0.5);
    d.friction = FXF(1.0);
    d.restitution = 0;
    d.localPosition = b2V(0, 0);
    d.filter.categoryBits = 1;
    p->shape[5] = b2Body_CreateShape(w2, &d);

    b2Body_SetMassFromShapes(b);
    b2Body_SetMassFromShapes(w1);
    b2Body_SetMassFromShapes(w2);
    b2Body_WakeUp(b);
}

static void fuji2_motors(SimPart *p, fx16 torque, fx16 speed)
{
    for (int k = 0; k < 2; k++) {
        b2Joint *j = p->phys.njoints > k ? p->phys.joints[k] : NULL;
        if (j) b2Joint_SetMaxMotorTorque(j, torque);
    }
    for (int k = 0; k < 2; k++) {
        b2Joint *j = p->phys.njoints > k ? p->phys.joints[k] : NULL;
        if (j) b2Joint_SetMotorSpeed(j, speed);
    }
}

static void fuji2_frame(Game *g, SimPart *p)
{
    (void)g;
    anim_advance(&p->anim, ANIM_DT);
    switch (FUJI_STATE(p)) {
    case 0:                                         /* 0x4148bc */
        if (FUJI_BOARD_TIMER(p) == 1) {
            if (main_body(p) && p->shape[6]) b2Body_DestroyShape(main_body(p), p->shape[6]);
            p->shape[6] = NULL;
        }
        if (FUJI_BOARD_TIMER(p) >= 1) {
            int t = (FUJI_BOARD_TIMER(p) + 1) & 0xffff;
            if (t >= 0x3c) {
                t = 0;
                FUJI_BOARDING(p) = (FUJI_BOARDING(p) & ~0xffff) | t;
                fuji2_rebuild(p, 0);
            }
            FUJI_BOARDING(p) = (FUJI_BOARDING(p) & ~0xffff) | t;
        } else if (FUJI_HIT(p) > 0x50000) {
            if (FUJI_BOARD_SIDE(p) == 1) p->flags |= 1u;
            if (FUJI_BOARD_SIDE(p) == 2) p->flags &= ~1u;
            FUJI_STATE_FRAMES(p) = 0;
            fuji2_motors(p, 0x28000, (p->flags & 1u) ? 0xf0000 : (fx16)0xfff10000);
            fuji2_rebuild(p, 1);
            anim_set(&p->anim, 7);
            FUJI_STATE(p) = 1;
            FUJI_ENGINE_SOUND(p) = 0;
            game_sound(g, SE_FUJI2_START);           /* 0x414a63 */
        }
        break;
    case 1:                                         /* 0x414a7c */
        if ((FUJI_STATE_FRAMES(p) & 0xffff) == 5) game_count(g, GC_FUJI2);
        if ((FUJI_STATE_FRAMES(p) & 0xffff) >= 0x2d && (uint32_t)FUJI_SINCE_WHEEL_TOUCH(p) < 3) {
            FUJI_STATE_FRAMES(p) = 0;
            fuji2_motors(p, 0xc8000, 0);
            FUJI_STATE(p) = 2;
        }
        FUJI_ENGINE_SOUND(p) = (FUJI_ENGINE_SOUND(p) + 1) & 0xffff;
        if (FUJI_ENGINE_SOUND(p) == 6) { game_sound(g, SE_FUJI2_ENGINE); FUJI_ENGINE_SOUND(p) = 0; }   /* 0x414b38 */
        break;
    case 2:                                         /* 0x414b51 */
        if ((uint32_t)FUJI_SINCE_WHEEL_TOUCH(p) < 3) {
            FUJI_STATE_FRAMES(p) = 0;
            anim_set(&p->anim, 8);
            FUJI_STATE(p) = 4;
        }
        FUJI_ENGINE_SOUND(p) = (FUJI_ENGINE_SOUND(p) + 1) & 0xffff;
        if (FUJI_ENGINE_SOUND(p) == 6) { game_sound(g, SE_FUJI2_ENGINE); FUJI_ENGINE_SOUND(p) = 0; }   /* 0x414bbd */
        break;
    case 4:                                         /* 0x414bd6 */
        if ((FUJI_STATE_FRAMES(p) & 0xffff) > 0x26) {
            p->flags ^= 1u;
            fuji2_rebuild(p, 0);
            anim_set(&p->anim, 9);
            FUJI_STATE(p) = 3;
        }
        break;
    case 3:                                         /* 0x414c22 */
        if (!anim_playing(&p->anim, 9)) {
            anim_set(&p->anim, 6);
            FUJI_STATE(p) = 0;
        }
        break;
    default:
        break;
    }
    if ((FUJI_STATE_FRAMES(p) & 0xffff) < 0x2710) FUJI_STATE_FRAMES(p) = (FUJI_STATE_FRAMES(p) + 1) & 0xffff;
    b2Body *b = main_body(p);
    if (b) b2Body_SetAngularVelocity(b, (fx16)((uint32_t)-b2Body_GetAngle(b) << 1));
    FUJI_HIT(p) = 0;
    FUJI_SINCE_WHEEL_TOUCH(p)++;
    FUJI_BOARDING(p) &= ~0xff0000;
}

/* 0x40f5c0: the blast shapes that start Fuji-2: Geotail's +0x74, a
   balloon's or big balloon's burst sensor (+0x7c), a bomb's blast (+0x80) */
static bool blast_shape(const SimPart *o, const b2Shape *s)
{
    if (!o) return false;
    switch (o->obj.type) {
    case PT_GEOTAIL: return o->shape[0] == s;
    case PT_BALLOON: return o->shape[2] == s;
    case PT_BOMB: return o->shape[3] == s;
    case PT_BIGBALLOON: return o->shape[2] == s;
    default: return false;
    }
}

static void fuji2_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    if ((c->shape1 == p->shape[3] || c->shape1 == p->shape[5]) && !b2Shape_IsSensor(c->shape2))
        FUJI_SINCE_WHEEL_TOUCH(p) = 0;
    SimPart *o = game_part_of_shape(g, c->shape2);
    if (blast_shape(o, c->shape2)) {
        FUJI_HIT(p) = 0x50001;
        b2Vec2 a = b2Body_GetWorldCenter(body_of(c->shape1));
        b2Vec2 b = b2Body_GetWorldCenter(body_of(c->shape2));
        FUJI_BOARDING(p) = (FUJI_BOARDING(p) & ~0xff0000) | ((a.x > b.x ? 1 : 2) << 16);
    }
}

static void fuji2_result(Game *g, SimPart *p, const b2ContactResult *r)
{
    (void)g;
    if (r->normalImpulse > FUJI_HIT(p)) FUJI_HIT(p) = r->normalImpulse;
}


/* ---------------- switch trigger (scissors, jack-in-the-box, puncher) ----------------
   persist 0x4234b0 / result 0x423520: Himawari's switch sensor or a hit
   harder than 0x78000 sets byte +0x73 from 0 to 1. */

static void trigger_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    if (g->haveHima && c->shape2 == g->hima.sSwitch && p->b73 == 0) p->b73 = 1;
}

static void trigger_result(Game *g, SimPart *p, const b2ContactResult *r)
{
    (void)g;
    if (r->normalImpulse > 0x78000 && p->b73 == 0) p->b73 = 1;
}

/* ---------------- iron ball (47): create 0x421330, frame 0x421e60 ----------------
   The string board (59: create 0x4256c0, frame 0x426190) is the same
   thing with a board on the string; the fields are the same.
   bodies[0] (+0x68) the ball, bodies[1] (+0x80) the anchor the pulley joint
   (+0x74) hangs it from. v[2] (+0x7c) its rope (index + 1), v[4]/v[5]
   (+0x84/+0x88) the anchor point, v[6] (+0x8c, word) the link a cutter
   crossed (-1 none, set by 0x40f730), v[7] (+0x90) cut done. */

/* the rope's end on the hanging body: the ball's top (0, -0xa800) or,
   for the string board (59, frame 0x426190), the board's top (0, -0x4000) */
static fx16 rope_attach(const SimPart *p)
{
    return p->obj.type == PT_BOARDSTRING ? 0x4000 : 0xa800;
}

static b2Vec2 ironball_top(const SimPart *p)
{
    return b2Body_GetWorldPoint(main_body(p), b2V(0, -rope_attach(p)));
}

static void ironball_init(Game *g, SimPart *p)
{
    b2Body *anchor = p->phys.nbodies > 1 ? p->phys.bodies[1] : NULL;
    uint16_t a = p->obj.angle;
    b2Vec2 ap = anchor ? b2Body_GetPosition(anchor) : b2V(p->obj.x, p->obj.y);
    IRONBALL_ANCHOR_X(p) = ap.x;
    IRONBALL_ANCHOR_Y(p) = ap.y;
    IRONBALL_CUT_LINK(p) = 0xffff;
    IRONBALL_CUT_DONE(p) = 0;
    fx16 tx = p->obj.x + game_mul(tsin(a), rope_attach(p));
    fx16 ty = p->obj.y - game_mul(tcos(a), rope_attach(p));
    IRONBALL_ROPE(p) = rope_new(g, tx, ty, IRONBALL_ANCHOR_X(p), IRONBALL_ANCHOR_Y(p), 0x8000, 0x4800, 5);
    anim_set(&p->anim, 6);
}

/* 0x422bb0: the pin left where a cut rope hung (no physics). v[0] (+0x74)
   the rope it holds, v[1]/v[2] (+0x78/+0x7c) its position. */
static void pin_init(Game *g, SimPart *p)
{
    (void)g;
    PIN_X(p) = p->obj.x;
    PIN_Y(p) = p->obj.y;
    anim_set(&p->anim, 6);
}

static void pin_frame(Game *g, SimPart *p)
{
    anim_advance(&p->anim, ANIM_DT);
    GameRope *r = rope_get(g, PIN_ROPE(p));
    if (r) rope_step(r, true, PIN_X(p), PIN_Y(p), false, 0, 0);     /* drawing only */
}

/* rope cut: the anchor body goes, a pin takes its place. Cut at link 0
   the pin takes the whole rope; cut at the last link the ball keeps it and
   no pin comes; otherwise the rope is split (0x45ab80): the ball keeps
   points cut..0 (ending on its top), the pin points n-1..cut (starting at
   the anchor), and the old rope is deleted. */
static void ironball_frame(Game *g, SimPart *p)
{
    anim_advance(&p->anim, ANIM_DT);
    int cut = (int16_t)IRONBALL_CUT_LINK(p);
    GameRope *r = rope_get(g, IRONBALL_ROPE(p));
    if (cut != -1 && IRONBALL_CUT_DONE(p) == 0) {
        IRONBALL_CUT_DONE(p) = 1;
        if (p->phys.nbodies > 1 && p->phys.bodies[1]) {
            b2World_DestroyBody(g->sim->world, p->phys.bodies[1]);
            p->phys.bodies[1] = NULL;
            for (int k = 0; k < p->phys.njoints; k++) p->phys.joints[k] = NULL;
        }
        if (cut == 0) {
            SimPart *pin = game_spawn(g, PT_PIN, IRONBALL_ANCHOR_X(p), IRONBALL_ANCHOR_Y(p), 0, 0);
            if (pin) PIN_ROPE(pin) = IRONBALL_ROPE(p);
            IRONBALL_ROPE(p) = 0;
            r = NULL;
        } else if (r && cut != r->n - 1) {
            int old = IRONBALL_ROPE(p), n = r->n;
            int ballRope = rope_copy(g, old, cut, 0);
            int pinRope = rope_copy(g, old, n - 1, cut);
            SimPart *pin = game_spawn(g, PT_PIN, IRONBALL_ANCHOR_X(p), IRONBALL_ANCHOR_Y(p), 0, 0);
            if (pin) PIN_ROPE(pin) = pinRope;
            rope_delete(g, old);
            IRONBALL_ROPE(p) = ballRope;
            r = rope_get(g, ballRope);
        } else if (!r) {
            game_spawn(g, PT_PIN, IRONBALL_ANCHOR_X(p), IRONBALL_ANCHOR_Y(p), 0, 0);
        }
    }
    if (r && main_body(p)) {
        b2Vec2 t = ironball_top(p);
        if (cut == -1) rope_follow(r, t.x, t.y, IRONBALL_ANCHOR_X(p), IRONBALL_ANCHOR_Y(p));
        else rope_step(r, false, 0, 0, true, t.x, t.y);
    }
}

/* ---------------- scissors (55): frame 0x423140 ----------------
   shape[0..2] (+0x74..+0x7c). When triggered (b73 = 1) they snap shut:
   every rope crossing the blade segment is cut (0x40f730) and the shapes
   become a closed handle box and a blade box (no mass update). */

static void scissors_init(Game *g, SimPart *p)
{
    (void)g;
    b2Body *b = main_body(p);
    for (int k = 0; k < 3; k++) p->shape[k] = nth_shape(b, k);
}

static void scissors_frame(Game *g, SimPart *p)
{
    b2Body *b = main_body(p);
    if (p->b73 == 1 && b) {
        b2Vec2 pos = b2Body_GetPosition(b);
        fx16 seg[4];
        if (p->flags & 1u) { seg[0] = pos.x - 0x1000; seg[2] = pos.x + 0xf000; }
        else               { seg[0] = pos.x + 0x1000; seg[2] = pos.x - 0xf000; }
        seg[1] = seg[3] = pos.y;
        game_cut_ropes(g, seg);
        for (int k = 0; k < 3; k++) {
            if (p->shape[k]) b2Body_DestroyShape(b, p->shape[k]);
            p->shape[k] = NULL;
        }
        b2ShapeDef d;
        b2PolygonDef_Init(&d);
        b2PolygonDef_SetAsOrientedBox(&d, FXF(0.75), FXF(0.1875), b2V(0, 0), 0);
        d.friction = FXF(0.5);
        d.density = 0;
        d.restitution = 0;
        d.filter.categoryBits = 1;
        p->shape[0] = b2Body_CreateShape(b, &d);
        b2PolygonDef_Init(&d);
        b2PolygonDef_SetAsOrientedBox(&d, FXF(0.25), FXF(0.5), b2V(FXF(0.5625), 0), 0);
        d.friction = FXF(0.5);
        d.density = 0;
        d.restitution = 0;
        d.filter.categoryBits = 0x80;
        if (p->flags & 1u) mirror_poly(&d);
        p->shape[2] = b2Body_CreateShape(b, &d);
        anim_set(&p->anim, 7);
        p->b73 = 2;
        game_sound(g, SE_SCISSORS);                  /* 0x423449 */
    }
    anim_advance(&p->anim, ANIM_DT);
}


/* 16.16 radians -> DS angle, as the game converts body angles */
static uint16_t rad_to_ds(fx16 a)
{
    return (uint16_t)(((int64_t)a * 0x28be60c0 + 0x80000000LL) >> 32);
}

/* 0x40f550: the fire shapes: the flashlight's focus (+0x84), a lit
   candle's flame (+0x78), a burning rocket's exhaust (+0x7c) */
static bool fire_shape(const SimPart *o, const b2Shape *s)
{
    if (!o || !s) return false;
    switch (o->obj.type) {
    case PT_FLASHLIGHT: return o->shape[4] == s;
    case PT_CANDLE: return o->shape[1] == s;
    case PT_ROCKET: return o->shape[2] == s;
    default: return false;
    }
}

/* bomb and rocket: the fuse state byte at +0x78 and the timer word at
   +0x7a share v[1] */
#define FUSE_STATE(p) ((p)->v[1] & 0xff)
#define FUSE_TIMER(p) (((uint32_t)(p)->v[1] >> 16) & 0xffff)
static void set_fuse_state(SimPart *p, int st) { p->v[1] = (int32_t)(((uint32_t)p->v[1] & ~0xffu) | (uint32_t)(st & 0xff)); }
static void set_fuse_timer(SimPart *p, int t) { p->v[1] = (int32_t)(((uint32_t)p->v[1] & 0xffffu) | ((uint32_t)(t & 0xffff) << 16)); }

/* ---------------- bomb (30): frame 0x41a8b0, persist 0x41ace0 ----------------
   shape[0] (+0x74) fuse, state byte +0x78 (0 idle, 1 lit, 2 burning, 3
   exploding), timer word +0x7a, shape[2] (+0x7c) blast sensor that pushes
   category-0x40 shapes away, shape[3] (+0x80) blast sensor that bursts
   balloons and starts Fuji-2 (category 0x400). Both last one frame. */

static void bomb_init(Game *g, SimPart *p)
{
    (void)g;
    p->shape[0] = nth_shape(main_body(p), 1);
}

static b2Shape *blast_sensor(b2Body *b, uint16_t cat)
{
    b2ShapeDef d;
    b2CircleDef_Init(&d);
    d.radius = FXF(4.0);
    d.isSensor = true;
    d.friction = 0;
    d.density = 0x199a;
    d.restitution = 0;
    d.filter.categoryBits = cat;
    d.filter.maskBits = cat;
    return b2Body_CreateShape(b, &d);
}

static void bomb_frame(Game *g, SimPart *p)
{
    anim_advance(&p->anim, ANIM_DT);
    b2Body *b = main_body(p);
    switch (FUSE_STATE(p)) {
    case 1:
        if (b && p->shape[0]) b2Body_DestroyShape(b, p->shape[0]);
        p->shape[0] = NULL;
        anim_set(&p->anim, 7);
        set_fuse_timer(p, 0);
        set_fuse_state(p, 2);
        p->v[4] = 0;
        break;
    case 2:
        set_fuse_timer(p, (int)FUSE_TIMER(p) + 1);
        if (FUSE_TIMER(p) == 0x2d) {
            set_fuse_timer(p, 0);
            anim_set(&p->anim, 8);
            set_fuse_state(p, 3);
        }
        break;
    case 3:
        if (FUSE_TIMER(p) == 0 && b) {
            p->shape[3] = blast_sensor(b, 0x400);
            p->shape[2] = blast_sensor(b, 0x40);
            b2Body_SetMassFromShapes(b);
            b2Body_WakeUp(b);
            game_count(g, GC_BOMB);
            game_sound(g, SE_BOMB);                  /* 0x41aaf3 */
        }
        if (FUSE_TIMER(p) == 1) {
            if (b && p->shape[3]) b2Body_DestroyShape(b, p->shape[3]);
            p->shape[3] = NULL;
            if (b && p->shape[2]) b2Body_DestroyShape(b, p->shape[2]);
            p->shape[2] = NULL;
        }
        set_fuse_timer(p, (int)FUSE_TIMER(p) + 1);
        if (!anim_playing(&p->anim, 8)) game_kill(p);
        break;
    default:
        break;
    }
}

static void bomb_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    SimPart *o = game_part_of_shape(g, c->shape2);
    if (FUSE_STATE(p) == 0 && c->shape1 == p->shape[0] && fire_shape(o, c->shape2)) set_fuse_state(p, 1);
    if (p->shape[2] && c->shape1 == p->shape[2]) {
        b2Vec2 bc = b2Body_GetWorldCenter(body_of(c->shape1));
        b2Body *ob = body_of(c->shape2);
        b2Vec2 oc = b2Body_GetWorldCenter(ob);
        b2Vec2 d = b2V(oc.x - bc.x, oc.y - bc.y);
        fx16 l2 = game_len2(d);
        fx16 f = (fx16)((uint32_t)(0x1000000 - l2) << 1);
        if (f > 0x15e0000) f = 0x15e0000;
        if (l2 >= 0 && f > 0) {
            b2Vec2_Normalize(&d);
            b2Body_ApplyForce(ob, b2V(game_mul(f, d.x), game_mul(f, d.y)), b2Body_GetWorldCenter(ob));
        }
    }
}

/* ---------------- candle (29): frame 0x41a1a0, persist 0x41a540 ----------------
   bodies[0] (+0x68) candle, bodies[1] (+0x74) flame body on a revolute
   joint, shape[1] (+0x78) flame sensor once lit, shape[2] (+0x7c) wick,
   v[3] (+0x80) caught fire, anim2 (+0x84) flame sprite. */

static void candle_init(Game *g, SimPart *p)
{
    (void)g;
    p->shape[2] = nth_shape(main_body(p), 1);
    anim_create(&p->anim2, (int)g_partInfo[PT_CANDLE].desc[4], 1);
    anim_set(&p->anim2, 8);                        /* the flame (0x41a176) */
}

static void candle_frame(Game *g, SimPart *p)
{
    anim_advance(&p->anim, ANIM_DT);
    anim_advance(&p->anim2, ANIM_DT);
    b2Body *fb = p->phys.nbodies > 1 ? p->phys.bodies[1] : NULL;
    if (fb) b2Body_SetAngularVelocity(fb, (fx16)((uint32_t)-b2Body_GetAngle(fb) << 2));
    if (p->shape[1] == NULL && CANDLE_CAUGHT_FIRE(p) == 1 && fb) {
        b2Body *b = main_body(p);
        if (b && p->shape[2]) b2Body_DestroyShape(b, p->shape[2]);
        p->shape[2] = NULL;
        anim_set(&p->anim, 7);
        b2ShapeDef d;
        b2CircleDef_Init(&d);
        d.radius = FXF(0.375);
        d.localPosition = b2V(0, (fx16)0xffffa000);
        d.friction = 0;
        d.density = 0xccd;
        d.restitution = 0;
        d.filter.categoryBits = 0x800;
        d.filter.maskBits = 0x800;
        d.isSensor = true;
        p->shape[1] = b2Body_CreateShape(fb, &d);
        b2Body_SetMassFromShapes(fb);
        if (b) b2Body_WakeUp(b);
        game_count(g, GC_CANDLE);
        game_sound(g, SE_CANDLE);                    /* 0x41a331 */
    }
}

static void candle_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    SimPart *o = game_part_of_shape(g, c->shape2);
    if (p->shape[1] == NULL && c->shape1 == p->shape[2] && fire_shape(o, c->shape2)) CANDLE_CAUGHT_FIRE(p) = 1;
}

/* ---------------- rocket (33): frame 0x41bd30, persist 0x41c060 ----------------
   shape[0] (+0x74) fuse, state byte +0x78 (0 idle, 1 lit, 2 fuse burning,
   3 flying, 4 spent), timer word +0x7a, shape[2] (+0x7c) exhaust flame
   (fire, no mass update). Flying pushes 0x18000 along the body's up. */

static void rocket_init(Game *g, SimPart *p)
{
    (void)g;
    p->shape[0] = nth_shape(main_body(p), 2);
}

static void rocket_frame(Game *g, SimPart *p)
{
    anim_advance(&p->anim, ANIM_DT);
    b2Body *b = main_body(p);
    switch (FUSE_STATE(p)) {
    case 1:
        if (b && p->shape[0]) b2Body_DestroyShape(b, p->shape[0]);
        p->shape[0] = NULL;
        anim_set(&p->anim, 7);
        set_fuse_timer(p, 0);
        set_fuse_state(p, 2);
        p->v[3] &= ~0xffff;                         /* word +0x80 */
        break;
    case 2:
        set_fuse_timer(p, (int)FUSE_TIMER(p) + 1);
        if (FUSE_TIMER(p) == 0x2d && b) {
            set_fuse_timer(p, 0);
            anim_set(&p->anim, 8);
            b2ShapeDef d;
            b2CircleDef_Init(&d);
            d.radius = FXF(0.3125);
            d.localPosition = b2V(0, FXF(1.625));
            d.friction = 0;
            d.density = 0xccd;
            d.restitution = 0;
            d.filter.categoryBits = 0x800;
            d.filter.maskBits = 0x800;
            d.isSensor = true;
            p->shape[2] = b2Body_CreateShape(b, &d);
            set_fuse_state(p, 3);
            game_sound(g, SE_ROCKET);                /* 0x41bee9 */
        }
        break;
    case 3: {
        uint16_t a = rad_to_ds(b2Body_GetAngle(b));
        b2Vec2 imp = b2V(game_mul(tsin(a), 0x18000), game_mul(tcos(a), (fx16)0xfffe8000));
        b2Body_ApplyImpulse(b, imp, b2Body_GetWorldCenter(b));
        set_fuse_timer(p, (int)FUSE_TIMER(p) + 1);
        if (FUSE_TIMER(p) == 0xf) game_count(g, GC_ROCKET);
        if (FUSE_TIMER(p) == 0x5a) {
            set_fuse_timer(p, 0);
            anim_set(&p->anim, 9);
            if (p->shape[2]) b2Body_DestroyShape(b, p->shape[2]);
            p->shape[2] = NULL;
            set_fuse_state(p, 4);
        }
        break;
    }
    default:
        break;
    }
}

static void rocket_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    SimPart *o = game_part_of_shape(g, c->shape2);
    if (FUSE_STATE(p) == 0 && c->shape1 == p->shape[0] && fire_shape(o, c->shape2)) set_fuse_state(p, 1);
}


/* ---------------- paper plane (34): frame 0x41c390, persist 0x41c4f0 ----------------
   v[0] (+0x74) airborne: cleared by any solid contact, set by the frame.
   While airborne and awake it glides: a small impulse forward and up in
   its own frame. */

static void plane_frame(Game *g, SimPart *p)
{
    (void)g;
    anim_advance(&p->anim, ANIM_DT);
    b2Body *b = main_body(p);
    if (PLANE_AIRBORNE(p) != 0 && b && !b2Body_IsSleeping(b)) {
        b2Vec2 v = b2V((p->flags & 1u) ? 0x3333 : (fx16)0xffffcccd, (fx16)0xffffb333);
        b2Body_ApplyImpulse(b, b2Body_GetWorldVector(b, v), b2Body_GetWorldCenter(b));
    }
    PLANE_AIRBORNE(p) = 1;
}

static void plane_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    (void)g;
    if (!b2Shape_IsSensor(c->shape2)) PLANE_AIRBORNE(p) = 0;
}


/* ---------------- bridge (36): frame 0x41cd90 ----------------
   Only a sound: the creak plays each time bodies[0] (+0x68) has turned
   another 0.2 rad (0x3333), counting turns either way. Both slots start at
   0 (0x41ca52). The exe skips the count while the world is paused after a
   clear (0x4065a0); nothing turns then, so the port needs no check. */

static void bridge_frame(Game *g, SimPart *p)
{
    b2Body *b = main_body(p);
    if (b) {
        int32_t angle = b2Body_GetAngle(b);
        int32_t turn = BRIDGE_LAST_ANGLE(p) - angle;
        BRIDGE_TURNED(p) += turn > 0 ? turn : -turn;     /* 0x415de0 */
        BRIDGE_LAST_ANGLE(p) = angle;
        if (BRIDGE_TURNED(p) > 0x3333) {
            BRIDGE_TURNED(p) -= 0x3333;
            game_sound(g, SE_BRIDGE);                /* 0x41ce1d */
        }
    }
    anim_advance(&p->anim, ANIM_DT);
}

/* ---------------- cart (24): frame 0x4186b0 ----------------
   Only wheel sounds: v[5]/v[6] (+0x88/+0x8c) keep the wheel angles. */

static void cart_frame(Game *g, SimPart *p)
{
    (void)g;
    if (p->phys.nbodies > 2) {
        CART_WHEEL2_ANGLE(p) = b2Body_GetAngle(p->phys.bodies[2]);
        CART_WHEEL1_ANGLE(p) = b2Body_GetAngle(p->phys.bodies[1]);
    }
    anim_advance(&p->anim, ANIM_DT);
}

/* ---------------- catapult (39): frame 0x41d940, persist 0x41def0, result 0x41de90 ----------------
   bodies[0] (+0x68) the spoon (static until fired), bodies[1] (+0x78) the
   base. Byte +0x84 (v[4]) 0 armed / 1 fire / 2 fired, v[5] (+0x88) fired
   flag. Firing rebuilds the spoon as a heavy dynamic body hinged on the
   base with a fast motor (+0x80) up to a limit of about 67 degrees. */

static void catapult_frame(Game *g, SimPart *p)
{
    b2Body *old = main_body(p);
    b2Body *base = p->phys.nbodies > 1 ? p->phys.bodies[1] : NULL;
    if ((CATAPULT_STATE(p) & 0xff) == 1 && old && base) {
        bool m = (p->flags & 1u) != 0;
        b2BodyDef bd;
        b2BodyDef_Init(&bd);
        bd.position = b2Body_GetPosition(old);
        b2World_DestroyBody(g->sim->world, old);
        b2Body *b = b2World_CreateBody(g->sim->world, &bd);
        p->phys.bodies[0] = b;
        static const struct { fx16 hx, hy, cx, cy, a; } box[3] = {
            { 0x4000, 0x1800, -0x1a000, 0x2000, 0x6487 },
            { 0x4000, 0x1800, -0x12000, 0x2000, 0x5e3f6 },
            { 0x8000, 0x1800, -0x9000, 0, 0 } };
        b2ShapeDef d;
        b2PolygonDef_Init(&d);
        d.friction = FXF(1.0);
        d.density = FXF(5.0);
        d.restitution = 0;
        d.filter.categoryBits = 1;
        for (int k = 0; k < 3; k++) {
            b2PolygonDef_SetAsOrientedBox(&d, box[k].hx, box[k].hy, b2V(box[k].cx, box[k].cy), box[k].a);
            if (m) mirror_poly(&d);
            b2Body_CreateShape(b, &d);
        }
        b2Body_SetUserData(b, p);
        b2Body_SetMassFromShapes(b);
        b2JointDef jd;
        b2JointDef_Init(&jd, e_revoluteJoint);
        b2RevoluteJointDef_Initialize(&jd, base, b, b2Body_GetPosition(b));
        jd.collideConnected = false;
        jd.enableMotor = true;
        jd.maxMotorTorque = 0x12c0000;
        jd.enableLimit = true;
        if (m) { jd.lowerAngle = (fx16)0xfffed269; jd.upperAngle = 0; jd.motorSpeed = (fx16)0xfed40000; }
        else   { jd.lowerAngle = 0; jd.upperAngle = 0x12d97; jd.motorSpeed = 0x12c0000; }
        b2Joint *j = b2World_CreateJoint(g->sim->world, &jd);
        if (p->phys.njoints < PART_MAX_JOINTS) p->phys.joints[p->phys.njoints++] = j;
        game_sound(g, SE_CATAPULT);                  /* 0x41dc74 */
        CATAPULT_STATE(p) = (CATAPULT_STATE(p) & ~0xff) | 2;
    }
    anim_advance(&p->anim, ANIM_DT);
}

static void catapult_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    if (g->haveHima && c->shape2 == g->hima.sSwitch && CATAPULT_FIRED(p) == 0 && (CATAPULT_STATE(p) & 0xff) == 0) {
        CATAPULT_STATE(p) = (CATAPULT_STATE(p) & ~0xff) | 1;
        CATAPULT_FIRED(p) = 1;
    }
}

static void catapult_result(Game *g, SimPart *p, const b2ContactResult *r)
{
    (void)g;
    b2Body *base = p->phys.nbodies > 1 ? p->phys.bodies[1] : NULL;
    if (body_of(r->shape1) == base && (CATAPULT_STATE(p) & 0xff) == 0 && r->normalImpulse > 0x78000) {
        CATAPULT_STATE(p) = (CATAPULT_STATE(p) & ~0xff) | 1;
        CATAPULT_FIRED(p) = 1;
    }
}


/* ---------------- egg (41): frame 0x41efa0, result 0x41ef60 ----------------
   shape[0]/shape[1] (+0x74/+0x78) the shell, byte +0x8c (v[6]) 0 whole /
   1 breaking / 2 broken, bodies +0x84/+0x88 the two shell halves made
   when it breaks (kept in phys.bodies), anim2 (+0x7c) a second sprite. */

static void egg_init(Game *g, SimPart *p)
{
    (void)g;
    b2Body *b = main_body(p);
    p->shape[0] = nth_shape(b, 0);
    p->shape[1] = nth_shape(b, 1);
    anim_create(&p->anim2, (int)g_partInfo[PT_EGG].desc[4], 7);
}

static void egg_piece(b2Body *b)
{
    b2ShapeDef d;
    b2CircleDef_Init(&d);
    d.radius = 0x9800;
    d.localPosition = b2V(0, FXF(0.125));
    d.friction = 0xcccd;
    d.density = FXF(1.0);
    d.restitution = 0;
    d.filter.categoryBits = 0;
    d.filter.maskBits = 0;
    b2Body_CreateShape(b, &d);
}

static b2Body *egg_half(Game *g, SimPart *p, b2Vec2 pos, fx16 ang, uint16_t dir)
{
    b2Body *b0 = main_body(p);
    b2BodyDef bd;
    b2BodyDef_Init(&bd);
    bd.position = pos;
    b2Body *b = b2World_CreateBody(g->sim->world, &bd);
    if (!b) return NULL;
    egg_piece(b);
    b2Body_SetXForm(b, pos, ang);
    b2Body_SetMassFromShapes(b);
    b2Vec2 v = b2Body_GetLinearVelocity(b0);
    v.x -= game_mul(tsin(dir), 0x50000);
    v.y += game_mul(tcos(dir), 0x50000);
    b2Body_SetLinearVelocity(b, v);
    b2Body_SetAngularVelocity(b, b2Body_GetAngularVelocity(b0));
    if (p->phys.nbodies < PART_MAX_BODIES) p->phys.bodies[p->phys.nbodies++] = b;
    return b;
}

static void egg_frame(Game *g, SimPart *p)
{
    b2Body *b = main_body(p);
    if ((EGG_STATE(p) & 0xff) == 1 && b) {
        for (int k = 0; k < 2; k++) {
            if (p->shape[k]) b2Body_DestroyShape(b, p->shape[k]);
            p->shape[k] = NULL;
        }
        egg_piece(b);
        b2Body_SetMassFromShapes(b);
        b2Vec2 v = b2Body_GetLinearVelocity(b);
        b2Body_SetLinearVelocity(b, b2V(game_mul(0x4ccd, v.x), game_mul(0x4ccd, v.y)));
        b2Body_SetAngularVelocity(b, game_mul(0x4ccd, b2Body_GetAngularVelocity(b)));
        b2Vec2 pos = b2Body_GetPosition(b);
        fx16 ang = b2Body_GetAngle(b);
        uint16_t a = rad_to_ds(ang);
        b2Vec2 off = b2V(-game_mul(tsin(a), 0x8000), game_mul(tcos(a), 0x8000));
        egg_half(g, p, b2V(pos.x - off.x, pos.y - off.y), ang, (uint16_t)(a + 0x8000));
        egg_half(g, p, b2V(pos.x + off.x, pos.y + off.y), ang, a);
        anim_set(&p->anim, 9);
        game_sound(g, SE_EGG);                       /* 0x41f59d */
        EGG_STATE(p) = (EGG_STATE(p) & ~0xff) | 2;
    }
    anim_advance(&p->anim, ANIM_DT);
    anim_advance(&p->anim2, ANIM_DT);
}

static void egg_result(Game *g, SimPart *p, const b2ContactResult *r)
{
    (void)g;
    if (r->normalImpulse > 0x78000 && (EGG_STATE(p) & 0xff) == 0) EGG_STATE(p) = (EGG_STATE(p) & ~0xff) | 1;
}


/* ---------------- watermelon (69): frame 0x42a250, result 0x42a210 ----------------
   shape[0] (+0x74) the melon, byte +0x80 (v[3] bits 0..7) 0 whole / 1
   breaking / 2 split, word +0x82 (bits 16..31) frames since, body +0x7c
   the second half (kept in phys.bodies), anim2 (+0x78) second sprite. */

static void melon_init(Game *g, SimPart *p)
{
    (void)g;
    p->shape[0] = nth_shape(main_body(p), 0);
    anim_create(&p->anim2, (int)g_partInfo[PT_WATERMELON].desc[4], 8);
}

static void melon_frame(Game *g, SimPart *p)
{
    b2Body *b = main_body(p);
    int st = MELON_STATE(p) & 0xff;
    if (st == 1 && b) {
        if (p->shape[0]) b2Body_DestroyShape(b, p->shape[0]);
        p->shape[0] = NULL;
        egg_piece(b);
        b2Body_SetMassFromShapes(b);
        b2Vec2 v = b2Body_GetLinearVelocity(b);
        b2Body_SetLinearVelocity(b, b2V(game_mul(0x4ccd, v.x), game_mul(0x4ccd, v.y)));
        b2Body_SetAngularVelocity(b, game_mul(0x4ccd, b2Body_GetAngularVelocity(b)));
        b2Vec2 pos = b2Body_GetPosition(b);
        fx16 ang = b2Body_GetAngle(b);
        uint16_t a = (uint16_t)(rad_to_ds(ang) + 0xc000);
        b2Vec2 off = b2V(-game_mul(tsin(a), 0x6666), game_mul(tcos(a), 0x6666));
        b2Vec2 v0 = b2Body_GetLinearVelocity(b);
        egg_piece(b);
        b2Body_SetXForm(b, b2V(pos.x - off.x, pos.y - off.y), ang);
        b2Body_SetMassFromShapes(b);
        uint16_t a2 = (uint16_t)(a - 0x8000);
        b2Body_SetLinearVelocity(b, b2V(v0.x - game_mul(tsin(a2), 0x20000), v0.y + game_mul(tcos(a2), 0x20000)));
        b2BodyDef bd;
        b2BodyDef_Init(&bd);
        bd.position = b2V(pos.x + off.x, pos.y + off.y);
        b2Body *h = b2World_CreateBody(g->sim->world, &bd);
        if (h) {
            egg_piece(h);
            b2Body_SetXForm(h, bd.position, ang);
            b2Body_SetMassFromShapes(h);
            b2Body_SetLinearVelocity(h, b2V(v0.x - game_mul(tsin(a), 0x20000), v0.y + game_mul(tcos(a), 0x20000)));
            b2Body_SetAngularVelocity(h, b2Body_GetAngularVelocity(b));
            if (p->phys.nbodies < PART_MAX_BODIES) p->phys.bodies[p->phys.nbodies++] = h;
        }
        anim_set(&p->anim, 7);
        game_sound(g, SE_MELON);                     /* 0x42a7ba */
        MELON_STATE(p) = (MELON_STATE(p) & ~0xff) | 2;
    } else if (st == 2) {
        int t = ((uint32_t)MELON_STATE(p) >> 16) & 0xffff;
        if (t < 0x64) t++;
        MELON_STATE(p) = (int32_t)(((uint32_t)MELON_STATE(p) & 0xffffu) | ((uint32_t)t << 16));
        if (t == 0xa) game_count(g, GC_WATERMELON);
    }
    anim_advance(&p->anim, ANIM_DT);
    anim_advance(&p->anim2, ANIM_DT);
}

static void melon_result(Game *g, SimPart *p, const b2ContactResult *r)
{
    (void)g;
    if (r->normalImpulse > 0x100000 && (MELON_STATE(p) & 0xff) == 0) MELON_STATE(p) = (MELON_STATE(p) & ~0xff) | 1;
}


/* ---------------- geotail (21): frame 0x416ba0, result 0x416e40 ----------------
   +0x74 (shape[0]) = the blast sensor (0x40f5c0), +0x78 (v[1]) = the
   strongest impulse this frame, word +0x7c (v[2]) = frames in the state,
   +0x80 (v[3]) = state. A hit harder than 5 sets off the roar (anim 7);
   the blast sensor is up on frames 1 and 14 of it and gone on 2 and 15
   (the second one counts). */

static void geotail_frame(Game *g, SimPart *p)
{
    anim_advance(&p->anim, ANIM_DT);
    b2Body *b = main_body(p);
    switch (GEOTAIL_STATE(p)) {
    case 0:
        if (GEOTAIL_HIT(p) > 0x50000) {
            GEOTAIL_STATE_FRAMES(p) = 0;
            GEOTAIL_STATE(p) = 1;
            anim_set(&p->anim, 7);
        }
        break;
    case 1:
        if ((GEOTAIL_STATE_FRAMES(p) == 1 || GEOTAIL_STATE_FRAMES(p) == 14) && b) {
            b2ShapeDef d;
            b2PolygonDef_Init(&d);
            b2PolygonDef_SetAsOrientedBox(&d, FXF(2.125), FXF(1.5), b2V(-FXF(3.125), -FXF(1.5)), 0);
            if (p->flags & 1u) mirror_poly(&d);
            d.isSensor = true;
            d.friction = 0;
            d.density = 0;
            d.restitution = 0;
            d.filter.categoryBits = 0x400;
            d.filter.maskBits = 0x400;
            p->shape[0] = b2Body_CreateShape(b, &d);
            b2Body_WakeUp(b);
            game_sound(g, SE_GEOTAIL);               /* 0x416d36 */
        }
        if (GEOTAIL_STATE_FRAMES(p) == 2 || GEOTAIL_STATE_FRAMES(p) == 15) {
            if (b && p->shape[0]) b2Body_DestroyShape(b, p->shape[0]);
            p->shape[0] = NULL;
            if (GEOTAIL_STATE_FRAMES(p) == 15) game_count(g, GC_GEOTAIL);
        }
        if (!anim_playing(&p->anim, 7)) {
            GEOTAIL_STATE_FRAMES(p) = 0;
            GEOTAIL_STATE(p) = 0;
            anim_set(&p->anim, 6);
        }
        break;
    default:
        break;
    }
    if (GEOTAIL_STATE_FRAMES(p) < 10000) GEOTAIL_STATE_FRAMES(p)++;
    GEOTAIL_HIT(p) = 0;
}

static void geotail_result(Game *g, SimPart *p, const b2ContactResult *r)
{
    (void)g;
    if (r->normalImpulse > GEOTAIL_HIT(p)) GEOTAIL_HIT(p) = r->normalImpulse;
}

/* ---------------- bubble (61): create 0x427050, frame 0x4271c0, result 0x427370 ----------------
   shape[1] (+0x78) = the bubble, word +0x74 (v[0]) = frames floating,
   b73 = state: 0 floating, 1 pop now, 2 popping (anim 7, then removed). */

static void bubble_init(Game *g, SimPart *p)
{
    (void)g;
    p->shape[1] = nth_shape(main_body(p), 0);
}

static void bubble_frame(Game *g, SimPart *p)
{
    (void)g;
    anim_advance(&p->anim, ANIM_DT);
    b2Body *b = main_body(p);
    if (!b) return;
    switch (p->b73) {
    case 0:
        b2Body_ApplyImpulse(b, b2V(0, -0xd99a), b2Body_GetWorldCenter(b));
        BUBBLE_FLOAT_FRAMES(p) = (uint16_t)(BUBBLE_FLOAT_FRAMES(p) + 1);
        if (BUBBLE_FLOAT_FRAMES(p) > 300) { p->b73 = 1; BUBBLE_FLOAT_FRAMES(p) = 0; }
        break;
    case 1: {
        p->b73 = 2;
        b2Vec2 v = b2Body_GetLinearVelocity(b);
        b2Body_SetLinearVelocity(b, b2V(game_mul(0x199a, v.x), game_mul(0x199a, v.y)));
        b2Body_SetAngularVelocity(b, game_mul(0x199a, b2Body_GetAngularVelocity(b)));
        if (p->shape[1]) b2Body_DestroyShape(b, p->shape[1]);
        p->shape[1] = NULL;
        anim_set(&p->anim, 7);
    }   /* fall through */
    case 2:
        if (!anim_playing(&p->anim, 7)) game_kill(p);
        break;
    default:
        break;
    }
}

static void bubble_result(Game *g, SimPart *p, const b2ContactResult *r)
{
    (void)g;
    if (r->normalImpulse > 0x30000 && p->b73 == 0) p->b73 = 1;
}

/* ---------------- bubble machine (62): frame 0x427890, persist 0x427d10, result 0x427f20 ----------------
   b73 = state (0 idle, 1 switched on, 2 waiting, 3 probing), word +0x74
   (v[0]) = wait timer, +0x78 (v[1]) = pressed, +0x7c (v[2]) = the probe
   touched something this step, +0x80 / +0x84 = the probe body and its
   sensor circle (kept as shape[4]; the body is its body), +0x88 / +0x8c
   = the nozzle sprite (drawing only). Once on it keeps blowing: every 30
   frames a sensor probe is put at the nozzle; if it stays clear for a step
   a bubble (61) is spawned there and pushed out. */

static void bmachine_init(Game *g, SimPart *p)
{
    (void)g;
    anim_create(&p->anim2, (int)g_partInfo[PT_BUBBLEMACHINE].desc[4], 8);   /* +0x88 nozzle (0x427499) */
}

static void bmachine_frame(Game *g, SimPart *p)
{
    anim_advance(&p->anim, ANIM_DT);
    anim_advance(&p->anim2, ANIM_DT);
    b2Body *b = main_body(p);
    switch (p->b73) {
    case 1:
        p->b73 = 2;
        anim_set(&p->anim, 7);
        game_sound(g, SE_SWITCH);                    /* 0x42797c */
        break;
    case 2:
        if ((int16_t)BUBBLER_WAIT(p) > 0) BUBBLER_WAIT(p) = (uint16_t)(BUBBLER_WAIT(p) - 1);
        if ((int16_t)BUBBLER_WAIT(p) <= 0 && b) {
            b2BodyDef bd;
            b2BodyDef_Init(&bd);
            b2Vec2 pos = b2Body_GetPosition(b);
            bd.position = b2V(pos.x + ((p->flags & 1u) ? 0x16000 : -0x16000), pos.y - 0x8000);
            b2Body *pb = b2World_CreateBody(g->sim->world, &bd);
            b2ShapeDef d;
            b2CircleDef_Init(&d);
            d.radius = FXF(0.5);
            d.localPosition = b2V(0, 0);
            d.isSensor = true;
            d.friction = 0;
            d.density = FXF(1.0);
            d.restitution = 0;
            d.filter.categoryBits = 1;
            p->shape[4] = b2Body_CreateShape(pb, &d);
            b2Body_SetMassFromShapes(pb);
            b2Body_SetUserData(pb, p);
            p->b73 = 3;
        }
        break;
    case 3:
        if (p->shape[4]) b2World_DestroyBody(g->sim->world, body_of(p->shape[4]));
        p->shape[4] = NULL;
        if (BUBBLER_PROBE_TOUCHED(p) == 0 && b) {
            b2Vec2 pos = b2Body_GetPosition(b);
            int32_t x = pos.x + ((p->flags & 1u) ? 0x16000 : -0x16000);
            SimPart *bub = game_spawn(g, PT_BUBBLE, x, pos.y - 0x8000, 0, 0);
            b2Body *bb = bub ? main_body(bub) : NULL;
            if (bb) {
                b2Vec2 c = b2Body_GetWorldCenter(bb);
                b2Body_ApplyImpulse(bb, b2V((p->flags & 1u) ? FXF(2.0) : -FXF(2.0), -FXF(1.0)), c);
                game_sound(g, SE_BUBBLE);            /* 0x427c24 */
            }
        } else {
            anim_restart(&p->anim2, 8);                    /* 0x427c3d: the nozzle puffs */
            BUBBLER_NOZZLE_ANIM(p) = 1;                    /* +0x8c */
        }
        p->b73 = 2;
        BUBBLER_WAIT(p) = 30;
        break;
    default:
        break;
    }
    if (BUBBLER_NOZZLE_ANIM(p) == 1 && !anim_playing(&p->anim2, 8)) BUBBLER_NOZZLE_ANIM(p) = 0;
    BUBBLER_PROBE_TOUCHED(p) = 0;
}

static void bmachine_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    if (g->haveHima && c->shape2 == g->hima.sSwitch && BUBBLER_PRESSED(p) == 0 && p->b73 == 0) {
        p->b73 = 1;
        BUBBLER_PRESSED(p) = 1;
    }
    if (p->shape[4] && c->shape1 == p->shape[4] && !b2Shape_IsSensor(c->shape2)
        && body_of(c->shape2) != main_body(p))
        BUBBLER_PROBE_TOUCHED(p) = 1;
}

static void bmachine_result(Game *g, SimPart *p, const b2ContactResult *r)
{
    (void)g;
    if (p->b73 == 0 && r->normalImpulse > 0x78000) { p->b73 = 1; BUBBLER_PRESSED(p) = 1; }
}

/* ---------------- characters (48-53): create 0x422360, frame 0x422500 ----------------
   shape[0] (+0x74) = the talk sensor in front of the face, v[1] (+0x78) =
   frames since the last turn. After 20 frames a character turns to face
   Himawari's last recorded position (0x4babb0); the sensor is rebuilt on
   the first frame and after every turn. */

static void chara_frame(Game *g, SimPart *p)
{
    b2Body *b = main_body(p);
    CHARACTER_TIMER(p) = (int32_t)((uint32_t)CHARACTER_TIMER(p) + 1);
    if ((uint32_t)CHARACTER_TIMER(p) > 20 && b) {
        fx16 x = b2Body_GetPosition(b).x;
        if (x > g->hima.pos.x) {
            if (p->flags & 1u) { p->flags &= ~1u; CHARACTER_TIMER(p) = 0; }
        } else if (!(p->flags & 1u)) {
            p->flags |= 1u;
            CHARACTER_TIMER(p) = 0;
        }
    }
    if (CHARACTER_TIMER(p) == 0 && b) {
        if (p->shape[0]) b2Body_DestroyShape(b, p->shape[0]);
        p->shape[0] = NULL;
        b2ShapeDef d;
        b2CircleDef_Init(&d);
        d.radius = FXF(0.25);
        d.localPosition = b2V((p->flags & 1u) ? FXF(1.0) : -FXF(1.0), -FXF(1.75));   /* 0x40f460 */
        d.friction = 0;
        d.density = 0;
        d.restitution = 0;
        d.isSensor = true;
        d.filter.categoryBits = 0x200;
        p->shape[0] = b2Body_CreateShape(b, &d);
        b2Body_SetMassFromShapes(b);
    }
    anim_advance(&p->anim, ANIM_DT);
}

/* ---------------- puncher (57): frame 0x424500, result 0x424750 ----------------
   bodies[0] (+0x68) the box, bodies[1] (+0x7c) the glove on a prismatic
   joint (+0x78). When triggered (b73 = 1) the joint's limits open to one
   unit and the glove is shot out with a single huge force. */

static void puncher_frame(Game *g, SimPart *p)
{
    (void)g;
    anim_advance(&p->anim, ANIM_DT);
    b2Body *fist = p->phys.nbodies > 1 ? p->phys.bodies[1] : NULL;
    b2Joint *j = p->phys.njoints > 0 ? p->phys.joints[0] : NULL;
    if (p->b73 == 1 && fist && j) {
        b2Joint_SetLimits(j, (fx16)0xffff0000, 0);
        if (b2Body_IsSleeping(fist)) b2Body_WakeUp(fist);
        b2Vec2 f = b2V((p->flags & 1u) ? FXF(1500.0) : (fx16)0xfa240000, 0);
        b2Body_ApplyForce(fist, f, b2Body_GetWorldCenter(fist));
        game_sound(g, SE_PUNCHER);                   /* 0x4245f0 */
        p->b73 = 2;
        anim_set(&p->anim, 7);
    }
}

static void puncher_result(Game *g, SimPart *p, const b2ContactResult *r)
{
    (void)g;
    if (r->normalImpulse > 0x78000 && body_of(r->shape1) == main_body(p) && p->b73 == 0) p->b73 = 1;
}

/* ---------------- jack-in-the-box (56): frame 0x423a90 ----------------
   bodies[1] (+0x80) the head on a prismatic joint (+0x7c), v[6] (+0x8c)
   the joint translation, word +0x88 (v[5]) a timer, shape[4] (+0x84) a
   short-lived burst sensor (category 0x400) once the head is out. b73:
   0 shut, 1 triggered, 2 springing, 3 sensor out, 4 done. */

static void jackbox_frame(Game *g, SimPart *p)
{
    (void)g;
    anim_advance(&p->anim, ANIM_DT);
    b2Body *head = p->phys.nbodies > 1 ? p->phys.bodies[1] : NULL;
    b2Joint *j = p->phys.njoints > 0 ? p->phys.joints[0] : NULL;
    b2Body *b = main_body(p);
    if (!head || !j || !b) return;
    JACK_HEAD_TRANSLATION(p) = b2Joint_GetJointTranslation(j);
    if (p->b73 > 0)
        b2Body_ApplyForce(head, b2V(0, (fx16)((uint32_t)((fx16)0xfffe0000 - JACK_HEAD_TRANSLATION(p)) << 4)),
                          b2Body_GetWorldCenter(head));
    int t = JACK_TIMER(p) & 0xffff;
    switch (p->b73) {
    case 1:
        anim_set(&p->anim, 9);
        b2Body_ApplyForce(head, b2V(0, (fx16)0xff9c0000), b2Body_GetWorldCenter(head));
        b2Joint_SetLimits(j, (fx16)0xfffd0000, (fx16)0xfffff000);
        JACK_TIMER(p) = 0;
        game_sound(g, SE_JACKBOX);                   /* 0x423bf7 */
        p->b73 = 2;
        break;
    case 2:
        if (t < 0xc8) JACK_TIMER(p) = ++t;
        if (JACK_HEAD_TRANSLATION(p) < (fx16)0xfffe4000 && t < 0xf) {
            b2ShapeDef d;
            b2PolygonDef_Init(&d);
            b2PolygonDef_SetAsOrientedBox(&d, 0x20000, 0xa000, b2V(0, (fx16)0xfffe2000), 0);
            d.isSensor = true;
            d.friction = 0;
            d.density = 0x199a;
            d.restitution = 0;
            d.filter.categoryBits = 0x400;
            d.filter.maskBits = 0x400;
            p->shape[4] = b2Body_CreateShape(b, &d);
            JACK_TIMER(p) = 0;
            p->b73 = 3;
        }
        break;
    case 3:
        JACK_TIMER(p) = ++t & 0xffff;
        if (t > 3) {
            if (p->shape[4]) b2Body_DestroyShape(b, p->shape[4]);
            p->shape[4] = NULL;
            p->b73 = 4;
        }
        break;
    default:
        break;
    }
}

/* ---------------- dispatch table ---------------- */

const PartBehaviour g_partBehaviour[PART_COUNT] = {
    [PT_HIMAWARI] = { hima_frame, hima_persist, hima_result, hima_init, NULL, true },
    [PT_BANANA]   = { banana_frame, NULL, NULL, banana_init, NULL, true },
    [PT_FAN]      = { fan_frame, fan_persist, fan_result, NULL, NULL, true },
    [PT_MAGNET]   = { NULL, magnet_persist, NULL, magnet_init, NULL, true },
    [PT_HOTAIRBALLOON] = { hotair_frame, NULL, NULL, hotair_init, NULL, true },
    [PT_SPRING]   = { spring_frame, spring_persist, NULL, spring_init, NULL, true },
    [PT_BUCKET]   = { bucket_frame, NULL, NULL, NULL, NULL, true },
    [PT_BASKET]   = { bucket_frame, NULL, NULL, NULL, NULL, true },
    [PT_UNSTABLEFLOOR] = { ufloor_frame, ufloor_persist, NULL, ufloor_init, NULL, true },
    [PT_STARMARKER] = { star_frame, star_persist, NULL, NULL, NULL, true },
    [PT_BALLOON]  = { balloon_frame, balloon_persist, NULL, balloon_init, NULL, true },
    [PT_FUJI2]    = { fuji2_frame, fuji2_persist, fuji2_result, fuji2_init, NULL, true },
    [PT_IRONBALL] = { ironball_frame, NULL, NULL, ironball_init, NULL, true },
    [PT_BOARDSTRING] = { ironball_frame, NULL, NULL, ironball_init, NULL, true },
    [PT_MOMO]     = { chara_frame, NULL, NULL, NULL, NULL, true },
    [PT_TSUBASA]  = { chara_frame, NULL, NULL, NULL, NULL, true },
    [PT_KIRARI]   = { chara_frame, NULL, NULL, NULL, NULL, true },
    [PT_NOZOMI]   = { chara_frame, NULL, NULL, NULL, NULL, true },
    [PT_HARUKA]   = { chara_frame, NULL, NULL, NULL, NULL, true },
    [PT_HINOTORI] = { chara_frame, NULL, NULL, NULL, NULL, true },
    [PT_PIN]      = { pin_frame, NULL, NULL, pin_init, NULL, true },
    [PT_SCISSORS] = { scissors_frame, trigger_persist, trigger_result, scissors_init, NULL, true },
    [PT_BOMB]     = { bomb_frame, bomb_persist, NULL, bomb_init, NULL, true },
    [PT_CANDLE]   = { candle_frame, candle_persist, NULL, candle_init, NULL, true },
    [PT_ROCKET]   = { rocket_frame, rocket_persist, NULL, rocket_init, NULL, true },
    [PT_BIGBALLOON] = { bigballoon_frame, balloon_persist, NULL, balloon_init, NULL, true },
    [PT_PAPERPLANE] = { plane_frame, plane_persist, NULL, NULL, NULL, true },
    [PT_CART]     = { cart_frame, NULL, NULL, NULL, NULL, true },
    [PT_BRIDGE]   = { bridge_frame, NULL, NULL, NULL, NULL, true },
    [PT_CATAPULT] = { catapult_frame, catapult_persist, catapult_result, NULL, NULL, true },
    [PT_EGG]      = { egg_frame, NULL, egg_result, egg_init, NULL, true },
    [PT_WATERMELON] = { melon_frame, NULL, melon_result, melon_init, NULL, true },
    [PT_PUNCHER]  = { puncher_frame, trigger_persist, puncher_result, NULL, NULL, true },
    [PT_JACKBOX]  = { jackbox_frame, trigger_persist, trigger_result, NULL, NULL, true },
    [PT_FLASHLIGHT] = { flash_frame, flash_persist, flash_result, NULL, NULL, true },
    [PT_BUTTERFLY] = { butterfly_frame, butterfly_persist, NULL, butterfly_init, NULL, true },
    [PT_GEOTAIL]  = { geotail_frame, NULL, geotail_result, NULL, NULL, true },
    [PT_BUBBLE]   = { bubble_frame, NULL, bubble_result, bubble_init, NULL, true },
    [PT_BUBBLEMACHINE] = { bmachine_frame, bmachine_persist, bmachine_result, bmachine_init, NULL, true },
    [PT_LENS]     = { NULL, NULL, NULL, lens_init, NULL, true },
};
