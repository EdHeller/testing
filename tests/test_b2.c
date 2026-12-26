/* test_b2.c - behaviour checks for the fixed-point Box2D port. */
#include <stdio.h>
#include "b2/b2.h"

static int fails;
#define CHECK(c, ...) do { if (!(c)) { printf("FAIL: " __VA_ARGS__); printf("\n"); fails++; } } while (0)

static b2World *make_world(void)
{
    b2AABB wa = { { FX(-100), FX(-100) }, { FX(100), FX(100) } };
    return b2World_Create(&wa, b2V(0, FX(-10)), true);
}

static b2Body *ground(b2World *w)
{
    b2BodyDef bd; b2BodyDef_Init(&bd);
    bd.position = b2V(0, FX(-1));
    b2Body *g = b2World_CreateBody(w, &bd);
    b2ShapeDef sd; b2PolygonDef_Init(&sd);
    b2PolygonDef_SetAsBox(&sd, FX(50), FX(1));
    b2Body_CreateShape(g, &sd);
    return g;
}

static void box_rests(void)
{
    b2World *w = make_world();
    ground(w);
    b2BodyDef bd; b2BodyDef_Init(&bd);
    bd.position = b2V(0, FX(4));
    b2Body *b = b2World_CreateBody(w, &bd);
    b2ShapeDef sd; b2PolygonDef_Init(&sd);
    b2PolygonDef_SetAsBox(&sd, FX_ONE / 2, FX_ONE / 2);
    sd.density = FX_ONE;
    b2Body_CreateShape(b, &sd);
    b2Body_SetMassFromShapes(b);
    CHECK(b2Body_GetMass(b) == FX_ONE, "box mass %d", b2Body_GetMass(b));

    for (int i = 0; i < 300; i++) b2World_Step(w, FX_ONE / 60, 10);
    b2Vec2 p = b2Body_GetPosition(b);
    printf("box rest: x=%.4f y=%.4f a=%.4f sleeping=%d contacts=%d\n",
           p.x / 65536.0, p.y / 65536.0, b2Body_GetAngle(b) / 65536.0,
           b2Body_IsSleeping(b), b2World_GetContactCount(w));
    CHECK(p.y > FX(1) * 4 / 10 && p.y < FX(1) * 6 / 10, "box should rest at y~0.5, got %f", p.y / 65536.0);
    CHECK(p.x > -FX(1) / 20 && p.x < FX(1) / 20, "box drifted x=%f", p.x / 65536.0);
    b2World_Destroy(w);
}

static void circle_rolls(void)
{
    b2World *w = make_world();
    ground(w);
    b2BodyDef bd; b2BodyDef_Init(&bd);
    bd.position = b2V(0, FX(2));
    b2Body *b = b2World_CreateBody(w, &bd);
    b2ShapeDef sd; b2CircleDef_Init(&sd);
    sd.radius = FX_ONE / 2;
    sd.density = FX_ONE;
    b2Body_CreateShape(b, &sd);
    b2Body_SetMassFromShapes(b);
    b2Body_SetLinearVelocity(b, b2V(FX(2), 0));
    for (int i = 0; i < 120; i++) b2World_Step(w, FX_ONE / 60, 10);
    b2Vec2 p = b2Body_GetPosition(b);
    printf("circle: x=%.4f y=%.4f w=%.4f\n", p.x / 65536.0, p.y / 65536.0,
           b2Body_GetAngularVelocity(b) / 65536.0);
    CHECK(p.y > FX(1) * 4 / 10 && p.y < FX(1) * 6 / 10, "circle should rest on ground, y=%f", p.y / 65536.0);
    CHECK(p.x > FX(1), "circle should move right, x=%f", p.x / 65536.0);
    CHECK(b2Body_GetAngularVelocity(b) < 0, "circle should roll clockwise");
    b2World_Destroy(w);
}

static void pendulum(void)
{
    b2World *w = make_world();
    b2Body *g = ground(w);
    b2BodyDef bd; b2BodyDef_Init(&bd);
    bd.position = b2V(FX(2), FX(5));
    b2Body *b = b2World_CreateBody(w, &bd);
    b2ShapeDef sd; b2CircleDef_Init(&sd);
    sd.radius = FX_ONE / 4;
    sd.density = FX_ONE;
    b2Body_CreateShape(b, &sd);
    b2Body_SetMassFromShapes(b);
    b2JointDef jd; b2JointDef_Init(&jd, e_revoluteJoint);
    b2RevoluteJointDef_Initialize(&jd, g, b, b2V(0, FX(5)));
    b2Joint *j = b2World_CreateJoint(w, &jd);
    CHECK(j != NULL, "revolute joint");
    fx16 miny = FX(100);
    for (int i = 0; i < 120; i++) {
        b2World_Step(w, FX_ONE / 60, 10);
        b2Vec2 p = b2Body_GetPosition(b);
        if (p.y < miny) miny = p.y;
        b2Vec2 d = b2V(p.x, p.y - FX(5));
        fx16 len = b2Vec2_Length(d);
        CHECK(len > FX(2) - FX(1) / 20 && len < FX(2) + FX(1) / 20, "rod length %f at step %d", len / 65536.0, i);
        if (fails > 5) break;
    }
    printf("pendulum lowest y=%.4f (expect ~3)\n", miny / 65536.0);
    CHECK(miny < FX(3) + FX(1) / 10, "pendulum should swing down to y~3");
    b2World_Destroy(w);
}

int main(void)
{
    box_rests();
    circle_rolls();
    pendulum();
    printf(fails ? "test_b2: %d failures\n" : "test_b2: ok\n", fails);
    return fails != 0;
}
