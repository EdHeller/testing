/*
 * b2_internal.h - private structures of the Box2D 2.0.1 C port.
 * Field order follows the C++ classes (useful when comparing with the
 * exe's memory), but nothing depends on the layout.
 */
#ifndef CORO_B2_INTERNAL_H
#define CORO_B2_INTERNAL_H

#include <stddef.h>
#include "b2_math.h"

#define B2_NULL_FEATURE 0xff
#define B2_NULL_PAIR    0xffff
#define B2_NULL_PROXY   0xffff
#define B2_TABLE_CAPACITY B2_MAX_PAIRS
#define B2_TABLE_MASK   (B2_TABLE_CAPACITY - 1)
#define B2_BP_MAX       (0xffff / 2)     /* B2BROADPHASE_MAX (fixed build) */
#define B2_INVALID      B2_BP_MAX
#define B2_MAX_TOI_CONTACTS 32
#define B2_FLT_MAX      FX(32767)        /* Fixed(FIXED_MAX) = 0x7fff0000 */

/* ---------------- collision ---------------- */
typedef union b2ContactID {
    struct { uint8_t referenceEdge, incidentEdge, incidentVertex, flip; } features;
    uint32_t key;
} b2ContactID;

typedef struct b2ManifoldPoint {
    b2Vec2 localPoint1, localPoint2;
    fx16 separation, normalImpulse, tangentImpulse;
    b2ContactID id;
} b2ManifoldPoint;

typedef struct b2Manifold {
    b2ManifoldPoint points[B2_MAX_MANIFOLD_POINTS];
    b2Vec2 normal;
    int32_t pointCount;
} b2Manifold;

typedef struct b2OBB { b2Mat22 R; b2Vec2 center, extents; } b2OBB;

/* ---------------- shapes ---------------- */
struct b2Shape {
    b2ShapeType type;
    b2Shape *next;
    b2Body *body;
    fx16 sweepRadius, density, friction, restitution;
    uint16_t proxyId;
    b2FilterData filter;
    bool isSensor;
    void *userData;
    /* circle */
    b2Vec2 localPosition;
    fx16 radius;
    /* polygon */
    b2Vec2 centroid;
    b2OBB obb;
    b2Vec2 vertices[B2_MAX_POLYGON_VERTICES];
    b2Vec2 normals[B2_MAX_POLYGON_VERTICES];
    b2Vec2 coreVertices[B2_MAX_POLYGON_VERTICES];
    int32_t vertexCount;
};

typedef struct b2BroadPhase b2BroadPhase;

b2Shape *shape_create(const b2ShapeDef *def);
void shape_compute_aabb(const b2Shape *s, b2AABB *aabb, const b2XForm *xf);
void shape_compute_swept_aabb(const b2Shape *s, b2AABB *aabb, const b2XForm *xf1, const b2XForm *xf2);
void shape_compute_mass(const b2Shape *s, b2MassData *md);
void shape_update_sweep_radius(b2Shape *s, b2Vec2 center);
void shape_create_proxy(b2Shape *s, b2BroadPhase *bp, const b2XForm *xf);
void shape_destroy_proxy(b2Shape *s, b2BroadPhase *bp);
bool shape_synchronize(b2Shape *s, b2BroadPhase *bp, const b2XForm *xf1, const b2XForm *xf2);
void shape_refilter_proxy(b2Shape *s, b2BroadPhase *bp, const b2XForm *xf);
b2Vec2 poly_support(const b2Shape *s, const b2XForm *xf, b2Vec2 d);
b2Vec2 poly_first_vertex(const b2Shape *s, const b2XForm *xf);

void b2CollideCircles(b2Manifold *m, const b2Shape *c1, const b2XForm *xf1, const b2Shape *c2, const b2XForm *xf2);
void b2CollidePolygonAndCircle(b2Manifold *m, const b2Shape *p, const b2XForm *xf1, const b2Shape *c, const b2XForm *xf2);
void b2CollidePolygons(b2Manifold *m, const b2Shape *pA, const b2XForm *xfA, const b2Shape *pB, const b2XForm *xfB);
fx16 b2Distance(b2Vec2 *x1, b2Vec2 *x2, const b2Shape *s1, const b2XForm *xf1, const b2Shape *s2, const b2XForm *xf2);
fx16 b2TimeOfImpact(const b2Shape *s1, const b2Sweep *sw1, const b2Shape *s2, const b2Sweep *sw2);
void sweep_get_xform(const b2Sweep *sw, b2XForm *xf, fx16 t);
void sweep_advance(b2Sweep *sw, fx16 t);

static inline bool aabb_overlap(const b2AABB *a, const b2AABB *b)
{
    b2Vec2 d1 = vsub(b->lowerBound, a->upperBound);
    b2Vec2 d2 = vsub(a->lowerBound, b->upperBound);
    if (d1.x > 0 || d1.y > 0) return false;
    if (d2.x > 0 || d2.y > 0) return false;
    return true;
}

