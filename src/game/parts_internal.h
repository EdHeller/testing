/* parts_internal.h - shared helpers for the part creation code
 * (parts.c hand-written, parts_gen.c generated). */
#ifndef CORO_PARTS_INTERNAL_H
#define CORO_PARTS_INTERNAL_H

#include "parts.h"
#include "../fx.h"

typedef struct PartCtx {
    b2World *w;
    int32_t x, y;        /* placement, fx32 px == 16.16 m */
    uint16_t a;          /* DS angle */
    uint32_t p;          /* size parameter */
    int m;               /* mirror (flags bit 0) */
    void *ud;
    b2Body *B[PART_MAX_BODIES];
    b2Joint *J[PART_MAX_JOINTS];
    int nb, nj;
} PartCtx;

typedef void (*PartCreateFn)(PartCtx *c);
extern const PartCreateFn g_partCreate[PART_COUNT];
/* the exe's (sin, cos) table at 0x4769e0, rebuilt by part_tables_init() */
extern int16_t g_partSinCos[4096][2];
void part_tables_init(void);

#define PART_LOCALS(c) \
    b2World *w = (c)->w; int32_t x = (c)->x, y = (c)->y; uint16_t a = (c)->a; \
    uint32_t p = (c)->p; int m = (c)->m; void *ud = (c)->ud; \
    b2Body **B = (c)->B; b2Joint **J = (c)->J; \
    b2Body *w_ground = b2World_GetGroundBody(w); \
    (void)x; (void)y; (void)a; (void)p; (void)m; (void)ud; (void)B; (void)J; (void)w_ground

/* angle -> 16.16 radians, as the exe: (a * 0x3243f) >> 15 */
#define P_RAD(v) fx_from_ds_angle((uint16_t)(v))
/* table sin/cos of a DS angle, widened to 16.16 like the exe (s16 << 4) */
#define P_S16(v) ((int32_t)g_partSinCos[(uint16_t)(v) >> 4][0] * 16)
#define P_C16(v) ((int32_t)g_partSinCos[(uint16_t)(v) >> 4][1] * 16)
/* size-param fields */
#define P_L(v) ((int32_t)((v) & 0xffff))
#define P_H(v) ((int32_t)(int16_t)((v) >> 16))
/* half a pixel count -> fx32: the exe goes ((v>>1)<<16) -> float (+-0.5)
   -> int -> >>4, which is exact (== (v>>1)*4096) for |v| < 65536. */
#define P_G(v) ((int32_t)((v) >> 1) * 4096)
/* string length in px -> fx32, via the exe's uint->float->int path:
   values whose <<16 overflows int32 convert to INT_MIN (cvttss2si). */
static inline int32_t P_UP(uint32_t v)
{
    uint32_t s = v << 16;
    int32_t i = (s >= 0x80000000u) ? INT32_MIN : (int32_t)s;
    return i >> 4;
}

#endif
