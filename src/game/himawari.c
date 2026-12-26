/*
 * himawari.c - Himawari, the walking girl (part 0).
 *
 * exe: create callback 0x42c6f0 (globals), frame function 0x42d120,
 * contact handlers 0x42feb0 (persisting points) and 0x42fe90 (results).
 * She is a box-ish body (pose polygon + head circle) on a wheel body joined
 * by a motorised revolute joint; the frame function runs a state machine
 * (state word 0x4b1728, high byte = behaviour, low byte = phase):
 *
 *   0x1xx walk         0x2xx airborne      0x3xx (idle)    0x4xx slipped on
 *   a banana          0x5xx kick           0x6xx pick up and throw
 *   0x7xx notice something, then go to the queued state
 *   0x8xx hit hard     0x9xx press a switch  0xaxx eat     0xbxx (hold up)
 *   0xcxx collapse (mood or stamina ran out)  0xdxx ride Fuji-2
 *   0xexx slip on a hazard (Geotail, balloon, bomb...)
 *
 * Every frame ends with the "keep upright" control: the body's angular
 * velocity is set to -(angle -/+ target) * 24.
 * See docs/GAMEPLAY.md for the full description.
 */
#include "game.h"

#include <string.h>

#define NONE_TYPE 0x51

/* pose table 0x48ebb8: 5 polygon vertices, head circle centre, wheel centre */
static const int32_t k_pose[7][14] = {
    { -18432, -217088, 18432, -217088, 18432, -16384, 2048, -4096, -18432, -16384, 0, -180224, 0, 0 },
    { -18432, -217088, 18432, -217088, 18432, -90112, 0, -83968, -18432, -90112, 0, -180224, 0, 0 },
    { -32768, -51200, 32768, -51200, 32768, -8192, 0, -4096, -32768, -8192, 32768, -81920, 0, 0 },
    { -24576, -114688, 16384, -114688, 16384, -16384, 0, -4096, -24576, -16384, -32768, -122880, 0, 0 },
    { -65536, -106496, 18432, -217088, 18432, -10240, 0, -4096, -18432, -10240, -16384, -180224, 0, 0 },
    { -18432, -135168, 18432, -135168, 18432, -16384, 0, -4096, -18432, -16384, 0, -139264, 0, 0 },
    { -18432, -135168, 18432, -135168, 18432, -16384, 0, -4096, -18432, -16384, 0, -139264, 0, 0 },
};

static bool mirrored(const SimPart *p) { return (p->flags & 1u) != 0; }

/* 0x42fb70 */
static void levels(Himawari *h)
{
    h->energyLv = h->energy <= 500 ? 0 : h->energy <= 1000 ? 1 : 2;
    h->moodLv = h->mood <= 500 ? 0 : h->mood <= 1000 ? 1 : 2;
}

/* 0x42fab0 / 0x42fb10 */
static int16_t clamp1500(int v) { return (int16_t)(v > 1500 ? 1500 : v < 0 ? 0 : v); }
static void add_energy(Himawari *h, int d) { h->energy = clamp1500((int16_t)(h->energy + d)); levels(h); }
static void add_mood(Himawari *h, int d) { h->mood = clamp1500((int16_t)(h->mood + d)); levels(h); }

static void set_speed(Himawari *h)
{
    b2Joint_SetMotorSpeed(h->joint, h->facing == 0 ? h->motorSpeed : -h->motorSpeed);
}

/* 0x42fc00: torque/speed from stamina, pose and the slip state */
static void motor(Himawari *h)
{
    static const int32_t push[3][2] = { { 0x28000, 0x20000 }, { 0xa0000, 0x48000 }, { 0xf0000, 0x70000 } };
    static const int32_t walk[3][2] = { { 0x28000, 0x50000 }, { 0x50000, 0x78000 }, { 0x78000, 0xa0000 } };
    levels(h);
    const int32_t *e = (h->pose == 4 ? push : walk)[h->energyLv];
    h->maxTorque = e[0];
    h->motorSpeed = e[1];
    if ((h->state & 0xff00) == HS_SLIP) { h->maxTorque = 0x98000; h->motorSpeed = 0x118000; }
    b2Joint_SetMaxMotorTorque(h->joint, h->maxTorque);
    set_speed(h);
}

static void kill_shape(b2Body *b, b2Shape **s)
{
    if (b && *s) b2Body_DestroyShape(b, *s);
    *s = NULL;
}

static b2Shape *sensor_box(b2Body *b, fx16 hx, fx16 hy, fx16 cx, fx16 cy,
                           uint16_t cat, uint16_t mask)
{
    b2ShapeDef d;
    b2PolygonDef_Init(&d);
    b2PolygonDef_SetAsOrientedBox(&d, hx, hy, b2V(cx, cy), 0);
    d.isSensor = true;
    d.filter.categoryBits = cat;
    d.filter.maskBits = mask;
    return b2Body_CreateShape(b, &d);
}

/* 0x42f640: the three look-ahead sensors on the facing side */
static void sensors(Himawari *h)
{
    kill_shape(h->body, &h->sReach);
    kill_shape(h->body, &h->sNear);
    kill_shape(h->body, &h->sTouch);
    b2Joint_SetMaxMotorTorque(h->joint, h->maxTorque);
    set_speed(h);
    fx16 s = h->facing == 0 ? 1 : -1;
    h->sReach = sensor_box(h->body, 0x1800, 0x3000, s * 0x8800, -0x9000, 0x10, 8);
    h->sNear = sensor_box(h->body, 0x5800, 0x7000, s * 0xc800, -0x9000, 0x10, 8);
    h->sTouch = sensor_box(h->body, 0x3000, 0x3000, s * 0x10000, -0x1c000, 0x10, 0x180);
    b2Body_SetMassFromShapes(h->body);
}

