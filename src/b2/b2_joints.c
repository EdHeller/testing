/* b2_joints.c - revolute, prismatic, distance, pulley and mouse joints.
 * Altered C port of Box2D 2.0.1 (zlib licence, see LICENSE-Box2D.txt).
 * Expression order follows the C++ (left-to-right fixed-point multiplies),
 * because each product rounds.  Gear joints are not used by the game and
 * are not implemented (b2World_CreateJoint returns NULL for them).       */
#include <stdlib.h>
#include <string.h>
#include "b2_internal.h"

#define FS(x) ((x) << 7)   /* B2FORCE_SCALE     */
#define FIS(x) ((x) >> 7)  /* B2FORCE_INV_SCALE */
#define MIN_PULLEY_LENGTH FX(2)


static inline b2Vec2 anchor_r(const b2Body *b, b2Vec2 localAnchor)
{
    return mmul(&b->xf.R, vsub(localAnchor, b->sweep.localCenter));
}

static b2Mat22 point_mass_matrix(fx16 invMass1, fx16 invI1, b2Vec2 r1, fx16 invMass2, fx16 invI2, b2Vec2 r2)
{
    b2Mat22 K;
    fx16 m = invMass1 + invMass2;
    K.col1.x = m + M(M(invI1, r1.y), r1.y) + M(M(invI2, r2.y), r2.y);
    K.col2.x = 0 + M(M(-invI1, r1.x), r1.y) + M(M(-invI2, r2.x), r2.y);
    K.col1.y = 0 + M(M(-invI1, r1.x), r1.y) + M(M(-invI2, r2.x), r2.y);
    K.col2.y = m + M(M(invI1, r1.x), r1.x) + M(M(invI2, r2.x), r2.x);
    return K;
}

static void apply_pair(b2Body *b1, b2Vec2 r1, b2Body *b2, b2Vec2 r2, b2Vec2 P, bool positions)
{
    if (positions) {
        b1->sweep.c = vsub(b1->sweep.c, vmul(b1->invMass, P));
        b1->sweep.a -= M(b1->invI, vcross(r1, P));
        b2->sweep.c = vadd(b2->sweep.c, vmul(b2->invMass, P));
        b2->sweep.a += M(b2->invI, vcross(r2, P));
    } else {
        b1->linearVelocity = vsub(b1->linearVelocity, vmul(b1->invMass, P));
        b1->angularVelocity -= M(b1->invI, vcross(r1, P));
        b2->linearVelocity = vadd(b2->linearVelocity, vmul(b2->invMass, P));
        b2->angularVelocity += M(b2->invI, vcross(r2, P));
    }
}

/* =========================================================== defs / create */
void b2JointDef_Init(b2JointDef *d, b2JointType type)
{
    memset(d, 0, sizeof *d);
    d->type = type;
    switch (type) {
    case e_distanceJoint: d->length = FX_ONE; break;
    case e_pulleyJoint: d->ratio = FX_ONE; d->collideConnected = true; break;
    case e_mouseJoint:
        d->frequencyHz = FX(5);
        d->dampingRatio = 45875;   /* 0.7f */
        d->timeStep = 1092;        /* 1.0f / 60.0f */
        break;
    case e_prismaticJoint: d->localAxis1 = v2(FX_ONE, 0); break;
    default: break;
    }
}

void b2RevoluteJointDef_Initialize(b2JointDef *d, b2Body *b1, b2Body *b2, b2Vec2 anchor)
{
    d->body1 = b1;
    d->body2 = b2;
    d->localAnchor1 = b2Body_GetLocalPoint(b1, anchor);
    d->localAnchor2 = b2Body_GetLocalPoint(b2, anchor);
    d->referenceAngle = b2->sweep.a - b1->sweep.a;
}

void b2PrismaticJointDef_Initialize(b2JointDef *d, b2Body *b1, b2Body *b2, b2Vec2 anchor, b2Vec2 axis)
{
    d->body1 = b1;
    d->body2 = b2;
    d->localAnchor1 = b2Body_GetLocalPoint(b1, anchor);
    d->localAnchor2 = b2Body_GetLocalPoint(b2, anchor);
    d->localAxis1 = b2Body_GetLocalVector(b1, axis);
    d->referenceAngle = b2->sweep.a - b1->sweep.a;
}

void b2DistanceJointDef_Initialize(b2JointDef *d, b2Body *b1, b2Body *b2, b2Vec2 anchor1, b2Vec2 anchor2)
{
    d->body1 = b1;
    d->body2 = b2;
    d->localAnchor1 = b2Body_GetLocalPoint(b1, anchor1);
    d->localAnchor2 = b2Body_GetLocalPoint(b2, anchor2);
    d->length = b2Vec2_Length(vsub(anchor2, anchor1));
}

void b2PulleyJointDef_Initialize(b2JointDef *d, b2Body *b1, b2Body *b2, b2Vec2 ga1, b2Vec2 ga2,
                                 b2Vec2 anchor1, b2Vec2 anchor2, fx16 r)
{
    d->body1 = b1;
    d->body2 = b2;
    d->groundAnchor1 = ga1;
    d->groundAnchor2 = ga2;
    d->localAnchor1 = b2Body_GetLocalPoint(b1, anchor1);
    d->localAnchor2 = b2Body_GetLocalPoint(b2, anchor2);
    d->length1 = b2Vec2_Length(vsub(anchor1, ga1));
    d->length2 = b2Vec2_Length(vsub(anchor2, ga2));
    d->ratio = r;
    fx16 C = d->length1 + M(d->ratio, d->length2);
    d->maxLength1 = C - M(d->ratio, MIN_PULLEY_LENGTH);
    d->maxLength2 = DV(C - MIN_PULLEY_LENGTH, d->ratio);
}

