/*
 * sim.c - stage simulation: world setup + part physics + stepping.
 */
#include "sim.h"

#include <stdlib.h>
#include <string.h>
#include <math.h>

/* The game's world keeps Box2D's default contact filter (see filter.h);
   install the explicit equivalent when that module is present. */
#if defined(__has_include)
#  if __has_include("filter.h")
#    include "filter.h"
#    define SIM_HAVE_GAME_FILTER 1
#  endif
#endif

bool sim_stage_copy(Stage *dst, const Stage *src)
{
    *dst = *src;
    dst->objs = NULL;
    if (src->nobj > 0) {
        dst->objs = (StageObj *)malloc(sizeof(StageObj) * (size_t)src->nobj);
        if (!dst->objs) { dst->nobj = 0; return false; }
        memcpy(dst->objs, src->objs, sizeof(StageObj) * (size_t)src->nobj);
    }
    return true;
}

/* game.c */
bool sim_game_tick_hook(Sim *sim);
bool sim_game_setup(Sim *sim, int stageId);
void sim_game_teardown(Sim *sim);

static void sim_destroy_world(Sim *sim)
{
    if (sim->game) sim_game_teardown(sim);
    if (sim->world) {
        /* Destroying the world frees every body/joint; the per-part handles
           just become stale, so drop them. */
        b2World_Destroy(sim->world);
        sim->world = NULL;
    }
    free(sim->parts);
    sim->parts = NULL;
    sim->nparts = 0;
    sim->cap = 0;
    sim->steps = 0;
}

/* Order in which the game creates the parts' physics (exe 0x4410a0).
 * At Play the game links one task per stage object, in file order, into its
 * init list, sorted by the key of 0x441200:
 *     ((type & 0xff) << 16 | (y >> 5) & 0xff00 | (x >> 13) & 0xff) + 10
 * (type, then the 8 px row, then the 8 px column; x/y are the raw fx32
 * values, shifted arithmetically). The insertion walks forward while the
 * node's key is <= the new key and the node has a successor, then inserts
 * before that node -- except that a walk ending on the last node always
 * appends, even when the last key is greater. Every create callback then
 * runs in list order (0x441470), so this is the Box2D body creation order,
 * which decides island and solver order. Verified for all 192 stages
 * (tools/golden/make_trace.py; docs/PHYSICS.md). */
static uint32_t spawn_key(const StageObj *o)
{
    return ((((o->type & 0xffu) << 16) | ((uint32_t)(o->y >> 5) & 0xff00u) |
             ((uint32_t)(o->x >> 13) & 0xffu)) + 10u);
}

void sim_spawn_order(const Stage *st, int *order)
{
    int n = 0;
    for (int i = 0; i < st->nobj; i++) {
        uint32_t k = spawn_key(&st->objs[i]);
        int c = 0;
        if (n > 0)
            while (spawn_key(&st->objs[order[c]]) <= k && c + 1 < n) c++;
        if (n == 0 || c == n - 1) {
            order[n++] = i;               /* stopped on the tail: append */
        } else {
            memmove(&order[c + 1], &order[c], (size_t)(n - c) * sizeof *order);
            order[c] = i;
            n++;
        }
    }
}

