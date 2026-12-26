/* b2_world.c - world management and stepping.
 * Altered C port of Box2D 2.0.1 (zlib licence, see LICENSE-Box2D.txt). */
#include <stdlib.h>
#include <string.h>
#include "b2_internal.h"

b2World *b2World_Create(const b2AABB *worldAABB, b2Vec2 gravity, bool doSleep)
{
    b2World *w = calloc(1, sizeof *w);
    if (!w) return NULL;
    w->positionCorrection = true;
    w->warmStarting = true;
    w->continuousPhysics = true;
    w->allowSleep = doSleep;
    w->gravity = gravity;
    b2PairCallback cb = { w, cm_pair_added, cm_pair_removed };
    w->broadPhase = bp_create(worldAABB, cb);
    if (!w->broadPhase) { free(w); return NULL; }
    b2BodyDef bd;
    b2BodyDef_Init(&bd);
    w->groundBody = b2World_CreateBody(w, &bd);
    return w;
}

void b2World_Destroy(b2World *w)
{
    if (!w) return;
    /* Tear everything down without callbacks (C++ leaves this to the allocator). */
    while (w->jointList) b2World_DestroyJoint(w, w->jointList);
    while (w->bodyList) b2World_DestroyBody(w, w->bodyList);
    bp_destroy(w->broadPhase);
    free(w);
}

void b2World_SetContactListener(b2World *w, const b2ContactListener *l)
{
    if (l) { w->contactListener = *l; w->hasContactListener = true; }
    else { memset(&w->contactListener, 0, sizeof w->contactListener); w->hasContactListener = false; }
}
void b2World_SetContactFilter(b2World *w, const b2ContactFilter *f)
{
    if (f) w->contactFilter = *f;
    else memset(&w->contactFilter, 0, sizeof w->contactFilter);
}
void b2World_SetDestructionListener(b2World *w, const b2DestructionListener *l)
{
    if (l) { w->destructionListener = *l; w->hasDestructionListener = true; }
    else w->hasDestructionListener = false;
}
void b2World_SetBoundaryListener(b2World *w, const b2BoundaryListener *l)
{
    if (l) { w->boundaryListener = *l; w->hasBoundaryListener = true; }
    else w->hasBoundaryListener = false;
}

b2Body *b2World_CreateBody(b2World *w, const b2BodyDef *def)
{
    if (w->lock) return NULL;
    b2Body *b = body_create(def, w);
    if (!b) return NULL;
    b->prev = NULL;
    b->next = w->bodyList;
    if (w->bodyList) w->bodyList->prev = b;
    w->bodyList = b;
    ++w->bodyCount;
    return b;
}

void b2World_DestroyBody(b2World *w, b2Body *b)
{
    if (w->lock) return;
    b2JointEdge *jn = b->jointList;
    while (jn) {
        b2JointEdge *jn0 = jn;
        jn = jn->next;
        if (w->hasDestructionListener && w->destructionListener.SayGoodbyeJoint)
            w->destructionListener.SayGoodbyeJoint(w->destructionListener.ctx, jn0->joint);
        b2World_DestroyJoint(w, jn0->joint);
    }
    b2Shape *s = b->shapeList;
    while (s) {
        b2Shape *s0 = s;
        s = s->next;
        if (w->hasDestructionListener && w->destructionListener.SayGoodbyeShape)
            w->destructionListener.SayGoodbyeShape(w->destructionListener.ctx, s0);
        shape_destroy_proxy(s0, w->broadPhase);
        free(s0);
    }
    if (b->prev) b->prev->next = b->next;
    if (b->next) b->next->prev = b->prev;
    if (b == w->bodyList) w->bodyList = b->next;
    if (b == w->groundBody) w->groundBody = NULL;
    --w->bodyCount;
    free(b);
}

static void refilter_smaller(b2World *w, b2Body *b1, b2Body *b2)
{
    b2Body *b = b1->shapeCount < b2->shapeCount ? b1 : b2;
    for (b2Shape *s = b->shapeList; s; s = s->next) shape_refilter_proxy(s, w->broadPhase, &b->xf);
}