b2Joint *joint_create(const b2JointDef *def, b2World *w)
{
    if (def->type < e_revoluteJoint || def->type > e_mouseJoint) return NULL;
    b2Joint *j = calloc(1, sizeof *j);
    if (!j) return NULL;
    j->type = def->type;
    j->body1 = def->body1;
    j->body2 = def->body2;
    j->collideConnected = def->collideConnected;
    j->userData = def->userData;
    j->localAnchor1 = def->localAnchor1;
    j->localAnchor2 = def->localAnchor2;

    switch (def->type) {
    case e_revoluteJoint:
        j->referenceAngle = def->referenceAngle;
        j->lowerAngle = def->lowerAngle;
        j->upperAngle = def->upperAngle;
        j->maxMotorTorque = def->maxMotorTorque;
        j->motorSpeed = def->motorSpeed;
        j->enableLimit = def->enableLimit;
        j->enableMotor = def->enableMotor;
        break;
    case e_prismaticJoint:
        j->localXAxis1 = def->localAxis1;
        j->localYAxis1 = vcross_sv(FX_ONE, j->localXAxis1);
        j->referenceAngle = def->referenceAngle;
        j->lowerTranslation = def->lowerTranslation;
        j->upperTranslation = def->upperTranslation;
        j->maxMotorForce = FIS(def->maxMotorForce);
        j->motorSpeed = def->motorSpeed;
        j->enableLimit = def->enableLimit;
        j->enableMotor = def->enableMotor;
        break;
    case e_distanceJoint:
        j->length = def->length;
        j->frequencyHz = def->frequencyHz;
        j->dampingRatio = def->dampingRatio;
        break;
    case e_pulleyJoint:
        j->ground = w->groundBody;
        j->groundAnchor1 = vsub(def->groundAnchor1, j->ground->xf.position);
        j->groundAnchor2 = vsub(def->groundAnchor2, j->ground->xf.position);
        j->ratio = def->ratio;
        j->constant = def->length1 + M(j->ratio, def->length2);
        j->maxLength1 = fx_min(def->maxLength1, j->constant - M(j->ratio, MIN_PULLEY_LENGTH));
        j->maxLength2 = fx_min(def->maxLength2, DV(j->constant - MIN_PULLEY_LENGTH, j->ratio));
        break;
    case e_mouseJoint: {
        j->target = def->target;
        j->localAnchor = xmulT(&j->body2->xf, j->target);
        j->mmaxForce = FIS(def->maxMotorForce);
        fx16 mass = j->body2->mass;
        fx16 omega = M(M(FX(2), b2_pi), def->frequencyHz);
        fx16 d = M(M(M(FX(2), mass), def->dampingRatio), omega);
        fx16 k = M(M(def->timeStep, mass), M(omega, omega));
        j->gamma = DV(FX_ONE, d + k);
        j->beta = DV(k, d + k);
        break;
    }
    default: break;
    }
    return j;
}

/* ================================================================ revolute */
static void rev_init_velocity(b2Joint *j, const b2TimeStep *step)
{
    b2Body *b1 = j->body1, *b2 = j->body2;
    b2Vec2 r1 = anchor_r(b1, j->localAnchor1), r2 = anchor_r(b2, j->localAnchor2);
    fx16 invMass1 = b1->invMass, invMass2 = b2->invMass, invI1 = b1->invI, invI2 = b2->invI;

    b2Mat22 K = point_mass_matrix(invMass1, invI1, r1, invMass2, invI2, r2);
    j->pivotMass = mat_invert(&K);
    j->motorMass = DV(FX_ONE, invI1 + invI2);
    if (!j->enableMotor) j->motorForce = 0;

    if (j->enableLimit) {
        fx16 jointAngle = b2->sweep.a - b1->sweep.a - j->referenceAngle;
        if (fx_abs(j->upperAngle - j->lowerAngle) < M(FX(2), b2_angularSlop)) {
            j->limitState = LIMIT_EQUAL;
        } else if (jointAngle <= j->lowerAngle) {
            if (j->limitState != LIMIT_LOWER) j->limitForce = 0;
            j->limitState = LIMIT_LOWER;
        } else if (jointAngle >= j->upperAngle) {
            if (j->limitState != LIMIT_UPPER) j->limitForce = 0;
            j->limitState = LIMIT_UPPER;
        } else {
            j->limitState = LIMIT_INACTIVE;
            j->limitForce = 0;
        }
    } else {
        j->limitForce = 0;
    }

    if (step->warmStarting) {
        fx16 sdt = FS(step->dt);
        fx16 extra = FIS(j->motorForce + j->limitForce);
        b1->linearVelocity = vsub(b1->linearVelocity, vmul(M(sdt, invMass1), j->pivotForce));
        b1->angularVelocity -= M(M(sdt, invI1), vcross(r1, j->pivotForce) + extra);
        b2->linearVelocity = vadd(b2->linearVelocity, vmul(M(sdt, invMass2), j->pivotForce));
        b2->angularVelocity += M(M(sdt, invI2), vcross(r2, j->pivotForce) + extra);
    } else {
        j->pivotForce = v2(0, 0);
        j->motorForce = 0;
        j->limitForce = 0;
    }
    j->limitPositionImpulse = 0;
}

