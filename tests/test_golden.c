/*
 * test_golden - replays golden physics traces recorded from coropata.exe's
 * own Box2D (tools/golden/make_trace.py, format in docs/PHYSICS.md) through
 * the C engine in src/b2 and compares every body after every step:
 * sweep.c, sweep.a, linearVelocity, angularVelocity (raw 16.16) and the
 * sleep/frozen flags, plus the world's contact count.
 *
 * For each trace it reports the first differing step, body and field
 * (digest traces, which store one hash per step, report the step only).
 *
 * usage: test_golden [-v] [--stages] [--sim] [--dump] [--phase N] [trace ...]
 *   --stages  use tests/data/golden_stages.txt (digest traces of all stages)
 *   --sim     build stage worlds with sim_init/part_create_physics from the
 *             user's game data (CORO_GAME_DIR; skipped when unset) instead of
 *             replaying the recorded Box2D calls; non-stage traces are skipped
 *   --dump    print the built world before step 1 and stop
 *   --phase N print island-solver phases during step N (tools/golden/phase_exe.py
 *             prints the same for the exe)
 * Without trace arguments every trace named in tests/data/golden_index.txt is
 * checked. Index lines are "<file> exact" (must match bit for bit: a
 * divergence fails the test) or "<file> track" (divergence is reported but
 * does not fail; used for traces still being worked on).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>
#include "b2/b2.h"
#include "b2/b2_internal.h"
#include "game/sim.h"
#include "assets/assets.h"

#define MAX_OBJ 4096

static int verbose;
/* --sim: build stage traces with the game code (sim_init ->
   part_create_physics, from the user's stage file) instead of the recorded
   API calls. Needs CORO_GAME_DIR. */
static GameData *sim_gd;

static FILE *open_data(const char *name)
{
    char path[4096];
    FILE *f;
    const char *env = getenv("CORO_TEST_DATA");
    if (env) {
        snprintf(path, sizeof path, "%s/%s", env, name);
        if ((f = fopen(path, "r"))) return f;
    }
    snprintf(path, sizeof path, "%s", __FILE__);
    char *slash = strrchr(path, '/');
    if (slash) {
        snprintf(slash + 1, sizeof path - (size_t)(slash + 1 - path), "data/%s", name);
        if ((f = fopen(path, "r"))) return f;
    }
    const char *rel[] = { "tests/data/", "../tests/data/", "../../tests/data/", "data/" };
    for (size_t i = 0; i < sizeof rel / sizeof rel[0]; i++) {
        snprintf(path, sizeof path, "%s%s", rel[i], name);
        if ((f = fopen(path, "r"))) return f;
    }
    return NULL;
}

/* ---- tokenizer over one line ---- */
typedef struct { char *p; int bad; } Tok;
static long long tnum(Tok *t)
{
    char *end;
    while (*t->p == ' ' || *t->p == '\t') t->p++;
    long long v = strtoll(t->p, &end, 10);
    if (end == t->p) t->bad = 1;
    t->p = end;
    return v;
}
static fx16 tfx(Tok *t) { return (fx16)(int32_t)tnum(t); }

typedef struct {
    b2World *w;
    b2Body *bodies[MAX_OBJ];
    b2Shape *shapes[MAX_OBJ];
    b2Joint *joints[MAX_OBJ];
    fx16 dt;
    int iters;
    int nbodies, njoints;   /* one past the highest index in use */
} Replay;

static int phase_step = -1;   /* --phase N: dump island phases during step N */
static int cur_step_g = -1;
static Replay *phase_sim;

/* Same lines as tools/golden/phase_exe.py prints for the exe. */
static void phase_hook(int phase, int iter, b2Body **bodies, int32_t nb)
{
    if (cur_step_g != phase_step) return;
    for (int32_t i = 0; i < nb; i++) {
        int idx = -1;
        for (int k = 0; k < MAX_OBJ; k++)
            if (phase_sim->bodies[k] == bodies[i]) { idx = k; break; }
        b2Body *b = bodies[i];
        printf("p %d %d b %d %d %d %d %d %d %d\n", phase, iter, idx, b->sweep.c.x, b->sweep.c.y,
               b->sweep.a, b->linearVelocity.x, b->linearVelocity.y, b->angularVelocity);
    }
}