b2Joint *b2World_CreateJoint(b2World *w, const b2JointDef *def)
{
    b2Joint *j = joint_create(def, w);
    if (!j) return NULL;
    j->prev = NULL;
    j->next = w->jointList;
    if (w->jointList) w->jointList->prev = j;
    w->jointList = j;
    ++w->jointCount;

    j->node1.joint = j;
    j->node1.other = j->body2;
    j->node1.prev = NULL;
    j->node1.next = j->body1->jointList;
    if (j->body1->jointList) j->body1->jointList->prev = &j->node1;
    j->body1->jointList = &j->node1;

    j->node2.joint = j;
    j->node2.other = j->body1;
    j->node2.prev = NULL;
    j->node2.next = j->body2->jointList;
    if (j->body2->jointList) j->body2->jointList->prev = &j->node2;
    j->body2->jointList = &j->node2;

    if (!def->collideConnected) refilter_smaller(w, def->body1, def->body2);
    return j;
}

void b2World_DestroyJoint(b2World *w, b2Joint *j)
{
    bool collideConnected = j->collideConnected;
    if (j->prev) j->prev->next = j->next;
    if (j->next) j->next->prev = j->prev;
    if (j == w->jointList) w->jointList = j->next;

    b2Body *body1 = j->body1, *body2 = j->body2;
    body_wake(body1);
    body_wake(body2);

    if (j->node1.prev) j->node1.prev->next = j->node1.next;
    if (j->node1.next) j->node1.next->prev = j->node1.prev;
    if (&j->node1 == body1->jointList) body1->jointList = j->node1.next;
    if (j->node2.prev) j->node2.prev->next = j->node2.next;
    if (j->node2.next) j->node2.next->prev = j->node2.prev;
    if (&j->node2 == body2->jointList) body2->jointList = j->node2.next;

    free(j);
    --w->jointCount;
    if (!collideConnected) refilter_smaller(w, body1, body2);
}

void b2World_Refilter(b2World *w, b2Shape *s)
{
    shape_refilter_proxy(s, w->broadPhase, &s->body->xf);
}

static void sync_or_violate(b2World *w, b2Body *b)
{
    bool inRange = body_synchronize_shapes(b);
    if (!inRange && w->hasBoundaryListener && w->boundaryListener.Violation)
        w->boundaryListener.Violation(w->boundaryListener.ctx, b);
}

static void world_solve(b2World *w, const b2TimeStep *step)
{
    w->positionIterationCount = 0;
    b2Body **bodies = malloc(sizeof *bodies * (size_t)(w->bodyCount + 1));
    b2Contact **contacts = malloc(sizeof *contacts * (size_t)(w->contactCount + 1));
    b2Joint **joints = malloc(sizeof *joints * (size_t)(w->jointCount + 1));
    b2Body **stack = malloc(sizeof *stack * (size_t)(w->bodyCount + 1));

    for (b2Body *b = w->bodyList; b; b = b->next) b->flags &= ~BODY_ISLAND;
    for (b2Contact *c = w->contactList; c; c = c->next) c->flags &= ~CONTACT_ISLAND;
    for (b2Joint *j = w->jointList; j; j = j->next) j->islandFlag = false;

    for (b2Body *seed = w->bodyList; seed; seed = seed->next) {
        if (seed->flags & (BODY_ISLAND | BODY_SLEEP | BODY_FROZEN)) continue;
        if (body_is_static(seed)) continue;
        int32_t nb = 0, nc = 0, nj = 0, sc = 0;
        stack[sc++] = seed;
        seed->flags |= BODY_ISLAND;
        while (sc > 0) {
            b2Body *b = stack[--sc];
            bodies[nb++] = b;
            b->flags &= ~BODY_SLEEP;
            if (body_is_static(b)) continue;
            for (b2ContactEdge *cn = b->contactList; cn; cn = cn->next) {
                if (cn->contact->flags & (CONTACT_ISLAND | CONTACT_NONSOLID)) continue;
                if (cn->contact->manifoldCount == 0) continue;
                contacts[nc++] = cn->contact;
                cn->contact->flags |= CONTACT_ISLAND;
                b2Body *other = cn->other;
                if (other->flags & BODY_ISLAND) continue;
                stack[sc++] = other;
                other->flags |= BODY_ISLAND;
            }
            for (b2JointEdge *jn = b->jointList; jn; jn = jn->next) {
                if (jn->joint->islandFlag) continue;
                joints[nj++] = jn->joint;
                jn->joint->islandFlag = true;
                b2Body *other = jn->other;
                if (other->flags & BODY_ISLAND) continue;
                stack[sc++] = other;
                other->flags |= BODY_ISLAND;
            }
        }
        island_solve(w, bodies, nb, contacts, nc, joints, nj, step);
        for (int32_t i = 0; i < nb; ++i)
            if (body_is_static(bodies[i])) bodies[i]->flags &= ~BODY_ISLAND;
    }
    free(stack);
    free(joints);
    free(contacts);
    free(bodies);

    for (b2Body *b = w->bodyList; b; b = b->next) {
        if (b->flags & (BODY_SLEEP | BODY_FROZEN)) continue;
        if (body_is_static(b)) continue;
        sync_or_violate(w, b);
    }
    bp_commit(w->broadPhase);
}

