/*
 * game.c - the running scene of coropata.exe on top of Sim: contact
 * listener, frame order, spawning and removing parts, clear test.
 *
 * One frame (exe main loop 0x40edb0 while the game scene 0x430fe0 is in
 * state 4) is, in this order:
 *   1. 0x405f80  listener reset (0x406560), b2World::Step(1/30 s, 5),
 *                then 0x4063f0: every recorded contact is handed to the
 *                owning part's handler (obj+0x60 per persisting point,
 *                then obj+0x64 per contact result)
 *   2. 0x436af0  the stage's clear test (0x49b310[cond])
 *   3. 0x45be90  the task tree: every live part's frame function (obj+0x34)
 *                in priority order (key 0x441200 = type, row, column), then
 *                the part manager 0x441330 (priority 0x100000a, last) which
 *                unlinks parts that left -12..40 m or asked to be removed
 *   4. 0x45bf50  unlinked tasks are deleted: their bodies are destroyed.
 */
#include "game.h"

#include <stdlib.h>
#include <string.h>

SimPart *game_part_of_shape(Game *g, b2Shape *s)
{
    if (!s) return NULL;
    b2Body *b = b2Shape_GetBody(s);
    return sim_part_of_body(g->sim, b);
}

uint32_t game_desc_flags(int type)
{
    if (type < 0 || type >= PART_COUNT) return 0;
    return g_partInfo[type].desc[6];
}

/* ---------------- contact listener (vtable 0x495508) ---------------- */

static bool has_persist(const SimPart *p)
{
    return p && !p->gone && p->obj.type < PART_COUNT && g_partBehaviour[p->obj.type].persist;
}
static bool has_result(const SimPart *p)
{
    return p && !p->gone && p->obj.type < PART_COUNT && g_partBehaviour[p->obj.type].result;
}

/* 0x405fc0: one entry per (shape1, shape2) */
static void rec_point(Game *g, const b2ContactPoint *c)
{
    if (g->npersist >= GAME_MAX_REC) return;
    for (int i = 0; i < g->npersist; i++)
        if (g->persist[i].shape1 == c->shape1 && g->persist[i].shape2 == c->shape2) return;
    g->persist[g->npersist++] = *c;
}

/* 0x406310: category-0x200 touches, one entry per (part, part) */
static void rec_touch(Game *g, const b2ContactPoint *c)
{
    if (g->ntouch >= GAME_MAX_REC) return;
    SimPart *a = game_part_of_shape(g, c->shape1), *b = game_part_of_shape(g, c->shape2);
    for (int i = 0; i < g->ntouch; i++)
        if (game_part_of_shape(g, g->touch[i].shape1) == a &&
            game_part_of_shape(g, g->touch[i].shape2) == b) return;
    g->touch[g->ntouch++] = *c;
}

/* 0x406060 */
static void rec_result(Game *g, const b2ContactResult *r)
{
    if (g->nresult >= GAME_MAX_REC) return;
    for (int i = 0; i < g->nresult; i++)
        if (g->result[i].shape1 == r->shape1 && g->result[i].shape2 == r->shape2) return;
    g->result[g->nresult++] = *r;
}

static b2ContactPoint swapped_point(const b2ContactPoint *c)
{
    b2ContactPoint s = *c;
    s.shape1 = c->shape2;
    s.shape2 = c->shape1;
    s.normal = b2V(game_mul(-0x10000, c->normal.x), game_mul(-0x10000, c->normal.y));
    return s;
}

/* 0x406860 */
static void lis_persist(void *ctx, const b2ContactPoint *c)
{
    Game *g = (Game *)ctx;
    SimPart *a = game_part_of_shape(g, c->shape1), *b = game_part_of_shape(g, c->shape2);
    if (has_persist(a)) rec_point(g, c);
    if (has_persist(b)) {
        b2ContactPoint s = swapped_point(c);
        rec_point(g, &s);
    }
    if ((b2Shape_GetFilterData(c->shape1).categoryBits & 0x200) && !b2Shape_IsSensor(c->shape2))
        rec_touch(g, c);
    if ((b2Shape_GetFilterData(c->shape2).categoryBits & 0x200) && !b2Shape_IsSensor(c->shape1)) {
        b2ContactPoint s = swapped_point(c);
        rec_touch(g, &s);
    }
}