/* 0x42cb80: rebuild body polygon, head and wheel blended between two
   poses (t = 0..64) */
static void pose(Himawari *h, SimPart *p, int a, int b, int t)
{
    if (t > 64) t = 64;
    if (t < 0) t = 0;
    int32_t m = mirrored(p) ? -1 : 1;
    int32_t pt[7][2];
    for (int k = 0; k < 7; k++) {
        pt[k][0] = ((((64 - t) * k_pose[a][2 * k]) >> 6) + ((k_pose[b][2 * k] * t) >> 6)) * m;
        pt[k][1] = (((64 - t) * k_pose[a][2 * k + 1]) >> 6) + ((k_pose[b][2 * k + 1] * t) >> 6);
    }
    kill_shape(h->body, &h->sPoly);
    kill_shape(h->body, &h->sHead);
    kill_shape(h->wheel, &h->sWheel);

    b2ShapeDef d;
    b2PolygonDef_Init(&d);
    d.vertexCount = 5;
    for (int k = 0; k < 5; k++) {
        int slot = mirrored(p) ? 4 - k : k;   /* keep the winding when mirrored */
        d.vertices[slot] = b2V(pt[k][0], pt[k][1]);
    }
    d.friction = 0x3333; d.density = 0x8000; d.restitution = 0x199a;
    d.filter.maskBits = 0xffef; d.filter.categoryBits = 0x450;

    b2ShapeDef c;
    b2CircleDef_Init(&c);
    c.radius = 0xa000;
    c.friction = 0x3333; c.density = 0x8000; c.restitution = 0x199a;
    c.localPosition = b2V(pt[5][0], pt[5][1]);
    c.filter.maskBits = 0xffef; c.filter.categoryBits = 0x410;
    h->sPoly = b2Body_CreateShape(h->body, &d);
    h->sHead = b2Body_CreateShape(h->body, &c);

    b2ShapeDef w;
    b2CircleDef_Init(&w);
    w.radius = 0x4000;
    w.density = 0x20000; w.friction = 0xa0000; w.restitution = 0x199a;
    w.localPosition = b2V(pt[6][0], pt[6][1]);
    w.filter.maskBits = 0xffef; w.filter.categoryBits = 0x10;
    h->sWheel = b2Body_CreateShape(h->wheel, &w);
    b2Body_SetMassFromShapes(h->body);
    b2Body_SetMassFromShapes(h->wheel);
}

/* 0x42f490: facing follows the mirror bit */
static void sync_facing(Himawari *h, SimPart *p)
{
    int want = mirrored(p) ? 0 : 1;
    if (h->facing == want) return;
    h->facing = want;
    sensors(h);
    h->t = 0;
    h->air = 0;
    h->t1720 = 100;
}

/* 0x42f510: walking animation by stamina and mood */
static void walk_anim(Himawari *h, SimPart *p)
{
    static const int a[3][3] = { { 0xf, 0xd, 0xe }, { 9, 7, 8 }, { 0xc, 0xa, 0xb } };
    if (h->energyLv >= 0 && h->energyLv < 3 && h->moodLv >= 0 && h->moodLv < 3)
        anim_set(&p->anim, a[h->energyLv][h->moodLv]);
}

static bool hit_hard(const Himawari *h) { return h->maxImpulse > 0xc0000; }   /* 0x42fa80 */

/* 0x42fe00: falling or a hard hit interrupts most actions */
static bool interrupted(Himawari *h)
{
    if (h->air > 5) { h->poseWant = 1; h->state = HS_AIRBORNE; return true; }
    if (hit_hard(h)) { h->poseWant = 1; h->state = HS_HIT; return true; }
    return false;
}

/* 0x4306a0: the object she is handling went away */
static bool lost_hold(Himawari *h)
{
    if (h->held == h->heldSeen) return false;
    h->state = HS_WALK;
    sensors(h);
    return true;
}

/* 0x42f9f0 / 0x42fa40 / 0x42fa60: sprite of the carried object */
static void carry(Himawari *h, SimPart *p, int type, int anim)
{
    anim_free(&p->anim2);
    h->carryType = type;
    if (type >= 0 && type < PART_COUNT) anim_create(&p->anim2, (int)g_partInfo[type].desc[4], anim);
}
static void carry_anim(SimPart *p, int anim) { anim_set(&p->anim2, anim); }
static void drop_carry(Himawari *h, SimPart *p) { anim_free(&p->anim2); h->carryType = -1; }

static void clear_hold(Himawari *h)
{
    h->held = NULL;
    h->heldSeen = NULL;
}

/* common "back to walking" tail of several states */
static void back_to_walk(Himawari *h)
{
    h->state = HS_WALK;
    h->t = 0;
    h->t16f4 = 0;
    sensors(h);
    clear_hold(h);
    h->targetId = 0;
}

/* put the carried object back into the world in front of her */
static void put_down(Game *g, Himawari *h, SimPart *p)
{
    b2Vec2 at = b2Body_GetPosition(h->body);
    at.y -= 0x20000;
    at.x += h->facing ? -0x10000 : 0x10000;
    game_spawn(g, h->heldType, at.x, at.y, 0, 0);
}

