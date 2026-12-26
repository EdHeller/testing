/*
 * fx.h - 16.16 fixed-point arithmetic, bit-exact with the original game.
 *
 * Coropata (DS 2008 / PC 2026) runs Box2D 2.0.1 compiled with
 * TARGET_FLOAT32_IS_FIXED, i.e. every float32 is a 16.16 integer. The PC
 * release kept that build so the physics behaves identically to the DS.
 * These primitives were recovered from coropata.exe:
 *
 *   mul   0x44d690  ((int64)a*b + 0x8000) >> 16           (rounded, wraps)
 *   div   0x406bc0  ((int64)a << 16) / (int64)b           (truncating)
 *   sqrt  0x406bf0  floor(sqrt((uint64)((int64)a << 16)))  (NitroSDK-style)
 *   sin   0x46f560  NitroSDK FX_SinFx64c-style polynomial on (a >> 4)
 *   cos   0x46f640  NitroSDK FX_CosFx64c-style polynomial on (a >> 4)
 *
 * Game-side coordinates are DS fx32 (20.12) pixels. Box2D metres are 16.16.
 * The game passes the raw fx32 pixel value straight in as a 16.16 metre
 * value, so 1 metre == 16 pixels and no conversion is needed:
 *   b2 raw value == fx32 pixel raw value.
 */
#ifndef CORO_FX_H
#define CORO_FX_H

#include <stdint.h>

typedef int32_t fx16;            /* 16.16 Box2D "float32" */

#define FX_ONE        65536
#define FX(i)         ((fx16)((i) * 65536))
/* Compile-time float -> fixed, rounding half away from zero like the exe's
   Fixed(float) constructor (0.5 is added/subtracted before truncation). */
#define FXF(f)        ((fx16)((f) >= 0 ? (f) * 65536.0 + 0.5 : (f) * 65536.0 - 0.5))
#define FX_EPSILON    5          /* Fixed(0.00007f); the exe compares against raw 5 */
#define FX_MAX        0x7fffffff

static inline fx16 fx_mul(fx16 a, fx16 b)
{
    int64_t p = (int64_t)a * (int64_t)b + 0x8000;
    return (fx16)(uint32_t)(uint64_t)(p >> 16);
}

/* Truncating 64-bit division like MSVC __alldiv. b == 0 crashes the
   original; we return a saturated value instead of trapping. */
static inline fx16 fx_div(fx16 a, fx16 b)
{
    if (b == 0) return a >= 0 ? 0x7fffffff : (fx16)0x80000001;
    int64_t q = ((int64_t)a * 65536) / (int64_t)b;
    return (fx16)(uint32_t)(uint64_t)q;
}

static inline fx16 fx_abs(fx16 a) { return a > 0 ? a : -a; }
static inline fx16 fx_min(fx16 a, fx16 b) { return a < b ? a : b; }
static inline fx16 fx_max(fx16 a, fx16 b) { return a > b ? a : b; }
static inline fx16 fx_clamp(fx16 a, fx16 lo, fx16 hi) { return fx_max(lo, fx_min(a, hi)); }

/* The game replaced Box2D's b2Dot / b2Cross(vec,vec) with a 64-bit
   accumulate (exe 0x41e010 / 0x40f970): each product is shifted right by
   one, summed, then shifted right by 15. No rounding; wraps to 32 bits.
     dot   = (a.x*b.x >> 1) + (a.y*b.y >> 1)  >> 15
     cross = (a.x*b.y >> 1) - (a.y*b.x >> 1)  >> 15                     */
static inline fx16 fx_dot64(fx16 ax, fx16 ay, fx16 bx, fx16 by)
{
    int64_t s = (((int64_t)ax * bx) >> 1) + (((int64_t)ay * by) >> 1);
    return (fx16)(uint32_t)(uint64_t)(s >> 15);
}
static inline fx16 fx_cross64(fx16 ax, fx16 ay, fx16 bx, fx16 by)
{
    int64_t s = (((int64_t)ax * by) >> 1) - (((int64_t)ay * bx) >> 1);
    return (fx16)(uint32_t)(uint64_t)(s >> 15);
}

fx16 fx_sqrt(fx16 a);
fx16 fx_sin(fx16 radians);
fx16 fx_cos(fx16 radians);

/* DS angle units (u16, 65536 = 2*pi) -> 16.16 radians, as the game does:
   (angle * 0x3243f) >> 15 using a 64-bit product. */
static inline fx16 fx_from_ds_angle(uint16_t a)
{
    return (fx16)(((int64_t)a * 0x3243f) >> 15);
}

static inline double fx_to_double(fx16 a) { return a / 65536.0; }

#endif