/* 0x406100: the impact sound's bookkeeping - each body (not static ground)
   that makes a new contact is noted once a step, up to 32 */
static void rec_impact_bodies(Game *g, const b2ContactPoint *c)
{
    b2Body *b[2] = { b2Shape_GetBody(c->shape1), b2Shape_GetBody(c->shape2) };
    if (g->nimpact >= 32 || b[0] == b[1]) return;
    for (int k = 0; k < 2; k++) {
        bool add = !b2Body_IsStatic(b[k]);
        for (int i = 0; add && i < g->nimpact; i++) if (g->impact[i].body == b[k]) add = false;
        if (add && g->nimpact < 32) {
            g->impact[g->nimpact].body = b[k];
            g->impact[g->nimpact].impulse = 0;
            g->nimpact++;
        }
    }
}

/* 0x406810: the impact bookkeeping (not for sensors), then the same as Persist */
static void lis_add(void *ctx, const b2ContactPoint *c)
{
    if (!b2Shape_IsSensor(c->shape1) && !b2Shape_IsSensor(c->shape2)) rec_impact_bodies((Game *)ctx, c);
    lis_persist(ctx, c);
}

/* 0x406a00 */
static void lis_result(void *ctx, const b2ContactResult *r)
{
    Game *g = (Game *)ctx;
    /* 0x406260: a noted body adds up the normal impulse of its contacts */
    b2Body *b1 = b2Shape_GetBody(r->shape1), *b2 = b2Shape_GetBody(r->shape2);
    if (b1 != b2)
        for (int i = 0; i < g->nimpact; i++) {
            if (g->impact[i].body == b1) g->impact[i].impulse += r->normalImpulse;
            if (g->impact[i].body == b2) g->impact[i].impulse += r->normalImpulse;
        }
    SimPart *a = game_part_of_shape(g, r->shape1), *b = game_part_of_shape(g, r->shape2);
    if (has_result(a)) rec_result(g, r);
    if (has_result(b)) {
        b2ContactResult s = *r;
        s.shape1 = r->shape2;
        s.shape2 = r->shape1;
        s.normal = b2V(game_mul(-0x10000, r->normal.x), game_mul(-0x10000, r->normal.y));
        rec_result(g, &s);
    }
}

/* 0x4063f0 */
static void post_step(Game *g)
{
    for (int i = 0; i < g->npersist; i++) {
        SimPart *p = game_part_of_shape(g, g->persist[i].shape1);
        if (has_persist(p)) g_partBehaviour[p->obj.type].persist(g, p, &g->persist[i]);
    }
    for (int i = 0; i < g->nresult; i++) {
        SimPart *p = game_part_of_shape(g, g->result[i].shape1);
        if (has_result(p)) g_partBehaviour[p->obj.type].result(g, p, &g->result[i]);
    }
    /* the hardest hit over its part's threshold (descriptor +0x28) sounds
       its part's impact effect (+0x24); one a step */
    fx16 best = 0;
    int se = 0;
    for (int i = 0; i < g->nimpact; i++) {
        SimPart *p = sim_part_of_body(g->sim, g->impact[i].body);
        if (!p || p->obj.type >= PART_COUNT) continue;
        fx16 thr = (fx16)g_partInfo[p->obj.type].desc[10], v = g->impact[i].impulse;
        if (v > 0 && thr > 0 && v > thr && best < v) { best = v; se = (int)g_partInfo[p->obj.type].desc[9]; }
    }
    if (best > 0) game_sound(g, se);
}

/* ---------------- ropes (0x45a6a0 class) ---------------- */

static void rope_free(GameRope *r)
{
    if (!r) return;
    free(r->x);
    free(r);
}

/* (k << 16) through the exe's float round trip: exact for small k */
static fx16 rope_links(int n)
{
    int k = n - 1;
    return (fx16)((uint32_t)k << 16);
}

