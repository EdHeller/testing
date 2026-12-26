/*
 * b2.h - C port of Box2D 2.0.1 (fixed-point build) as used by Coropata.
 *
 * Box2D (c) 2006-2008 Erin Catto, zlib license (see docs/LICENSE-Box2D.txt).
 * This is an altered C translation; all arithmetic is 16.16 fixed point
 * (see fx.h) with the tuning constants recovered from coropata.exe.
 *
 * Naming follows the C++ API: b2World_CreateBody(world, &def) ==
 * world->CreateBody(&def), and so on. Struct members keep the C++ names
 * (m_ prefix dropped).
 */
#ifndef CORO_B2_H
#define CORO_B2_H

#include <stdint.h>
#include <stdbool.h>
#include "../fx.h"

/* ------------------------------------------------------------------ */
/* Settings (b2Settings.h) - values as compiled into coropata.exe      */
/* ------------------------------------------------------------------ */
#define B2_MAX_MANIFOLD_POINTS   2
#define B2_MAX_POLYGON_VERTICES  8
#define B2_MAX_PROXIES           512   /* [exe] broadphase offsets 0x14014/0x17418; stock 2048 */
#define B2_MAX_PAIRS             (8 * B2_MAX_PROXIES)

/* Tunables (16.16). Recovered from coropata.exe static initialisers and
   immediates; see docs/PHYSICS.md for the evidence of each value. */
extern const fx16 b2_pi;
extern const fx16 b2_linearSlop;
extern const fx16 b2_angularSlop;
extern const fx16 b2_toiSlop;
extern const fx16 b2_velocityThreshold;
extern const fx16 b2_maxLinearCorrection;
extern const fx16 b2_maxAngularCorrection;
extern const fx16 b2_maxLinearVelocity;
extern const fx16 b2_maxLinearVelocitySquared;
extern const fx16 b2_maxAngularVelocity;
extern const fx16 b2_contactBaumgarte;
extern const fx16 b2_timeToSleep;
extern const fx16 b2_linearSleepTolerance;
extern const fx16 b2_angularSleepTolerance;

/* ------------------------------------------------------------------ */
/* Math                                                                */
/* ------------------------------------------------------------------ */
typedef struct b2Vec2 { fx16 x, y; } b2Vec2;
typedef struct b2Mat22 { b2Vec2 col1, col2; } b2Mat22;
typedef struct b2XForm { b2Vec2 position; b2Mat22 R; } b2XForm;
typedef struct b2Sweep {
    b2Vec2 localCenter;
    b2Vec2 c0, c;
    fx16 a0, a;
    fx16 t0;
} b2Sweep;
typedef struct b2AABB { b2Vec2 lowerBound, upperBound; } b2AABB;

static inline b2Vec2 b2V(fx16 x, fx16 y) { b2Vec2 v; v.x = x; v.y = y; return v; }
/* The game's modified b2Vec2::Length / Normalize (see docs/PHYSICS.md). */
fx16 b2Vec2_Length(b2Vec2 v);
fx16 b2Vec2_Normalize(b2Vec2 *v);

/* ------------------------------------------------------------------ */
/* Forward declarations                                                */
/* ------------------------------------------------------------------ */
typedef struct b2World b2World;
typedef struct b2Body b2Body;
typedef struct b2Shape b2Shape;
typedef struct b2Joint b2Joint;
typedef struct b2Contact b2Contact;

/* ------------------------------------------------------------------ */
/* Shapes                                                              */
/* ------------------------------------------------------------------ */
typedef enum b2ShapeType {
    e_unknownShape = -1,
    e_circleShape = 0,
    e_polygonShape = 1,
} b2ShapeType;

typedef struct b2FilterData {
    uint16_t categoryBits;
    uint16_t maskBits;
    int16_t groupIndex;
} b2FilterData;

/* b2ShapeDef + b2CircleDef + b2PolygonDef merged. Call b2CircleDef_Init or
   b2PolygonDef_Init to get the exe's defaults (friction 0.2 = 0x3333,
   category 1, mask 0xffff, circle radius 1.0). */
typedef struct b2ShapeDef {
    b2ShapeType type;
    void *userData;
    fx16 friction;
    fx16 restitution;
    fx16 density;
    bool isSensor;
    b2FilterData filter;
    /* circle */
    b2Vec2 localPosition;
    fx16 radius;
    /* polygon */
    b2Vec2 vertices[B2_MAX_POLYGON_VERTICES];
    int32_t vertexCount;
} b2ShapeDef;

