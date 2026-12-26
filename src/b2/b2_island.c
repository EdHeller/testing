/* b2_island.c - contact solver and island integration.
 * Altered C port of Box2D 2.0.1 (zlib licence, see LICENSE-Box2D.txt). */
#include <stdlib.h>
#include <string.h>
#include "b2_internal.h"

typedef struct {
    b2Vec2 localAnchor1, localAnchor2, r1, r2;
    fx16 normalImpulse, tangentImpulse, positionImpulse;
    fx16 normalMass, tangentMass, equalizedMass;
    fx16 separation, velocityBias;
} CCPoint;

typedef struct {
    CCPoint points[B2_MAX_MANIFOLD_POINTS];
    b2Vec2 normal;
    b2Manifold *manifold;
    b2Body *body1, *body2;
    fx16 friction, restitution;
    int32_t pointCount;
} CConstraint;

typedef struct {
    b2TimeStep step;
    CConstraint *c;
    int32_t count;
} Solver;

static void solver_init(Solver *s, const b2TimeStep *step, b2Contact **contacts, int32_t n)
{
    s->step = *step;
    s->count = 0;
    for (int32_t i = 0; i < n; ++i) s->count += contacts[i]->manifoldCount;
    s->c = s->count ? calloc((size_t)s->count, sizeof *s->c) : NULL;

    int32_t count = 0;
    for (int32_t i = 0; i < n; ++i) {
        b2Contact *contact = contacts[i];
        b2Body *b1 = contact->shape1->body, *b2 = contact->shape2->body;
        b2Vec2 v1 = b1->linearVelocity, v2_ = b2->linearVelocity;
        fx16 w1 = b1->angularVelocity, w2 = b2->angularVelocity;
        for (int32_t j = 0; j < contact->manifoldCount; ++j) {
            b2Manifold *m = &contact->manifold;
            b2Vec2 normal = m->normal;
            CConstraint *c = &s->c[count];
            c->body1 = b1;
            c->body2 = b2;
            c->manifold = m;
            c->normal = normal;
            c->pointCount = m->pointCount;
            c->friction = contact->friction;
            c->restitution = contact->restitution;
            for (int32_t k = 0; k < c->pointCount; ++k) {
                b2ManifoldPoint *cp = &m->points[k];
                CCPoint *ccp = &c->points[k];
                ccp->normalImpulse = cp->normalImpulse;
                ccp->tangentImpulse = cp->tangentImpulse;
                ccp->separation = cp->separation;
                ccp->positionImpulse = 0;
                ccp->localAnchor1 = cp->localPoint1;
                ccp->localAnchor2 = cp->localPoint2;
                ccp->r1 = mmul(&b1->xf.R, vsub(cp->localPoint1, b1->sweep.localCenter));
                ccp->r2 = mmul(&b2->xf.R, vsub(cp->localPoint2, b2->sweep.localCenter));

                fx16 r1Sqr = vdot(ccp->r1, ccp->r1), r2Sqr = vdot(ccp->r2, ccp->r2);
                fx16 rn1 = vdot(ccp->r1, normal), rn2 = vdot(ccp->r2, normal);
                fx16 kNormal = b1->invMass + b2->invMass;
                kNormal += M(b1->invI, r1Sqr - M(rn1, rn1)) + M(b2->invI, r2Sqr - M(rn2, rn2));
                ccp->normalMass = DV(FX_ONE, kNormal);

                fx16 kEq = M(b1->mass, b1->invMass) + M(b2->mass, b2->invMass);
                kEq += M(M(b1->mass, b1->invI), r1Sqr - M(rn1, rn1))
                     + M(M(b2->mass, b2->invI), r2Sqr - M(rn2, rn2));
                ccp->equalizedMass = DV(FX_ONE, kEq);

                b2Vec2 tangent = vcross_vs(normal, FX_ONE);
                fx16 rt1 = vdot(ccp->r1, tangent), rt2 = vdot(ccp->r2, tangent);
                fx16 kT = b1->invMass + b2->invMass;
                kT += M(b1->invI, r1Sqr - M(rt1, rt1)) + M(b2->invI, r2Sqr - M(rt2, rt2));
                ccp->tangentMass = DV(FX_ONE, kT);

                ccp->velocityBias = 0;
                if (ccp->separation > 0) ccp->velocityBias = M(FX(-60), ccp->separation);
                b2Vec2 dv = vsub(vsub(vadd(v2_, vcross_sv(w2, ccp->r2)), v1), vcross_sv(w1, ccp->r1));
                fx16 vRel = vdot(c->normal, dv);
                if (vRel < -b2_velocityThreshold) ccp->velocityBias += M(-c->restitution, vRel);
            }
            ++count;
        }
    }
}