void hima_init(Game *g, SimPart *p)
{
    Himawari *h = &g->hima;
    memset(h, 0, sizeof *h);
    g->haveHima = true;
    h->obj = p;
    h->body = p->phys.bodies[0];
    h->wheel = p->phys.bodies[1];
    h->joint = p->phys.joints[0];
    /* shapes as part_create_physics made them (lists are newest first):
       body: touch, near, reach, head, polygon, feet sensor; wheel: wheel */
    b2Shape *s = h->body ? b2Body_GetShapeList(h->body) : NULL;
    b2Shape **slot[6] = { &h->sTouch, &h->sNear, &h->sReach, &h->sHead, &h->sPoly, &h->sFeet };
    for (int k = 0; k < 6 && s; k++, s = b2Shape_GetNext(s)) *slot[k] = s;
    h->sWheel = h->wheel ? b2Body_GetShapeList(h->wheel) : NULL;
    h->prevPos = b2Body_GetPosition(h->body);
    h->pos = h->prevPos;
    h->prevAng = b2Body_GetAngle(h->body);
    h->animOn = 1;
    h->heldType = NONE_TYPE;
    h->carryType = -1;
    h->handFree = 1;
    h->t16f4 = 500;
    h->t174c = 500;
    h->mood = g->mood0;
    h->energy = g->energy0;
    h->pose = 1;
    h->poseWant = 1;
    h->state = HS_WALK;
    h->facing = mirrored(p) ? 0 : 1;
    motor(h);
    h->butterflyDir = h->facing;
    h->upright = 1;
    /* sprite: set 0, idle face by mood (task fn 0x42c150) */
    anim_create(&p->anim, 0, 1);
    anim_set(&p->anim, h->moodLv == 0 ? 0x22 : h->moodLv == 1 ? 1 : 0x21);
}

/* 0x42bec0: 32-frame motion history used to detect being stuck */
static void history(Himawari *h, b2Vec2 pos, fx16 ang, b2Vec2 dv)
{
    int32_t *e = h->ring[h->idx];
    h->pos = pos;
    e[0] = pos.x - h->prevPos.x;
    e[1] = pos.y - h->prevPos.y;
    e[2] = ang - h->prevAng;
    e[3] = dv.x;
    e[4] = dv.y;
    h->sumAbsPos.x += game_abs(e[0]); h->sumAbsPos.y += game_abs(e[1]);
    h->sumAbsAng += game_abs(e[2]);
    h->sumAbsVel.x += game_abs(e[3]); h->sumAbsVel.y += game_abs(e[4]);
    h->sumPos.x += e[0]; h->sumPos.y += e[1];
    h->sumAng += e[2];
    h->sumVel.x += e[3]; h->sumVel.y += e[4];
    h->idx = (h->idx + 1) & 31;
    e = h->ring[h->idx];               /* the oldest entry leaves the sums */
    h->sumAbsPos.x -= game_abs(e[0]); h->sumAbsPos.y -= game_abs(e[1]);
    h->sumAbsAng -= game_abs(e[2]);
    h->sumAbsVel.x -= game_abs(e[3]); h->sumAbsVel.y -= game_abs(e[4]);
    h->sumPos.x -= e[0]; h->sumPos.y -= e[1];
    h->sumAng -= e[2];
    h->sumVel.x -= e[3]; h->sumVel.y -= e[4];
    h->avgPos = b2V(h->sumPos.x >> 5, h->sumPos.y >> 5);
    h->avgAng = h->sumAng >> 5;
    h->avgVel = b2V(h->sumVel.x >> 5, h->sumVel.y >> 5);
    h->prevPos = pos;
    h->prevAng = ang;
}

static void walk(Game *g, Himawari *h, SimPart *p)
{
    if (h->state == HS_WALK) {
        h->land = 0;
        h->t = 0;
        h->pushT = 0;
        h->t1720 = 100;
        sensors(h);
        h->upright = 1;
        b2Body_ApplyTorque(h->wheel, h->facing == 0 ? h->motorSpeed : -h->motorSpeed);
        h->pose = 1;
        h->poseWant = 1;
        h->state = HS_WALK + 1;
    }
    motor(h);
    bool plain = true;
    if (h->butterfly == 1) {                 /* chasing a butterfly */
        h->tilt = 0;
        h->poseWant = 3;
        plain = false;
        h->t175c = 0;
    } else if (h->t175c <= 10) {
        plain = false;
    }
    if (h->pushBox == 1 && h->butterfly != 1 && h->air < 2) {   /* pushing a box */
        h->t1720 = 0;
        h->poseWant = 4;
        h->tilt = 0;
        plain = false;
        h->pushT += 8;
        pose(h, p, 0, 4, h->pushT);
    } else if (h->t1720 > 3) {
        h->pushT = 0;
        h->tilt = 0;
    } else {
        plain = false;
    }
    if (plain) h->poseWant = 1;

    /* the butterfly went behind her: turn round */
    if (h->pose == 3 && h->facing != h->butterflyDir && (h->t177c > 20 || h->t17ac <= 1)) {
        p->flags ^= 1u;
        h->t177c = 0;
    }
    h->t177c++;
    /* stuck (no progress for a while): turn round */
    if ((h->pose == 1 || h->pose == 2 || h->pose == 0 || h->pose == 4) &&
        h->t > 30 && h->t177c > 20 &&
        game_abs(h->avgVel.x) < 0x51f && game_abs(h->avgVel.y) < 0x8f5c &&
        game_abs(h->avgAng) < 0xa4 &&
        game_len2(b2Body_GetLinearVelocity(h->body)) < 0x640000) {
        p->flags ^= 1u;
        h->poseWant = 1;
    }
    sync_facing(h, p);
    if (h->air > 2) { h->poseWant = 1; h->state = HS_AIRBORNE; }
    if (h->slip) { h->poseWant = 1; h->state = HS_SLIP; h->slipDir = h->slip; }
    if (hit_hard(h)) { h->poseWant = 1; h->state = HS_HIT; }
    if (h->poseWant != h->pose) {
        h->pose = h->poseWant;
        if (h->pose == 1) pose(h, p, 0, 0, 0);
        else if (h->pose == 3) anim_set(&p->anim, 0x1a);
        else if (h->pose == 4) anim_set(&p->anim, 0x18);
    }
    if (h->pose == 1) walk_anim(h, p);
    if (h->air == 0) {                     /* footsteps (0x42d886): slower when tired */
        int every = 20;
        if (h->pose != 4 && h->pose != 3)
            every = h->energyLv == 0 ? 27 : h->energyLv == 1 ? 15 : h->energyLv == 2 ? 12 : 20;
        if (++h->seCount >= every) { h->seCount = 0; game_sound(g, SE_STEP); }
    }
    add_energy(h, -1);
    if (h->mood == 0 || h->energy == 0) { h->poseWant = 1; h->state = HS_COLLAPSE; }
    if (h->state != HS_WALK + 1) pose(h, p, 0, 0, 0);
}