static int body_index(const b2Body *b)
{
    for (int k = 0; k < MAX_OBJ; k++)
        if (phase_sim->bodies[k] == b) return k;
    return -1;
}

static void toi_hook(const b2Body *b1, const b2Sweep *s1, const b2Body *b2, const b2Sweep *s2, fx16 toi)
{
    if (cur_step_g != phase_step) return;
    printf("t %d %d %d %d %d %d %d %d %d | %d %d %d %d %d %d %d -> %d\n", body_index(b1),
           s1->c0.x, s1->c0.y, s1->c.x, s1->c.y, s1->a0, s1->a, s1->t0, body_index(b2),
           s2->c0.x, s2->c0.y, s2->c.x, s2->c.y, s2->a0, s2->a, s2->t0, toi);
}

static void shape_common(Tok *t, b2ShapeDef *d)
{
    d->friction = tfx(t);
    d->restitution = tfx(t);
    d->density = tfx(t);
    d->isSensor = tnum(t) != 0;
    d->filter.categoryBits = (uint16_t)tnum(t);
    d->filter.maskBits = (uint16_t)tnum(t);
    d->filter.groupIndex = (int16_t)tnum(t);
}

/* Applies one op line. Returns 0 on success, -1 on a parse/unsupported op. */
static int apply_op(Replay *s, char *line, char *err, size_t errsz)
{
    char kw[32];
    if (sscanf(line, "%31s", kw) != 1) return -1;
    Tok t = { line + strlen(kw), 0 };
    if (!strcmp(kw, "body")) {
        int idx = (int)tnum(&t);
        b2BodyDef d;
        b2BodyDef_Init(&d);
        d.massData.mass = tfx(&t);
        d.massData.center.x = tfx(&t);
        d.massData.center.y = tfx(&t);
        d.massData.I = tfx(&t);
        d.position.x = tfx(&t);
        d.position.y = tfx(&t);
        d.angle = tfx(&t);
        d.linearDamping = tfx(&t);
        d.angularDamping = tfx(&t);
        d.allowSleep = tnum(&t) != 0;
        d.isSleeping = tnum(&t) != 0;
        d.fixedRotation = tnum(&t) != 0;
        d.isBullet = tnum(&t) != 0;
        if (t.bad || idx <= 0 || idx >= MAX_OBJ) return -1;
        s->bodies[idx] = b2World_CreateBody(s->w, &d);
        if (!s->bodies[idx]) { snprintf(err, errsz, "CreateBody %d returned NULL", idx); return -1; }
        if (idx >= s->nbodies) s->nbodies = idx + 1;
    } else if (!strcmp(kw, "circle") || !strcmp(kw, "poly")) {
        int sidx = (int)tnum(&t), bidx = (int)tnum(&t);
        b2ShapeDef d;
        if (kw[0] == 'c') b2CircleDef_Init(&d); else b2PolygonDef_Init(&d);
        shape_common(&t, &d);
        if (kw[0] == 'c') {
            d.localPosition.x = tfx(&t);
            d.localPosition.y = tfx(&t);
            d.radius = tfx(&t);
        } else {
            int n = (int)tnum(&t);
            if (n < 3 || n > B2_MAX_POLYGON_VERTICES) return -1;
            d.vertexCount = n;
            for (int i = 0; i < n; i++) {
                d.vertices[i].x = tfx(&t);
                d.vertices[i].y = tfx(&t);
            }
        }
        if (t.bad || sidx < 0 || sidx >= MAX_OBJ || bidx < 0 || bidx >= MAX_OBJ || !s->bodies[bidx]) return -1;
        s->shapes[sidx] = b2Body_CreateShape(s->bodies[bidx], &d);
    } else if (!strcmp(kw, "massfromshapes")) {
        int b = (int)tnum(&t);
        if (t.bad || !s->bodies[b]) return -1;
        b2Body_SetMassFromShapes(s->bodies[b]);
    } else if (!strcmp(kw, "setxform")) {
        int b = (int)tnum(&t);
        fx16 x = tfx(&t), y = tfx(&t), a = tfx(&t);
        if (t.bad || !s->bodies[b]) return -1;
        b2Body_SetXForm(s->bodies[b], b2V(x, y), a);
    } else if (!strcmp(kw, "joint")) {
        int idx = (int)tnum(&t), type = (int)tnum(&t);
        int b1 = (int)tnum(&t), b2 = (int)tnum(&t);
        b2JointDef d;
        if (type < 1 || type > 5) {
            snprintf(err, errsz, "joint type %d not supported by the trace reader", type);
            return -1;
        }
        b2JointDef_Init(&d, (b2JointType)type);
        d.body1 = s->bodies[b1];
        d.body2 = s->bodies[b2];
        d.collideConnected = tnum(&t) != 0;
        switch (type) {
        case e_revoluteJoint:
            d.localAnchor1.x = tfx(&t); d.localAnchor1.y = tfx(&t);
            d.localAnchor2.x = tfx(&t); d.localAnchor2.y = tfx(&t);
            d.referenceAngle = tfx(&t);
            d.enableLimit = tnum(&t) != 0;
            d.lowerAngle = tfx(&t); d.upperAngle = tfx(&t);
            d.enableMotor = tnum(&t) != 0;
            d.motorSpeed = tfx(&t);
            d.maxMotorTorque = tfx(&t);
            break;
        case e_prismaticJoint:
            d.localAnchor1.x = tfx(&t); d.localAnchor1.y = tfx(&t);
            d.localAnchor2.x = tfx(&t); d.localAnchor2.y = tfx(&t);
            d.localAxis1.x = tfx(&t); d.localAxis1.y = tfx(&t);
            d.referenceAngle = tfx(&t);
            d.enableLimit = tnum(&t) != 0;
            d.lowerTranslation = tfx(&t); d.upperTranslation = tfx(&t);
            d.enableMotor = tnum(&t) != 0;
            d.maxMotorForce = tfx(&t);
            d.motorSpeed = tfx(&t);
            break;
        case e_distanceJoint:
            d.localAnchor1.x = tfx(&t); d.localAnchor1.y = tfx(&t);
            d.localAnchor2.x = tfx(&t); d.localAnchor2.y = tfx(&t);
            d.length = tfx(&t);
            d.frequencyHz = tfx(&t);
            d.dampingRatio = tfx(&t);
            break;
        case e_pulleyJoint:
            d.groundAnchor1.x = tfx(&t); d.groundAnchor1.y = tfx(&t);
            d.groundAnchor2.x = tfx(&t); d.groundAnchor2.y = tfx(&t);
            d.localAnchor1.x = tfx(&t); d.localAnchor1.y = tfx(&t);
            d.localAnchor2.x = tfx(&t); d.localAnchor2.y = tfx(&t);
            d.length1 = tfx(&t); d.maxLength1 = tfx(&t);
            d.length2 = tfx(&t); d.maxLength2 = tfx(&t);
            d.ratio = tfx(&t);
            break;
        case e_mouseJoint:
            d.target.x = tfx(&t); d.target.y = tfx(&t);
            d.maxMotorForce = tfx(&t);
            d.frequencyHz = tfx(&t);
            d.dampingRatio = tfx(&t);
            d.timeStep = tfx(&t);
            break;
        }
        if (t.bad || idx < 0 || idx >= MAX_OBJ) return -1;
        s->joints[idx] = b2World_CreateJoint(s->w, &d);
        if (idx >= s->njoints) s->njoints = idx + 1;
    } else if (!strcmp(kw, "destroybody")) {
        int b = (int)tnum(&t);
        if (t.bad || !s->bodies[b]) return -1;
        b2World_DestroyBody(s->w, s->bodies[b]);
        s->bodies[b] = NULL;
    } else if (!strcmp(kw, "destroyshape")) {
        int b = (int)tnum(&t), sh = (int)tnum(&t);
        if (t.bad || !s->bodies[b] || !s->shapes[sh]) return -1;
        b2Body_DestroyShape(s->bodies[b], s->shapes[sh]);
        s->shapes[sh] = NULL;
    } else if (!strcmp(kw, "setlimits")) {
        int j = (int)tnum(&t);
        fx16 lo = tfx(&t), hi = tfx(&t);
        if (t.bad || !s->joints[j]) return -1;
        b2Joint_SetLimits(s->joints[j], lo, hi);
    } else if (!strcmp(kw, "setvel")) {
        int b = (int)tnum(&t);
        fx16 vx = tfx(&t), vy = tfx(&t), w = tfx(&t);
        if (t.bad || !s->bodies[b]) return -1;
        b2Body_SetLinearVelocity(s->bodies[b], b2V(vx, vy));
        b2Body_SetAngularVelocity(s->bodies[b], w);
    } else if (!strcmp(kw, "motorspeed")) {
        int j = (int)tnum(&t);
        fx16 v = tfx(&t);
        if (t.bad || !s->joints[j]) return -1;
        b2Joint_SetMotorSpeed(s->joints[j], v);
    } else if (!strcmp(kw, "maxmotortorque")) {
        int j = (int)tnum(&t);
        fx16 v = tfx(&t);
        if (t.bad || !s->joints[j]) return -1;
        b2Joint_SetMaxMotorTorque(s->joints[j], v);
    } else {
        snprintf(err, errsz, "unknown op '%s'", kw);
        return -1;
    }
    return 0;
}

