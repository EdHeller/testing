/*
 * b2_math.h - internal vector/matrix helpers mirroring Box2D 2.0.1's
 * b2Math.h as compiled into coropata.exe (TARGET_FLOAT32_IS_FIXED).
 *
 * Every C++ operator in the original is a separate Fixed operation, so the
 * exact grouping and the place of unary minus matter for bit-exactness:
 *   s * v            -> (mul(s, v.x), mul(s, v.y))
 *   b2Cross(v, s)    -> (mul(s, v.y), mul(-s, v.x))
 *   b2Cross(s, v)    -> (mul(-s, v.y), mul(s, v.x))
 * The game replaced b2Dot / b2Cross(v, v) with 64-bit accumulating
 * versions (fx_dot64 / fx_cross64), simplified Length() and uses a
 * shift-and-divide Normalize(). See docs/PHYSICS.md.
 */
#ifndef CORO_B2_MATH_H
#define CORO_B2_MATH_H

#include "b2.h"

#define M(a, b) fx_mul((a), (b))
#define DV(a, b) fx_div((a), (b))

static inline b2Vec2 v2(fx16 x, fx16 y) { b2Vec2 v; v.x = x; v.y = y; return v; }
static inline b2Vec2 vadd(b2Vec2 a, b2Vec2 b) { return v2(a.x + b.x, a.y + b.y); }
static inline b2Vec2 vsub(b2Vec2 a, b2Vec2 b) { return v2(a.x - b.x, a.y - b.y); }
static inline b2Vec2 vneg(b2Vec2 a) { return v2(-a.x, -a.y); }
static inline b2Vec2 vmul(fx16 s, b2Vec2 a) { return v2(M(s, a.x), M(s, a.y)); }
static inline fx16 vdot(b2Vec2 a, b2Vec2 b) { return fx_dot64(a.x, a.y, b.x, b.y); }
static inline fx16 vcross(b2Vec2 a, b2Vec2 b) { return fx_cross64(a.x, a.y, b.x, b.y); }
static inline b2Vec2 vcross_vs(b2Vec2 a, fx16 s) { return v2(M(s, a.y), M(-s, a.x)); }
static inline b2Vec2 vcross_sv(fx16 s, b2Vec2 a) { return v2(M(-s, a.y), M(s, a.x)); }
static inline b2Vec2 vabs(b2Vec2 a) { return v2(fx_abs(a.x), fx_abs(a.y)); }
static inline b2Vec2 vmin(b2Vec2 a, b2Vec2 b) { return v2(fx_min(a.x, b.x), fx_min(a.y, b.y)); }
static inline b2Vec2 vmax(b2Vec2 a, b2Vec2 b) { return v2(fx_max(a.x, b.x), fx_max(a.y, b.y)); }
/* x *= s (operator*=) */
static inline void vscale_in(b2Vec2 *v, fx16 s) { v->x = M(v->x, s); v->y = M(v->y, s); }

fx16 b2Vec2_Length(b2Vec2 v);
fx16 b2Vec2_Normalize(b2Vec2 *v);

static inline b2Vec2 mmul(const b2Mat22 *A, b2Vec2 v)
{
    return v2(M(A->col1.x, v.x) + M(A->col2.x, v.y),
              M(A->col1.y, v.x) + M(A->col2.y, v.y));
}
static inline b2Vec2 mmulT(const b2Mat22 *A, b2Vec2 v)
{
    return v2(vdot(v, A->col1), vdot(v, A->col2));
}
static inline b2Vec2 xmul(const b2XForm *T, b2Vec2 v) { return vadd(T->position, mmul(&T->R, v)); }
static inline b2Vec2 xmulT(const b2XForm *T, b2Vec2 v) { return mmulT(&T->R, vsub(v, T->position)); }

/* b2Mat22::Set(angle) - exe 0x415e10 */
static inline void mat_set_angle(b2Mat22 *R, fx16 angle)
{
    fx16 c = fx_cos(angle), s = fx_sin(angle);
    R->col1.x = c; R->col2.x = -s;
    R->col1.y = s; R->col2.y = c;
}
b2Mat22 mat_invert(const b2Mat22 *A);
b2Vec2 mat_solve(const b2Mat22 *A, b2Vec2 b);

#endif
