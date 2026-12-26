/* parts.c - part creation entry points; the per-type creation code is
 * generated into parts_gen.c (see tools/re/parts/gen_parts.py and
 * docs/PARTS.md). */
#include <string.h>
#include <math.h>
#include "parts_internal.h"

int16_t g_partSinCos[4096][2];

/* The exe keeps a 4096-entry (sin, cos) s16 table at 0x4769e0, indexed by
   (u16 angle >> 4). Every entry equals round(sin|cos(2*pi*i/4096) * 4096)
   (checked against the exe: 0 mismatches), so we rebuild it here. */
void part_tables_init(void)
{
    static bool done;
    int i;
    if (done) return;
    for (i = 0; i < 4096; i++) {
        double t = 2.0 * 3.14159265358979323846 * i / 4096.0;
        g_partSinCos[i][0] = (int16_t)lround(sin(t) * 4096.0);
        g_partSinCos[i][1] = (int16_t)lround(cos(t) * 4096.0);
    }
    done = true;
}

/* Himawari's walking motor (exe 0x42fc00, also repeated by 0x42f640).
 * The create callback of part 0 calls it right after building the body, and
 * the game calls it again whenever the walking state changes. It picks a
 * (max torque, speed) pair from game state and applies it to the wheel
 * joint through b2RevoluteJoint::SetMaxMotorTorque / SetMotorSpeed:
 *   mode == 4:  level 0: (2.5, 2)    level 1: (10, 4.5)   else: (15, 7)
 *   otherwise:  level 0: (2.5, 5)    level 1: (5, 7.5)    else: (7.5, 10)
 *   (flags & 0xff00) == 0xe00 overrides both with (9.5, 17.5)
 * The speed is negated when `reverse` is set (global 0x4b1718; at creation
 * it is the inverse of the part's mirror bit). */
void part_himawari_set_motor(b2Joint *j, int mode, int level, uint32_t flags, bool reverse)
{
    fx16 torque, speed;
    if (mode == 4) {
        if (level == 0)      { torque = 0x28000; speed = 0x20000; }
        else if (level == 1) { torque = 0xa0000; speed = 0x48000; }
        else                 { torque = 0xf0000; speed = 0x70000; }
    } else {
        if (level == 0)      { torque = 0x28000; speed = 0x50000; }
        else if (level == 1) { torque = 0x50000; speed = 0x78000; }
        else                 { torque = 0x78000; speed = 0xa0000; }
    }
    if ((flags & 0xff00u) == 0xe00u) { torque = 0x98000; speed = 0x118000; }
    b2Joint_SetMaxMotorTorque(j, torque);
    b2Joint_SetMotorSpeed(j, reverse ? -speed : speed);
}

bool part_create_physics(b2World *w, int type, int32_t x, int32_t y,
                         uint16_t angle, uint32_t param, uint32_t flags,
                         void *userData, PartPhys *out)
{
    PartCtx c;
    memset(out, 0, sizeof *out);
    if (type < 0 || type >= PART_COUNT || !w) return false;
    part_tables_init();
    memset(&c, 0, sizeof c);
    c.w = w; c.x = x; c.y = y; c.a = angle; c.p = param;
    c.m = (int)(flags & 1);   /* only the mirror bit changes creation */
    c.ud = userData;
    g_partCreate[type](&c);
    if (type == PT_HIMAWARI && c.nj > 0 && c.J[0]) {
        /* the create callback ends by setting the walking motor; with the
           game state at stage start (mode 0, level 0, no special flags) and
           facing taken from the mirror bit. Golden stage traces show
           (2.5, -5) for unmirrored and (2.5, +5) for mirrored starts. */
        part_himawari_set_motor(c.J[0], 0, 0, 0, !c.m);
    }
    out->nbodies = c.nb;
    out->njoints = c.nj;
    memcpy(out->bodies, c.B, sizeof c.B);
    memcpy(out->joints, c.J, sizeof c.J);
    return c.nb > 0;
}

void part_destroy_physics(b2World *w, PartPhys *pp)
{
    int i;
    /* joints first (b2World_DestroyBody would also take them down) */
    for (i = 0; i < pp->njoints; i++)
        if (pp->joints[i]) b2World_DestroyJoint(w, pp->joints[i]);
    for (i = 0; i < pp->nbodies; i++)
        if (pp->bodies[i]) b2World_DestroyBody(w, pp->bodies[i]);
    memset(pp, 0, sizeof *pp);
}