/* 0x45a880 */
int rope_new(Game *g, fx16 x0, fx16 y0, fx16 x1, fx16 y1, fx16 grav, fx16 seg, int iters)
{
    if (g->nropes >= GAME_MAX_ROPES) return 0;
    GameRope *r = (GameRope *)calloc(1, sizeof *r);
    if (!r) return 0;
    r->grav = game_mul(grav, 0x148);
    r->seg = seg;
    r->iters = (uint8_t)iters;
    r->relax = 1;
    fx16 dx = x0 - x1, dy = y0 - y1;
    r->len2 = game_mul(dx, dx) + game_mul(dy, dy);
    fx16 d = fx_sqrt(r->len2);
    r->n = (uint16_t)((fx_div(d, 0x5000) >> 16) + 1);
    if (r->n < 2) r->n = 2;     /* the exe divides by zero below */
    r->x = (fx16 *)calloc((size_t)r->n * 6, sizeof(fx16));
    if (!r->x) { free(r); return 0; }
    r->y = r->x + r->n;
    r->ox = r->y + r->n;
    r->oy = r->ox + r->n;
    r->vx = r->oy + r->n;
    r->vy = r->vx + r->n;
    fx16 sx = fx_div(dx, rope_links(r->n)), sy = fx_div(dy, rope_links(r->n));
    /* the last point sits on (x1, y1), the first near (x0, y0) */
    fx16 px = x1, py = y1;
    for (int i = r->n - 1; i >= 0; i--) {
        r->x[i] = r->ox[i] = px;
        r->y[i] = r->oy[i] = py;
        r->vx[i] = r->vy[i] = 0;
        px += sx;
        py += sy;
    }
    g->ropes[g->nropes++] = r;
    return g->nropes;
}

/* 0x45ab80: a new rope holding points from..to of src (either way round:
   the new rope's first point is src's point `from`), with src's settings */
int rope_copy(Game *g, int src, int from, int to)
{
    GameRope *o = rope_get(g, src);
    if (!o || g->nropes >= GAME_MAX_ROPES) return 0;
    GameRope *r = (GameRope *)calloc(1, sizeof *r);
    if (!r) return 0;
    r->grav = o->grav;
    r->seg = o->seg;
    r->iters = o->iters;
    r->relax = o->relax;
    r->len2 = o->len2;
    r->n = (to > from ? to - from : from - to) + 1;
    r->x = (fx16 *)calloc((size_t)r->n * 6, sizeof(fx16));
    if (!r->x) { free(r); return 0; }
    r->y = r->x + r->n;
    r->ox = r->y + r->n;
    r->oy = r->ox + r->n;
    r->vx = r->oy + r->n;
    r->vy = r->vx + r->n;
    int d = to >= from ? 1 : -1;
    for (int k = 0, i = from; k < r->n; k++, i += d) {
        r->x[k] = o->x[i]; r->y[k] = o->y[i];
        r->ox[k] = o->ox[i]; r->oy[k] = o->oy[i];
        r->vx[k] = o->vx[i]; r->vy[k] = o->vy[i];
    }
    g->ropes[g->nropes++] = r;
    return g->nropes;
}

/* the rope is deleted (0x417010); its slot stays empty */
void rope_delete(Game *g, int id)
{
    if (id <= 0 || id > g->nropes) return;
    rope_free(g->ropes[id - 1]);
    g->ropes[id - 1] = NULL;
}

GameRope *rope_get(Game *g, int id)
{
    return (id > 0 && id <= g->nropes) ? g->ropes[id - 1] : NULL;
}