/* flags compared: frozen and sleeping (the island bit is transient) */
#define CMP_FLAGS (0x2 | 0x8)

typedef struct {
    int steps_total;
    int steps_matched;      /* steps before the first divergence */
    int diverged;
    char where[512];
} Result;

/* Builds the world for stage `id` the way the game does (src/game/sim.c)
   and indexes bodies/joints by creation order, like the trace. */
static bool build_from_stage(int id, Sim *gs, Replay *s, char *err, size_t errsz)
{
    char name[64];
    snprintf(name, sizeof name, "data/stage/stagedata%03d.dat", id);
    size_t size = 0;
    uint8_t *data = gd_read(sim_gd, name, &size);
    Stage st;
    if (!data || !stage_load(data, size, &st)) {
        free(data);
        snprintf(err, errsz, "cannot load %s", name);
        return false;
    }
    free(data);
    bool ok = sim_init(gs, &st);
    stage_free(&st);
    if (!ok) { snprintf(err, errsz, "sim_init failed"); return false; }
    s->w = gs->world;
    int nb = 0, nj = 0;
    for (b2Body *b = b2World_GetBodyList(s->w); b; b = b2Body_GetNext(b)) nb++;
    for (b2Joint *j = b2World_GetJointList(s->w); j; j = b2Joint_GetNext(j)) nj++;
    if (nb > MAX_OBJ || nj > MAX_OBJ) { snprintf(err, errsz, "too many objects"); return false; }
    /* lists are newest-first; the ground body was created first */
    int i = nb - 1;
    for (b2Body *b = b2World_GetBodyList(s->w); b; b = b2Body_GetNext(b)) s->bodies[i--] = b;
    i = nj - 1;
    for (b2Joint *j = b2World_GetJointList(s->w); j; j = b2Joint_GetNext(j)) s->joints[i--] = j;
    s->nbodies = nb;
    s->njoints = nj;
    return true;
}