static void solver_init_velocity(Solver *s, const b2TimeStep *step)
{
    for (int32_t i = 0; i < s->count; ++i) {
        CConstraint *c = &s->c[i];
        b2Body *b1 = c->body1, *b2 = c->body2;
        b2Vec2 normal = c->normal, tangent = vcross_vs(normal, FX_ONE);
        if (step->warmStarting) {
            for (int32_t j = 0; j < c->pointCount; ++j) {
                CCPoint *ccp = &c->points[j];
                ccp->normalImpulse = M(ccp->normalImpulse, step->dtRatio);
                ccp->tangentImpulse = M(ccp->tangentImpulse, step->dtRatio);
                b2Vec2 P = vadd(vmul(ccp->normalImpulse, normal), vmul(ccp->tangentImpulse, tangent));
                b1->angularVelocity -= M(b1->invI, vcross(ccp->r1, P));
                b1->linearVelocity = vsub(b1->linearVelocity, vmul(b1->invMass, P));
                b2->angularVelocity += M(b2->invI, vcross(ccp->r2, P));
                b2->linearVelocity = vadd(b2->linearVelocity, vmul(b2->invMass, P));
            }
        } else {
            for (int32_t j = 0; j < c->pointCount; ++j) {
                c->points[j].normalImpulse = 0;
                c->points[j].tangentImpulse = 0;
            }
        }
    }
}

static void solver_solve_velocity(Solver *s)
{
    for (int32_t i = 0; i < s->count; ++i) {
        CConstraint *c = &s->c[i];
        b2Body *b1 = c->body1, *b2 = c->body2;
        fx16 w1 = b1->angularVelocity, w2 = b2->angularVelocity;
        b2Vec2 v1 = b1->linearVelocity, v2_ = b2->linearVelocity;
        fx16 invMass1 = b1->invMass, invI1 = b1->invI, invMass2 = b2->invMass, invI2 = b2->invI;
        b2Vec2 normal = c->normal, tangent = vcross_vs(normal, FX_ONE);

        for (int32_t j = 0; j < c->pointCount; ++j) {
            CCPoint *ccp = &c->points[j];
            b2Vec2 dv = vsub(vsub(vadd(v2_, vcross_sv(w2, ccp->r2)), v1), vcross_sv(w1, ccp->r1));
            fx16 vn = vdot(dv, normal);
            fx16 lambda = M(-ccp->normalMass, vn - ccp->velocityBias);
            fx16 newImpulse = fx_max(ccp->normalImpulse + lambda, 0);
            lambda = newImpulse - ccp->normalImpulse;
            b2Vec2 P = vmul(lambda, normal);
            v1 = vsub(v1, vmul(invMass1, P));
            w1 -= M(invI1, vcross(ccp->r1, P));
            v2_ = vadd(v2_, vmul(invMass2, P));
            w2 += M(invI2, vcross(ccp->r2, P));
            ccp->normalImpulse = newImpulse;
        }
        for (int32_t j = 0; j < c->pointCount; ++j) {
            CCPoint *ccp = &c->points[j];
            b2Vec2 dv = vsub(vsub(vadd(v2_, vcross_sv(w2, ccp->r2)), v1), vcross_sv(w1, ccp->r1));
            fx16 vt = vdot(dv, tangent);
            fx16 lambda = M(ccp->tangentMass, -vt);
            fx16 maxFriction = M(c->friction, ccp->normalImpulse);
            fx16 newImpulse = fx_clamp(ccp->tangentImpulse + lambda, -maxFriction, maxFriction);
            lambda = newImpulse - ccp->tangentImpulse;
            b2Vec2 P = vmul(lambda, tangent);
            v1 = vsub(v1, vmul(invMass1, P));
            w1 -= M(invI1, vcross(ccp->r1, P));
            v2_ = vadd(v2_, vmul(invMass2, P));
            w2 += M(invI2, vcross(ccp->r2, P));
            ccp->tangentImpulse = newImpulse;
        }
        b1->linearVelocity = v1;
        b1->angularVelocity = w1;
        b2->linearVelocity = v2_;
        b2->angularVelocity = w2;
    }
}

static void solver_finalize(Solver *s)
{
    for (int32_t i = 0; i < s->count; ++i) {
        CConstraint *c = &s->c[i];
        for (int32_t j = 0; j < c->pointCount; ++j) {
            c->manifold->points[j].normalImpulse = c->points[j].normalImpulse;
            c->manifold->points[j].tangentImpulse = c->points[j].tangentImpulse;
        }
    }
}