void rope_step(GameRope *r, bool pinA, fx16 ax, fx16 ay, bool pinB, fx16 bx, fx16 by)
{
    int n = r->n;
    bool still = true;
    for (int i = 0; i < n; i++) {
        r->x[i] += r->vx[i];
        r->y[i] += r->vy[i] + r->grav;
        if (r->vx[i] != 0) still = false;
    }
    if (still) {   /* a hanging rope at rest gets a sideways nudge */
        if (pinA && !pinB && r->y[n - 1] < r->y[0]) r->x[n - 1] += 8;
        if (!pinA && pinB && r->y[n - 1] > r->y[0]) r->x[0] += 8;
    }
    for (int it = 0; it < r->iters; it++) {
        if (pinA) { r->x[0] = r->ox[0] = ax; r->y[0] = r->oy[0] = ay; }
        if (pinB) { r->x[n - 1] = r->ox[n - 1] = bx; r->y[n - 1] = r->oy[n - 1] = by; }
        for (int i = 0; i < n - 1; i++) {
            fx16 dx = r->x[i + 1] - r->x[i], dy = r->y[i + 1] - r->y[i];
            fx16 l = fx_sqrt(game_mul(dx, dx) + game_mul(dy, dy));
            fx16 e = (r->seg - l) >> 2;
            if (l == 0) continue;
            r->x[i] -= game_mul(fx_div(dx, l), e);
            r->y[i] -= game_mul(fx_div(dy, l), e);
            r->x[i + 1] += game_mul(fx_div(dx, l), e);
            r->y[i + 1] += game_mul(fx_div(dy, l), e);
        }
    }
    for (int i = 0; i < n; i++) {
        fx16 dx = r->x[i] - r->ox[i], dy = r->y[i] - r->oy[i];
        r->vx[i] = dx - (dx >> 6);
        r->vy[i] = dy - (dy >> 6);
        r->ox[i] = r->x[i];
        r->oy[i] = r->y[i];
    }
    if (r->relax != 1) r->relax--;
}

/* 0x45b320: pull the points toward the straight line between the ends */
static void rope_straighten(GameRope *r, fx16 ax, fx16 ay, fx16 bx, fx16 by)
{
    int n = r->n;
    r->x[0] = r->ox[0] = ax;
    r->y[0] = r->oy[0] = ay;
    r->x[n - 1] = r->ox[n - 1] = bx;
    r->y[n - 1] = r->oy[n - 1] = by;
    fx16 sx = fx_div(bx - ax, rope_links(n)), sy = fx_div(by - ay, rope_links(n));
    fx16 cx = r->x[0], cy = r->y[0];
    for (int i = 1; i < n - 1; i++) {
        cx += sx;
        cy += sy;
        r->x[i] -= ((r->x[i] - cx) >> 2) * r->relax;
        r->y[i] -= ((r->y[i] - cy) >> 2) * r->relax;
    }
    if (r->relax != 4) r->relax++;
    for (int i = 0; i < n; i++) {
        r->vx[i] = r->vy[i] = 0;
        r->ox[i] = r->x[i];
        r->oy[i] = r->y[i];
    }
}

void rope_follow(GameRope *r, fx16 ax, fx16 ay, fx16 bx, fx16 by)
{
    fx16 dx = ax - bx, dy = ay - by;
    if (r->len2 >= game_mul(dx, dx) + game_mul(dy, dy) + 0x24000)
        rope_step(r, true, ax, ay, true, bx, by);
    else
        rope_straighten(r, ax, ay, bx, by);
}

/* 0x4078b0: segment test of the game (a = link a0-a1, c = cutter c0-c1) */
static bool seg_cross(fx16 ax, fx16 ay, fx16 bx, fx16 by, const fx16 s[4])
{
    fx16 cx = s[0], cy = s[1], dx = s[2], dy = s[3];
    fx16 den = game_mul(cx - ax, dy - ay) - game_mul(cy - ay, dx - ax);
    if (den != 0) {
        fx16 u = game_mul(dy - ay, bx - ax) - game_mul(by - ay, dx - ax);
        fx16 v = game_mul(cx - ax, by - ay) - game_mul(cy - ay, bx - ax);
        if (den < 0 && (u > 0 || v > 0)) return false;
        if (den > 0 && (u < 0 || v < 0)) return false;
        return fx_div(u + v, den) >= 0x10000;
    }
    if (game_mul(cx - ax, dx - ax) + game_mul(cy - ay, dy - ay) <= 0) return true;
    if (game_mul(cx - bx, dx - bx) + game_mul(cy - by, dy - by) <= 0) return true;
    if (game_mul(ax - cx, bx - cx) + game_mul(ay - cy, by - cy) <= 0) return true;
    return false;
}

int rope_hit(const GameRope *r, const fx16 seg[4])
{
    for (int i = 0; i < r->n - 1; i++)
        if (seg_cross(r->x[i], r->y[i], r->x[i + 1], r->y[i + 1], seg)) return (int16_t)i;
    return -1;
}