/* --dump: print the built world (before the first step) for diffing the
   recorded-call replay against the sim build. */
static int dump_world;
static int shape_body_index(const Replay *s, const b2Body *b)
{
    for (int k = 0; k < MAX_OBJ; k++) if (s->bodies[k] == b) return k;
    return -1;
}
static void print_world(const Replay *s)
{
    for (int k = 0; k < MAX_OBJ && s->bodies[k]; k++) {
        const b2Body *b = s->bodies[k];
        printf("B %d flags %x mass %d I %d lc %d %d xf %d %d\n", k, b->flags, b->mass, b->I,
               b->sweep.localCenter.x, b->sweep.localCenter.y, b->xf.position.x, b->xf.position.y);
        int n = 0;
        for (const b2Shape *sh = b->shapeList; sh; sh = sh->next, n++) {
            printf("  S %d.%d t%d f %d r %d d %d sensor %d filt %x %x %d sr %d", k, n, sh->type, sh->friction,
                   sh->restitution, sh->density, sh->isSensor, sh->filter.categoryBits, sh->filter.maskBits,
                   sh->filter.groupIndex, sh->sweepRadius);
            if (sh->type == e_circleShape) printf(" c %d %d %d", sh->localPosition.x, sh->localPosition.y, sh->radius);
            else for (int v = 0; v < sh->vertexCount; v++) printf(" %d,%d", sh->vertices[v].x, sh->vertices[v].y);
            printf("\n");
        }
    }
    for (int k = 0; k < MAX_OBJ && s->joints[k]; k++) {
        const b2Joint *j = s->joints[k];
        printf("J %d t%d b %d %d cc %d la %d %d %d %d ref %d motor %d %d %d %d limit %d %d %d\n", k, j->type,
               shape_body_index(s, j->body1), shape_body_index(s, j->body2), j->collideConnected,
               j->localAnchor1.x, j->localAnchor1.y, j->localAnchor2.x, j->localAnchor2.y, j->referenceAngle,
               j->enableMotor, j->motorSpeed, j->maxMotorTorque, j->maxMotorForce,
               j->enableLimit, j->lowerAngle, j->upperAngle);
    }
    for (b2Contact *c = s->w->contactList; c; c = c->next)
        printf("C %d %d mc %d\n", shape_body_index(s, c->shape1->body), shape_body_index(s, c->shape2->body),
               c->manifoldCount);
}