/* ---------------- broadphase ---------------- */
typedef struct b2Pair {
    void *userData;
    uint16_t proxyId1, proxyId2, next, status;
} b2Pair;
enum { PAIR_BUFFERED = 1, PAIR_REMOVED = 2, PAIR_FINAL = 4 };

typedef struct b2BufferedPair { uint16_t proxyId1, proxyId2; } b2BufferedPair;

typedef struct b2PairCallback {
    void *ctx;
    void *(*PairAdded)(void *ctx, void *ud1, void *ud2);
    void (*PairRemoved)(void *ctx, void *ud1, void *ud2, void *pairUserData);
} b2PairCallback;

typedef struct b2PairManager {
    b2BroadPhase *broadPhase;
    b2PairCallback callback;
    b2Pair pairs[B2_MAX_PAIRS];
    uint16_t freePair;
    int32_t pairCount;
    b2BufferedPair pairBuffer[B2_MAX_PAIRS];
    int32_t pairBufferCount;
    uint16_t hashTable[B2_TABLE_CAPACITY];
} b2PairManager;

typedef struct b2Bound { uint16_t value, proxyId, stabbingCount; } b2Bound;
typedef struct b2Proxy {
    uint16_t lowerBounds[2], upperBounds[2];
    uint16_t overlapCount, timeStamp;
    void *userData;
} b2Proxy;

struct b2BroadPhase {
    b2PairManager pairManager;
    b2Proxy proxyPool[B2_MAX_PROXIES];
    uint16_t freeProxy;
    b2Bound bounds[2][2 * B2_MAX_PROXIES];
    uint16_t queryResults[B2_MAX_PROXIES];
    int32_t queryResultCount;
    b2AABB worldAABB;
    b2Vec2 quantizationFactor;
    int32_t proxyCount;
    uint16_t timeStamp;
};

b2BroadPhase *bp_create(const b2AABB *worldAABB, b2PairCallback cb);
void bp_destroy(b2BroadPhase *bp);
bool bp_in_range(const b2BroadPhase *bp, const b2AABB *aabb);
uint16_t bp_create_proxy(b2BroadPhase *bp, const b2AABB *aabb, void *userData);
void bp_destroy_proxy(b2BroadPhase *bp, int32_t proxyId);
void bp_move_proxy(b2BroadPhase *bp, int32_t proxyId, const b2AABB *aabb);
void bp_commit(b2BroadPhase *bp);
int32_t bp_query(b2BroadPhase *bp, const b2AABB *aabb, void **userData, int32_t maxCount);

/* ---------------- bodies ---------------- */
typedef struct b2JointEdge {
    b2Body *other;
    b2Joint *joint;
    struct b2JointEdge *prev, *next;
} b2JointEdge;

typedef struct b2ContactEdge {
    b2Body *other;
    b2Contact *contact;
    struct b2ContactEdge *prev, *next;
} b2ContactEdge;

enum {
    BODY_FROZEN = 0x2, BODY_ISLAND = 0x4, BODY_SLEEP = 0x8,
    BODY_ALLOW_SLEEP = 0x10, BODY_BULLET = 0x20, BODY_FIXED_ROT = 0x40,
};
enum { BODY_STATIC = 0, BODY_DYNAMIC = 1 };

struct b2Body {
    uint16_t flags;
    int16_t type;
    b2XForm xf;
    b2Sweep sweep;
    b2Vec2 linearVelocity;
    fx16 angularVelocity;
    b2Vec2 force;
    fx16 torque;
    b2World *world;
    b2Body *prev, *next;
    b2Shape *shapeList;
    int32_t shapeCount;
    b2JointEdge *jointList;
    b2ContactEdge *contactList;
    fx16 mass, invMass, I, invI;
    fx16 linearDamping, angularDamping;
    fx16 sleepTime;
    void *userData;
};

static inline void body_wake(b2Body *b) { b->flags &= ~BODY_SLEEP; b->sleepTime = 0; }
static inline bool body_is_static(const b2Body *b) { return b->type == BODY_STATIC; }
static inline void body_sync_transform(b2Body *b)
{
    mat_set_angle(&b->xf.R, b->sweep.a);
    b->xf.position = vsub(b->sweep.c, mmul(&b->xf.R, b->sweep.localCenter));
}
static inline void body_advance(b2Body *b, fx16 t)
{
    sweep_advance(&b->sweep, t);
    b->sweep.c = b->sweep.c0;
    b->sweep.a = b->sweep.a0;
    body_sync_transform(b);
}
static inline b2Vec2 body_vel_at_world(const b2Body *b, b2Vec2 p)
{
    return vadd(b->linearVelocity, vcross_sv(b->angularVelocity, vsub(p, b->sweep.c)));
}
bool body_synchronize_shapes(b2Body *b);
bool body_is_connected(const b2Body *b, const b2Body *other);
b2Body *body_create(const b2BodyDef *bd, b2World *w);