static void rev_solve_velocity(b2Joint *j, const b2TimeStep *step)
{
    b2Body *b1 = j->body1, *b2 = j->body2;
    b2Vec2 r1 = anchor_r(b1, j->localAnchor1), r2 = anchor_r(b2, j->localAnchor2);

    b2Vec2 pivotCdot = vsub(vsub(vadd(b2->linearVelocity, vcross_sv(b2->angularVelocity, r2)),
                                 b1->linearVelocity), vcross_sv(b1->angularVelocity, r1));
    b2Vec2 pivotForce = vmul(-FIS(step->inv_dt), mmul(&j->pivotMass, pivotCdot));
    j->pivotForce = vadd(j->pivotForce, pivotForce);
    b2Vec2 P = vmul(FS(step->dt), pivotForce);
    apply_pair(b1, r1, b2, r2, P, false);

    if (j->enableMotor && j->limitState != LIMIT_EQUAL) {
        fx16 motorCdot = b2->angularVelocity - b1->angularVelocity - j->motorSpeed;
        fx16 motorForce = M(M(-step->inv_dt, j->motorMass), motorCdot);
        fx16 old = j->motorForce;
        j->motorForce = fx_clamp(j->motorForce + motorForce, -j->maxMotorTorque, j->maxMotorTorque);
        motorForce = j->motorForce - old;
        fx16 Pm = M(step->dt, motorForce);
        b1->angularVelocity -= M(b1->invI, Pm);
        b2->angularVelocity += M(b2->invI, Pm);
    }

    if (j->enableLimit && j->limitState != LIMIT_INACTIVE) {
        fx16 limitCdot = b2->angularVelocity - b1->angularVelocity;
        fx16 limitForce = M(M(-step->inv_dt, j->motorMass), limitCdot);
        if (j->limitState == LIMIT_EQUAL) {
            j->limitForce += limitForce;
        } else if (j->limitState == LIMIT_LOWER) {
            fx16 old = j->limitForce;
            j->limitForce = fx_max(j->limitForce + limitForce, 0);
            limitForce = j->limitForce - old;
        } else if (j->limitState == LIMIT_UPPER) {
            fx16 old = j->limitForce;
            j->limitForce = fx_min(j->limitForce + limitForce, 0);
            limitForce = j->limitForce - old;
        }
        fx16 Pl = M(step->dt, limitForce);
        b1->angularVelocity -= M(b1->invI, Pl);
        b2->angularVelocity += M(b2->invI, Pl);
    }
}

static bool rev_solve_position(b2Joint *j)
{
    b2Body *b1 = j->body1, *b2 = j->body2;
    b2Vec2 r1 = anchor_r(b1, j->localAnchor1), r2 = anchor_r(b2, j->localAnchor2);
    b2Vec2 ptpC = vsub(vadd(b2->sweep.c, r2), vadd(b1->sweep.c, r1));
    fx16 positionError = b2Vec2_Length(ptpC);

    b2Mat22 K = point_mass_matrix(b1->invMass, b1->invI, r1, b2->invMass, b2->invI, r2);
    b2Vec2 impulse = mat_solve(&K, vneg(ptpC));
    apply_pair(b1, r1, b2, r2, impulse, true);
    body_sync_transform(b1);
    body_sync_transform(b2);

    fx16 angularError = 0;
    if (j->enableLimit && j->limitState != LIMIT_INACTIVE) {
        fx16 angle = b2->sweep.a - b1->sweep.a - j->referenceAngle;
        fx16 limitImpulse = 0;
        if (j->limitState == LIMIT_EQUAL) {
            fx16 limitC = fx_clamp(angle, -b2_maxAngularCorrection, b2_maxAngularCorrection);
            limitImpulse = M(-j->motorMass, limitC);
            angularError = fx_abs(limitC);
        } else if (j->limitState == LIMIT_LOWER) {
            fx16 limitC = angle - j->lowerAngle;
            angularError = fx_max(0, -limitC);
            limitC = fx_clamp(limitC + b2_angularSlop, -b2_maxAngularCorrection, 0);
            limitImpulse = M(-j->motorMass, limitC);
            fx16 old = j->limitPositionImpulse;
            j->limitPositionImpulse = fx_max(j->limitPositionImpulse + limitImpulse, 0);
            limitImpulse = j->limitPositionImpulse - old;
        } else if (j->limitState == LIMIT_UPPER) {
            fx16 limitC = angle - j->upperAngle;
            angularError = fx_max(0, limitC);
            limitC = fx_clamp(limitC - b2_angularSlop, 0, b2_maxAngularCorrection);
            limitImpulse = M(-j->motorMass, limitC);
            fx16 old = j->limitPositionImpulse;
            j->limitPositionImpulse = fx_min(j->limitPositionImpulse + limitImpulse, 0);
            limitImpulse = j->limitPositionImpulse - old;
        }
        b1->sweep.a -= M(b1->invI, limitImpulse);
        b2->sweep.a += M(b2->invI, limitImpulse);
        body_sync_transform(b1);
        body_sync_transform(b2);
    }
    return positionError <= b2_linearSlop && angularError <= b2_angularSlop;
}

/* =============================================================== prismatic */
static inline void jac_set(b2Jacobian *J, b2Vec2 x1, fx16 a1, b2Vec2 x2, fx16 a2)
{
    J->linear1 = x1; J->angular1 = a1; J->linear2 = x2; J->angular2 = a2;
}
static inline fx16 jac_compute(const b2Jacobian *J, b2Vec2 x1, fx16 a1, b2Vec2 x2, fx16 a2)
{
    return vdot(J->linear1, x1) + M(J->angular1, a1) + vdot(J->linear2, x2) + M(J->angular2, a2);
}
static fx16 jac_mass(const b2Jacobian *J, fx16 invMass1, fx16 invI1, fx16 invMass2, fx16 invI2)
{
    return invMass1 + M(M(invI1, J->angular1), J->angular1) + invMass2 + M(M(invI2, J->angular2), J->angular2);
}
static void jac_apply(const b2Jacobian *J, b2Body *b1, b2Body *b2, fx16 P, bool positions)
{
    b2Vec2 d1 = vmul(M(b1->invMass, P), J->linear1);
    fx16 a1 = M(M(b1->invI, P), J->angular1);
    b2Vec2 d2 = vmul(M(b2->invMass, P), J->linear2);
    fx16 a2 = M(M(b2->invI, P), J->angular2);
    if (positions) {
        b1->sweep.c = vadd(b1->sweep.c, d1); b1->sweep.a += a1;
        b2->sweep.c = vadd(b2->sweep.c, d2); b2->sweep.a += a2;
    } else {
        b1->linearVelocity = vadd(b1->linearVelocity, d1); b1->angularVelocity += a1;
        b2->linearVelocity = vadd(b2->linearVelocity, d2); b2->angularVelocity += a2;
    }
}

