/* b2_contact.c - contacts and the contact manager.
 * Altered C port of Box2D 2.0.1 (zlib licence, see LICENSE-Box2D.txt). */
#include <stdlib.h>
#include <string.h>
#include "b2_internal.h"

/* Sentinel returned for pairs that must not collide (m_nullContact). */
static b2Contact s_nullContact;

bool b2DefaultShouldCollide(b2Shape *s1, b2Shape *s2)
{
    const b2FilterData *f1 = &s1->filter, *f2 = &s2->filter;
    if (f1->groupIndex == f2->groupIndex && f1->groupIndex != 0) return f1->groupIndex > 0;
    return (f1->maskBits & f2->categoryBits) != 0 && (f1->categoryBits & f2->maskBits) != 0;
}

static b2Contact *contact_alloc(b2Shape *s1, b2Shape *s2, int kind)
{
    b2Contact *c = calloc(1, sizeof *c);
    if (!c) return NULL;
    c->kind = kind;
    if (s1->isSensor || s2->isSensor) c->flags |= CONTACT_NONSOLID;
    c->shape1 = s1;
    c->shape2 = s2;
    c->friction = fx_sqrt(M(s1->friction, s2->friction));            /* b2MixFriction */
    c->restitution = s1->restitution > s2->restitution ? s1->restitution : s2->restitution;
    c->manifold.pointCount = 0;
    return c;
}

/* b2Contact::Create with the 2.0.1 type registry: circle-circle, poly-circle
   (primary when the polygon comes first) and poly-poly. */
b2Contact *contact_create(b2Shape *s1, b2Shape *s2)
{
    b2ShapeType t1 = s1->type, t2 = s2->type;
    if (t1 == e_circleShape && t2 == e_circleShape) return contact_alloc(s1, s2, CONTACT_CIRCLE);
    if (t1 == e_polygonShape && t2 == e_polygonShape) return contact_alloc(s1, s2, CONTACT_POLY);
    if (t1 == e_polygonShape && t2 == e_circleShape) return contact_alloc(s1, s2, CONTACT_POLYCIRCLE);
    if (t1 == e_circleShape && t2 == e_polygonShape) {
        b2Contact *c = contact_alloc(s2, s1, CONTACT_POLYCIRCLE);
        if (c)   /* manifoldCount is still 0 here, so the normal flip loop is a no-op */
            for (int32_t i = 0; i < c->manifoldCount; ++i) c->manifold.normal = vneg(c->manifold.normal);
        return c;
    }
    return NULL;
}

void contact_destroy(b2Contact *c)
{
    if (c->manifoldCount > 0) {
        body_wake(c->shape1->body);
        body_wake(c->shape2->body);
    }
    free(c);
}

static void fill_point(b2ContactPoint *cp, const b2Body *b1, const b2Body *b2,
                       const b2ManifoldPoint *mp, b2Vec2 normal)
{
    cp->position = xmul(&b1->xf, mp->localPoint1);
    b2Vec2 v1 = body_vel_at_world(b1, xmul(&b1->xf, mp->localPoint1));
    b2Vec2 v2_ = body_vel_at_world(b2, xmul(&b2->xf, mp->localPoint2));
    cp->velocity = vsub(v2_, v1);
    cp->normal = normal;
    cp->separation = mp->separation;
    cp->id = mp->id.key;
}

static void call(void (*fn)(void *, const b2ContactPoint *), void *ctx, const b2ContactPoint *cp)
{
    if (fn) fn(ctx, cp);
}