/* extra: room for parts created while the game runs */
static bool sim_build(Sim *sim, int extra)
{
    b2AABB aabb;
    aabb.lowerBound = b2V(FX(-28), FX(-28));
    aabb.upperBound = b2V(FX(56), FX(56));
    sim->world = b2World_Create(&aabb, b2V(0, FX(20)), true);
    if (!sim->world) return false;

#ifdef SIM_HAVE_GAME_FILTER
    b2World_SetContactFilter(sim->world, &g_gameContactFilter);
#endif

    sim->nparts = sim->stage.nobj;
    sim->cap = sim->nparts + extra;
    sim->parts = NULL;
    if (sim->cap > 0) {
        sim->parts = (SimPart *)calloc((size_t)sim->cap, sizeof(SimPart));
        if (!sim->parts) { sim->nparts = 0; sim->cap = 0; return false; }
    }
    int *order = NULL;
    if (sim->nparts > 0) {
        order = (int *)malloc((size_t)sim->nparts * sizeof *order);
        if (!order) { free(sim->parts); sim->parts = NULL; sim->nparts = 0; return false; }
        sim_spawn_order(&sim->stage, order);
    }
    for (int k = 0; k < sim->nparts; k++) {
        int i = order[k];
        SimPart *p = &sim->parts[i];
        const StageObj *o = &sim->stage.objs[i];
        p->index = i;
        p->obj = *o;
        p->next = -1;
        memset(&p->phys, 0, sizeof p->phys);
        p->hasPhysics = false;
        if (o->type >= PART_COUNT) continue;
        /* The loader ORs bit 1 into every object's flags (exe 0x43b7c0). */
        p->hasPhysics = part_create_physics(sim->world, (int)o->type, o->x, o->y,
                                            o->angle, o->param, o->flags | 2u,
                                            p, &p->phys);
        if (!p->hasPhysics) memset(&p->phys, 0, sizeof p->phys);
    }
    free(order);
    sim->steps = 0;
    return true;
}

bool sim_init(Sim *sim, const Stage *stage)
{
    memset(sim, 0, sizeof *sim);
    if (!sim_stage_copy(&sim->stage, stage)) return false;
    return sim_build(sim, 0);
}

void sim_free(Sim *sim)
{
    sim_destroy_world(sim);
    free(sim->stage.objs);
    memset(sim, 0, sizeof *sim);
}

void sim_reset(Sim *sim)
{
    sim_destroy_world(sim);
    sim_build(sim, 0);
}

/* GAME_MAX_SPAWN (game.h) */
#define SIM_GAME_EXTRA 512

bool sim_game_start(Sim *sim, int stageId)
{
    sim_destroy_world(sim);
    if (!sim_build(sim, SIM_GAME_EXTRA)) return false;
    return sim_game_setup(sim, stageId);
}

void sim_game_stop(Sim *sim)
{
    sim_destroy_world(sim);
    sim_build(sim, 0);
}

bool sim_set_stage(Sim *sim, const Stage *stage)
{
    Stage copy;
    if (!sim_stage_copy(&copy, stage)) return false;
    sim_destroy_world(sim);
    free(sim->stage.objs);
    sim->stage = copy;
    return sim_build(sim, 0);
}

/* Per-frame part behaviour that runs outside Box2D. Only the Balloon's
   floating state is ported so far (docs/PARTS.md, exe 0x4175d0): a constant
   upward force at its centre, then an angular velocity that rights it.
   Popping (states 1-2) and other parts' forces (fans, magnets, rockets...)
   are not ported. Running this before the world step is an assumption that
   has not yet been checked against the exe's frame order. */
static void sim_part_frames(Sim *sim)
{
    for (int i = 0; i < sim->nparts; i++) {
        SimPart *p = &sim->parts[i];
        if (!p->hasPhysics || p->phys.nbodies < 1 || !p->phys.bodies[0]) continue;
        if (p->obj.type == 22) {   /* Balloon */
            b2Body *b = p->phys.bodies[0];
            b2Body_ApplyForce(b, b2V(0, -0xd1ec), b2Body_GetWorldCenter(b));
            b2Body_SetAngularVelocity(b, -(b2Body_GetAngle(b) >> 5));
        }
    }
}

void sim_step(Sim *sim)
{
    if (!sim->world) return;
    if (sim_game_tick_hook(sim)) return;   /* game logic on: game.c runs the frame */
    sim_part_frames(sim);
    b2World_Step(sim->world, SIM_TIMESTEP, SIM_ITERATIONS);
    sim->steps++;
}

SimPart *sim_part_of_body(Sim *sim, b2Body *b)
{
    if (!b || !sim->parts) return NULL;
    SimPart *p = (SimPart *)b2Body_GetUserData(b);
    if (p >= sim->parts && p < sim->parts + sim->nparts && !p->gone) return p;
    return NULL;
}

