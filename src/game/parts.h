/*
 * parts.h - the 80 Coropata part types ("parts"): static info + the
 * physics bodies each one creates, ported from the per-part create
 * callbacks in coropata.exe (descriptor table at 0x49a4f8, stride 0x2c;
 * descriptor[0] = task fn, which installs obj+0x5c = create(obj,x,y,ang,param)).
 */
#ifndef CORO_PARTS_H
#define CORO_PARTS_H

#include <stdint.h>
#include <stdbool.h>
#include "../b2/b2.h"

#define PART_COUNT 80
#define PART_MAX_BODIES 8
#define PART_MAX_JOINTS 8

typedef enum PartType {
    PT_HIMAWARI = 0, PT_BANANA, PT_FAN, PT_MAGNET, PT_CANNONBALL, PT_BUTTERFLY,
    PT_BOX, PT_CAKE, PT_RADISH, PT_CANDY, PT_RICEBALL, PT_ASPHALT, PT_ARROW,
    PT_FUJI2, PT_WOODBOARD, PT_GREENBOARD, PT_LOG, PT_BASEBALL, PT_BASKETBALL,
    PT_BEACHBALL, PT_SEESAW, PT_GEOTAIL, PT_BALLOON, PT_DART, PT_CART,
    PT_FLASHLIGHT, PT_MIRROR, PT_DISCOBALL, PT_LENS, PT_CANDLE, PT_BOMB,
    PT_IRONBOARD, PT_HOTAIRBALLOON, PT_ROCKET, PT_PAPERPLANE, PT_HAMMER,
    PT_BRIDGE, PT_POLE, PT_CROSS, PT_CATAPULT, PT_SPRING, PT_EGG, PT_BUCKET,
    PT_BASKET, PT_CONCRETEWALL, PT_LINOLEUM, PT_TATAMI, PT_IRONBALL, PT_MOMO,
    PT_TSUBASA, PT_KIRARI, PT_NOZOMI, PT_HARUKA, PT_HINOTORI, PT_PIN,
    PT_SCISSORS, PT_JACKBOX, PT_PUNCHER, PT_UNSTABLEFLOOR, PT_BOARDSTRING,
    PT_BIGBALLOON, PT_BUBBLE, PT_BUBBLEMACHINE, PT_STARMARKER, PT_LOWTABLE,
    PT_SPINBOARD, PT_GUARDRAIL, PT_TELPOLE, PT_COLUMN, PT_WATERMELON, PT_PEN,
    PT_INVITATION, PT_BUNNY, PT_SAND, PT_WALL, PT_TSUBASA2, PT_SWIMTOP_W,
    PT_SWIMBOT_W, PT_SWIMTOP_B, PT_SWIMBOT_B
} PartType;

/* What kind of size parameter the part's `param` holds. */
typedef enum PartParamKind {
    PARAM_NONE = 0,
    PARAM_LENGTH,     /* param = length in pixels (ground strips, poles) */
    PARAM_WH,         /* param = width | height << 16 (walls) */
    PARAM_STRING,     /* param = string length in pixels (iron ball, board) */
} PartParamKind;

typedef struct PartInfo {
    const char *id;         /* stable ascii identifier, e.g. "cannonball" */
    const char *name_en;    /* English name from partsdata_u.csv */
    PartParamKind paramKind;
    int32_t defaultParam;   /* sensible default for the editor */
    uint32_t desc[11];      /* raw descriptor words from exe 0x49a4f8 */
} PartInfo;

extern const PartInfo g_partInfo[PART_COUNT];

/* Physics created for one placed part. */
typedef struct PartPhys {
    int nbodies;
    b2Body *bodies[PART_MAX_BODIES];
    int njoints;
    b2Joint *joints[PART_MAX_JOINTS];
} PartPhys;

/* Create the Box2D bodies/shapes/joints for a part exactly as the original
 * create callback does. x, y are stage fx32 pixel values (== 16.16 metres),
 * angle is the DS u16 angle, param/flags as stored in the stage file.
 * userData is stored on every created body. Returns false for parts that
 * create nothing on their own (e.g. PT_PIN). */
bool part_create_physics(b2World *w, int type, int32_t x, int32_t y,
                         uint16_t angle, uint32_t param, uint32_t flags,
                         void *userData, PartPhys *out);
void part_destroy_physics(b2World *w, PartPhys *pp);

/* Himawari's walking motor (exe 0x42fc00): sets max torque and speed of the
   character's wheel joint from the game's walking state (see parts.c). */
void part_himawari_set_motor(b2Joint *j, int mode, int level, uint32_t flags, bool reverse);

/* Placement grid of the game's drag code (exe 0x43f536..0x43f64c for a new
   part, 0x43fbbd..0x43fcd8 for one being moved): positions snap to 4 px,
   plus a per-type offset in whole pixels, signed descriptor byte +0x15
   for x and +0x16 for y. (The exe turns the byte into float, adds or takes
   0.5 away from zero, truncates and shifts; that is exactly byte << 12.)
   x and y are fx32 pixels (4096 = 1 px). */
static inline int32_t part_snap_off(int b) { return b * 4096; }
static inline int part_snap_bx(int type)
{
    return (type >= 0 && type < PART_COUNT) ? (int8_t)(g_partInfo[type].desc[5] >> 8) : 0;
}
static inline int part_snap_by(int type)
{
    return (type >= 0 && type < PART_COUNT) ? (int8_t)(g_partInfo[type].desc[5] >> 16) : 0;
}
static inline void part_snap(int type, int32_t *x, int32_t *y)
{
    *x = (*x & ~0x3fff) + part_snap_off(part_snap_bx(type));
    *y = (*y & ~0x3fff) + part_snap_off(part_snap_by(type));
}

/* part_snap for a point that should end up at the part's centre: the
   offset is taken off before rounding, so the result is within 4 px of
   the point instead of up to 4 px + the offset away. */
static inline void part_snap_centred(int type, int32_t *x, int32_t *y)
{
    *x -= part_snap_off(part_snap_bx(type)) - 0x2000;   /* and round to nearest */
    *y -= part_snap_off(part_snap_by(type)) - 0x2000;
    part_snap(type, x, y);
}

/* The drag area (exe 0x43fce9..0x43fd60): after snapping, a part's centre
   is held to 24..440 x 24..360 px plus its snap offset. */
static inline void part_clamp(int type, int32_t *x, int32_t *y)
{
    int32_t ox = part_snap_off(part_snap_bx(type)), oy = part_snap_off(part_snap_by(type));
    if (*x < 24 * 4096) *x = ox + 24 * 4096;
    if (*y < 24 * 4096) *y = oy + 24 * 4096;
    if (*x > 440 * 4096) *x = ox + 440 * 4096;
    if (*y > 360 * 4096) *y = oy + 360 * 4096;
}

#endif