static void pri_init_velocity(b2Joint *j, const b2TimeStep *step)
{
    b2Body *b1 = j->body1, *b2 = j->body2;
    b2Vec2 r1 = anchor_r(b1, j->localAnchor1), r2 = anchor_r(b2, j->localAnchor2);
    fx16 invMass1 = b1->invMass, invMass2 = b2->invMass, invI1 = b1->invI, invI2 = b2->invI;

    b2Vec2 ay1 = mmul(&b1->xf.R, j->localYAxis1);
    b2Vec2 e = vsub(vadd(b2->sweep.c, r2), b1->sweep.c);
    jac_set(&j->linearJacobian, vneg(ay1), -vcross(e, ay1), ay1, vcross(r2, ay1));
    j->linearMass = DV(FX_ONE, jac_mass(&j->linearJacobian, invMass1, invI1, invMass2, invI2));
    j->angularMass = invI1 + invI2;
    if (j->angularMass > FX_EPSILON) j->angularMass = DV(FX_ONE, j->angularMass);

    if (j->enableLimit || j->enableMotor) {
        b2Vec2 ax1 = mmul(&b1->xf.R, j->localXAxis1);
        jac_set(&j->motorJacobian, vneg(ax1), -vcross(e, ax1), ax1, vcross(r2, ax1));
        j->motorMass = DV(FX_ONE, jac_mass(&j->motorJacobian, invMass1, invI1, invMass2, invI2));
        if (j->enableLimit) {
            b2Vec2 d = vsub(e, r1);
            fx16 jt = vdot(ax1, d);
            if (fx_abs(j->upperTranslation - j->lowerTranslation) < M(FX(2), b2_linearSlop)) {
                j->limitState = LIMIT_EQUAL;
            } else if (jt <= j->lowerTranslation) {
                if (j->limitState != LIMIT_LOWER) j->limitForce = 0;
                j->limitState = LIMIT_LOWER;
            } else if (jt >= j->upperTranslation) {
                if (j->limitState != LIMIT_UPPER) j->limitForce = 0;
                j->limitState = LIMIT_UPPER;
            } else {
                j->limitState = LIMIT_INACTIVE;
                j->limitForce = 0;
            }
        }
    }
    if (!j->enableMotor) j->motorForce = 0;
    if (!j->enableLimit) j->limitForce = 0;

    if (step->warmStarting) {
        fx16 sdt = FS(step->dt);
        fx16 ml = j->motorForce + j->limitForce;
        const b2Jacobian *LJ = &j->linearJacobian, *MJ = &j->motorJacobian;
        b2Vec2 P1 = vmul(sdt, vadd(vmul(j->force, LJ->linear1), vmul(ml, MJ->linear1)));
        b2Vec2 P2 = vmul(sdt, vadd(vmul(j->force, LJ->linear2), vmul(ml, MJ->linear2)));
        fx16 L1 = M(sdt, M(j->force, LJ->angular1) - j->torque + M(ml, MJ->angular1));
        fx16 L2 = M(sdt, M(j->force, LJ->angular2) + j->torque + M(ml, MJ->angular2));
        b1->linearVelocity = vadd(b1->linearVelocity, vmul(invMass1, P1));
        b1->angularVelocity += M(invI1, L1);
        b2->linearVelocity = vadd(b2->linearVelocity, vmul(invMass2, P2));
        b2->angularVelocity += M(invI2, L2);
    } else {
        j->force = 0;
        j->torque = 0;
        j->limitForce = 0;
        j->motorForce = 0;
    }
    j->limitPositionImpulse = 0;
}

static void pri_solve_velocity(b2Joint *j, const b2TimeStep *step)
{
    b2Body *b1 = j->body1, *b2 = j->body2;
    fx16 invI1 = b1->invI, invI2 = b2->invI;
    fx16 sdt = FS(step->dt), nis = -FIS(step->inv_dt);

    fx16 linearCdot = jac_compute(&j->linearJacobian, b1->linearVelocity, b1->angularVelocity,
                                  b2->linearVelocity, b2->angularVelocity);
    fx16 force = M(M(nis, j->linearMass), linearCdot);
    j->force += force;
    jac_apply(&j->linearJacobian, b1, b2, M(sdt, force), false);

    fx16 angularCdot = b2->angularVelocity - b1->angularVelocity;
    fx16 torque = M(M(nis, j->angularMass), angularCdot);
    j->torque += torque;
    fx16 L = M(sdt, torque);
    b1->angularVelocity -= M(invI1, L);
    b2->angularVelocity += M(invI2, L);

    if (j->enableMotor && j->limitState != LIMIT_EQUAL) {
        fx16 motorCdot = jac_compute(&j->motorJacobian, b1->linearVelocity, b1->angularVelocity,
                                     b2->linearVelocity, b2->angularVelocity) - j->motorSpeed;
        fx16 motorForce = M(M(nis, j->motorMass), motorCdot);
        fx16 old = j->motorForce;
        j->motorForce = fx_clamp(j->motorForce + motorForce, -j->maxMotorForce, j->maxMotorForce);
        motorForce = j->motorForce - old;
        jac_apply(&j->motorJacobian, b1, b2, M(sdt, motorForce), false);
    }
    if (j->enableLimit && j->limitState != LIMIT_INACTIVE) {
        fx16 limitCdot = jac_compute(&j->motorJacobian, b1->linearVelocity, b1->angularVelocity,
                                     b2->linearVelocity, b2->angularVelocity);
        fx16 limitForce = M(M(nis, j->motorMass), limitCdot);
        if (j->limitState == LIMIT_EQUAL) {
            j->limitForce += limitForce;
        } else if (j->limitState == LIMIT_LOWER) {
            fx16 old = j->limitForce;
            j->limitForce = fx_max(j->limitForce + limitForce, 0);
            limitForce = j->limitForce - old;
        } else if (j->limitState == LIMIT_UPPER) {
            fx16 old = j->limitForce;
            j->limitForce = fx_min(j->limitForce + limitForce, 0);
            limitForce = j->limitForce - old;
        }
        jac_apply(&j->motorJacobian, b1, b2, M(sdt, limitForce), false);
    }
}