/* Transforms a local point (raw) by a body transform, result in pixels. */
static void xf_point_px(const b2XForm *xf, b2Vec2 v, double *ox, double *oy)
{
    double c1x = xf->R.col1.x / 65536.0, c1y = xf->R.col1.y / 65536.0;
    double c2x = xf->R.col2.x / 65536.0, c2y = xf->R.col2.y / 65536.0;
    double lx = v.x, ly = v.y;
    double wx = xf->position.x + c1x * lx + c2x * ly;
    double wy = xf->position.y + c1y * lx + c2y * ly;
    *ox = wx / 4096.0;
    *oy = wy / 4096.0;
}


/* ---- placement legality: exact shape overlap (separating axes) ---- */
#define OV_MAX 16
typedef struct OvPoly { int n; double x[OV_MAX], y[OV_MAX]; } OvPoly;

static int shape_polys(const b2Shape *s, const b2XForm *xf, OvPoly *out)
{
    if (b2Shape_GetType(s) == e_circleShape) {
        double cx, cy;
        xf_point_px(xf, b2Shape_GetLocalPosition(s), &cx, &cy);
        double r = b2Shape_GetRadius(s) / 4096.0;
        out->n = 16;
        for (int k = 0; k < 16; k++) {
            out->x[k] = cx + r * cos(k * 0.39269908);
            out->y[k] = cy + r * sin(k * 0.39269908);
        }
        return 1;
    }
    if (b2Shape_GetType(s) == e_polygonShape) {
        int n = b2Shape_GetVertexCount(s);
        if (n > OV_MAX) n = OV_MAX;
        const b2Vec2 *v = b2Shape_GetVertices(s);
        out->n = n;
        for (int k = 0; k < n; k++) {
            xf_point_px(xf, v[k], &out->x[k], &out->y[k]);
        }
        return 1;
    }
    return 0;
}

/* smallest overlap of the two convex polygons along their edge normals;
   <= 0 when separated */
static double ov_depth(const OvPoly *a, const OvPoly *b)
{
    double best = 1e30;
    for (int pass = 0; pass < 2; pass++) {
        const OvPoly *p = pass ? b : a;
        for (int i = 0; i < p->n; i++) {
            int j = (i + 1) % p->n;
            double nx = -(p->y[j] - p->y[i]), ny = p->x[j] - p->x[i], L = sqrt(nx * nx + ny * ny);
            if (L < 1e-9) continue;
            nx /= L; ny /= L;
            double a0 = 1e30, a1 = -1e30, b0 = 1e30, b1 = -1e30;
            for (int k = 0; k < a->n; k++) { double d = a->x[k] * nx + a->y[k] * ny; if (d < a0) a0 = d; if (d > a1) a1 = d; }
            for (int k = 0; k < b->n; k++) { double d = b->x[k] * nx + b->y[k] * ny; if (d < b0) b0 = d; if (d > b1) b1 = d; }
            double o = (a1 < b1 ? a1 : b1) - (a0 > b0 ? a0 : b0);
            if (o < best) best = o;
            if (best <= 0) return best;
        }
    }
    return best;
}

bool sim_part_overlaps(Sim *sim, int part, double tol_px)
{
    if (part < 0 || part >= sim->nparts) return false;
    SimPart *p = &sim->parts[part];
    for (int bi = 0; bi < p->phys.nbodies; bi++) {
        b2Body *b = p->phys.bodies[bi];
        if (!b) continue;
        for (b2Shape *s = b2Body_GetShapeList(b); s; s = b2Shape_GetNext(s)) {
            if (b2Shape_IsSensor(s)) continue;
            OvPoly A;
            if (!shape_polys(s, b2Body_GetXForm(b), &A)) continue;
            for (int j = 0; j < sim->nparts; j++) {
                if (j == part) continue;
                SimPart *q = &sim->parts[j];
                for (int bj = 0; bj < q->phys.nbodies; bj++) {
                    b2Body *c = q->phys.bodies[bj];
                    if (!c) continue;
                    for (b2Shape *t = b2Body_GetShapeList(c); t; t = b2Shape_GetNext(t)) {
                        if (b2Shape_IsSensor(t)) continue;
                        OvPoly B;
                        if (!shape_polys(t, b2Body_GetXForm(c), &B)) continue;
                        if (ov_depth(&A, &B) > tol_px) return true;
                    }
                }
            }
        }
    }
    return false;
}