/* Debug hook for tools/golden: every b2TimeOfImpact call made by the TOI
   solver (sweeps as passed in, raw result). NULL in normal use. */
void (*b2_debug_toi_hook)(const b2Body *b1, const b2Sweep *sw1, const b2Body *b2, const b2Sweep *sw2, fx16 toi);

static void world_solve_toi(b2World *w, const b2TimeStep *step)
{
    const b2ContactListener *l = w->hasContactListener ? &w->contactListener : NULL;
    b2Body **bodies = malloc(sizeof *bodies * (size_t)(w->bodyCount + 1));
    b2Body **stack = malloc(sizeof *stack * (size_t)(w->bodyCount + 1));
    b2Contact *contacts[B2_MAX_TOI_CONTACTS];

    for (b2Body *b = w->bodyList; b; b = b->next) {
        b->flags &= ~BODY_ISLAND;
        b->sweep.t0 = 0;
    }
    for (b2Contact *c = w->contactList; c; c = c->next) c->flags &= ~(CONTACT_TOI | CONTACT_ISLAND);

    for (;;) {
        b2Contact *minContact = NULL;
        fx16 minTOI = FX_ONE;
        for (b2Contact *c = w->contactList; c; c = c->next) {
            if (c->flags & (CONTACT_SLOW | CONTACT_NONSOLID)) continue;
            fx16 toi = FX_ONE;
            if (c->flags & CONTACT_TOI) {
                toi = c->toi;
            } else {
                b2Body *b1 = c->shape1->body, *b2 = c->shape2->body;
                if ((body_is_static(b1) || (b1->flags & BODY_SLEEP)) &&
                    (body_is_static(b2) || (b2->flags & BODY_SLEEP))) continue;
                fx16 t0 = b1->sweep.t0;
                if (b1->sweep.t0 < b2->sweep.t0) {
                    t0 = b2->sweep.t0;
                    sweep_advance(&b1->sweep, t0);
                } else if (b2->sweep.t0 < b1->sweep.t0) {
                    t0 = b1->sweep.t0;
                    sweep_advance(&b2->sweep, t0);
                }
                toi = b2TimeOfImpact(c->shape1, &b1->sweep, c->shape2, &b2->sweep);
                if (b2_debug_toi_hook) b2_debug_toi_hook(b1, &b1->sweep, b2, &b2->sweep, toi);
                if (toi > 0 && toi < FX_ONE) toi = fx_min(M(FX_ONE - toi, t0) + toi, FX_ONE);
                c->toi = toi;
                c->flags |= CONTACT_TOI;
            }
            if (FX_EPSILON < toi && toi < minTOI) { minContact = c; minTOI = toi; }
        }
        if (!minContact || FX_ONE - 100 * FX_EPSILON < minTOI) break;

        b2Body *b1 = minContact->shape1->body, *b2 = minContact->shape2->body;
        body_advance(b1, minTOI);
        body_advance(b2, minTOI);
        contact_update(minContact, l);
        minContact->flags &= ~CONTACT_TOI;
        if (minContact->manifoldCount == 0) continue;

        b2Body *seed = body_is_static(b1) ? b2 : b1;
        int32_t nb = 0, nc = 0, sc = 0;
        stack[sc++] = seed;
        seed->flags |= BODY_ISLAND;
        while (sc > 0) {
            b2Body *b = stack[--sc];
            bodies[nb++] = b;
            b->flags &= ~BODY_SLEEP;
            if (body_is_static(b)) continue;
            for (b2ContactEdge *cn = b->contactList; cn; cn = cn->next) {
                if (nc == B2_MAX_TOI_CONTACTS) continue;
                if (cn->contact->flags & (CONTACT_ISLAND | CONTACT_SLOW | CONTACT_NONSOLID)) continue;
                if (cn->contact->manifoldCount == 0) continue;
                contacts[nc++] = cn->contact;
                cn->contact->flags |= CONTACT_ISLAND;
                b2Body *other = cn->other;
                if (other->flags & BODY_ISLAND) continue;
                if (!body_is_static(other)) {
                    body_advance(other, minTOI);
                    body_wake(other);
                }
                stack[sc++] = other;
                other->flags |= BODY_ISLAND;
            }
        }

        /* The exe leaves the other subStep fields uninitialised; the TOI
           solver never reads them (no warm start, no joints). */
        b2TimeStep subStep;
        memset(&subStep, 0, sizeof subStep);
        subStep.dt = M(FX_ONE - minTOI, step->dt);
        subStep.inv_dt = DV(FX_ONE, subStep.dt);
        subStep.maxIterations = step->maxIterations;
        island_solve_toi(w, bodies, nb, contacts, nc, &subStep);

        /* 2.0.1 clears these flags after the body loop below, but a body that
           leaves the world there freezes, and destroying its proxies frees
           its contacts, some of them in contacts[]. In the exe that late
           write lands in a freed b2BlockAllocator block, whose only live
           word is the free-list link at +0 (m_flags is at +4), so it is
           harmless. Here it would be a use-after-free. Nothing in the body
           loop reads these two bits, so clearing them first leaves every
           surviving contact exactly as the exe does (rand43 trace). */
        for (int32_t i = 0; i < nc; ++i) contacts[i]->flags &= ~(CONTACT_TOI | CONTACT_ISLAND);
        for (int32_t i = 0; i < nb; ++i) {
            b2Body *b = bodies[i];
            b->flags &= ~BODY_ISLAND;
            if (b->flags & (BODY_SLEEP | BODY_FROZEN)) continue;
            if (body_is_static(b)) continue;
            sync_or_violate(w, b);
            for (b2ContactEdge *cn = b->contactList; cn; cn = cn->next) cn->contact->flags &= ~CONTACT_TOI;
        }
        bp_commit(w->broadPhase);
    }
    free(stack);
    free(bodies);
}