static bool pri_solve_position(b2Joint *j)
{
    b2Body *b1 = j->body1, *b2 = j->body2;
    b2Vec2 r1 = anchor_r(b1, j->localAnchor1), r2 = anchor_r(b2, j->localAnchor2);
    b2Vec2 d = vsub(vadd(b2->sweep.c, r2), vadd(b1->sweep.c, r1));
    b2Vec2 ay1 = mmul(&b1->xf.R, j->localYAxis1);
    fx16 linearC = fx_clamp(vdot(ay1, d), -b2_maxLinearCorrection, b2_maxLinearCorrection);
    fx16 linearImpulse = M(-j->linearMass, linearC);
    jac_apply(&j->linearJacobian, b1, b2, linearImpulse, true);
    fx16 positionError = fx_abs(linearC);

    fx16 angularC = b2->sweep.a - b1->sweep.a - j->referenceAngle;
    angularC = fx_clamp(angularC, -b2_maxAngularCorrection, b2_maxAngularCorrection);
    fx16 angularImpulse = M(-j->angularMass, angularC);
    b1->sweep.a -= M(b1->invI, angularImpulse);
    b2->sweep.a += M(b2->invI, angularImpulse);
    body_sync_transform(b1);
    body_sync_transform(b2);
    fx16 angularError = fx_abs(angularC);

    if (j->enableLimit && j->limitState != LIMIT_INACTIVE) {
        r1 = anchor_r(b1, j->localAnchor1);
        r2 = anchor_r(b2, j->localAnchor2);
        d = vsub(vadd(b2->sweep.c, r2), vadd(b1->sweep.c, r1));
        b2Vec2 ax1 = mmul(&b1->xf.R, j->localXAxis1);
        fx16 translation = vdot(ax1, d);
        fx16 limitImpulse = 0;
        if (j->limitState == LIMIT_EQUAL) {
            fx16 limitC = fx_clamp(translation, -b2_maxLinearCorrection, b2_maxLinearCorrection);
            limitImpulse = M(-j->motorMass, limitC);
            positionError = fx_max(positionError, fx_abs(angularC));
        } else if (j->limitState == LIMIT_LOWER) {
            fx16 limitC = translation - j->lowerTranslation;
            positionError = fx_max(positionError, -limitC);
            limitC = fx_clamp(limitC + b2_linearSlop, -b2_maxLinearCorrection, 0);
            limitImpulse = M(-j->motorMass, limitC);
            fx16 old = j->limitPositionImpulse;
            j->limitPositionImpulse = fx_max(j->limitPositionImpulse + limitImpulse, 0);
            limitImpulse = j->limitPositionImpulse - old;
        } else if (j->limitState == LIMIT_UPPER) {
            fx16 limitC = translation - j->upperTranslation;
            positionError = fx_max(positionError, limitC);
            limitC = fx_clamp(limitC - b2_linearSlop, 0, b2_maxLinearCorrection);
            limitImpulse = M(-j->motorMass, limitC);
            fx16 old = j->limitPositionImpulse;
            j->limitPositionImpulse = fx_min(j->limitPositionImpulse + limitImpulse, 0);
            limitImpulse = j->limitPositionImpulse - old;
        }
        jac_apply(&j->motorJacobian, b1, b2, limitImpulse, true);
        body_sync_transform(b1);
        body_sync_transform(b2);
    }
    return positionError <= b2_linearSlop && angularError <= b2_angularSlop;
}

/* ================================================================ distance */
static void dist_init_velocity(b2Joint *j, const b2TimeStep *step)
{
    j->inv_dt = step->inv_dt;
    b2Body *b1 = j->body1, *b2 = j->body2;
    b2Vec2 r1 = anchor_r(b1, j->localAnchor1), r2 = anchor_r(b2, j->localAnchor2);
    j->u = vsub(vsub(vadd(b2->sweep.c, r2), b1->sweep.c), r1);
    fx16 length = b2Vec2_Length(j->u);
    if (length > b2_linearSlop) vscale_in(&j->u, DV(FX_ONE, length));
    else j->u = v2(0, 0);

    fx16 cr1u = vcross(r1, j->u), cr2u = vcross(r2, j->u);
    fx16 invMass = b1->invMass + M(M(b1->invI, cr1u), cr1u) + b2->invMass + M(M(b2->invI, cr2u), cr2u);
    j->mass = DV(FX_ONE, invMass);
    if (j->frequencyHz > 0) {
        fx16 C = length - j->length;
        fx16 omega = M(M(FX(2), b2_pi), j->frequencyHz);
        fx16 d = M(M(M(FX(2), j->mass), j->dampingRatio), omega);
        fx16 k = M(M(j->mass, omega), omega);
        j->gamma = DV(FX_ONE, M(step->dt, d + M(step->dt, k)));
        j->bias = M(M(M(C, step->dt), k), j->gamma);
        j->mass = DV(FX_ONE, invMass + j->gamma);
    }
    if (step->warmStarting) {
        j->impulse = M(j->impulse, step->dtRatio);
        apply_pair(b1, r1, b2, r2, vmul(j->impulse, j->u), false);
    } else {
        j->impulse = 0;
    }
}

static void dist_solve_velocity(b2Joint *j, const b2TimeStep *step)
{
    (void)step;
    b2Body *b1 = j->body1, *b2 = j->body2;
    b2Vec2 r1 = anchor_r(b1, j->localAnchor1), r2 = anchor_r(b2, j->localAnchor2);
    b2Vec2 v1 = vadd(b1->linearVelocity, vcross_sv(b1->angularVelocity, r1));
    b2Vec2 v2_ = vadd(b2->linearVelocity, vcross_sv(b2->angularVelocity, r2));
    fx16 Cdot = vdot(j->u, vsub(v2_, v1));
    fx16 impulse = M(-j->mass, Cdot + j->bias + M(j->gamma, j->impulse));
    j->impulse += impulse;
    apply_pair(b1, r1, b2, r2, vmul(impulse, j->u), false);
}