void hima_frame(Game *g, SimPart *p)
{
    Himawari *h = &g->hima;
    if (h->obj != p) { anim_advance(&p->anim, ANIM_DT); return; }
    if (h->animOn) {
        anim_advance(&p->anim, ANIM_DT);
        if (p->anim2.on) anim_advance(&p->anim2, ANIM_DT);
    }
    h->grabNow = 0;
    switch (h->state) {
    case HS_WALK: case HS_WALK + 1:
        walk(g, h, p);
        break;

    case HS_AIRBORNE:                             /* airborne */
        h->tilt = 0;
        h->t = 0;
        h->land = 0;
        b2Joint_SetMotorSpeed(h->joint, 0);
        h->state = HS_AIRBORNE + 1;
        h->animOn = 0;
        walk_anim(h, p);
        /* fall through */
    case HS_AIRBORNE + 1:
        if (h->air < 2) h->land++; else h->land = 0;
        if (h->land > 2) { h->land = 0; h->t = 0; h->animOn = 1; h->state = HS_WALK; }
        if (hit_hard(h)) {
            h->land = 0; h->t = 0; h->animOn = 1; h->poseWant = 1; h->state = HS_HIT;
        }
        break;

    case HS_SLIP:                             /* slipping on a hazard */
        h->tilt = 0;
        b2Joint_SetMotorSpeed(h->joint, 0);
        h->state = HS_SLIP + 1;
        h->t = 0;
        anim_set(&p->anim, 0x1f);
        game_sound(g, SE_SLIP);                     /* 0x42dab5 */
        /* fall through */
    case HS_SLIP + 1:
        if (!anim_playing(&p->anim, 0x1f)) {
            game_count(g, GC_SLIP);
            h->state = HS_SLIP + 2;
            if (h->slipDir == 1) { p->flags |= 1u; h->facing = 0; }
            if (h->slipDir == 2) { p->flags &= ~1u; h->facing = 1; }
            motor(h);
            anim_set(&p->anim, 0x20);
        }
        break;
    case HS_SLIP + 2:
        if (h->air == 0 && ++h->seCount >= 12) { h->seCount = 0; game_sound(g, SE_STEP); }   /* 0x42db9e */
        if (hit_hard(h)) { h->poseWant = 1; h->state = HS_HIT; break; }
        if (h->t >= 60) { h->state = HS_WALK; h->t = 0; sensors(h); }
        break;

    case HS_STAND:
        h->tilt = 0;
        anim_set(&p->anim, 6);
        h->upright = 0;
        break;

    case HS_BANANA:                             /* stepped on a banana */
        anim_set(&p->anim, 0x10);
        h->tilt = 0;
        b2Body_ApplyImpulse(h->body, b2V(0, -0x30000), b2Body_GetWorldCenter(h->body));
        b2Joint_SetMotorSpeed(h->joint, 0);
        h->state = HS_BANANA + 1;
        h->t = 0;
        game_sound(g, SE_BANANA);                   /* 0x42dc90 */
        /* fall through */
    case HS_BANANA + 1:
        if (h->t >= 0 && h->t < 7) pose(h, p, 0, 1, h->t << 4);
        if (h->t >= 7 && h->t < 32) pose(h, p, 0, 2, (h->t - 7) * 7);
        if (h->t >= 35 && h->t < 57) pose(h, p, 2, 3, (h->t - 35) * 5);
        if (h->t >= 57 && h->t < 87) pose(h, p, 3, 0, (h->t - 57) * 8);
        if (!anim_playing(&p->anim, 0x10)) anim_set(&p->anim, 0x11);
        if (!anim_playing(&p->anim, 0x11)) {
            h->state = HS_WALK;
            h->t = 0;
            sensors(h);
            pose(h, p, 0, 0, 0);
            add_mood(h, -500);
        }
        break;

    case HS_NOTICE:                             /* noticed something */
        pose(h, p, 0, 0, 0);
        h->tilt = 0;
        b2Joint_SetMotorSpeed(h->joint, 0);
        h->state = HS_NOTICE + 1;
        h->t = 0;
        anim_set(&p->anim, 0x15);
        h->seCount = 0;
        /* fall through */
    case HS_NOTICE + 1:
        if (++h->seCount == 9) game_sound(g, SE_NOTICE);   /* 0x42de66 */
        if (interrupted(h)) { h->nextState = 0; break; }
        if (!anim_playing(&p->anim, 0x15)) { h->state = h->nextState; h->nextState = 0; }
        break;

    case HS_HIT:                             /* hit */
        pose(h, p, 0, 0, 0);
        h->tilt = 0;
        b2Joint_SetMotorSpeed(h->joint, 0);
        h->state = HS_HIT + 1;
        h->t = 0;
        anim_set(&p->anim, 0x14);
        game_sound(g, SE_HIT);                      /* 0x42df10 */
        /* fall through */
    case HS_HIT + 1:
        if (!anim_playing(&p->anim, 0x14)) {
            h->state = HS_WALK;
            h->t = 0;
            sensors(h);
            add_mood(h, -250);
        }
        break;

    case HS_KICK:                             /* kick */
        clear_hold(h);
        h->tilt = 0;
        h->state = HS_KICK + 1;
        h->t = 0;
        anim_set(&p->anim, 0x16);
        /* fall through */
    case HS_KICK + 1:
        if (interrupted(h)) { h->t = 0; h->t16f4 = 0; h->targetId = 0; break; }
        if (h->t == 7) h->state = HS_KICK + 2;
        break;
    case HS_KICK + 2:
        if (interrupted(h)) { h->t = 0; h->t16f4 = 0; h->targetId = 0; clear_hold(h); break; }
        if (h->t == 8 && h->held) {
            b2Vec2 imp = b2V(h->facing ? -0xa0000 : 0xa0000, -0x30000);
            b2Vec2 at = b2Body_GetWorldCenter(h->held);
            at.y += 0x1000;
            b2Body_ApplyImpulse(h->held, imp, at);
            clear_hold(h);
            game_sound(g, SE_KICK);                 /* 0x42e0c4 */
        }
        if (!anim_playing(&p->anim, 0x16)) back_to_walk(h);
        break;

    case HS_REACH:                             /* reach for an object */
        clear_hold(h);
        if (interrupted(h)) break;
        h->tilt = 0;
        kill_shape(h->body, &h->sHand);
        {
            b2ShapeDef d;
            b2PolygonDef_Init(&d);
            b2PolygonDef_SetAsOrientedBox(&d, 0x8000, 0x8000,
                                          b2V(h->facing == 0 ? 0xe000 : -0xe000, -0x3a000), 0);
            d.isSensor = true;
            d.filter.maskBits = 0xffef;
            d.filter.categoryBits = 0x10;
            h->sHand = b2Body_CreateShape(h->body, &d);
        }
        h->handFree = 1;
        h->state = HS_REACH + 1;
        break;
    case HS_REACH + 1:
        kill_shape(h->body, &h->sHand);
        if (interrupted(h)) {
            clear_hold(h); h->t = 0; h->targetId = 0; h->t174c = 0;
            break;
        }
        if (h->handFree == 1 && h->held) {
            h->state = HS_REACH + 2;
            anim_set(&p->anim, 0x12);
            h->t = 0;
        } else {
            back_to_walk(h);
            h->t174c = 0;
        }
        break;
    case HS_REACH + 2:                             /* lift it, hold it up, throw */
        if (interrupted(h) || lost_hold(h)) {
            if (h->carryType >= 0) {
                b2Vec2 at = b2Body_GetPosition(h->body);
                at.y -= 0x20000;
                at.x += h->facing ? -0x10000 : 0x10000;
                uint32_t fl = (h->heldType == PT_DART || h->heldType == PT_PAPERPLANE) ? (p->flags & 1u) : 0;
                game_spawn(g, h->heldType, at.x, at.y, 0, fl);
                drop_carry(h, p);
            }
            h->t = 0; h->t16f4 = 0; clear_hold(h); h->targetId = 0;
            break;
        }
        if (h->t == 11) { h->grabNow = 1; h->heldSeen = NULL; }
        if (h->t == 12) {
            SimPart *o = sim_part_of_body(g->sim, h->held);
            h->heldType = o ? (int32_t)o->obj.type : NONE_TYPE;
            game_kill(o);
            clear_hold(h);
            carry(h, p, h->heldType, 2);
        }
        if (!anim_playing(&p->anim, 0x12)) { anim_set(&p->anim, 0x13); carry_anim(p, 3); }
        if (h->t == 40) {
            b2Vec2 at = b2Body_GetPosition(h->body);
            at.y -= 0x3a000;
            fx16 ix = 0x50000, iy = h->heldType == PT_PAPERPLANE ? -0x50000 : -0x70000;
            if (h->facing) { at.x -= 0x10000; ix = -ix; } else at.x += 0x10000;
            bool aimed = h->heldType == PT_DART || h->heldType == PT_PAPERPLANE;
            SimPart *n = game_spawn(g, h->heldType, at.x, at.y, 0, aimed ? (p->flags & 1u) : 0);
            if (n && n->phys.nbodies > 0 && n->phys.bodies[0]) {
                b2Body *nb = n->phys.bodies[0];
                b2Vec2 c = b2Body_GetWorldCenter(nb);
                c.y += aimed ? 0 : 0x2000;
                b2Body_ApplyImpulse(nb, b2V(ix, iy), c);
            }
            drop_carry(h, p);
            game_sound(g, SE_THROW);                /* 0x42e6f1 */
            h->heldType = NONE_TYPE;
        }
        if (!anim_playing(&p->anim, 0x13)) back_to_walk(h);
        break;

    case HS_SWITCH:                             /* press a switch */
        pose(h, p, 0, 0, 0);
        h->tilt = 0;
        b2Joint_SetMotorSpeed(h->joint, 0);
        h->state = HS_SWITCH + 1;
        h->t = 0;
        anim_set(&p->anim, 0x19);
        /* fall through */
    case HS_SWITCH + 1:
        if (interrupted(h)) { h->t = 0; break; }
        if (h->t == 18) {
            kill_shape(h->body, &h->sSwitch);
            b2ShapeDef d;
            b2PolygonDef_Init(&d);
            b2PolygonDef_SetAsOrientedBox(&d, 0x4800, 0x4800,
                                          b2V(h->facing == 0 ? 0x10000 : -0x10000, -0x1c000), 0);
            d.isSensor = true;
            d.filter.maskBits = 0x80;
            d.filter.categoryBits = 1;
            h->sSwitch = b2Body_CreateShape(h->body, &d);
            h->state = HS_SWITCH + 2;
        }
        break;
    case HS_SWITCH + 2:
        kill_shape(h->body, &h->sSwitch);
        h->state = HS_SWITCH + 3;
        /* fall through */
    case HS_SWITCH + 3:
        if (interrupted(h)) { h->t = 0; break; }
        if (!anim_playing(&p->anim, 0x19)) { h->state = HS_WALK; h->t = 0; sensors(h); }
        break;

    case HS_EAT:                             /* eat */
        clear_hold(h);
        if (interrupted(h)) { h->t = 0; h->targetId = 0; h->t174c = 0; break; }
        h->tilt = 0;
        b2Joint_SetMotorSpeed(h->joint, 0);
        h->state = HS_EAT + 1;
        break;
    case HS_EAT + 1:
        if (interrupted(h)) { h->t = 0; h->targetId = 0; h->t174c = 0; clear_hold(h); break; }
        if (h->held) {
            h->state = HS_EAT + 2;
            anim_set(&p->anim, 0x12);
            h->t = 0;
        } else {
            back_to_walk(h);
            h->t174c = 0;
        }
        break;
    case HS_EAT + 2:
        if (interrupted(h) || lost_hold(h)) {
            if (h->carryType >= 0 && h->heldType != NONE_TYPE) {
                drop_carry(h, p);
                put_down(g, h, p);
            }
            h->heldType = NONE_TYPE; h->t = 0; h->t174c = 0; clear_hold(h); h->targetId = 0;
            break;
        }
        if (p->anim.cur == 0x12 && h->t == 11) { h->grabNow = 1; h->heldSeen = NULL; }
        if (p->anim.cur == 0x12 && h->t == 12) {
            SimPart *o = sim_part_of_body(g->sim, h->held);
            h->heldType = o ? (int32_t)o->obj.type : NONE_TYPE;
            carry(h, p, h->heldType, 2);
            game_kill(o);
            clear_hold(h);
        }
        if (!anim_playing(&p->anim, 0x12)) { anim_set(&p->anim, 0x17); carry_anim(p, 4); h->t = 0; }
        if (p->anim.cur == 0x17 && h->t == 8) {
            switch (h->heldType) {
            case PT_CAKE: add_energy(h, 500); add_mood(h, 500); game_count(g, GC_EAT_CAKE); break;
            case PT_CANDY: add_mood(h, 500); game_count(g, GC_EAT_CANDY); break;
            case PT_RICEBALL: add_energy(h, 500); game_count(g, GC_EAT_RICEBALL); break;
            default: break;
            }
            h->heldType = NONE_TYPE;
            drop_carry(h, p);
            game_sound(g, SE_EAT);                  /* 0x42ecec */
        }
        if (!anim_playing(&p->anim, 0x17)) back_to_walk(h);
        break;

    case HS_HOLD:                             /* hold it up */
        clear_hold(h);
        if (interrupted(h)) { h->t = 0; h->targetId = 0; h->t174c = 0; break; }
        h->tilt = 0;
        b2Joint_SetMotorSpeed(h->joint, 0);
        h->state = HS_HOLD + 1;
        break;
    case HS_HOLD + 1:
        if (interrupted(h)) { h->t = 0; h->targetId = 0; h->t174c = 0; clear_hold(h); break; }
        if (h->held) {
            h->state = HS_HOLD + 2;
            anim_set(&p->anim, 0x12);
            h->t = 0;
        } else {
            back_to_walk(h);
            h->t174c = 0;
        }
        break;
    case HS_HOLD + 2:
        if (interrupted(h) || lost_hold(h)) {
            if (h->carryType >= 0) { drop_carry(h, p); put_down(g, h, p); }
            h->heldType = NONE_TYPE; h->t = 0; h->t174c = 0; clear_hold(h); h->targetId = 0;
            break;
        }
        if (h->t == 11) { h->grabNow = 1; h->heldSeen = NULL; }
        if (h->t == 12) {
            SimPart *o = sim_part_of_body(g->sim, h->held);
            h->heldType = o ? (int32_t)o->obj.type : NONE_TYPE;
            carry(h, p, h->heldType, 2);
            game_kill(o);
            clear_hold(h);
        }
        if (!anim_playing(&p->anim, 0x12)) { anim_set(&p->anim, 0x1d); carry_anim(p, 5); }
        if (h->t == 30) game_sound(g, SE_HOLD_UP); /* 0x42f00c */
        if (h->t >= 49) {
            drop_carry(h, p);
            back_to_walk(h);
            h->heldType = NONE_TYPE;
            game_count(g, GC_THROW);
        }
        break;

    case HS_RIDE:                             /* ride Fuji-2 */
        h->tilt = 0;
        b2Joint_SetMotorSpeed(h->joint, 0);
        h->state = HS_RIDE + 1;
        anim_set(&p->anim, 0x1e);
        h->t = 0;
        /* fall through */
    case HS_RIDE + 1:
        if (interrupted(h)) { pose(h, p, 0, 0, 0); h->t = 0; break; }
        pose(h, p, 0, 6, h->t << 3);
        if (h->t > 42) {
            game_count(g, GC_FUJI2_RIDE);
            add_mood(h, 250);
            h->t = 0;
            h->state = HS_RIDE + 2;
        }
        break;
    case HS_RIDE + 2:
        if (interrupted(h)) {
            pose(h, p, 0, 0, 0);
            h->t = 0;
            p->flags ^= 1u;
            sync_facing(h, p);
            break;
        }
        pose(h, p, 6, 0, h->t << 3);
        if (!anim_playing(&p->anim, 0x1e)) {
            pose(h, p, 0, 0, 0);
            p->flags ^= 1u;
            h->poseWant = 1;
            h->state = HS_WALK;
            h->t = 0;
            sync_facing(h, p);
        }
        break;

    case HS_COLLAPSE:                             /* collapse */
        game_count(g, GC_COLLAPSE);
        pose(h, p, 0, 0, 0);
        h->tilt = 0;
        b2Joint_SetMotorSpeed(h->joint, 0);
        h->state = HS_COLLAPSE + 1;
        h->t = 0;
        pose(h, p, 5, 5, 0);
        anim_set(&p->anim, 0x1b);
        h->seCount = 0;
        /* fall through */
    case HS_COLLAPSE + 1:
        if (++h->seCount >= 28) { h->seCount = 14; game_sound(g, SE_COLLAPSE); }   /* 0x42f2d3 */
        if (!anim_playing(&p->anim, 0x1b)) anim_set(&p->anim, 0x1c);
        break;

    default:
        break;
    }

    h->t17ac++;
    h->t++;
    h->air++;
    h->t16f4++;
    h->t174c++;
    h->t1720++;
    h->t175c++;
    if (h->upright) {
        fx16 a = b2Body_GetAngle(h->body);
        fx16 e = h->facing == 0 ? a - h->tilt : a + h->tilt;
        b2Body_SetAngularVelocity(h->body, (fx16)((uint32_t)(-e) * 24u));
    }
    b2Vec2 v = b2Body_GetLinearVelocity(h->body);
    b2Vec2 dv = b2V(v.x - h->groundVel.x, v.y - h->groundVel.y);
    history(h, b2Body_GetPosition(h->body), b2Body_GetAngle(h->body), dv);
    h->groundVelPrev = h->groundVel;
    h->groundVel = b2V(0, 0);
    h->maxImpulse = 0;
    h->butterfly = 0;
    h->pushBox = 0;
    h->slip = 0;
}