/* ---------------- contacts ---------------- */
enum { CONTACT_NONSOLID = 1, CONTACT_SLOW = 2, CONTACT_ISLAND = 4, CONTACT_TOI = 8 };
enum { CONTACT_NULL, CONTACT_CIRCLE, CONTACT_POLYCIRCLE, CONTACT_POLY };

struct b2Contact {
    int kind;
    uint32_t flags;
    int32_t manifoldCount;
    b2Contact *prev, *next;
    b2ContactEdge node1, node2;
    b2Shape *shape1, *shape2;
    fx16 friction, restitution, toi;
    b2Manifold manifold;
};

b2Contact *contact_create(b2Shape *s1, b2Shape *s2);
void contact_destroy(b2Contact *c);
void contact_update(b2Contact *c, const b2ContactListener *listener);
void *cm_pair_added(void *ctx, void *ud1, void *ud2);
void cm_pair_removed(void *ctx, void *ud1, void *ud2, void *pairUserData);
void cm_collide(b2World *w);

/* ---------------- joints ---------------- */
typedef enum { LIMIT_INACTIVE, LIMIT_LOWER, LIMIT_UPPER, LIMIT_EQUAL } b2LimitState;

typedef struct b2TimeStep {
    fx16 dt, inv_dt, dtRatio;
    int32_t maxIterations;
    bool warmStarting, positionCorrection;
} b2TimeStep;

typedef struct b2Jacobian { b2Vec2 linear1; fx16 angular1; b2Vec2 linear2; fx16 angular2; } b2Jacobian;

struct b2Joint {
    b2JointType type;
    b2Joint *prev, *next;
    b2JointEdge node1, node2;
    b2Body *body1, *body2;
    fx16 inv_dt;
    bool islandFlag;
    void *userData;
    bool collideConnected;
    /* common */
    b2Vec2 localAnchor1, localAnchor2;
    b2LimitState limitState;
    bool enableMotor, enableLimit;
    fx16 motorSpeed, motorForce, limitForce, limitPositionImpulse, motorMass;
    /* revolute */
    b2Vec2 pivotForce;
    b2Mat22 pivotMass;
    fx16 maxMotorTorque, referenceAngle, lowerAngle, upperAngle;
    /* prismatic */
    b2Vec2 localXAxis1, localYAxis1;
    b2Jacobian linearJacobian, motorJacobian;
    fx16 linearMass, force, angularMass, torque;
    fx16 lowerTranslation, upperTranslation, maxMotorForce;
    /* distance */
    b2Vec2 u;
    fx16 length, frequencyHz, dampingRatio, impulse, gamma, bias, mass;
    /* pulley */
    b2Body *ground;
    b2Vec2 groundAnchor1, groundAnchor2, u1, u2;
    fx16 constant, ratio, maxLength1, maxLength2, pulleyMass, limitMass1, limitMass2;
    fx16 limitForce1, limitForce2, positionImpulse, limitPositionImpulse1, limitPositionImpulse2;
    b2LimitState state, limitState1, limitState2;
    /* mouse */
    b2Vec2 target, localAnchor, mimpulse, C;
    b2Mat22 mmass;
    fx16 mmaxForce, beta;
};

b2Joint *joint_create(const b2JointDef *def, b2World *w);
void joint_init_velocity(b2Joint *j, const b2TimeStep *step);
void joint_solve_velocity(b2Joint *j, const b2TimeStep *step);
bool joint_solve_position(b2Joint *j);

/* ---------------- world ---------------- */
struct b2World {
    b2BroadPhase *broadPhase;
    b2Body *bodyList;
    b2Joint *jointList;
    b2Contact *contactList;
    int32_t bodyCount, contactCount, jointCount;
    b2Vec2 gravity;
    bool allowSleep;
    b2Body *groundBody;
    b2DestructionListener destructionListener;
    b2BoundaryListener boundaryListener;
    b2ContactFilter contactFilter;
    b2ContactListener contactListener;
    bool hasDestructionListener, hasBoundaryListener, hasContactListener;
    fx16 inv_dt0;
    bool lock;
    bool positionCorrection, warmStarting, continuousPhysics;
    int32_t positionIterationCount;
};

extern void (*b2_debug_toi_hook)(const b2Body *b1, const b2Sweep *sw1, const b2Body *b2, const b2Sweep *sw2, fx16 toi);
extern void (*b2_debug_island_hook)(int phase, int iter, b2Body **bodies, int32_t nb);
void world_destroy_contact(b2World *w, b2Contact *c);
void island_solve(b2World *w, b2Body **bodies, int32_t nb, b2Contact **contacts, int32_t nc,
                  b2Joint **joints, int32_t nj, const b2TimeStep *step);
void island_solve_toi(b2World *w, b2Body **bodies, int32_t nb, b2Contact **contacts, int32_t nc,
                      const b2TimeStep *step);

#endif