static bool dist_solve_position(b2Joint *j)
{
    if (j->frequencyHz > 0) return true;
    b2Body *b1 = j->body1, *b2 = j->body2;
    b2Vec2 r1 = anchor_r(b1, j->localAnchor1), r2 = anchor_r(b2, j->localAnchor2);
    b2Vec2 d = vsub(vsub(vadd(b2->sweep.c, r2), b1->sweep.c), r1);
    fx16 length = b2Vec2_Normalize(&d);
    fx16 C = fx_clamp(length - j->length, -b2_maxLinearCorrection, b2_maxLinearCorrection);
    fx16 impulse = M(-j->mass, C);
    j->u = d;
    apply_pair(b1, r1, b2, r2, vmul(impulse, j->u), true);
    body_sync_transform(b1);
    body_sync_transform(b2);
    return fx_abs(C) < b2_linearSlop;
}

/* ================================================================== pulley */
static fx16 unit_or_zero(b2Vec2 *u)
{
    fx16 length = b2Vec2_Length(*u);
    if (length > b2_linearSlop) vscale_in(u, DV(FX_ONE, length));
    else *u = v2(0, 0);
    return length;
}

static void pul_init_velocity(b2Joint *j, const b2TimeStep *step)
{
    b2Body *b1 = j->body1, *b2 = j->body2;
    b2Vec2 r1 = anchor_r(b1, j->localAnchor1), r2 = anchor_r(b2, j->localAnchor2);
    b2Vec2 p1 = vadd(b1->sweep.c, r1), p2 = vadd(b2->sweep.c, r2);
    b2Vec2 s1 = vadd(j->ground->xf.position, j->groundAnchor1);
    b2Vec2 s2 = vadd(j->ground->xf.position, j->groundAnchor2);
    j->u1 = vsub(p1, s1);
    j->u2 = vsub(p2, s2);
    fx16 length1 = unit_or_zero(&j->u1);
    fx16 length2 = unit_or_zero(&j->u2);

    fx16 C = j->constant - length1 - M(j->ratio, length2);
    if (C > 0) { j->state = LIMIT_INACTIVE; j->force = 0; }
    else { j->state = LIMIT_UPPER; j->positionImpulse = 0; }
    if (length1 < j->maxLength1) { j->limitState1 = LIMIT_INACTIVE; j->limitForce1 = 0; }
    else { j->limitState1 = LIMIT_UPPER; j->limitPositionImpulse1 = 0; }
    if (length2 < j->maxLength2) { j->limitState2 = LIMIT_INACTIVE; j->limitForce2 = 0; }
    else { j->limitState2 = LIMIT_UPPER; j->limitPositionImpulse2 = 0; }

    fx16 cr1u1 = vcross(r1, j->u1), cr2u2 = vcross(r2, j->u2);
    j->limitMass1 = b1->invMass + M(M(b1->invI, cr1u1), cr1u1);
    j->limitMass2 = b2->invMass + M(M(b2->invI, cr2u2), cr2u2);
    j->pulleyMass = j->limitMass1 + M(M(j->ratio, j->ratio), j->limitMass2);
    j->limitMass1 = DV(FX_ONE, j->limitMass1);
    j->limitMass2 = DV(FX_ONE, j->limitMass2);
    j->pulleyMass = DV(FX_ONE, j->pulleyMass);

    if (step->warmStarting) {
        fx16 sdt = FS(step->dt);
        b2Vec2 P1 = vmul(M(sdt, -j->force - j->limitForce1), j->u1);
        b2Vec2 P2 = vmul(M(sdt, M(-j->ratio, j->force) - j->limitForce2), j->u2);
        b1->linearVelocity = vadd(b1->linearVelocity, vmul(b1->invMass, P1));
        b1->angularVelocity += M(b1->invI, vcross(r1, P1));
        b2->linearVelocity = vadd(b2->linearVelocity, vmul(b2->invMass, P2));
        b2->angularVelocity += M(b2->invI, vcross(r2, P2));
    } else {
        j->force = 0;
        j->limitForce1 = 0;
        j->limitForce2 = 0;
    }
}

static void pul_solve_velocity(b2Joint *j, const b2TimeStep *step)
{
    b2Body *b1 = j->body1, *b2 = j->body2;
    b2Vec2 r1 = anchor_r(b1, j->localAnchor1), r2 = anchor_r(b2, j->localAnchor2);
    fx16 nis = -FIS(step->inv_dt), sdt = FS(step->dt);

    if (j->state == LIMIT_UPPER) {
        b2Vec2 v1 = vadd(b1->linearVelocity, vcross_sv(b1->angularVelocity, r1));
        b2Vec2 v2_ = vadd(b2->linearVelocity, vcross_sv(b2->angularVelocity, r2));
        fx16 Cdot = -vdot(j->u1, v1) - M(j->ratio, vdot(j->u2, v2_));
        fx16 force = M(M(nis, j->pulleyMass), Cdot);
        fx16 old = j->force;
        j->force = fx_max(0, j->force + force);
        force = j->force - old;
        b2Vec2 P1 = vmul(M(-sdt, force), j->u1);
        b2Vec2 P2 = vmul(M(M(-sdt, j->ratio), force), j->u2);
        b1->linearVelocity = vadd(b1->linearVelocity, vmul(b1->invMass, P1));
        b1->angularVelocity += M(b1->invI, vcross(r1, P1));
        b2->linearVelocity = vadd(b2->linearVelocity, vmul(b2->invMass, P2));
        b2->angularVelocity += M(b2->invI, vcross(r2, P2));
    }
    if (j->limitState1 == LIMIT_UPPER) {
        b2Vec2 v1 = vadd(b1->linearVelocity, vcross_sv(b1->angularVelocity, r1));
        fx16 Cdot = -vdot(j->u1, v1);
        fx16 force = M(M(nis, j->limitMass1), Cdot);
        fx16 old = j->limitForce1;
        j->limitForce1 = fx_max(0, j->limitForce1 + force);
        force = j->limitForce1 - old;
        b2Vec2 P1 = vmul(M(-sdt, force), j->u1);
        b1->linearVelocity = vadd(b1->linearVelocity, vmul(b1->invMass, P1));
        b1->angularVelocity += M(b1->invI, vcross(r1, P1));
    }
    if (j->limitState2 == LIMIT_UPPER) {
        b2Vec2 v2_ = vadd(b2->linearVelocity, vcross_sv(b2->angularVelocity, r2));
        fx16 Cdot = -vdot(j->u2, v2_);
        fx16 force = M(M(nis, j->limitMass2), Cdot);
        fx16 old = j->limitForce2;
        j->limitForce2 = fx_max(0, j->limitForce2 + force);
        force = j->limitForce2 - old;
        b2Vec2 P2 = vmul(M(-sdt, force), j->u2);
        b2->linearVelocity = vadd(b2->linearVelocity, vmul(b2->invMass, P2));
        b2->angularVelocity += M(b2->invI, vcross(r2, P2));
    }
}