void game_cut_ropes(Game *g, const fx16 seg[4])
{
    SimPart *P = g->sim->parts;
    for (int c = g->head; c >= 0; c = P[c].next) {
        SimPart *o = &P[c];
        if (o->gone || o->dying) continue;
        if (o->obj.type != PT_IRONBALL && o->obj.type != PT_BOARDSTRING) continue;
        GameRope *r = rope_get(g, IRONBALL_ROPE(o));          /* +0x7c */
        if ((int16_t)IRONBALL_CUT_LINK(o) != -1 || !r) continue;  /* +0x8c */
        IRONBALL_CUT_LINK(o) = (uint16_t)rope_hit(r, seg);
    }
}

/* ---------------- frame order (task tree) ---------------- */

/* 0x441200 */
static uint32_t task_key(uint32_t type, int32_t x, int32_t y)
{
    return (((type << 16) & 0xff0000u) | ((uint32_t)(y >> 5) & 0xff00u) |
            ((uint32_t)(x >> 13) & 0xffu)) + 10u;
}

/* 0x45bc80: after every task whose key is <= the new one */
static void order_insert(Game *g, int idx)
{
    SimPart *P = g->sim->parts;
    P[idx].next = -1;
    if (g->head < 0 || P[g->head].key > P[idx].key) {
        P[idx].next = g->head;
        g->head = idx;
        return;
    }
    int c = g->head;
    while (P[c].next >= 0 && P[P[c].next].key <= P[idx].key) c = P[c].next;
    P[idx].next = P[c].next;
    P[c].next = idx;
}

static void order_remove(Game *g, int idx)
{
    SimPart *P = g->sim->parts;
    if (g->head == idx) { g->head = P[idx].next; P[idx].next = -1; return; }
    for (int c = g->head; c >= 0; c = P[c].next)
        if (P[c].next == idx) { P[c].next = P[idx].next; break; }
    P[idx].next = -1;
}

static void part_game_init(Game *g, SimPart *p, int idx)
{
    p->gone = false;
    p->dying = false;
    p->id = g->nextId++;            /* 0x4410a0 */
    p->key = task_key(p->obj.type, p->obj.x, p->obj.y);
    memset(p->shape, 0, sizeof p->shape);
    memset(p->v, 0, sizeof p->v);
    p->b73 = 0;
    memset(&p->anim2, 0, sizeof p->anim2);
    if (p->obj.type < PART_COUNT) {
        anim_create(&p->anim, (int)g_partInfo[p->obj.type].desc[4], 1);
        if (g_partBehaviour[p->obj.type].init) g_partBehaviour[p->obj.type].init(g, p);
    } else {
        memset(&p->anim, 0, sizeof p->anim);
    }
    order_insert(g, idx);
}

SimPart *game_spawn(Game *g, int type, int32_t x, int32_t y, uint16_t angle, uint32_t flags)
{
    Sim *sim = g->sim;
    if (sim->nparts >= sim->cap || type < 0 || type >= PART_COUNT) return NULL;
    int idx = sim->nparts++;
    SimPart *p = &sim->parts[idx];
    memset(p, 0, sizeof *p);
    p->index = -1;
    p->obj.type = (uint32_t)type;
    p->obj.x = x;
    p->obj.y = y;
    p->obj.angle = angle;
    p->obj.flags = flags;
    p->flags = flags;
    p->hasPhysics = part_create_physics(sim->world, type, x, y, angle, 0, flags, p, &p->phys);
    if (!p->hasPhysics) memset(&p->phys, 0, sizeof p->phys);
    part_game_init(g, p, idx);
    return p;
}

/* 0x441330 */
static void manager(Game *g)
{
    SimPart *P = g->sim->parts;
    for (int c = g->head; c >= 0; c = P[c].next) {
        SimPart *p = &P[c];
        if (p->dying || p->gone) continue;
        if (p->phys.nbodies > 0 && p->phys.bodies[0]) {
            b2Vec2 v = b2Body_GetPosition(p->phys.bodies[0]);
            if (v.x < -0xc0000 || v.x > 0x280000 || v.y < -0xc0000 || v.y > 0x280000)
                p->dying = true;
        }
        if (p->flags & 0x20u) p->dying = true;
    }
}

