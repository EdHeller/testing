/* fx.c - fixed-point sqrt and trig, transcribed from coropata.exe. */
#include "fx.h"

/* 0x46f940: bitwise 64-bit integer square root (DS SQRT unit emulation).
   Input is (int64)a << 16 reinterpreted as unsigned. */
static uint64_t isqrt64(uint64_t num)
{
    uint64_t res = 0, bit;
    if (num < 1) return 0;
    for (bit = (uint64_t)1 << 62; bit != 0; bit >>= 2) {
        if (num >= (res | bit)) {
            num -= (res | bit);
            res = (res >> 1) | bit;
        } else {
            res >>= 1;
        }
    }
    return res;
}

fx16 fx_sqrt(fx16 a)
{
    uint64_t v = (uint64_t)((int64_t)a * 65536);
    return (fx16)(uint32_t)isqrt64(v);
}

/* 0x46f420: cos(pi/4 * x) for x in [0,1] as 32.32 fixed. */
static uint64_t cos_poly(uint64_t x)
{
    if (x == ((uint64_t)1 << 32)) return 0xb504f334u;
    uint64_t x2 = (x * x) >> 32;
    uint64_t t;
    t = ((uint64_t)1 << 32) - ((x2 * 0x2d1e41du) >> 32);
    t = ((uint64_t)1 << 32) - ((((x2 * 0x54387adu) >> 32) * t) >> 32);
    t = ((uint64_t)1 << 32) - ((((x2 * 0xd28d331u) >> 32) * t) >> 32);
    t = ((uint64_t)1 << 32) - ((((x2 * 0x4ef4f327u) >> 32) * t) >> 32);
    return t;
}

/* 0x46f2c0: sin(pi/4 * x) for x in [0,1] as 32.32 fixed. */
static uint64_t sin_poly(uint64_t x)
{
    if (x == ((uint64_t)1 << 32)) return 0xb504f334u;
    uint64_t x2 = (x * x) >> 32;
    uint64_t t;
    t = ((uint64_t)1 << 32) - ((x2 * 0x2317888u) >> 32);
    t = ((uint64_t)1 << 32) - ((((x2 * 0x3c2857cu) >> 32) * t) >> 32);
    t = ((uint64_t)1 << 32) - ((((x2 * 0x7e54b84u) >> 32) * t) >> 32);
    t = (uint64_t)0xc90fdaa2u - ((((x2 * 0x14abbce6u) >> 32) * t) >> 32);
    return (x * t) >> 32;
}

/* Shared octant reduction. rad is fx32 (20.12) radians, rad >= 0.
   Returns 32.32 result; cos selects the complementary polynomial and
   offsets the sign octant by 2. */
static int64_t trig64(int32_t rad, int is_cos)
{
    uint64_t r = (uint64_t)(((int64_t)rad * (int64_t)0x145f306ddLL) >> 12);
    uint32_t idx = (uint32_t)(r >> 32);
    uint64_t frac = r & 0xffffffffu;
    if (idx & 1) frac = ((uint64_t)1 << 32) - frac;
    uint64_t v;
    if (!is_cos) v = ((idx + 1) & 2) ? cos_poly(frac) : sin_poly(frac);
    else         v = ((idx + 1) & 2) ? sin_poly(frac) : cos_poly(frac);
    int64_t s = (int64_t)v;
    uint32_t oct = is_cos ? ((idx + 2) & 7) : (idx & 7);
    if (oct > 3) s = -s;
    return s;
}

static int64_t sin64(int32_t rad)
{
    if (rad < 0) return -sin64(-rad);
    return trig64(rad, 0);
}

static int64_t cos64(int32_t rad)
{
    if (rad < 0) return cos64(-rad);
    return trig64(rad, 1);
}

/* 0x415e10 (b2Mat22::Set): c = cos(a>>4) >> 16, s = sin(a>>4) >> 16. */
fx16 fx_sin(fx16 radians) { return (fx16)(uint32_t)(uint64_t)(sin64(radians >> 4) >> 16); }
fx16 fx_cos(fx16 radians) { return (fx16)(uint32_t)(uint64_t)(cos64(radians >> 4) >> 16); }