static fx16 pul_limit(b2Body *b, b2Vec2 localAnchor, b2Vec2 s, b2Vec2 *u, fx16 maxLength,
                      fx16 limitMass, fx16 *posImpulse, fx16 linearError)
{
    b2Vec2 r = anchor_r(b, localAnchor);
    *u = vsub(vadd(b->sweep.c, r), s);
    fx16 length = unit_or_zero(u);
    fx16 C = maxLength - length;
    linearError = fx_max(linearError, -C);
    C = fx_clamp(C + b2_linearSlop, -b2_maxLinearCorrection, 0);
    fx16 impulse = M(-limitMass, C);
    fx16 old = *posImpulse;
    *posImpulse = fx_max(0, *posImpulse + impulse);
    impulse = *posImpulse - old;
    b2Vec2 P = vmul(-impulse, *u);
    b->sweep.c = vadd(b->sweep.c, vmul(b->invMass, P));
    b->sweep.a += M(b->invI, vcross(r, P));
    body_sync_transform(b);
    return linearError;
}

static bool pul_solve_position(b2Joint *j)
{
    b2Body *b1 = j->body1, *b2 = j->body2;
    b2Vec2 s1 = vadd(j->ground->xf.position, j->groundAnchor1);
    b2Vec2 s2 = vadd(j->ground->xf.position, j->groundAnchor2);
    fx16 linearError = 0;

    if (j->state == LIMIT_UPPER) {
        b2Vec2 r1 = anchor_r(b1, j->localAnchor1), r2 = anchor_r(b2, j->localAnchor2);
        j->u1 = vsub(vadd(b1->sweep.c, r1), s1);
        j->u2 = vsub(vadd(b2->sweep.c, r2), s2);
        fx16 length1 = unit_or_zero(&j->u1);
        fx16 length2 = unit_or_zero(&j->u2);
        fx16 C = j->constant - length1 - M(j->ratio, length2);
        linearError = fx_max(linearError, -C);
        C = fx_clamp(C + b2_linearSlop, -b2_maxLinearCorrection, 0);
        fx16 impulse = M(-j->pulleyMass, C);
        fx16 old = j->positionImpulse;
        j->positionImpulse = fx_max(0, j->positionImpulse + impulse);
        impulse = j->positionImpulse - old;
        b2Vec2 P1 = vmul(-impulse, j->u1);
        b2Vec2 P2 = vmul(M(-j->ratio, impulse), j->u2);
        b1->sweep.c = vadd(b1->sweep.c, vmul(b1->invMass, P1));
        b1->sweep.a += M(b1->invI, vcross(r1, P1));
        b2->sweep.c = vadd(b2->sweep.c, vmul(b2->invMass, P2));
        b2->sweep.a += M(b2->invI, vcross(r2, P2));
        body_sync_transform(b1);
        body_sync_transform(b2);
    }
    if (j->limitState1 == LIMIT_UPPER)
        linearError = pul_limit(b1, j->localAnchor1, s1, &j->u1, j->maxLength1, j->limitMass1,
                                &j->limitPositionImpulse1, linearError);
    if (j->limitState2 == LIMIT_UPPER)
        linearError = pul_limit(b2, j->localAnchor2, s2, &j->u2, j->maxLength2, j->limitMass2,
                                &j->limitPositionImpulse2, linearError);
    return linearError < b2_linearSlop;
}

/* =================================================================== mouse */
static void mouse_init_velocity(b2Joint *j, const b2TimeStep *step)
{
    b2Body *b = j->body2;
    b2Vec2 r = anchor_r(b, j->localAnchor);
    fx16 invMass = b->invMass, invI = b->invI;
    b2Mat22 K;
    K.col1.x = invMass + M(M(invI, r.y), r.y);
    K.col2.x = 0 + M(M(-invI, r.x), r.y);
    K.col1.y = 0 + M(M(-invI, r.x), r.y);
    K.col2.y = invMass + M(M(invI, r.x), r.x);
    K.col1.x += j->gamma;
    K.col2.y += j->gamma;
    j->mmass = mat_invert(&K);
    j->C = vsub(vadd(b->sweep.c, r), j->target);
    /* [exe 0x454237] "Cheat with some damping": w = mul(w, 0xfae1), the
       ordinary rounded 16.16 multiply (0x453b30), not a low-precision
       Fixed*float product (mouse.trace diverged at step 2 with it). */
    b->angularVelocity = M(b->angularVelocity, 0xfae1 /* 0.98f */);
    b2Vec2 P = vmul(FS(step->dt), j->mimpulse);
    b->linearVelocity = vadd(b->linearVelocity, vmul(invMass, P));
    b->angularVelocity += M(invI, vcross(r, P));
}