/* Digest of one step, the same as tools/golden/make_trace.py digest():
   64-bit FNV-1a over the little-endian 32-bit words of every body in world
   list order (index, sweep.c, sweep.a, v, w, flags & CMP_FLAGS), then for
   each live revolute/prismatic joint by index a marker, the index and its
   angle/translation. */
static uint64_t fnv_word(uint64_t h, uint32_t v)
{
    for (int k = 0; k < 4; k++) {
        h ^= (v >> (8 * k)) & 0xffu;
        h *= 0x100000001b3ull;
    }
    return h;
}
static uint64_t state_digest(const Replay *s)
{
    uint64_t h = 0xcbf29ce484222325ull;
    for (b2Body *b = b2World_GetBodyList(s->w); b; b = b2Body_GetNext(b)) {
        int idx = -1;
        for (int k = 0; k < s->nbodies; k++)
            if (s->bodies[k] == b) { idx = k; break; }
        int32_t v[8] = { idx, b->sweep.c.x, b->sweep.c.y, b->sweep.a, b->linearVelocity.x,
                         b->linearVelocity.y, b->angularVelocity, b->flags & CMP_FLAGS };
        for (int k = 0; k < 8; k++) h = fnv_word(h, (uint32_t)v[k]);
    }
    for (int k = 0; k < s->njoints; k++) {
        b2Joint *j = s->joints[k], *l;
        if (!j) continue;
        for (l = b2World_GetJointList(s->w); l && l != j; l = b2Joint_GetNext(l)) {}
        if (!l) continue;   /* destroyed with its body */
        b2JointType t = b2Joint_GetType(j);
        if (t != e_revoluteJoint && t != e_prismaticJoint) continue;
        int32_t v = t == e_prismaticJoint ? b2Joint_GetJointTranslation(j) : b2Joint_GetJointAngle(j);
        h = fnv_word(h, 0x7fffffffu);
        h = fnv_word(h, (uint32_t)k);
        h = fnv_word(h, (uint32_t)v);
    }
    return h;
}

