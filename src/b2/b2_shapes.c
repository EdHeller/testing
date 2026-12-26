/* b2_shapes.c - b2Shape / b2CircleShape / b2PolygonShape (Box2D 2.0.1). */
#include <stdlib.h>
#include <string.h>
#include "b2_internal.h"

#define K_INV3 21845   /* Fixed(1.0f/3.0f) */
#define K_HALF 0x8000
#define K_QUARTER 0x4000

static b2Vec2 compute_centroid(const b2Vec2 *vs, int32_t count)
{
    b2Vec2 c = v2(0, 0);
    fx16 area = 0;
    b2Vec2 pRef = v2(0, 0);
    for (int32_t i = 0; i < count; ++i) {
        b2Vec2 p1 = pRef, p2 = vs[i];
        b2Vec2 p3 = i + 1 < count ? vs[i + 1] : vs[0];
        b2Vec2 e1 = vsub(p2, p1), e2 = vsub(p3, p1);
        fx16 D = vcross(e1, e2);
        fx16 triangleArea = M(K_HALF, D);
        area += triangleArea;
        c = vadd(c, vmul(M(triangleArea, K_INV3), vadd(vadd(p1, p2), p3)));
    }
    vscale_in(&c, DV(FX_ONE, area));
    return c;
}

static void compute_obb(b2OBB *obb, const b2Vec2 *vs, int32_t count)
{
    b2Vec2 p[B2_MAX_POLYGON_VERTICES + 1];
    for (int32_t i = 0; i < count; ++i) p[i] = vs[i];
    p[count] = p[0];
    fx16 minArea = B2_FLT_MAX;
    for (int32_t i = 1; i <= count; ++i) {
        b2Vec2 root = p[i - 1];
        b2Vec2 ux = vsub(p[i], root);
        b2Vec2_Normalize(&ux);
        b2Vec2 uy = v2(-ux.y, ux.x);
        b2Vec2 lower = v2(B2_FLT_MAX, B2_FLT_MAX);
        b2Vec2 upper = v2(-B2_FLT_MAX, -B2_FLT_MAX);
        for (int32_t j = 0; j < count; ++j) {
            b2Vec2 d = vsub(p[j], root);
            b2Vec2 r = v2(vdot(ux, d), vdot(uy, d));
            lower = vmin(lower, r);
            upper = vmax(upper, r);
        }
        fx16 area = M(upper.x - lower.x, upper.y - lower.y);
        if (area < M(0xf333 /* 0.95f */, minArea)) {
            minArea = area;
            obb->R.col1 = ux;
            obb->R.col2 = uy;
            b2Vec2 center = vmul(K_HALF, vadd(lower, upper));
            obb->center = vadd(root, mmul(&obb->R, center));
            obb->extents = vmul(K_HALF, vsub(upper, lower));
        }
    }
}

b2Shape *shape_create(const b2ShapeDef *def)
{
    b2Shape *s = calloc(1, sizeof *s);
    if (!s) return NULL;
    s->userData = def->userData;
    s->friction = def->friction;
    s->restitution = def->restitution;
    s->density = def->density;
    s->proxyId = B2_NULL_PROXY;
    s->filter = def->filter;
    s->isSensor = def->isSensor;
    s->type = def->type;
    if (def->type == e_circleShape) {
        s->localPosition = def->localPosition;
        s->radius = def->radius;
        return s;
    }
    s->vertexCount = def->vertexCount;
    for (int32_t i = 0; i < s->vertexCount; ++i) s->vertices[i] = def->vertices[i];
    for (int32_t i = 0; i < s->vertexCount; ++i) {
        int32_t i2 = i + 1 < s->vertexCount ? i + 1 : 0;
        b2Vec2 edge = vsub(s->vertices[i2], s->vertices[i]);
        s->normals[i] = vcross_vs(edge, FX_ONE);
        b2Vec2_Normalize(&s->normals[i]);
    }
    s->centroid = compute_centroid(def->vertices, def->vertexCount);
    compute_obb(&s->obb, s->vertices, s->vertexCount);
    for (int32_t i = 0; i < s->vertexCount; ++i) {
        int32_t i1 = i - 1 >= 0 ? i - 1 : s->vertexCount - 1;
        b2Vec2 n1 = s->normals[i1], n2 = s->normals[i];
        b2Vec2 v = vsub(s->vertices[i], s->centroid);
        b2Vec2 d = v2(vdot(n1, v) - b2_toiSlop, vdot(n2, v) - b2_toiSlop);
        b2Mat22 A;
        A.col1.x = n1.x; A.col2.x = n1.y;
        A.col1.y = n2.x; A.col2.y = n2.y;
        s->coreVertices[i] = vadd(mat_solve(&A, d), s->centroid);
    }
    return s;
}

