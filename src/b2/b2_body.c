/* b2_body.c - rigid bodies.
 * Altered C port of Box2D 2.0.1 (zlib licence, see LICENSE-Box2D.txt). */
#include <stdlib.h>
#include <string.h>
#include "b2_internal.h"

void b2BodyDef_Init(b2BodyDef *d)
{
    memset(d, 0, sizeof *d);
    d->allowSleep = true;
}

static void update_type(b2Body *b)
{
    b->type = (b->invMass == 0 && b->invI == 0) ? BODY_STATIC : BODY_DYNAMIC;
}

b2Body *body_create(const b2BodyDef *bd, b2World *w)
{
    b2Body *b = calloc(1, sizeof *b);
    if (!b) return NULL;
    if (bd->isBullet) b->flags |= BODY_BULLET;
    if (bd->fixedRotation) b->flags |= BODY_FIXED_ROT;
    if (bd->allowSleep) b->flags |= BODY_ALLOW_SLEEP;
    if (bd->isSleeping) b->flags |= BODY_SLEEP;
    b->world = w;
    b->xf.position = bd->position;
    mat_set_angle(&b->xf.R, bd->angle);
    b->sweep.localCenter = bd->massData.center;
    b->sweep.t0 = FX_ONE;
    b->sweep.a0 = b->sweep.a = bd->angle;
    b->sweep.c0 = b->sweep.c = xmul(&b->xf, b->sweep.localCenter);
    b->linearDamping = bd->linearDamping;
    b->angularDamping = bd->angularDamping;
    b->mass = bd->massData.mass;
    if (b->mass > 0) b->invMass = DV(FX_ONE, b->mass);
    if ((b->flags & BODY_FIXED_ROT) == 0) b->I = bd->massData.I;
    if (b->I > 0) b->invI = DV(FX_ONE, b->I);
    update_type(b);
    b->userData = bd->userData;
    return b;
}

b2Shape *b2Body_CreateShape(b2Body *b, const b2ShapeDef *def)
{
    if (b->world->lock) return NULL;
    b2Shape *s = shape_create(def);
    if (!s) return NULL;
    s->next = b->shapeList;
    b->shapeList = s;
    ++b->shapeCount;
    s->body = b;
    shape_create_proxy(s, b->world->broadPhase, &b->xf);
    shape_update_sweep_radius(s, b->sweep.localCenter);
    return s;
}

void b2Body_DestroyShape(b2Body *b, b2Shape *s)
{
    if (b->world->lock) return;
    shape_destroy_proxy(s, b->world->broadPhase);
    for (b2Shape **node = &b->shapeList; *node; node = &(*node)->next) {
        if (*node == s) { *node = s->next; break; }
    }
    s->body = NULL;
    s->next = NULL;
    --b->shapeCount;
    free(s);
}

static void finish_mass_change(b2Body *b)
{
    b->sweep.c0 = b->sweep.c = xmul(&b->xf, b->sweep.localCenter);
    for (b2Shape *s = b->shapeList; s; s = s->next) shape_update_sweep_radius(s, b->sweep.localCenter);
    int16_t oldType = b->type;
    update_type(b);
    if (oldType != b->type)
        for (b2Shape *s = b->shapeList; s; s = s->next) shape_refilter_proxy(s, b->world->broadPhase, &b->xf);
}

void b2Body_SetMass(b2Body *b, const b2MassData *md)
{
    if (b->world->lock) return;
    b->invMass = 0;
    b->I = 0;
    b->invI = 0;
    b->mass = md->mass;
    if (b->mass > 0) b->invMass = DV(FX_ONE, b->mass);
    if ((b->flags & BODY_FIXED_ROT) == 0) b->I = md->I;
    if (b->I > 0) b->invI = DV(FX_ONE, b->I);
    b->sweep.localCenter = md->center;
    finish_mass_change(b);
}

void b2Body_SetMassFromShapes(b2Body *b)
{
    if (b->world->lock) return;
    b->mass = 0;
    b->invMass = 0;
    b->I = 0;
    b->invI = 0;
    b2Vec2 center = v2(0, 0);
    for (b2Shape *s = b->shapeList; s; s = s->next) {
        b2MassData md;
        shape_compute_mass(s, &md);
        b->mass += md.mass;
        center = vadd(center, vmul(md.mass, md.center));
        b->I += md.I;
    }
    if (b->mass > 0) {
        b->invMass = DV(FX_ONE, b->mass);
        vscale_in(&center, b->invMass);
    }
    if (b->I > 0 && (b->flags & BODY_FIXED_ROT) == 0) {
        b->I -= M(b->mass, vdot(center, center));
        b->invI = DV(FX_ONE, b->I);
    } else {
        b->I = 0;
        b->invI = 0;
    }
    b->sweep.localCenter = center;
    finish_mass_change(b);
}

static void freeze(b2Body *b)
{
    b->flags |= BODY_FROZEN;
    b->linearVelocity = v2(0, 0);
    b->angularVelocity = 0;
    for (b2Shape *s = b->shapeList; s; s = s->next) shape_destroy_proxy(s, b->world->broadPhase);
}

bool b2Body_SetXForm(b2Body *b, b2Vec2 position, fx16 angle)
{
    if (b->world->lock) return true;
    if (b->flags & BODY_FROZEN) return false;
    mat_set_angle(&b->xf.R, angle);
    b->xf.position = position;
    b->sweep.c0 = b->sweep.c = xmul(&b->xf, b->sweep.localCenter);
    b->sweep.a0 = b->sweep.a = angle;
    bool frz = false;
    for (b2Shape *s = b->shapeList; s; s = s->next) {
        if (!shape_synchronize(s, b->world->broadPhase, &b->xf, &b->xf)) { frz = true; break; }
    }
    if (frz) { freeze(b); return false; }
    bp_commit(b->world->broadPhase);
    return true;
}