static bool solver_solve_position(Solver *s, fx16 baumgarte)
{
    fx16 minSeparation = 0;
    for (int32_t i = 0; i < s->count; ++i) {
        CConstraint *c = &s->c[i];
        b2Body *b1 = c->body1, *b2 = c->body2;
        fx16 invMass1 = M(b1->mass, b1->invMass), invI1 = M(b1->mass, b1->invI);
        fx16 invMass2 = M(b2->mass, b2->invMass), invI2 = M(b2->mass, b2->invI);
        b2Vec2 normal = c->normal;
        for (int32_t j = 0; j < c->pointCount; ++j) {
            CCPoint *ccp = &c->points[j];
            b2Vec2 r1 = mmul(&b1->xf.R, vsub(ccp->localAnchor1, b1->sweep.localCenter));
            b2Vec2 r2 = mmul(&b2->xf.R, vsub(ccp->localAnchor2, b2->sweep.localCenter));
            b2Vec2 dp = vsub(vadd(b2->sweep.c, r2), vadd(b1->sweep.c, r1));
            fx16 separation = vdot(dp, normal) + ccp->separation;
            minSeparation = fx_min(minSeparation, separation);
            fx16 C = M(baumgarte, fx_clamp(separation + b2_linearSlop, -b2_maxLinearCorrection, 0));
            fx16 dImpulse = M(-ccp->equalizedMass, C);
            fx16 impulse0 = ccp->positionImpulse;
            ccp->positionImpulse = fx_max(impulse0 + dImpulse, 0);
            dImpulse = ccp->positionImpulse - impulse0;
            b2Vec2 impulse = vmul(dImpulse, normal);
            b1->sweep.c = vsub(b1->sweep.c, vmul(invMass1, impulse));
            b1->sweep.a -= M(invI1, vcross(r1, impulse));
            body_sync_transform(b1);
            b2->sweep.c = vadd(b2->sweep.c, vmul(invMass2, impulse));
            b2->sweep.a += M(invI2, vcross(r2, impulse));
            body_sync_transform(b2);
        }
    }
    return minSeparation >= M(0x18000 /* 1.5f */, -b2_linearSlop);
}

static void report(b2World *w, b2Contact **contacts, int32_t nc, const Solver *s)
{
    if (!w->hasContactListener || !w->contactListener.Result) return;
    for (int32_t i = 0; i < nc; ++i) {
        b2Contact *c = contacts[i];
        const CConstraint *cc = &s->c[i];
        b2ContactResult cr;
        cr.shape1 = c->shape1;
        cr.shape2 = c->shape2;
        b2Body *b1 = cr.shape1->body;
        for (int32_t j = 0; j < c->manifoldCount; ++j) {
            b2Manifold *m = &c->manifold;
            cr.normal = m->normal;
            for (int32_t k = 0; k < m->pointCount; ++k) {
                cr.position = xmul(&b1->xf, m->points[k].localPoint1);
                cr.normalImpulse = cc->points[k].normalImpulse;
                cr.tangentImpulse = cc->points[k].tangentImpulse;
                cr.id = m->points[k].id.key;
                w->contactListener.Result(w->contactListener.ctx, &cr);
            }
        }
    }
}

static void integrate_positions(b2Body **bodies, int32_t nb, fx16 dt)
{
    for (int32_t i = 0; i < nb; ++i) {
        b2Body *b = bodies[i];
        if (body_is_static(b)) continue;
        b->sweep.c0 = b->sweep.c;
        b->sweep.a0 = b->sweep.a;
        b->sweep.c = vadd(b->sweep.c, vmul(dt, b->linearVelocity));
        b->sweep.a += M(dt, b->angularVelocity);
        body_sync_transform(b);
    }
}

/* Debug hook for tools/golden: called at fixed points of island_solve with
   the island's bodies (phase numbers in tools/golden/phase_exe.py). NULL in normal use. */
void (*b2_debug_island_hook)(int phase, int iter, b2Body **bodies, int32_t nb);
#define ISLAND_HOOK(ph, it) do { if (b2_debug_island_hook) b2_debug_island_hook(ph, it, bodies, nb); } while (0)