/* ---------------- contact handlers ---------------- */

/* 0x42fe50: walking with the wheel on the ground */
static bool grounded(const Himawari *h)
{
    return (h->state & 0xff00) == HS_WALK && h->air <= 2;
}

/* 0x42fd70: the other body is slow, relative to what she stands on */
static bool slow_contact(const Himawari *h, b2Shape *other, fx16 s)
{
    b2Vec2 v = b2Body_GetLinearVelocity(b2Shape_GetBody(other));
    if (game_len2(v) > 0x640000) return false;
    b2Vec2 d = b2V(v.x - h->groundVelPrev.x, v.y - h->groundVelPrev.y);
    return game_mul(s, s) >= game_len2(d);
}

/* 0x42fd30: an object she has not just dealt with */
static bool fresh(const Himawari *h, uint16_t id)
{
    if (h->t174c < 35) return false;
    if (id != h->lastId) return true;
    return h->t16f4 > 45;
}

/* 0x40f5c0: the hazard shape of Geotail, balloons, bombs, big balloons */
static bool hazard(const SimPart *o, const b2Shape *s)
{
    switch (o->obj.type) {
    case PT_GEOTAIL: return o->shape[0] == s;
    case PT_BALLOON: return o->shape[2] == s;
    case PT_BOMB: return o->shape[3] == s;
    case PT_BIGBALLOON: return o->shape[2] == s;
    default: return false;
    }
}