void b2CircleDef_Init(b2ShapeDef *def);
void b2PolygonDef_Init(b2ShapeDef *def);
void b2PolygonDef_SetAsBox(b2ShapeDef *def, fx16 hx, fx16 hy);
void b2PolygonDef_SetAsOrientedBox(b2ShapeDef *def, fx16 hx, fx16 hy, b2Vec2 center, fx16 angle);

typedef struct b2MassData {
    fx16 mass;
    b2Vec2 center;
    fx16 I;
} b2MassData;

b2ShapeType b2Shape_GetType(const b2Shape *s);
b2Body *b2Shape_GetBody(b2Shape *s);
b2Shape *b2Shape_GetNext(b2Shape *s);
void *b2Shape_GetUserData(const b2Shape *s);
void b2Shape_SetUserData(b2Shape *s, void *data);
bool b2Shape_IsSensor(const b2Shape *s);
b2FilterData b2Shape_GetFilterData(const b2Shape *s);
void b2Shape_SetFilterData(b2Shape *s, b2FilterData f);
fx16 b2Shape_GetFriction(const b2Shape *s);
void b2Shape_SetFriction(b2Shape *s, fx16 f);
fx16 b2Shape_GetRestitution(const b2Shape *s);
void b2Shape_SetRestitution(b2Shape *s, fx16 r);
fx16 b2Shape_GetDensity(const b2Shape *s);
bool b2Shape_TestPoint(const b2Shape *s, const b2XForm *xf, b2Vec2 p);
/* circle accessors */
b2Vec2 b2Shape_GetLocalPosition(const b2Shape *s);
fx16 b2Shape_GetRadius(const b2Shape *s);
/* polygon accessors */
int32_t b2Shape_GetVertexCount(const b2Shape *s);
const b2Vec2 *b2Shape_GetVertices(const b2Shape *s);
const b2AABB *b2Shape_GetProxyAABB(const b2Shape *s);   /* may be NULL */
/* b2Shape::TestSegment (circle exe 0x448cc0, polygon 0x44a050): the game's
   fixed-point variant. Segment p1 -> p2; on a hit returns true with the
   fraction *lambda (<= maxLambda) and the surface normal. */
bool b2Shape_TestSegment(const b2Shape *s, const b2XForm *xf, b2Vec2 p1, b2Vec2 p2,
                         fx16 maxLambda, fx16 *lambda, b2Vec2 *normal);
/* b2Shape::ComputeAABB (vtable +8) */
void b2Shape_ComputeAABB(const b2Shape *s, const b2XForm *xf, b2AABB *aabb);
/* b2TestOverlap(aabb, aabb) (exe 0x4059c0) */
bool b2AABB_TestOverlap(const b2AABB *a, const b2AABB *b);
/* v rotated by b2Mat22(angle) (exe 0x415e10 then b2Mul) */
b2Vec2 b2RotateVec(fx16 angle, b2Vec2 v);

/* ------------------------------------------------------------------ */
/* Bodies                                                              */
/* ------------------------------------------------------------------ */
typedef struct b2BodyDef {
    b2MassData massData;
    void *userData;
    b2Vec2 position;
    fx16 angle;
    fx16 linearDamping;
    fx16 angularDamping;
    bool allowSleep;
    bool isSleeping;
    bool fixedRotation;
    bool isBullet;
} b2BodyDef;

void b2BodyDef_Init(b2BodyDef *def);