bool sim_part_bounds(Sim *sim, int part, double *x0, double *y0, double *x1, double *y1)
{
    if (part < 0 || part >= sim->nparts) return false;
    SimPart *p = &sim->parts[part];
    bool any = false;
    double ax0 = 0, ay0 = 0, ax1 = 0, ay1 = 0;
#define GROW(px_, py_) do { \
        if (!any) { ax0 = ax1 = (px_); ay0 = ay1 = (py_); any = true; } \
        else { if ((px_) < ax0) { ax0 = (px_); } if ((px_) > ax1) { ax1 = (px_); } \
               if ((py_) < ay0) { ay0 = (py_); } if ((py_) > ay1) { ay1 = (py_); } } } while (0)
    for (int bi = 0; bi < p->phys.nbodies; bi++) {
        b2Body *b = p->phys.bodies[bi];
        if (!b) continue;
        const b2XForm *xf = b2Body_GetXForm(b);
        for (b2Shape *s = b2Body_GetShapeList(b); s; s = b2Shape_GetNext(s)) {
            if (b2Shape_GetType(s) == e_circleShape) {
                double cx, cy;
                xf_point_px(xf, b2Shape_GetLocalPosition(s), &cx, &cy);
                double r = b2Shape_GetRadius(s) / 4096.0;
                GROW(cx - r, cy - r);
                GROW(cx + r, cy + r);
            } else if (b2Shape_GetType(s) == e_polygonShape) {
                int n = b2Shape_GetVertexCount(s);
                const b2Vec2 *v = b2Shape_GetVertices(s);
                for (int k = 0; k < n; k++) {
                    double vx, vy;
                    xf_point_px(xf, v[k], &vx, &vy);
                    GROW(vx, vy);
                }
            }
        }
    }
#undef GROW
    if (!any) return false;
    *x0 = ax0; *y0 = ay0; *x1 = ax1; *y1 = ay1;
    return true;
}

int sim_part_at(Sim *sim, int32_t x, int32_t y, double fallback_radius_px)
{
    b2Vec2 pt = b2V(x, y);
    int sensorHit = -1;
    for (int i = sim->nparts - 1; i >= 0; i--) {
        SimPart *p = &sim->parts[i];
        for (int bi = 0; bi < p->phys.nbodies; bi++) {
            b2Body *b = p->phys.bodies[bi];
            if (!b) continue;
            const b2XForm *xf = b2Body_GetXForm(b);
            for (b2Shape *s = b2Body_GetShapeList(b); s; s = b2Shape_GetNext(s)) {
                if (!b2Shape_TestPoint(s, xf, pt)) continue;
                if (b2Shape_IsSensor(s)) {
                    if (sensorHit < 0) sensorHit = i;
                    continue;
                }
                return i;
            }
        }
    }
    if (sensorHit >= 0) return sensorHit;
    /* Parts without shapes (or points just outside thin shapes): nearest
       anchor within the radius. */
    int best = -1;
    double bestd = fallback_radius_px * fallback_radius_px;
    double px = x / 4096.0, py = y / 4096.0;
    for (int i = sim->nparts - 1; i >= 0; i--) {
        if (sim->parts[i].gone) continue;
        const StageObj *o = &sim->parts[i].obj;
        double dx = o->x / 4096.0 - px, dy = o->y / 4096.0 - py;
        double d = dx * dx + dy * dy;
        if (d <= bestd) { bestd = d; best = i; }
    }
    return best;
}