void hima_persist(Game *g, SimPart *p, const b2ContactPoint *c)
{
    Himawari *h = &g->hima;
    if (h->obj != p) return;
    b2Shape *mine = c->shape1, *other = c->shape2;
    SimPart *o = game_part_of_shape(g, other);
    if (h->mood == 0 || h->energy == 0) return;

    if (mine == h->sWheel && !b2Shape_IsSensor(other)) {
        h->groundVel = b2Body_GetLinearVelocity(b2Shape_GetBody(other));
        h->air = 0;
    }
    if (!o) return;   /* the ground body has no part (the exe never meets it) */
    if (mine == h->sPoly && hazard(o, other)) {
        fx16 mx = b2Body_GetWorldCenter(b2Shape_GetBody(mine)).x;
        fx16 ox = b2Body_GetWorldCenter(b2Shape_GetBody(other)).x;
        h->slip = mx > ox ? 1 : 2;
    }
    if (o->obj.type == PT_JACKBOX && mine == h->sHead && o->shape[4] == other) {
        fx16 mx = b2Body_GetWorldCenter(b2Shape_GetBody(mine)).x;
        fx16 ox = b2Body_GetWorldCenter(b2Shape_GetBody(other)).x;
        if (mx > ox) { if (!(p->flags & 1u)) h->slip = 1; }
        else if (p->flags & 1u) h->slip = 2;
    }
    if (mine == h->sFeet && (grounded(h) || (h->state & 0xff00) == HS_SLIP) &&
        o->obj.type == PT_BANANA && slow_contact(h, other, 0x30000)) {
        if (BANANA_STATE(o) == 0) BANANA_STATE(o) = 1;           /* banana +0x80: drop its shapes */
        b2Body *bb = b2Shape_GetBody(other);
        b2Vec2 imp;
        if (h->facing) { imp = b2V(-0x80000, -0x80000); b2Body_ApplyTorque(bb, 0x60000); }
        else { imp = b2V(0x80000, -0x80000); b2Body_ApplyTorque(bb, -0x60000); }
        b2Body_ApplyImpulse(bb, imp, b2Body_GetWorldCenter(bb));
        h->state = HS_BANANA;
    }
    if (mine == h->sReach) {
        if (fresh(h, o->id) && grounded(h)) {
            uint32_t df = game_desc_flags((int)o->obj.type);
            if (df & 4) {                          /* kick it or pick it up */
                if (slow_contact(h, other, 0x4ccd)) {
                    if (h->moodLv == 0) h->nextState = HS_KICK;
                    else if (h->moodLv <= 2) h->nextState = HS_REACH;
                    h->targetId = o->id;
                    h->lastId = o->id;
                    h->state = HS_NOTICE;
                }
            } else if (df & 8) {                   /* food */
                if (slow_contact(h, other, 0x4ccd)) {
                    if (h->energyLv == 2) h->nextState = HS_REACH;
                    else if (h->energyLv == 1) h->nextState = h->moodLv == 0 ? HS_KICK : HS_EAT;
                    else if (h->energyLv == 0) h->nextState = HS_EAT;
                    h->targetId = o->id;
                    h->lastId = o->id;
                    h->state = HS_NOTICE;
                }
            } else if (df & 0x10) {
                if (slow_contact(h, other, 0x4ccd)) {
                    h->nextState = HS_HOLD;
                    h->targetId = o->id;
                    h->lastId = o->id;
                    h->state = HS_NOTICE;
                }
            } else if ((df & 0x20) && o->obj.type == PT_FUJI2 && FUJI_STATE(o) == 0 &&
                       slow_contact(h, other, 0x4ccd)) {
                h->lastId = o->id;
                h->state = HS_RIDE;
                FUJI_BOARDING(o) = (FUJI_BOARDING(o) & ~0xffff) | 1;   /* word +0xa8 */
            }
        }
        if (h->state == HS_KICK + 2) { h->held = o->phys.bodies[0]; h->heldSeen = o->phys.bodies[0]; }
        if ((h->state == HS_REACH + 1 || h->state == HS_EAT + 1 || h->state == HS_HOLD + 1) && h->targetId == o->id) {
            h->held = o->phys.bodies[0];
            h->heldSeen = o->phys.bodies[0];
        }
    }
    if (mine == h->sNear && h->grabNow && h->targetId == o->id) h->heldSeen = o->phys.bodies[0];
    if (mine == h->sHand && h->state == HS_REACH + 1 && !b2Shape_IsSensor(other)) h->handFree = 0;
    if (mine == h->sTouch && grounded(h)) {
        switch (o->obj.type) {
        case PT_FAN: if (FAN_JUST_SWITCHED(o) == 0) { h->lastId = o->id; h->state = HS_SWITCH; } break;
        case PT_FLASHLIGHT: if (FLASH_ON(o) == 0) { h->lastId = o->id; h->state = HS_SWITCH; } break;
        case PT_CATAPULT: if (CATAPULT_FIRED(o) == 0) { h->lastId = o->id; h->state = HS_SWITCH; } break;
        case PT_SCISSORS: case PT_JACKBOX: case PT_PUNCHER:
            if (o->b73 == 0) { h->lastId = o->id; h->state = HS_SWITCH; } break;
        case PT_BUBBLEMACHINE: if (BUBBLER_PRESSED(o) == 0) { h->lastId = o->id; h->state = HS_SWITCH; } break;
        case PT_BOX: if (slow_contact(h, other, 0x30000)) h->pushBox = 1; break;
        default: break;
        }
    }
    if (mine == h->sPoly && grounded(h) && o->obj.type == PT_BUTTERFLY && o->shape[0] == other) {
        h->butterfly = 1;
        fx16 mx = b2Body_GetWorldCenter(b2Shape_GetBody(mine)).x;
        fx16 ox = b2Body_GetWorldCenter(b2Shape_GetBody(other)).x;
        h->butterflyDir = mx < ox ? 0 : 1;
    }
}

void hima_result(Game *g, SimPart *p, const b2ContactResult *r)
{
    Himawari *h = &g->hima;
    if (h->obj != p) return;
    if (r->normalImpulse > h->maxImpulse) h->maxImpulse = r->normalImpulse;
}