b2Shape *b2Body_CreateShape(b2Body *b, const b2ShapeDef *def);
void b2Body_DestroyShape(b2Body *b, b2Shape *s);
void b2Body_SetMass(b2Body *b, const b2MassData *md);
void b2Body_SetMassFromShapes(b2Body *b);
bool b2Body_SetXForm(b2Body *b, b2Vec2 position, fx16 angle);
const b2XForm *b2Body_GetXForm(const b2Body *b);
b2Vec2 b2Body_GetPosition(const b2Body *b);
fx16 b2Body_GetAngle(const b2Body *b);
b2Vec2 b2Body_GetWorldCenter(const b2Body *b);
b2Vec2 b2Body_GetLocalCenter(const b2Body *b);
void b2Body_SetLinearVelocity(b2Body *b, b2Vec2 v);
b2Vec2 b2Body_GetLinearVelocity(const b2Body *b);
void b2Body_SetAngularVelocity(b2Body *b, fx16 w);
fx16 b2Body_GetAngularVelocity(const b2Body *b);
void b2Body_ApplyForce(b2Body *b, b2Vec2 force, b2Vec2 point);
void b2Body_ApplyTorque(b2Body *b, fx16 torque);
void b2Body_ApplyImpulse(b2Body *b, b2Vec2 impulse, b2Vec2 point);
fx16 b2Body_GetMass(const b2Body *b);
fx16 b2Body_GetInertia(const b2Body *b);
b2Vec2 b2Body_GetWorldPoint(const b2Body *b, b2Vec2 localPoint);
b2Vec2 b2Body_GetWorldVector(const b2Body *b, b2Vec2 localVector);
b2Vec2 b2Body_GetLocalPoint(const b2Body *b, b2Vec2 worldPoint);
b2Vec2 b2Body_GetLocalVector(const b2Body *b, b2Vec2 worldVector);
b2Vec2 b2Body_GetLinearVelocityFromWorldPoint(const b2Body *b, b2Vec2 p);
bool b2Body_IsBullet(const b2Body *b);
void b2Body_SetBullet(b2Body *b, bool flag);
bool b2Body_IsStatic(const b2Body *b);
bool b2Body_IsDynamic(const b2Body *b);
bool b2Body_IsFrozen(const b2Body *b);
bool b2Body_IsSleeping(const b2Body *b);
void b2Body_AllowSleeping(b2Body *b, bool flag);
void b2Body_WakeUp(b2Body *b);
void b2Body_PutToSleep(b2Body *b);
b2Shape *b2Body_GetShapeList(b2Body *b);
b2Body *b2Body_GetNext(b2Body *b);
void *b2Body_GetUserData(const b2Body *b);
void b2Body_SetUserData(b2Body *b, void *data);
b2World *b2Body_GetWorld(b2Body *b);

/* ------------------------------------------------------------------ */
/* Joints                                                              */
/* ------------------------------------------------------------------ */
typedef enum b2JointType {
    e_unknownJoint,
    e_revoluteJoint,
    e_prismaticJoint,
    e_distanceJoint,
    e_pulleyJoint,
    e_mouseJoint,
    e_gearJoint,
} b2JointType;

/* One def struct for every joint type (fields unused by a type are
   ignored). Call b2JointDef_Init(def, type) for the C++ defaults. */
typedef struct b2JointDef {
    b2JointType type;
    void *userData;
    b2Body *body1, *body2;
    bool collideConnected;
    /* revolute / prismatic / distance / pulley */
    b2Vec2 localAnchor1, localAnchor2;
    fx16 referenceAngle;          /* revolute, prismatic */
    bool enableLimit;             /* revolute, prismatic */
    fx16 lowerAngle, upperAngle;  /* revolute */
    bool enableMotor;             /* revolute, prismatic */
    fx16 motorSpeed;              /* revolute, prismatic */
    fx16 maxMotorTorque;          /* revolute */
    b2Vec2 localAxis1;            /* prismatic */
    fx16 lowerTranslation, upperTranslation; /* prismatic */
    fx16 maxMotorForce;           /* prismatic, mouse (maxForce) */
    fx16 length;                  /* distance */
    fx16 frequencyHz, dampingRatio; /* distance, mouse */
    b2Vec2 groundAnchor1, groundAnchor2; /* pulley */
    fx16 length1, maxLength1, length2, maxLength2, ratio; /* pulley */
    b2Vec2 target;                /* mouse */
    fx16 timeStep;                /* mouse */
} b2JointDef;

void b2JointDef_Init(b2JointDef *def, b2JointType type);
void b2RevoluteJointDef_Initialize(b2JointDef *def, b2Body *b1, b2Body *b2, b2Vec2 anchor);
void b2PrismaticJointDef_Initialize(b2JointDef *def, b2Body *b1, b2Body *b2, b2Vec2 anchor, b2Vec2 axis);
void b2DistanceJointDef_Initialize(b2JointDef *def, b2Body *b1, b2Body *b2, b2Vec2 anchor1, b2Vec2 anchor2);
void b2PulleyJointDef_Initialize(b2JointDef *def, b2Body *b1, b2Body *b2,
                                 b2Vec2 groundAnchor1, b2Vec2 groundAnchor2,
                                 b2Vec2 anchor1, b2Vec2 anchor2, fx16 ratio);