void shape_update_sweep_radius(b2Shape *s, b2Vec2 center)
{
    if (s->type == e_circleShape) {
        b2Vec2 d = vsub(s->localPosition, center);
        s->sweepRadius = b2Vec2_Length(d) + s->radius - b2_toiSlop;
        return;
    }
    s->sweepRadius = 0;
    for (int32_t i = 0; i < s->vertexCount; ++i) {
        b2Vec2 d = vsub(s->coreVertices[i], center);
        s->sweepRadius = fx_max(s->sweepRadius, b2Vec2_Length(d));
    }
}

bool b2Shape_TestPoint(const b2Shape *s, const b2XForm *xf, b2Vec2 p)
{
    if (s->type == e_circleShape) {
        b2Vec2 center = vadd(xf->position, mmul(&xf->R, s->localPosition));
        b2Vec2 d = vsub(p, center);
        return vdot(d, d) <= M(s->radius, s->radius);
    }
    b2Vec2 pLocal = mmulT(&xf->R, vsub(p, xf->position));
    for (int32_t i = 0; i < s->vertexCount; ++i)
        if (vdot(s->normals[i], vsub(pLocal, s->vertices[i])) > 0) return false;
    return true;
}

void shape_compute_aabb(const b2Shape *s, b2AABB *aabb, const b2XForm *xf)
{
    if (s->type == e_circleShape) {
        b2Vec2 p = vadd(xf->position, mmul(&xf->R, s->localPosition));
        aabb->lowerBound = v2(p.x - s->radius, p.y - s->radius);
        aabb->upperBound = v2(p.x + s->radius, p.y + s->radius);
        return;
    }
    b2Mat22 R;
    R.col1 = mmul(&xf->R, s->obb.R.col1);
    R.col2 = mmul(&xf->R, s->obb.R.col2);
    b2Mat22 absR; absR.col1 = vabs(R.col1); absR.col2 = vabs(R.col2);
    b2Vec2 h = mmul(&absR, s->obb.extents);
    b2Vec2 position = vadd(xf->position, mmul(&xf->R, s->obb.center));
    aabb->lowerBound = vsub(position, h);
    aabb->upperBound = vadd(position, h);
}

void shape_compute_swept_aabb(const b2Shape *s, b2AABB *aabb, const b2XForm *xf1, const b2XForm *xf2)
{
    if (s->type == e_circleShape) {
        b2Vec2 p1 = vadd(xf1->position, mmul(&xf1->R, s->localPosition));
        b2Vec2 p2 = vadd(xf2->position, mmul(&xf2->R, s->localPosition));
        b2Vec2 lower = vmin(p1, p2), upper = vmax(p1, p2);
        aabb->lowerBound = v2(lower.x - s->radius, lower.y - s->radius);
        aabb->upperBound = v2(upper.x + s->radius, upper.y + s->radius);
        return;
    }
    b2AABB a1, a2;
    shape_compute_aabb(s, &a1, xf1);
    shape_compute_aabb(s, &a2, xf2);
    aabb->lowerBound = vmin(a1.lowerBound, a2.lowerBound);
    aabb->upperBound = vmax(a1.upperBound, a2.upperBound);
}

void shape_compute_mass(const b2Shape *s, b2MassData *md)
{
    if (s->type == e_circleShape) {
        md->mass = M(M(M(s->density, b2_pi), s->radius), s->radius);
        md->center = s->localPosition;
        md->I = M(md->mass, M(M(K_HALF, s->radius), s->radius) + vdot(s->localPosition, s->localPosition));
        return;
    }
    b2Vec2 center = v2(0, 0);
    fx16 area = 0, I = 0;
    b2Vec2 pRef = v2(0, 0);
    for (int32_t i = 0; i < s->vertexCount; ++i) {
        b2Vec2 p1 = pRef, p2 = s->vertices[i];
        b2Vec2 p3 = i + 1 < s->vertexCount ? s->vertices[i + 1] : s->vertices[0];
        b2Vec2 e1 = vsub(p2, p1), e2 = vsub(p3, p1);
        fx16 D = vcross(e1, e2);
        fx16 triangleArea = M(K_HALF, D);
        area += triangleArea;
        center = vadd(center, vmul(M(triangleArea, K_INV3), vadd(vadd(p1, p2), p3)));
        fx16 px = p1.x, py = p1.y;
        fx16 ex1 = e1.x, ey1 = e1.y, ex2 = e2.x, ey2 = e2.y;
        fx16 intx2 = M(K_INV3, M(K_QUARTER, M(ex1, ex1) + M(ex2, ex1) + M(ex2, ex2)) + (M(px, ex1) + M(px, ex2)))
                   + M(M(K_HALF, px), px);
        fx16 inty2 = M(K_INV3, M(K_QUARTER, M(ey1, ey1) + M(ey2, ey1) + M(ey2, ey2)) + (M(py, ey1) + M(py, ey2)))
                   + M(M(K_HALF, py), py);
        I += M(D, intx2 + inty2);
    }
    md->mass = M(s->density, area);
    vscale_in(&center, DV(FX_ONE, area));
    md->center = center;
    md->I = M(s->density, I);
}