static void evaluate_circle(b2Contact *c, const b2ContactListener *l)
{
    b2Body *b1 = c->shape1->body, *b2 = c->shape2->body;
    b2Manifold m0 = c->manifold;
    b2CollideCircles(&c->manifold, c->shape1, &b1->xf, c->shape2, &b2->xf);
    b2ContactPoint cp;
    memset(&cp, 0, sizeof cp);
    cp.shape1 = c->shape1;
    cp.shape2 = c->shape2;
    cp.friction = c->friction;
    cp.restitution = c->restitution;

    if (c->manifold.pointCount > 0) {
        c->manifoldCount = 1;
        b2ManifoldPoint *mp = &c->manifold.points[0];
        if (m0.pointCount == 0) {
            mp->normalImpulse = 0;
            mp->tangentImpulse = 0;
            if (l) { fill_point(&cp, b1, b2, mp, c->manifold.normal); call(l->Add, l->ctx, &cp); }
        } else {
            mp->normalImpulse = m0.points[0].normalImpulse;
            mp->tangentImpulse = m0.points[0].tangentImpulse;
            if (l) { fill_point(&cp, b1, b2, mp, c->manifold.normal); call(l->Persist, l->ctx, &cp); }
        }
    } else {
        c->manifoldCount = 0;
        if (m0.pointCount > 0 && l) {
            fill_point(&cp, b1, b2, &m0.points[0], m0.normal);
            call(l->Remove, l->ctx, &cp);
        }
    }
}

static void evaluate_poly(b2Contact *c, const b2ContactListener *l)
{
    b2Body *b1 = c->shape1->body, *b2 = c->shape2->body;
    b2Manifold m0 = c->manifold;
    if (c->kind == CONTACT_POLY)
        b2CollidePolygons(&c->manifold, c->shape1, &b1->xf, c->shape2, &b2->xf);
    else
        b2CollidePolygonAndCircle(&c->manifold, c->shape1, &b1->xf, c->shape2, &b2->xf);

    bool persisted[B2_MAX_MANIFOLD_POINTS] = { false, false };
    b2ContactPoint cp;
    memset(&cp, 0, sizeof cp);
    cp.shape1 = c->shape1;
    cp.shape2 = c->shape2;
    cp.friction = c->friction;
    cp.restitution = c->restitution;

    if (c->manifold.pointCount > 0) {
        for (int32_t i = 0; i < c->manifold.pointCount; ++i) {
            b2ManifoldPoint *mp = &c->manifold.points[i];
            mp->normalImpulse = 0;
            mp->tangentImpulse = 0;
            bool found = false;
            for (int32_t j = 0; j < m0.pointCount; ++j) {
                if (persisted[j]) continue;
                b2ManifoldPoint *mp0 = &m0.points[j];
                if (mp0->id.key == mp->id.key) {
                    persisted[j] = true;
                    mp->normalImpulse = mp0->normalImpulse;
                    mp->tangentImpulse = mp0->tangentImpulse;
                    found = true;
                    if (l) { fill_point(&cp, b1, b2, mp, c->manifold.normal); call(l->Persist, l->ctx, &cp); }
                    break;
                }
            }
            if (!found && l) { fill_point(&cp, b1, b2, mp, c->manifold.normal); call(l->Add, l->ctx, &cp); }
        }
        c->manifoldCount = 1;
    } else {
        c->manifoldCount = 0;
    }
    if (!l) return;
    for (int32_t i = 0; i < m0.pointCount; ++i) {
        if (persisted[i]) continue;
        fill_point(&cp, b1, b2, &m0.points[i], m0.normal);
        call(l->Remove, l->ctx, &cp);
    }
}

void contact_update(b2Contact *c, const b2ContactListener *listener)
{
    int32_t oldCount = c->manifoldCount;
    if (c->kind == CONTACT_CIRCLE) evaluate_circle(c, listener);
    else evaluate_poly(c, listener);
    int32_t newCount = c->manifoldCount;
    b2Body *b1 = c->shape1->body, *b2 = c->shape2->body;
    if (newCount == 0 && oldCount > 0) { body_wake(b1); body_wake(b2); }
    if (body_is_static(b1) || (b1->flags & BODY_BULLET) || body_is_static(b2) || (b2->flags & BODY_BULLET))
        c->flags &= ~CONTACT_SLOW;
    else
        c->flags |= CONTACT_SLOW;
}