b2JointType b2Joint_GetType(const b2Joint *j);
b2Body *b2Joint_GetBody1(b2Joint *j);
b2Body *b2Joint_GetBody2(b2Joint *j);
b2Vec2 b2Joint_GetAnchor1(const b2Joint *j);
b2Vec2 b2Joint_GetAnchor2(const b2Joint *j);
b2Joint *b2Joint_GetNext(b2Joint *j);
void *b2Joint_GetUserData(const b2Joint *j);
void b2Joint_SetUserData(b2Joint *j, void *data);
/* revolute / prismatic helpers */
fx16 b2Joint_GetJointAngle(const b2Joint *j);
fx16 b2Joint_GetJointSpeed(const b2Joint *j);
fx16 b2Joint_GetJointTranslation(const b2Joint *j);
void b2Joint_EnableMotor(b2Joint *j, bool flag);
void b2Joint_SetMotorSpeed(b2Joint *j, fx16 speed);
void b2Joint_SetMaxMotorTorque(b2Joint *j, fx16 torque);
void b2Joint_SetMaxMotorForce(b2Joint *j, fx16 force);
void b2Joint_EnableLimit(b2Joint *j, bool flag);
void b2Joint_SetLimits(b2Joint *j, fx16 lower, fx16 upper);
void b2MouseJoint_SetTarget(b2Joint *j, b2Vec2 target);

/* ------------------------------------------------------------------ */
/* Callbacks                                                           */
/* ------------------------------------------------------------------ */
typedef struct b2ContactPoint {
    b2Shape *shape1, *shape2;
    b2Vec2 position;
    b2Vec2 velocity;
    b2Vec2 normal;
    fx16 separation;
    fx16 friction;
    fx16 restitution;
    uint32_t id;          /* b2ContactID.key */
} b2ContactPoint;

typedef struct b2ContactResult {
    b2Shape *shape1, *shape2;
    b2Vec2 position;
    b2Vec2 normal;
    fx16 normalImpulse;
    fx16 tangentImpulse;
    uint32_t id;
} b2ContactResult;

typedef struct b2ContactListener {
    void *ctx;
    void (*Add)(void *ctx, const b2ContactPoint *p);
    void (*Persist)(void *ctx, const b2ContactPoint *p);
    void (*Remove)(void *ctx, const b2ContactPoint *p);
    void (*Result)(void *ctx, const b2ContactResult *r);
} b2ContactListener;

/* Return true if the shapes should collide. NULL ShouldCollide means the
   default Box2D group/category/mask rule. */
typedef struct b2ContactFilter {
    void *ctx;
    bool (*ShouldCollide)(void *ctx, b2Shape *s1, b2Shape *s2);
} b2ContactFilter;
bool b2DefaultShouldCollide(b2Shape *s1, b2Shape *s2);

typedef struct b2DestructionListener {
    void *ctx;
    void (*SayGoodbyeJoint)(void *ctx, b2Joint *j);
    void (*SayGoodbyeShape)(void *ctx, b2Shape *s);
} b2DestructionListener;

typedef struct b2BoundaryListener {
    void *ctx;
    void (*Violation)(void *ctx, b2Body *b);
} b2BoundaryListener;

/* ------------------------------------------------------------------ */
/* World                                                               */
/* ------------------------------------------------------------------ */
b2World *b2World_Create(const b2AABB *worldAABB, b2Vec2 gravity, bool doSleep);
void b2World_Destroy(b2World *w);
void b2World_SetContactListener(b2World *w, const b2ContactListener *l);
void b2World_SetContactFilter(b2World *w, const b2ContactFilter *f);
void b2World_SetDestructionListener(b2World *w, const b2DestructionListener *l);
void b2World_SetBoundaryListener(b2World *w, const b2BoundaryListener *l);
b2Body *b2World_CreateBody(b2World *w, const b2BodyDef *def);
void b2World_DestroyBody(b2World *w, b2Body *b);
b2Joint *b2World_CreateJoint(b2World *w, const b2JointDef *def);
void b2World_DestroyJoint(b2World *w, b2Joint *j);
b2Body *b2World_GetGroundBody(b2World *w);
void b2World_Step(b2World *w, fx16 timeStep, int32_t iterations);
/* Query shapes whose AABB overlaps; returns count written (<= maxCount). */
int32_t b2World_Query(b2World *w, const b2AABB *aabb, b2Shape **shapes, int32_t maxCount);
b2Body *b2World_GetBodyList(b2World *w);
b2Joint *b2World_GetJointList(b2World *w);
int32_t b2World_GetBodyCount(const b2World *w);
int32_t b2World_GetJointCount(const b2World *w);
int32_t b2World_GetContactCount(const b2World *w);
int32_t b2World_GetProxyCount(const b2World *w);
void b2World_SetGravity(b2World *w, b2Vec2 g);
b2Vec2 b2World_GetGravity(const b2World *w);
void b2World_Refilter(b2World *w, b2Shape *s);
/* Global solver switches (C++ statics in 2.0.1 / members here). */
void b2World_SetWarmStarting(b2World *w, bool flag);
void b2World_SetPositionCorrection(b2World *w, bool flag);
void b2World_SetContinuousPhysics(b2World *w, bool flag);

#endif