static int run_trace(const char *name, Result *r)
{
    memset(r, 0, sizeof *r);
    char path[512];
    snprintf(path, sizeof path, "golden/%s", name);
    FILE *f = open_data(path);
    if (!f) f = fopen(name, "r");
    if (!f) { snprintf(r->where, sizeof r->where, "cannot open"); return -1; }

    static Replay s;
    static Sim gs;
    memset(&s, 0, sizeof s);
    char line[8192], err[256] = "";
    int cur_step = -1, ok = 0, lineno = 0, stage_id = -1;
    bool from_sim = false;
    while (fgets(line, sizeof line, f)) {
        lineno++;
        if (line[0] == '#') {
            sscanf(line, "# source: stagedata%d.dat", &stage_id);
            continue;
        }
        if (line[0] == '\n') continue;
        char kw[32];
        if (sscanf(line, "%31s", kw) != 1) continue;
        Tok t = { line + strlen(kw), 0 };
        if (!strcmp(kw, "name") || !strcmp(kw, "ops") || !strcmp(kw, "steps")) {
            if (!strcmp(kw, "steps")) r->steps_total = (int)tnum(&t);
            continue;
        }
        if (!strcmp(kw, "world") && sim_gd) {
            /* --sim: the world comes from the game's own stage builder */
            if (stage_id < 0) { fclose(f); return 2; }   /* not a stage trace */
            if (!build_from_stage(stage_id, &gs, &s, err, sizeof err)) {
                snprintf(r->where, sizeof r->where, "%s", err);
                fclose(f);
                return -1;
            }
            from_sim = true;
            continue;
        }
        if (!strcmp(kw, "world")) {
            b2AABB aabb;
            aabb.lowerBound.x = tfx(&t); aabb.lowerBound.y = tfx(&t);
            aabb.upperBound.x = tfx(&t); aabb.upperBound.y = tfx(&t);
            fx16 gx = tfx(&t), gy = tfx(&t);
            bool sleep = tnum(&t) != 0;
            s.w = b2World_Create(&aabb, b2V(gx, gy), sleep);
            s.bodies[0] = b2World_GetGroundBody(s.w);
            s.nbodies = 1;
            continue;
        }
        if (!strcmp(kw, "step")) {
            s.dt = tfx(&t);
            s.iters = (int)tnum(&t);
            continue;
        }
        if (!strcmp(kw, "end")) { ok = 1; break; }
        if (!strcmp(kw, "s")) {
            int i = (int)tnum(&t);
            int cc = (int)tnum(&t);
            if (dump_world && cur_step < 0) { print_world(&s); break; }
            while (cur_step < i) {
                cur_step_g = cur_step + 1;
                phase_sim = &s;
                if (cur_step >= 0) b2World_Step(s.w, s.dt, s.iters);
                cur_step++;
            }
            if (phase_step >= 0 && cur_step >= phase_step) break;
            if (b2World_GetContactCount(s.w) != cc && !getenv("GOLDEN_IGNORE_CONTACTS")) {
                snprintf(r->where, sizeof r->where, "step %d: contactCount exe %d c %d", i, cc,
                         b2World_GetContactCount(s.w));
                r->diverged = 1;
                break;
            }
            r->steps_matched = i;  /* provisional: confirmed when all b lines pass */
            continue;
        }
        if (!strcmp(kw, "b")) {
            int idx = (int)tnum(&t);
            int32_t ev[7];
            for (int k = 0; k < 7; k++) ev[k] = (int32_t)tnum(&t);
            b2Body *b = (idx >= 0 && idx < MAX_OBJ) ? s.bodies[idx] : NULL;
            if (!b) {
                snprintf(r->where, sizeof r->where, "step %d: body %d missing in C world", cur_step, idx);
                r->diverged = 1;
                break;
            }
            int32_t cv[7] = { b->sweep.c.x, b->sweep.c.y, b->sweep.a, b->linearVelocity.x,
                              b->linearVelocity.y, b->angularVelocity, b->flags };
            static const char *fn[7] = { "sweep.c.x", "sweep.c.y", "sweep.a", "linearVelocity.x",
                                         "linearVelocity.y", "angularVelocity", "flags" };
            for (int k = 0; k < 7; k++) {
                int32_t a = ev[k], c = cv[k];
                if (k == 6) { a &= CMP_FLAGS; c &= CMP_FLAGS; }
                if (a != c) {
                    snprintf(r->where, sizeof r->where,
                             "step %d body %d %s: exe %" PRId32 " (%#" PRIx32 ") c %" PRId32 " (%#" PRIx32 ") diff %" PRId32,
                             cur_step, idx, fn[k], a, (uint32_t)a, c, (uint32_t)c, c - a);
                    r->diverged = 1;
                    break;
                }
            }
            if (r->diverged) break;
            continue;
        }
        if (!strcmp(kw, "h")) {
            /* digest trace: hash of every 'b' and 'j' line of this step */
            char *end;
            uint64_t ev = strtoull(t.p, &end, 16);
            uint64_t cv = state_digest(&s);
            if (cv != ev) {
                snprintf(r->where, sizeof r->where,
                         "step %d: state digest differs (regenerate the full trace with "
                         "make_trace.py stage N to see which body)", cur_step);
                r->diverged = 1;
                break;
            }
            continue;
        }
        if (!strcmp(kw, "j")) {
            /* joint getter the game uses: revolute GetJointAngle,
               prismatic GetJointTranslation */
            int idx = (int)tnum(&t);
            int32_t ev = (int32_t)tnum(&t);
            b2Joint *j = (idx >= 0 && idx < MAX_OBJ) ? s.joints[idx] : NULL;
            if (!j) {
                snprintf(r->where, sizeof r->where, "step %d: joint %d missing in C world", cur_step, idx);
                r->diverged = 1;
                break;
            }
            int32_t cv = b2Joint_GetType(j) == e_prismaticJoint ? b2Joint_GetJointTranslation(j)
                                                                 : b2Joint_GetJointAngle(j);
            if (cv != ev) {
                snprintf(r->where, sizeof r->where, "step %d joint %d %s: exe %" PRId32 " c %" PRId32,
                         cur_step, idx, b2Joint_GetType(j) == e_prismaticJoint ? "translation" : "angle", ev, cv);
                r->diverged = 1;
                break;
            }
            continue;
        }
        /* everything else is a setup op */
        if (from_sim && cur_step < 0) continue;   /* the sim built the world */
        if (cur_step >= 0 || !s.w || apply_op(&s, line, err, sizeof err)) {
            snprintf(r->where, sizeof r->where, "line %d: bad op %s%s%.60s", lineno,
                     err[0] ? err : "", err[0] ? ": " : "", line);
            fclose(f);
            if (from_sim) sim_free(&gs); else if (s.w) b2World_Destroy(s.w);
            return -1;
        }
    }
    fclose(f);
    if (r->diverged) r->steps_matched = cur_step > 0 ? cur_step - 1 : 0;
    if (!r->diverged && !ok) { snprintf(r->where, sizeof r->where, "truncated trace"); }
    if (from_sim) sim_free(&gs);
    else if (s.w) b2World_Destroy(s.w);
    return (!r->diverged && ok) ? 0 : 1;
}