static void mouse_solve_velocity(b2Joint *j, const b2TimeStep *step)
{
    b2Body *b = j->body2;
    b2Vec2 r = anchor_r(b, j->localAnchor);
    b2Vec2 Cdot = vadd(b->linearVelocity, vcross_sv(b->angularVelocity, r));
    b2Vec2 inner = vadd(vadd(Cdot, vmul(M(j->beta, step->inv_dt), j->C)),
                        vmul(FS(step->dt), vmul(j->gamma, j->mimpulse)));
    b2Vec2 force = vmul(-FIS(step->inv_dt), mmul(&j->mmass, inner));
    b2Vec2 oldForce = j->mimpulse;
    j->mimpulse = vadd(j->mimpulse, force);
    fx16 mag = b2Vec2_Length(j->mimpulse);
    if (mag > j->mmaxForce) vscale_in(&j->mimpulse, DV(j->mmaxForce, mag));
    force = vsub(j->mimpulse, oldForce);
    b2Vec2 P = vmul(FS(step->dt), force);
    b->linearVelocity = vadd(b->linearVelocity, vmul(b->invMass, P));
    b->angularVelocity += M(b->invI, vcross(r, P));
}

/* ================================================================ dispatch */
void joint_init_velocity(b2Joint *j, const b2TimeStep *step)
{
    switch (j->type) {
    case e_revoluteJoint: rev_init_velocity(j, step); break;
    case e_prismaticJoint: pri_init_velocity(j, step); break;
    case e_distanceJoint: dist_init_velocity(j, step); break;
    case e_pulleyJoint: pul_init_velocity(j, step); break;
    case e_mouseJoint: mouse_init_velocity(j, step); break;
    default: break;
    }
}

void joint_solve_velocity(b2Joint *j, const b2TimeStep *step)
{
    switch (j->type) {
    case e_revoluteJoint: rev_solve_velocity(j, step); break;
    case e_prismaticJoint: pri_solve_velocity(j, step); break;
    case e_distanceJoint: dist_solve_velocity(j, step); break;
    case e_pulleyJoint: pul_solve_velocity(j, step); break;
    case e_mouseJoint: mouse_solve_velocity(j, step); break;
    default: break;
    }
}

bool joint_solve_position(b2Joint *j)
{
    switch (j->type) {
    case e_revoluteJoint: return rev_solve_position(j);
    case e_prismaticJoint: return pri_solve_position(j);
    case e_distanceJoint: return dist_solve_position(j);
    case e_pulleyJoint: return pul_solve_position(j);
    default: return true;   /* mouse */
    }
}

/* =============================================================== accessors */
b2JointType b2Joint_GetType(const b2Joint *j) { return j->type; }
b2Body *b2Joint_GetBody1(b2Joint *j) { return j->body1; }
b2Body *b2Joint_GetBody2(b2Joint *j) { return j->body2; }
b2Vec2 b2Joint_GetAnchor1(const b2Joint *j)
{
    if (j->type == e_mouseJoint) return j->target;
    if (j->type == e_pulleyJoint) return xmul(&j->body1->xf, j->localAnchor1);
    return xmul(&j->body1->xf, j->localAnchor1);
}
b2Vec2 b2Joint_GetAnchor2(const b2Joint *j)
{
    if (j->type == e_mouseJoint) return xmul(&j->body2->xf, j->localAnchor);
    return xmul(&j->body2->xf, j->localAnchor2);
}
b2Joint *b2Joint_GetNext(b2Joint *j) { return j->next; }
void *b2Joint_GetUserData(const b2Joint *j) { return j->userData; }
void b2Joint_SetUserData(b2Joint *j, void *d) { j->userData = d; }

fx16 b2Joint_GetJointAngle(const b2Joint *j)
{
    return j->body2->sweep.a - j->body1->sweep.a - j->referenceAngle;
}
fx16 b2Joint_GetJointSpeed(const b2Joint *j)
{
    if (j->type == e_revoluteJoint) return j->body2->angularVelocity - j->body1->angularVelocity;
    /* prismatic */
    const b2Body *b1 = j->body1, *b2 = j->body2;
    b2Vec2 r1 = anchor_r(b1, j->localAnchor1), r2 = anchor_r(b2, j->localAnchor2);
    b2Vec2 d = vsub(vadd(b2->sweep.c, r2), vadd(b1->sweep.c, r1));
    b2Vec2 axis = mmul(&b1->xf.R, j->localXAxis1);
    b2Vec2 v1 = b1->linearVelocity, v2_ = b2->linearVelocity;
    fx16 w1 = b1->angularVelocity, w2 = b2->angularVelocity;
    return vdot(d, vcross_sv(w1, axis))
         + vdot(axis, vsub(vsub(vadd(v2_, vcross_sv(w2, r2)), v1), vcross_sv(w1, r1)));
}
fx16 b2Joint_GetJointTranslation(const b2Joint *j)
{
    b2Vec2 p1 = xmul(&j->body1->xf, j->localAnchor1);
    b2Vec2 p2 = xmul(&j->body2->xf, j->localAnchor2);
    b2Vec2 axis = mmul(&j->body1->xf.R, j->localXAxis1);
    return vdot(vsub(p2, p1), axis);
}
void b2Joint_EnableMotor(b2Joint *j, bool f) { j->enableMotor = f; }
void b2Joint_SetMotorSpeed(b2Joint *j, fx16 s) { j->motorSpeed = s; }
void b2Joint_SetMaxMotorTorque(b2Joint *j, fx16 t) { j->maxMotorTorque = t; }
void b2Joint_SetMaxMotorForce(b2Joint *j, fx16 f) { j->maxMotorForce = FIS(f); }
void b2Joint_EnableLimit(b2Joint *j, bool f) { j->enableLimit = f; }
void b2Joint_SetLimits(b2Joint *j, fx16 lower, fx16 upper)
{
    if (j->type == e_prismaticJoint) { j->lowerTranslation = lower; j->upperTranslation = upper; }
    else { j->lowerAngle = lower; j->upperAngle = upper; }
}
void b2MouseJoint_SetTarget(b2Joint *j, b2Vec2 target)
{
    if (j->body2->flags & BODY_SLEEP) body_wake(j->body2);
    j->target = target;
}
