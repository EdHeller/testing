/* stub_b2.c - records the Box2D calls made by src/game/parts_gen.c as JSON
 * lines so check_gen.py can diff them against the exe recordings (sweep.py)
 * without needing the engine. Build:
 *   cc -O1 -I src tools/re/parts/stub_b2.c src/game/parts.c src/game/parts_gen.c \
 *      -lm -o stub_parts
 * usage: stub_parts type x y angle flags param  */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "game/parts_internal.h"

static int nbody;
static intptr_t bodies[64];
#define BID(b) ((int)((intptr_t)(b)) - 1000)
static b2Vec2 bpos[64];

b2World *b2World_Create(const b2AABB *a, b2Vec2 g, bool s) { (void)a; (void)g; (void)s; return (b2World *)1; }
b2Body *b2World_GetGroundBody(b2World *w) { (void)w; return (b2Body *)(intptr_t)999; }
b2Body *b2World_CreateBody(b2World *w, const b2BodyDef *d)
{
    (void)w;
    printf("[\"body\", {\"mass\": %d, \"center\": [%d, %d], \"I\": %d, \"position\": [%d, %d], \"angle\": %d, "
           "\"linearDamping\": %d, \"angularDamping\": %d, \"allowSleep\": %d, \"isSleeping\": %d, "
           "\"fixedRotation\": %d, \"isBullet\": %d}]\n", d->massData.mass, d->massData.center.x,
           d->massData.center.y, d->massData.I, d->position.x, d->position.y, d->angle, d->linearDamping,
           d->angularDamping, d->allowSleep, d->isSleeping, d->fixedRotation, d->isBullet);
    bpos[nbody] = d->position;
    bodies[nbody] = 1000 + nbody;
    return (b2Body *)bodies[nbody++];
}
b2Shape *b2Body_CreateShape(b2Body *b, const b2ShapeDef *d)
{
    int i;
    printf("[\"shape\", %d, {\"type\": %d, \"friction\": %d, \"restitution\": %d, \"density\": %d, "
           "\"isSensor\": %d, \"category\": %d, \"mask\": %d, \"group\": %d", BID(b), d->type, d->friction,
           d->restitution, d->density, d->isSensor, d->filter.categoryBits, d->filter.maskBits, d->filter.groupIndex);
    if (d->type == e_circleShape)
        printf(", \"localPosition\": [%d, %d], \"radius\": %d", d->localPosition.x, d->localPosition.y, d->radius);
    else {
        printf(", \"vertexCount\": %d, \"vertices\": [", d->vertexCount);
        for (i = 0; i < d->vertexCount; i++) printf("%s[%d, %d]", i ? ", " : "", d->vertices[i].x, d->vertices[i].y);
        printf("]");
    }
    printf("}]\n");
    return (b2Shape *)1;
}
void b2Body_SetMassFromShapes(b2Body *b) { printf("[\"mass\", %d]\n", BID(b)); }
bool b2Body_SetXForm(b2Body *b, b2Vec2 p, fx16 a)
{
    printf("[\"xform\", %d, [%d, %d], %d]\n", BID(b), p.x, p.y, a);
    if (BID(b) >= 0) bpos[BID(b)] = p;
    return true;
}
void b2Body_SetUserData(b2Body *b, void *u) { (void)u; printf("[\"userdata\", %d]\n", BID(b)); }
b2Vec2 b2Body_GetWorldCenter(const b2Body *b) { return bpos[BID(b)]; }   /* circle at origin */
b2Vec2 b2Body_GetPosition(const b2Body *b) { return bpos[BID(b)]; }
void b2PulleyJointDef_Initialize(b2JointDef *d, b2Body *b1, b2Body *b2, b2Vec2 g1, b2Vec2 g2,
                                 b2Vec2 a1, b2Vec2 a2, fx16 r)
{
    d->groundAnchor1 = g1; d->groundAnchor2 = g2; (void)b1; (void)b2; (void)a1; (void)r;
    d->localAnchor2 = a2;   /* marker: world point, real code converts to local */
}
void b2PrismaticJointDef_Initialize(b2JointDef *d, b2Body *b1, b2Body *b2, b2Vec2 an, b2Vec2 ax)
{
    (void)d; (void)b1; (void)b2; (void)an; (void)ax;
}
static void v(const char *n, b2Vec2 a) { printf(", \"%s\": [%d, %d]", n, a.x, a.y); }
b2Joint *b2World_CreateJoint(b2World *w, const b2JointDef *d)
{
    (void)w;
    printf("[\"joint\", {\"type\": %d, \"body1\": %d, \"body2\": %d, \"collideConnected\": %d",
           d->type, BID(d->body1) == -1 ? -1 : BID(d->body1), BID(d->body2) == -1 ? -1 : BID(d->body2),
           d->collideConnected);
    if (d->type == e_revoluteJoint) {
        v("localAnchor1", d->localAnchor1); v("localAnchor2", d->localAnchor2);
        printf(", \"referenceAngle\": %d, \"enableLimit\": %d, \"lowerAngle\": %d, \"upperAngle\": %d, "
               "\"enableMotor\": %d, \"motorSpeed\": %d, \"maxMotorTorque\": %d", d->referenceAngle,
               d->enableLimit, d->lowerAngle, d->upperAngle, d->enableMotor, d->motorSpeed, d->maxMotorTorque);
    } else if (d->type == e_prismaticJoint) {
        v("localAnchor1", d->localAnchor1); v("localAnchor2", d->localAnchor2); v("localAxis1", d->localAxis1);
        printf(", \"referenceAngle\": %d, \"enableLimit\": %d, \"lowerTranslation\": %d, \"upperTranslation\": %d, "
               "\"enableMotor\": %d, \"maxMotorForce\": %d, \"motorSpeed\": %d", d->referenceAngle, d->enableLimit,
               d->lowerTranslation, d->upperTranslation, d->enableMotor, d->maxMotorForce, d->motorSpeed);
    } else if (d->type == e_pulleyJoint) {
        v("groundAnchor1", d->groundAnchor1); v("groundAnchor2", d->groundAnchor2);
        v("localAnchor1", d->localAnchor1); v("localAnchor2", d->localAnchor2);
        printf(", \"length1\": %d, \"maxLength1\": %d, \"length2\": %d, \"maxLength2\": %d, \"ratio\": %d",
               d->length1, d->maxLength1, d->length2, d->maxLength2, d->ratio);
    }
    printf("}]\n");
    return (b2Joint *)1;
}
void b2World_DestroyBody(b2World *w, b2Body *b) { (void)w; printf("[\"destroy\", %d]\n", BID(b)); }
void b2World_DestroyJoint(b2World *w, b2Joint *j) { (void)w; (void)j; }

int main(int argc, char **argv)
{
    PartPhys pp;
    if (argc < 7) return 2;
    b2World *w = (b2World *)1;
    part_create_physics(w, atoi(argv[1]), (int32_t)strtol(argv[2], 0, 0), (int32_t)strtol(argv[3], 0, 0),
                        (uint16_t)strtol(argv[4], 0, 0), (uint32_t)strtoul(argv[5 + 1], 0, 0),
                        (uint32_t)strtoul(argv[5], 0, 0), NULL, &pp);
    printf("[\"counts\", %d, %d]\n", pp.nbodies, pp.njoints);
    return 0;
}
