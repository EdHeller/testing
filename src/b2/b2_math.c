/* b2_math.c - non-inline math helpers (see b2_math.h). */
#include "b2_math.h"

/* exe 0x408970: sqrt(x*x + y*y), no range scaling */
fx16 b2Vec2_Length(b2Vec2 v)
{
    return fx_sqrt(M(v.x, v.x) + M(v.y, v.y));
}

/* exe 0x4089c0 */
fx16 b2Vec2_Normalize(b2Vec2 *v)
{
    fx16 length = b2Vec2_Length(*v);
    if (length < FX_EPSILON)
        return 0;
    if (length < 0x1000) {             /* 1/16 */
        v->x = (fx16)((uint32_t)v->x << 4);
        v->y = (fx16)((uint32_t)v->y << 4);
        return M(0x1000, b2Vec2_Normalize(v));
    } else if (length > 0x100000) {    /* 16 */
        v->x >>= 4;
        v->y >>= 4;
        return M(0x100000, b2Vec2_Normalize(v));
    }
    v->x = DV(v->x, length);
    v->y = DV(v->y, length);
    return length;
}

#define EPS_SHL8 (FX_EPSILON << 8)

/* b2Mat22::Invert, TARGET_FLOAT32_IS_FIXED variant */
b2Mat22 mat_invert(const b2Mat22 *A)
{
    fx16 a = A->col1.x, b = A->col2.x, c = A->col1.y, d = A->col2.y;
    fx16 det = M(a, d) - M(b, c);
    b2Mat22 B;
    int n;
    if (fx_abs(det) <= EPS_SHL8) {
        n = 3;
        a = (fx16)((uint32_t)a << n); b = (fx16)((uint32_t)b << n);
        c = (fx16)((uint32_t)c << n); d = (fx16)((uint32_t)d << n);
        det = M(a, d) - M(b, c);
        det = DV(FX_ONE, det);
        B.col1.x = (fx16)((uint32_t)M(det, d) << n);  B.col2.x = (fx16)((uint32_t)M(-det, b) << n);
        B.col1.y = (fx16)((uint32_t)M(-det, c) << n); B.col2.y = (fx16)((uint32_t)M(det, a) << n);
    } else {
        n = (fx_abs(det) >= FX(16)) ? 4 : 0;
        det = DV(FX(1 << n), det);
        B.col1.x = M(det, d) >> n;  B.col2.x = M(-det, b) >> n;
        B.col1.y = M(-det, c) >> n; B.col2.y = M(det, a) >> n;
    }
    return B;
}

/* b2Mat22::Solve, TARGET_FLOAT32_IS_FIXED variant */
b2Vec2 mat_solve(const b2Mat22 *A, b2Vec2 b)
{
    fx16 a11 = A->col1.x, a12 = A->col2.x, a21 = A->col1.y, a22 = A->col2.y;
    fx16 det = M(a11, a22) - M(a12, a21);
    b2Vec2 x;
    int n;
    if (fx_abs(det) <= EPS_SHL8) {
        n = 3;
        a11 = (fx16)((uint32_t)A->col1.x << n); a12 = (fx16)((uint32_t)A->col2.x << n);
        a21 = (fx16)((uint32_t)A->col1.y << n); a22 = (fx16)((uint32_t)A->col2.y << n);
        det = M(a11, a22) - M(a12, a21);
        det = DV(FX_ONE, det);
        x.x = (fx16)((uint32_t)M(det, M(a22, b.x) - M(a12, b.y)) << n);
        x.y = (fx16)((uint32_t)M(det, M(a11, b.y) - M(a21, b.x)) << n);
    } else {
        n = (fx_abs(det) >= FX(16)) ? 4 : 0;
        det = DV(FX(1 << n), det);
        x.x = M(det, M(a22, b.x) - M(a12, b.y)) >> n;
        x.y = M(det, M(a11, b.y) - M(a21, b.x)) >> n;
    }
    return x;
}