bool body_synchronize_shapes(b2Body *b)
{
    b2XForm xf1;
    mat_set_angle(&xf1.R, b->sweep.a0);
    xf1.position = vsub(b->sweep.c0, mmul(&xf1.R, b->sweep.localCenter));
    bool inRange = true;
    for (b2Shape *s = b->shapeList; s; s = s->next) {
        inRange = shape_synchronize(s, b->world->broadPhase, &xf1, &b->xf);
        if (!inRange) break;
    }
    if (!inRange) { freeze(b); return false; }
    return true;
}

bool body_is_connected(const b2Body *b, const b2Body *other)
{
    for (b2JointEdge *jn = b->jointList; jn; jn = jn->next)
        if (jn->other == other) return jn->joint->collideConnected == false;
    return false;
}

/* ---- accessors ---- */
const b2XForm *b2Body_GetXForm(const b2Body *b) { return &b->xf; }
b2Vec2 b2Body_GetPosition(const b2Body *b) { return b->xf.position; }
fx16 b2Body_GetAngle(const b2Body *b) { return b->sweep.a; }
b2Vec2 b2Body_GetWorldCenter(const b2Body *b) { return b->sweep.c; }
b2Vec2 b2Body_GetLocalCenter(const b2Body *b) { return b->sweep.localCenter; }
void b2Body_SetLinearVelocity(b2Body *b, b2Vec2 v) { b->linearVelocity = v; }
b2Vec2 b2Body_GetLinearVelocity(const b2Body *b) { return b->linearVelocity; }
void b2Body_SetAngularVelocity(b2Body *b, fx16 w) { b->angularVelocity = w; }
fx16 b2Body_GetAngularVelocity(const b2Body *b) { return b->angularVelocity; }

void b2Body_ApplyForce(b2Body *b, b2Vec2 force, b2Vec2 point)
{
    if (b->flags & BODY_SLEEP) body_wake(b);
    b->force = vadd(b->force, force);
    b->torque += vcross(vsub(point, b->sweep.c), force);
}
void b2Body_ApplyTorque(b2Body *b, fx16 torque)
{
    if (b->flags & BODY_SLEEP) body_wake(b);
    b->torque += torque;
}
void b2Body_ApplyImpulse(b2Body *b, b2Vec2 impulse, b2Vec2 point)
{
    if (b->flags & BODY_SLEEP) body_wake(b);
    b->linearVelocity = vadd(b->linearVelocity, vmul(b->invMass, impulse));
    b->angularVelocity += M(b->invI, vcross(vsub(point, b->sweep.c), impulse));
}

fx16 b2Body_GetMass(const b2Body *b) { return b->mass; }
fx16 b2Body_GetInertia(const b2Body *b) { return b->I; }
b2Vec2 b2Body_GetWorldPoint(const b2Body *b, b2Vec2 p) { return xmul(&b->xf, p); }
b2Vec2 b2Body_GetWorldVector(const b2Body *b, b2Vec2 v) { return mmul(&b->xf.R, v); }
b2Vec2 b2Body_GetLocalPoint(const b2Body *b, b2Vec2 p) { return xmulT(&b->xf, p); }
b2Vec2 b2Body_GetLocalVector(const b2Body *b, b2Vec2 v) { return mmulT(&b->xf.R, v); }
b2Vec2 b2Body_GetLinearVelocityFromWorldPoint(const b2Body *b, b2Vec2 p) { return body_vel_at_world(b, p); }
bool b2Body_IsBullet(const b2Body *b) { return (b->flags & BODY_BULLET) != 0; }
void b2Body_SetBullet(b2Body *b, bool f) { if (f) b->flags |= BODY_BULLET; else b->flags &= ~BODY_BULLET; }
bool b2Body_IsStatic(const b2Body *b) { return b->type == BODY_STATIC; }
bool b2Body_IsDynamic(const b2Body *b) { return b->type == BODY_DYNAMIC; }
bool b2Body_IsFrozen(const b2Body *b) { return (b->flags & BODY_FROZEN) != 0; }
bool b2Body_IsSleeping(const b2Body *b) { return (b->flags & BODY_SLEEP) != 0; }
void b2Body_AllowSleeping(b2Body *b, bool f)
{
    if (f) b->flags |= BODY_ALLOW_SLEEP;
    else { b->flags &= ~BODY_ALLOW_SLEEP; body_wake(b); }
}
void b2Body_WakeUp(b2Body *b) { body_wake(b); }
void b2Body_PutToSleep(b2Body *b)
{
    b->flags |= BODY_SLEEP;
    b->sleepTime = 0;
    b->linearVelocity = v2(0, 0);
    b->angularVelocity = 0;
    b->force = v2(0, 0);
    b->torque = 0;
}
b2Shape *b2Body_GetShapeList(b2Body *b) { return b->shapeList; }
b2Body *b2Body_GetNext(b2Body *b) { return b->next; }
void *b2Body_GetUserData(const b2Body *b) { return b->userData; }
void b2Body_SetUserData(b2Body *b, void *d) { b->userData = d; }
b2World *b2Body_GetWorld(b2Body *b) { return b->world; }