static void destroy_part(Game *g, SimPart *p)
{
    if (p->obj.type < PART_COUNT && g_partBehaviour[p->obj.type].destroy)
        g_partBehaviour[p->obj.type].destroy(g, p);
    /* Himawari left the world: her bodies, joint and shapes go with the
       part, so drop the pointers to them (the exe's statics keep stale
       ones, which nothing reads once her part is gone) */
    if (g->haveHima && g->hima.obj == p) {
        Himawari *h = &g->hima;
        h->body = h->wheel = NULL;
        h->joint = NULL;
        h->sFeet = h->sPoly = h->sHead = h->sWheel = NULL;
        h->sReach = h->sNear = h->sTouch = h->sHand = h->sSwitch = NULL;
    }
    /* bodies in creation order (the destructors free obj+0x68 first) */
    for (int i = 0; i < p->phys.nbodies; i++)
        if (p->phys.bodies[i]) b2World_DestroyBody(g->sim->world, p->phys.bodies[i]);
    memset(&p->phys, 0, sizeof p->phys);
    memset(p->shape, 0, sizeof p->shape);
    anim_free(&p->anim);
    anim_free(&p->anim2);
    p->gone = true;
    p->dying = false;
}

/* 0x45bf50 */
static void delete_dying(Game *g)
{
    SimPart *P = g->sim->parts;
    int c = g->head;
    while (c >= 0) {
        int n = P[c].next;
        if (P[c].dying) {
            order_remove(g, c);
            destroy_part(g, &P[c]);
        }
        c = n;
    }
}

static void game_tick(Game *g)
{
    Sim *sim = g->sim;
    g->npersist = g->nresult = g->ntouch = g->nimpact = 0;
    b2World_Step(sim->world, SIM_TIMESTEP, SIM_ITERATIONS);
    post_step(g);
    sim->steps++;
    if (!g->cleared) {
        bool known = true;
        if (game_clear_test(g, g->clearCond, &known)) g->cleared = (int)sim->steps;
    }
    SimPart *P = sim->parts;
    for (int c = g->head; c >= 0; c = P[c].next) {
        SimPart *p = &P[c];
        if (p->dying || p->gone || p->obj.type >= PART_COUNT) continue;
        PartFrameFn f = g_partBehaviour[p->obj.type].frame;
        if (f) f(g, p);
        else anim_advance(&p->anim, ANIM_DT);
    }
    manager(g);
    delete_dying(g);
    g->frames++;
}

/* ---------------- Sim entry points ---------------- */

bool sim_game_tick_hook(Sim *sim);
bool sim_game_tick_hook(Sim *sim)
{
    if (!sim->game || !sim->world) return false;
    game_tick(sim->game);
    return true;
}

bool sim_game_setup(Sim *sim, int stageId);
bool sim_game_setup(Sim *sim, int stageId)
{
    Game *g = (Game *)calloc(1, sizeof *g);
    if (!g) return false;
    g->sim = sim;
    g->stageId = stageId;
    g->clearCond = stageId;      /* stagedata_u.csv: clear condition == stage id */
    g->head = -1;
    g->nextId = 1;               /* 0x441910 */
    g->mood0 = (int16_t)(sim->stage.ninfo > 0 ? sim->stage.info[0] : 0);
    g->energy0 = (int16_t)(sim->stage.ninfo > 1 ? sim->stage.info[1] : 0);
    g->listener.ctx = g;
    g->listener.Add = lis_add;
    g->listener.Persist = lis_persist;
    g->listener.Result = lis_result;
    g->listener.Remove = NULL;
    sim->game = g;
    b2World_SetContactListener(sim->world, &g->listener);
    /* ids follow the record slots (stage order); creation already happened
       in spawn order inside sim_build. */
    for (int i = 0; i < sim->nparts; i++) {
        SimPart *p = &sim->parts[i];
        p->flags = p->obj.flags | 2u;
        part_game_init(g, p, i);
    }
    return true;
}

void sim_game_teardown(Sim *sim);
void sim_game_teardown(Sim *sim)
{
    if (sim->game)
        for (int i = 0; i < sim->game->nropes; i++) rope_free(sim->game->ropes[i]);
    free(sim->game);
    sim->game = NULL;
}

bool sim_game_running(const Sim *sim) { return sim->game != NULL; }