int main(int argc, char **argv)
{
    char names[256][128];
    int exact[256];
    int n = 0;
    const char *index_name = "golden_index.txt";
    int quiet_matches = 0;   /* --stages prints divergences only */
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-v")) { verbose = 1; continue; }
        if (!strcmp(argv[i], "--stages")) { index_name = "golden_stages.txt"; quiet_matches = 1; continue; }
        if (!strcmp(argv[i], "--dump")) { dump_world = 1; continue; }
        if (!strcmp(argv[i], "--sim")) {
            const char *dir = getenv("CORO_GAME_DIR");
            char gerr[512];
            if (!dir) { printf("test_golden --sim: CORO_GAME_DIR not set, skipped\n"); return 0; }
            sim_gd = gd_open(dir, GD_LANG_US, gerr, sizeof gerr);
            if (!sim_gd) { printf("test_golden --sim: %s\n", gerr); return 1; }
            continue;
        }
        if (!strcmp(argv[i], "--phase") && i + 1 < argc) {
            phase_step = atoi(argv[++i]);
            b2_debug_island_hook = phase_hook;
            b2_debug_toi_hook = toi_hook;
            continue;
        }
        if (n < 256) { snprintf(names[n], sizeof names[n], "%s", argv[i]); exact[n++] = 1; }
    }
    if (n == 0) {
        FILE *idx = open_data(index_name);
        if (!idx) { fprintf(stderr, "test_golden: %s not found\n", index_name); return 1; }
        char line[512];
        while (fgets(line, sizeof line, idx) && n < 256) {
            char file[128], mode[32] = "exact";
            if (line[0] == '#' || sscanf(line, "%127s %31s", file, mode) < 1) continue;
            snprintf(names[n], sizeof names[n], "%s", file);
            exact[n++] = strcmp(mode, "track") != 0;
        }
        fclose(idx);
    }
    int fails = 0, matched = 0, n_skipped = 0;
    long steps_ok = 0, steps_all = 0;
    for (int i = 0; i < n; i++) {
        Result r;
        int rc = run_trace(names[i], &r);
        if (rc == 2) { n_skipped++; continue; }
        steps_ok += rc == 0 ? r.steps_total : r.steps_matched;
        steps_all += r.steps_total;
        if (rc == 0) {
            matched++;
            if (verbose || !quiet_matches)
                printf("  match    %-18s %d/%d steps\n", names[i], r.steps_total, r.steps_total);
        } else {
            printf("  %s %-18s %d/%d steps exact; first divergence: %s\n",
                   exact[i] ? "FAIL   " : "diverge", names[i], r.steps_matched, r.steps_total, r.where);
            if (exact[i] || rc < 0) fails++;
        }
    }
    printf("test_golden%s: %d/%d traces match exactly, %ld/%ld steps before first divergence%s\n",
           sim_gd ? " (worlds built by sim_init/part_create_physics)" : "",
           matched, n - n_skipped, steps_ok, steps_all, fails ? " - FAILED" : "");
    return fails ? 1 : 0;
}