b2Vec2 poly_support(const b2Shape *s, const b2XForm *xf, b2Vec2 d)
{
    b2Vec2 dLocal = mmulT(&xf->R, d);
    int32_t bestIndex = 0;
    fx16 bestValue = vdot(s->coreVertices[0], dLocal);
    for (int32_t i = 1; i < s->vertexCount; ++i) {
        fx16 value = vdot(s->coreVertices[i], dLocal);
        if (value > bestValue) { bestIndex = i; bestValue = value; }
    }
    return xmul(xf, s->coreVertices[bestIndex]);
}

b2Vec2 poly_first_vertex(const b2Shape *s, const b2XForm *xf)
{
    return xmul(xf, s->coreVertices[0]);
}

void shape_create_proxy(b2Shape *s, b2BroadPhase *bp, const b2XForm *xf)
{
    b2AABB aabb;
    shape_compute_aabb(s, &aabb, xf);
    s->proxyId = bp_in_range(bp, &aabb) ? bp_create_proxy(bp, &aabb, s) : B2_NULL_PROXY;
}

void shape_destroy_proxy(b2Shape *s, b2BroadPhase *bp)
{
    if (s->proxyId != B2_NULL_PROXY) {
        bp_destroy_proxy(bp, s->proxyId);
        s->proxyId = B2_NULL_PROXY;
    }
}

bool shape_synchronize(b2Shape *s, b2BroadPhase *bp, const b2XForm *xf1, const b2XForm *xf2)
{
    if (s->proxyId == B2_NULL_PROXY) return false;
    b2AABB aabb;
    shape_compute_swept_aabb(s, &aabb, xf1, xf2);
    if (bp_in_range(bp, &aabb)) {
        bp_move_proxy(bp, s->proxyId, &aabb);
        return true;
    }
    return false;
}

void shape_refilter_proxy(b2Shape *s, b2BroadPhase *bp, const b2XForm *xf)
{
    if (s->proxyId == B2_NULL_PROXY) return;
    bp_destroy_proxy(bp, s->proxyId);
    b2AABB aabb;
    shape_compute_aabb(s, &aabb, xf);
    s->proxyId = bp_in_range(bp, &aabb) ? bp_create_proxy(bp, &aabb, s) : B2_NULL_PROXY;
}

/* ---- public accessors / defs ---- */
void b2CircleDef_Init(b2ShapeDef *d)
{
    memset(d, 0, sizeof *d);
    d->type = e_circleShape;
    d->friction = 0x3333;   /* 0.2f */
    d->filter.categoryBits = 1;
    d->filter.maskBits = 0xffff;
    d->radius = FX_ONE;
}
void b2PolygonDef_Init(b2ShapeDef *d)
{
    memset(d, 0, sizeof *d);
    d->type = e_polygonShape;
    d->friction = 0x3333;
    d->filter.categoryBits = 1;
    d->filter.maskBits = 0xffff;
}
void b2PolygonDef_SetAsBox(b2ShapeDef *d, fx16 hx, fx16 hy)
{
    d->vertexCount = 4;
    d->vertices[0] = v2(-hx, -hy);
    d->vertices[1] = v2(hx, -hy);
    d->vertices[2] = v2(hx, hy);
    d->vertices[3] = v2(-hx, hy);
}
void b2PolygonDef_SetAsOrientedBox(b2ShapeDef *d, fx16 hx, fx16 hy, b2Vec2 center, fx16 angle)
{
    b2PolygonDef_SetAsBox(d, hx, hy);
    b2XForm xf;
    xf.position = center;
    mat_set_angle(&xf.R, angle);
    for (int32_t i = 0; i < d->vertexCount; ++i) d->vertices[i] = xmul(&xf, d->vertices[i]);
}