bool sim_hima_stats(const Sim *sim, int *mood, int *energy)
{
    if (!sim->game || !sim->game->haveHima) return false;
    *mood = sim->game->hima.mood;
    *energy = sim->game->hima.energy;
    return true;
}
bool sim_hima_pos(const Sim *sim, double *x, double *y)
{
    if (!sim->game || !sim->game->haveHima || !sim->game->hima.body) return false;
    b2Vec2 v = b2Body_GetPosition(sim->game->hima.body);
    *x = v.x / 4096.0;
    *y = v.y / 4096.0;
    return true;
}
uint32_t sim_game_cleared(const Sim *sim) { return sim->game ? (uint32_t)sim->game->cleared : 0; }
bool sim_game_clear_known(const Sim *sim)
{
    bool known = true;
    if (!sim->game) return false;
    (void)game_clear_test(sim->game, -sim->game->clearCond - 1, &known);
    return known;
}
int sim_rope_count(const Sim *sim) { return sim->game ? sim->game->nropes : 0; }

int sim_rope_points(const Sim *sim, int i, double *xs, double *ys, int max)
{
    if (!sim->game || i < 0 || i >= sim->game->nropes) return 0;
    const GameRope *r = sim->game->ropes[i];
    if (!r || !r->x || !r->y) return 0;
    int n = r->n < max ? r->n : max;
    for (int k = 0; k < n; k++) { xs[k] = r->x[k] / 4096.0; ys[k] = r->y[k] / 4096.0; }
    return n;
}

int sim_game_goals(Sim *sim, int (*pairs)[2], int max)
{
    Game *g = sim->game;
    if (!g) return 0;
    if (!g->cleared) {
        /* one collecting pass so pairs behind short-circuits show up too */
        int16_t hold = g->hold;
        bool known = true;
        g->collecting = true;
        (void)game_clear_test(g, g->clearCond, &known);
        g->collecting = false;
        g->hold = hold;
    }
    int n = 0;
    for (int i = 0; i < g->ngoal && n < max; i++, n++) {
        pairs[n][0] = g->goal[i][0];
        pairs[n][1] = g->goal[i][1];
    }
    return n;
}

uint32_t sim_game_want_counters(const Sim *sim) { return sim->game ? sim->game->wantCounters : 0; }

int sim_game_counter(const Sim *sim, int n)
{
    if (!sim->game || n < 0 || n >= GAME_NCOUNTERS) return 0;
    return sim->game->counters[n];
}

bool sim_game_himawari(const Sim *sim, int *mood, int *energy, int *state)
{
    if (!sim->game || !sim->game->haveHima) return false;
    const Himawari *h = &sim->game->hima;
    if (mood) *mood = h->mood;
    if (energy) *energy = h->energy;
    if (state) *state = h->state;
    return true;
}

bool sim_part_view(const Sim *sim, int part, SimPartView *out)
{
    memset(out, 0, sizeof *out);
    out->animSet = out->anim = out->cell = -1;
    out->carrySet = out->carryAnim = out->carryCell = -1;
    if (part < 0 || part >= sim->nparts) return false;
    const SimPart *p = &sim->parts[part];
    out->type = (int)p->obj.type;
    out->gone = p->gone;
    out->mirrored = ((sim->game ? p->flags : p->obj.flags) & 1u) != 0;
    if (p->gone) return true;
    if (p->anim.on) {
        out->animSet = p->anim.set;
        out->anim = p->anim.cur;
        out->cell = anim_cell(&p->anim);
        out->animTime = p->anim.time;
    }
    if (p->anim2.on) {
        out->carrySet = p->anim2.set;
        out->carryAnim = p->anim2.cur;
        out->carryCell = anim_cell(&p->anim2);
    }
    if (sim->game && p->obj.type == PT_HIMAWARI && sim->game->haveHima && sim->game->hima.obj == p)
        out->state = sim->game->hima.state;
    else
        out->state = p->v[0];
    if (p->obj.type == PT_BALLOON || p->obj.type == PT_BIGBALLOON) {
        out->state = BALLOON_STATE(p);                 /* +0x88 */
        out->popped = BALLOON_STATE(p) != 0;
    }
    return true;
}