void b2World_Step(b2World *w, fx16 dt, int32_t iterations)
{
    w->lock = true;
    b2TimeStep step;
    step.dt = dt;
    step.maxIterations = iterations;
    step.inv_dt = dt > 0 ? DV(FX_ONE, dt) : 0;
    step.dtRatio = M(w->inv_dt0, dt);
    step.positionCorrection = w->positionCorrection;
    step.warmStarting = w->warmStarting;

    cm_collide(w);
    if (step.dt > 0) world_solve(w, &step);
    if (w->continuousPhysics && step.dt > 0) world_solve_toi(w, &step);

    w->inv_dt0 = step.inv_dt;
    w->lock = false;
}

int32_t b2World_Query(b2World *w, const b2AABB *aabb, b2Shape **shapes, int32_t maxCount)
{
    void **results = malloc(sizeof *results * (size_t)(maxCount > 0 ? maxCount : 1));
    int32_t count = bp_query(w->broadPhase, aabb, results, maxCount);
    for (int32_t i = 0; i < count; ++i) shapes[i] = results[i];
    free(results);
    return count;
}

b2Body *b2World_GetGroundBody(b2World *w) { return w->groundBody; }
b2Body *b2World_GetBodyList(b2World *w) { return w->bodyList; }
b2Joint *b2World_GetJointList(b2World *w) { return w->jointList; }
int32_t b2World_GetBodyCount(const b2World *w) { return w->bodyCount; }
int32_t b2World_GetJointCount(const b2World *w) { return w->jointCount; }
int32_t b2World_GetContactCount(const b2World *w) { return w->contactCount; }
int32_t b2World_GetProxyCount(const b2World *w) { return w->broadPhase->proxyCount; }
void b2World_SetGravity(b2World *w, b2Vec2 g) { w->gravity = g; }
b2Vec2 b2World_GetGravity(const b2World *w) { return w->gravity; }
void b2World_SetWarmStarting(b2World *w, bool f) { w->warmStarting = f; }
void b2World_SetPositionCorrection(b2World *w, bool f) { w->positionCorrection = f; }
void b2World_SetContinuousPhysics(b2World *w, bool f) { w->continuousPhysics = f; }