b2ShapeType b2Shape_GetType(const b2Shape *s) { return s->type; }
b2Body *b2Shape_GetBody(b2Shape *s) { return s->body; }
b2Shape *b2Shape_GetNext(b2Shape *s) { return s->next; }
void *b2Shape_GetUserData(const b2Shape *s) { return s->userData; }
void b2Shape_SetUserData(b2Shape *s, void *d) { s->userData = d; }
bool b2Shape_IsSensor(const b2Shape *s) { return s->isSensor; }
b2FilterData b2Shape_GetFilterData(const b2Shape *s) { return s->filter; }
void b2Shape_SetFilterData(b2Shape *s, b2FilterData f) { s->filter = f; }
fx16 b2Shape_GetFriction(const b2Shape *s) { return s->friction; }
void b2Shape_SetFriction(b2Shape *s, fx16 f) { s->friction = f; }
fx16 b2Shape_GetRestitution(const b2Shape *s) { return s->restitution; }
void b2Shape_SetRestitution(b2Shape *s, fx16 r) { s->restitution = r; }
fx16 b2Shape_GetDensity(const b2Shape *s) { return s->density; }
b2Vec2 b2Shape_GetLocalPosition(const b2Shape *s) { return s->localPosition; }
fx16 b2Shape_GetRadius(const b2Shape *s) { return s->radius; }
int32_t b2Shape_GetVertexCount(const b2Shape *s) { return s->vertexCount; }
const b2Vec2 *b2Shape_GetVertices(const b2Shape *s) { return s->vertices; }
const b2AABB *b2Shape_GetProxyAABB(const b2Shape *s) { (void)s; return NULL; }

bool b2Shape_TestSegment(const b2Shape *s, const b2XForm *xf, b2Vec2 p1, b2Vec2 p2,
                         fx16 maxLambda, fx16 *lambda, b2Vec2 *normal)
{
    if (s->type == e_circleShape) {
        /* exe 0x448cc0: everything is pre-scaled by 1/16 to keep the
           products in range */
        b2Vec2 position = vadd(xf->position, mmul(&xf->R, s->localPosition));
        b2Vec2 sv = vsub(p1, position);
        sv.x >>= 4;
        sv.y >>= 4;
        fx16 r = s->radius >> 4;
        fx16 b = vdot(sv, sv) - M(r, r);
        if (b < 0) return false;
        b2Vec2 d = vsub(p2, p1);
        d.x >>= 4;
        d.y >>= 4;
        fx16 c = vdot(sv, d);
        fx16 rr = vdot(d, d);
        fx16 sigma = M(c, c) - M(rr, b);
        if (sigma < 0 || rr < FX_EPSILON) return false;
        fx16 a = -(fx_sqrt(sigma) + c);
        if (a < 0) return false;
        if (a > M(maxLambda, rr)) return false;
        a = fx_div(a, rr);
        *lambda = a;
        *normal = vadd(sv, vmul(a, d));
        b2Vec2_Normalize(normal);
        return true;
    }
    /* exe 0x44a050 */
    fx16 lower = 0, upper = maxLambda;
    b2Vec2 q1 = mmulT(&xf->R, vsub(p1, xf->position));
    b2Vec2 q2 = mmulT(&xf->R, vsub(p2, xf->position));
    b2Vec2 d = vsub(q2, q1);
    int32_t index = -1;
    for (int32_t i = 0; i < s->vertexCount; ++i) {
        fx16 numerator = vdot(s->normals[i], vsub(s->vertices[i], q1));
        fx16 denominator = vdot(s->normals[i], d);
        if (denominator < 0 && numerator < M(lower, denominator)) {
            lower = fx_div(numerator, denominator);
            index = i;
        } else if (denominator > 0 && numerator < M(upper, denominator)) {
            upper = fx_div(numerator, denominator);
        }
        if (upper < lower) return false;
    }
    if (index < 0) return false;
    *lambda = lower;
    *normal = mmul(&xf->R, s->normals[index]);
    return true;
}

void b2Shape_ComputeAABB(const b2Shape *s, const b2XForm *xf, b2AABB *aabb)
{
    shape_compute_aabb(s, aabb, xf);
}

bool b2AABB_TestOverlap(const b2AABB *a, const b2AABB *b)
{
    return aabb_overlap(a, b);
}

b2Vec2 b2RotateVec(fx16 angle, b2Vec2 v)
{
    b2Mat22 R;
    mat_set_angle(&R, angle);
    return mmul(&R, v);
}