void island_solve(b2World *w, b2Body **bodies, int32_t nb, b2Contact **contacts, int32_t nc,
                  b2Joint **joints, int32_t nj, const b2TimeStep *step)
{
    b2Vec2 gravity = w->gravity;
    for (int32_t i = 0; i < nb; ++i) {
        b2Body *b = bodies[i];
        if (body_is_static(b)) continue;
        b->linearVelocity = vadd(b->linearVelocity, vmul(step->dt, vadd(gravity, vmul(b->invMass, b->force))));
        b->angularVelocity += M(M(step->dt, b->invI), b->torque);
        b->force = v2(0, 0);
        b->torque = 0;
        vscale_in(&b->linearVelocity, fx_clamp(FX_ONE - M(step->dt, b->linearDamping), 0, FX_ONE));
        b->angularVelocity = M(b->angularVelocity, fx_clamp(FX_ONE - M(step->dt, b->angularDamping), 0, FX_ONE));
        /* [exe 0x44ce41..0x44ce94] The game does NOT use 2.0.1's fixed-point
           branch (Length() > 100 then scale by 100/len). It uses the float
           branch's shape with its own limits: if Dot(v, v) (the game's
           64-bit dot, fx_dot64) exceeds b2_maxLinearVelocitySquared
           (= mul(15, 15) = 0xe10000, a per-TU static initialiser) the
           velocity is Normalize()d (game version) and scaled by 15; then the
           angular velocity is clamped to +-10 rad/s. Found by golden traces:
           every free fall diverged at step 23, the first step v.y > 15. */
        if (fx_dot64(b->linearVelocity.x, b->linearVelocity.y,
                     b->linearVelocity.x, b->linearVelocity.y) > b2_maxLinearVelocitySquared) {
            b2Vec2_Normalize(&b->linearVelocity);
            vscale_in(&b->linearVelocity, b2_maxLinearVelocity);
        }
        b->angularVelocity = fx_clamp(b->angularVelocity, -b2_maxAngularVelocity, b2_maxAngularVelocity);
    }

    ISLAND_HOOK(0, 0);
    Solver s;
    solver_init(&s, step, contacts, nc);
    solver_init_velocity(&s, step);
    for (int32_t i = 0; i < nj; ++i) joint_init_velocity(joints[i], step);
    for (int32_t i = 0; i < step->maxIterations; ++i) {
        ISLAND_HOOK(1, i);
        solver_solve_velocity(&s);
        for (int32_t j = 0; j < nj; ++j) joint_solve_velocity(joints[j], step);
    }
    ISLAND_HOOK(2, 0);
    solver_finalize(&s);

    integrate_positions(bodies, nb, step->dt);

    if (step->positionCorrection) {
        int32_t it;
        for (it = 0; it < step->maxIterations; ++it) {
            ISLAND_HOOK(3, it);
            bool contactsOkay = solver_solve_position(&s, b2_contactBaumgarte);
            bool jointsOkay = true;
            for (int32_t i = 0; i < nj; ++i) {
                bool ok = joint_solve_position(joints[i]);
                jointsOkay = jointsOkay && ok;
            }
            if (contactsOkay && jointsOkay) break;
        }
        if (it > w->positionIterationCount) w->positionIterationCount = it;
    }

    ISLAND_HOOK(4, 0);
    report(w, contacts, nc, &s);

    if (w->allowSleep) {
        fx16 minSleepTime = B2_FLT_MAX;
        for (int32_t i = 0; i < nb; ++i) {
            b2Body *b = bodies[i];
            if (b->invMass == 0) continue;
            if ((b->flags & BODY_ALLOW_SLEEP) == 0) { b->sleepTime = 0; minSleepTime = 0; }
            if ((b->flags & BODY_ALLOW_SLEEP) == 0 ||
                fx_abs(b->angularVelocity) > b2_angularSleepTolerance ||
                fx_abs(b->linearVelocity.x) > b2_linearSleepTolerance ||
                fx_abs(b->linearVelocity.y) > b2_linearSleepTolerance) {
                b->sleepTime = 0;
                minSleepTime = 0;
            } else {
                b->sleepTime += step->dt;
                minSleepTime = fx_min(minSleepTime, b->sleepTime);
            }
        }
        if (minSleepTime >= b2_timeToSleep) {
            for (int32_t i = 0; i < nb; ++i) {
                b2Body *b = bodies[i];
                b->flags |= BODY_SLEEP;
                b->linearVelocity = v2(0, 0);
                b->angularVelocity = 0;
            }
        }
    }
    free(s.c);
}

void island_solve_toi(b2World *w, b2Body **bodies, int32_t nb, b2Contact **contacts, int32_t nc,
                      const b2TimeStep *subStep)
{
    Solver s;
    solver_init(&s, subStep, contacts, nc);
    for (int32_t i = 0; i < subStep->maxIterations; ++i) {
        ISLAND_HOOK(11, i);
        solver_solve_velocity(&s);
    }
    integrate_positions(bodies, nb, subStep->dt);
    for (int32_t i = 0; i < subStep->maxIterations; ++i) {
        ISLAND_HOOK(13, i);
        if (solver_solve_position(&s, 0xc000 /* k_toiBaumgarte 0.75f */)) break;
    }
    ISLAND_HOOK(14, 0);
    report(w, contacts, nc, &s);
    free(s.c);
}