/* ------------------------------------------------------- contact manager */
static const b2ContactListener *world_listener(const b2World *w)
{
    return w->hasContactListener ? &w->contactListener : NULL;
}

static bool should_collide(b2World *w, b2Shape *s1, b2Shape *s2)
{
    if (w->contactFilter.ShouldCollide) return w->contactFilter.ShouldCollide(w->contactFilter.ctx, s1, s2);
    return b2DefaultShouldCollide(s1, s2);
}

void *cm_pair_added(void *ctx, void *ud1, void *ud2)
{
    b2World *w = ctx;
    b2Shape *s1 = ud1, *s2 = ud2;
    b2Body *b1 = s1->body, *b2 = s2->body;
    if (body_is_static(b1) && body_is_static(b2)) return &s_nullContact;
    if (s1->body == s2->body) return &s_nullContact;
    if (body_is_connected(b2, b1)) return &s_nullContact;
    if (!should_collide(w, s1, s2)) return &s_nullContact;

    b2Contact *c = contact_create(s1, s2);
    if (!c) return &s_nullContact;
    s1 = c->shape1; s2 = c->shape2;
    b1 = s1->body; b2 = s2->body;

    c->prev = NULL;
    c->next = w->contactList;
    if (w->contactList) w->contactList->prev = c;
    w->contactList = c;

    c->node1.contact = c;
    c->node1.other = b2;
    c->node1.prev = NULL;
    c->node1.next = b1->contactList;
    if (b1->contactList) b1->contactList->prev = &c->node1;
    b1->contactList = &c->node1;

    c->node2.contact = c;
    c->node2.other = b1;
    c->node2.prev = NULL;
    c->node2.next = b2->contactList;
    if (b2->contactList) b2->contactList->prev = &c->node2;
    b2->contactList = &c->node2;

    ++w->contactCount;
    return c;
}

void world_destroy_contact(b2World *w, b2Contact *c)
{
    b2Shape *s1 = c->shape1, *s2 = c->shape2;
    const b2ContactListener *l = world_listener(w);
    if (c->manifoldCount > 0 && l) {
        b2Body *b1 = s1->body, *b2 = s2->body;
        b2ContactPoint cp;
        memset(&cp, 0, sizeof cp);
        cp.shape1 = s1;
        cp.shape2 = s2;
        cp.friction = c->friction;
        cp.restitution = c->restitution;
        for (int32_t j = 0; j < c->manifold.pointCount; ++j) {
            fill_point(&cp, b1, b2, &c->manifold.points[j], c->manifold.normal);
            call(l->Remove, l->ctx, &cp);
        }
    }
    if (c->prev) c->prev->next = c->next;
    if (c->next) c->next->prev = c->prev;
    if (c == w->contactList) w->contactList = c->next;

    b2Body *b1 = s1->body, *b2 = s2->body;
    if (c->node1.prev) c->node1.prev->next = c->node1.next;
    if (c->node1.next) c->node1.next->prev = c->node1.prev;
    if (&c->node1 == b1->contactList) b1->contactList = c->node1.next;
    if (c->node2.prev) c->node2.prev->next = c->node2.next;
    if (c->node2.next) c->node2.next->prev = c->node2.prev;
    if (&c->node2 == b2->contactList) b2->contactList = c->node2.next;

    contact_destroy(c);
    --w->contactCount;
}

void cm_pair_removed(void *ctx, void *ud1, void *ud2, void *pairUserData)
{
    (void)ud1; (void)ud2;
    if (!pairUserData || pairUserData == &s_nullContact) return;
    world_destroy_contact(ctx, pairUserData);
}

void cm_collide(b2World *w)
{
    const b2ContactListener *l = world_listener(w);
    for (b2Contact *c = w->contactList; c; c = c->next) {
        b2Body *b1 = c->shape1->body, *b2 = c->shape2->body;
        if ((b1->flags & BODY_SLEEP) && (b2->flags & BODY_SLEEP)) continue;
        contact_update(c, l);
    }
}
