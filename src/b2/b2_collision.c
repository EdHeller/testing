/* b2_collision.c - narrow phase, GJK distance and time of impact.
 * C port of Box2D 2.0.1 (zlib licence, see LICENSE-Box2D.txt), fixed-point
 * build, using the game's modified dot/cross/normalize primitives.        */
#include "b2_internal.h"

#define K_HALF 0x8000
#define EPS FX_EPSILON

/* ---------------------------------------------------------------- circles */
void b2CollideCircles(b2Manifold *m, const b2Shape *c1, const b2XForm *xf1,
                      const b2Shape *c2, const b2XForm *xf2)
{
    m->pointCount = 0;
    b2Vec2 p1 = xmul(xf1, c1->localPosition);
    b2Vec2 p2 = xmul(xf2, c2->localPosition);
    b2Vec2 d = vsub(p2, p1);
    fx16 distSqr = vdot(d, d);
    fx16 r1 = c1->radius, r2 = c2->radius;
    fx16 radiusSum = r1 + r2;
    if (distSqr > M(radiusSum, radiusSum)) return;

    fx16 separation;
    if (distSqr < EPS) {
        separation = -radiusSum;
        m->normal = v2(0, FX_ONE);
    } else {
        fx16 dist = fx_sqrt(distSqr);
        separation = dist - radiusSum;
        fx16 a = DV(FX_ONE, dist);
        m->normal = v2(M(a, d.x), M(a, d.y));
    }
    m->pointCount = 1;
    m->points[0].id.key = 0;
    m->points[0].separation = separation;
    p1 = vadd(p1, vmul(r1, m->normal));
    p2 = vsub(p2, vmul(r2, m->normal));
    b2Vec2 p = vmul(K_HALF, vadd(p1, p2));
    m->points[0].localPoint1 = xmulT(xf1, p);
    m->points[0].localPoint2 = xmulT(xf2, p);
}

void b2CollidePolygonAndCircle(b2Manifold *m, const b2Shape *poly, const b2XForm *xf1,
                               const b2Shape *circle, const b2XForm *xf2)
{
    m->pointCount = 0;
    b2Vec2 c = xmul(xf2, circle->localPosition);
    b2Vec2 cLocal = xmulT(xf1, c);
    int32_t normalIndex = 0;
    fx16 separation = -B2_FLT_MAX;
    fx16 radius = circle->radius;
    int32_t n = poly->vertexCount;
    const b2Vec2 *vs = poly->vertices, *ns = poly->normals;

    for (int32_t i = 0; i < n; ++i) {
        fx16 s = vdot(ns[i], vsub(cLocal, vs[i]));
        if (s > radius) return;
        if (s > separation) { separation = s; normalIndex = i; }
    }

    b2ManifoldPoint *mp = &m->points[0];
    if (separation < EPS) {
        m->pointCount = 1;
        m->normal = mmul(&xf1->R, ns[normalIndex]);
        mp->id.features.incidentEdge = (uint8_t)normalIndex;
        mp->id.features.incidentVertex = B2_NULL_FEATURE;
        mp->id.features.referenceEdge = 0;
        mp->id.features.flip = 0;
        b2Vec2 position = vsub(c, vmul(radius, m->normal));
        mp->localPoint1 = xmulT(xf1, position);
        mp->localPoint2 = xmulT(xf2, position);
        mp->separation = separation - radius;
        return;
    }

    int32_t i1 = normalIndex;
    int32_t i2 = i1 + 1 < n ? i1 + 1 : 0;
    b2Vec2 e = vsub(vs[i2], vs[i1]);
    fx16 length = b2Vec2_Normalize(&e);
    fx16 u = vdot(vsub(cLocal, vs[i1]), e);
    b2Vec2 p;
    if (u <= 0) {
        p = vs[i1];
        mp->id.features.incidentEdge = B2_NULL_FEATURE;
        mp->id.features.incidentVertex = (uint8_t)i1;
    } else if (u >= length) {
        p = vs[i2];
        mp->id.features.incidentEdge = B2_NULL_FEATURE;
        mp->id.features.incidentVertex = (uint8_t)i2;
    } else {
        p = vadd(vs[i1], vmul(u, e));
        mp->id.features.incidentEdge = (uint8_t)normalIndex;
        mp->id.features.incidentVertex = 0;
    }

    b2Vec2 d = vsub(cLocal, p);
    fx16 dist = b2Vec2_Normalize(&d);
    if (dist > radius) return;

    m->pointCount = 1;
    m->normal = mmul(&xf1->R, d);
    b2Vec2 position = vsub(c, vmul(radius, m->normal));
    mp->localPoint1 = xmulT(xf1, position);
    mp->localPoint2 = xmulT(xf2, position);
    mp->separation = dist - radius;
    mp->id.features.referenceEdge = 0;
    mp->id.features.flip = 0;
}

/* --------------------------------------------------------------- polygons */
typedef struct { b2Vec2 v; b2ContactID id; } ClipVertex;

static int32_t clip_segment(ClipVertex out[2], const ClipVertex in[2], b2Vec2 normal, fx16 offset)
{
    int32_t num = 0;
    fx16 d0 = vdot(normal, in[0].v) - offset;
    fx16 d1 = vdot(normal, in[1].v) - offset;
    if (d0 <= 0) out[num++] = in[0];
    if (d1 <= 0) out[num++] = in[1];
    if (M(d0, d1) < 0) {
        fx16 interp = DV(d0, d0 - d1);
        out[num].v = vadd(in[0].v, vmul(interp, vsub(in[1].v, in[0].v)));
        out[num].id = d0 > 0 ? in[0].id : in[1].id;
        ++num;
    }
    return num;
}

static fx16 edge_separation(const b2Shape *p1, const b2XForm *xf1, int32_t edge1,
                            const b2Shape *p2, const b2XForm *xf2)
{
    b2Vec2 n1World = mmul(&xf1->R, p1->normals[edge1]);
    b2Vec2 n1 = mmulT(&xf2->R, n1World);
    int32_t index = 0;
    fx16 minDot = B2_FLT_MAX;
    for (int32_t i = 0; i < p2->vertexCount; ++i) {
        fx16 dot = vdot(p2->vertices[i], n1);
        if (dot < minDot) { minDot = dot; index = i; }
    }
    b2Vec2 v1 = xmul(xf1, p1->vertices[edge1]);
    b2Vec2 v2_ = xmul(xf2, p2->vertices[index]);
    return vdot(vsub(v2_, v1), n1World);
}

static fx16 find_max_separation(int32_t *edgeIndex, const b2Shape *p1, const b2XForm *xf1,
                                const b2Shape *p2, const b2XForm *xf2)
{
    int32_t count1 = p1->vertexCount;
    b2Vec2 d = vsub(xmul(xf2, p2->centroid), xmul(xf1, p1->centroid));
    b2Vec2 dLocal1 = mmulT(&xf1->R, d);

    int32_t edge = 0;
    fx16 maxDot = -B2_FLT_MAX;
    for (int32_t i = 0; i < count1; ++i) {
        fx16 dot = vdot(p1->normals[i], dLocal1);
        if (dot > maxDot) { maxDot = dot; edge = i; }
    }

    fx16 s = edge_separation(p1, xf1, edge, p2, xf2);
    if (s > 0) return s;
    int32_t prevEdge = edge - 1 >= 0 ? edge - 1 : count1 - 1;
    fx16 sPrev = edge_separation(p1, xf1, prevEdge, p2, xf2);
    if (sPrev > 0) return sPrev;
    int32_t nextEdge = edge + 1 < count1 ? edge + 1 : 0;
    fx16 sNext = edge_separation(p1, xf1, nextEdge, p2, xf2);
    if (sNext > 0) return sNext;

    int32_t bestEdge, increment;
    fx16 bestSep;
    if (sPrev > s && sPrev > sNext) { increment = -1; bestEdge = prevEdge; bestSep = sPrev; }
    else if (sNext > s)             { increment = 1;  bestEdge = nextEdge; bestSep = sNext; }
    else { *edgeIndex = edge; return s; }

    for (;;) {
        if (increment == -1) edge = bestEdge - 1 >= 0 ? bestEdge - 1 : count1 - 1;
        else                 edge = bestEdge + 1 < count1 ? bestEdge + 1 : 0;
        s = edge_separation(p1, xf1, edge, p2, xf2);
        if (s > 0) return s;
        if (s > bestSep) { bestEdge = edge; bestSep = s; }
        else break;
    }
    *edgeIndex = bestEdge;
    return bestSep;
}

static void find_incident_edge(ClipVertex c[2], const b2Shape *p1, const b2XForm *xf1, int32_t edge1,
                               const b2Shape *p2, const b2XForm *xf2)
{
    b2Vec2 n1 = mmulT(&xf2->R, mmul(&xf1->R, p1->normals[edge1]));
    int32_t index = 0;
    fx16 minDot = B2_FLT_MAX;
    for (int32_t i = 0; i < p2->vertexCount; ++i) {
        fx16 dot = vdot(n1, p2->normals[i]);
        if (dot < minDot) { minDot = dot; index = i; }
    }
    int32_t i1 = index, i2 = i1 + 1 < p2->vertexCount ? i1 + 1 : 0;
    c[0].v = xmul(xf2, p2->vertices[i1]);
    c[0].id.features.referenceEdge = (uint8_t)edge1;
    c[0].id.features.incidentEdge = (uint8_t)i1;
    c[0].id.features.incidentVertex = 0;
    c[0].id.features.flip = 0;
    c[1].v = xmul(xf2, p2->vertices[i2]);
    c[1].id.features.referenceEdge = (uint8_t)edge1;
    c[1].id.features.incidentEdge = (uint8_t)i2;
    c[1].id.features.incidentVertex = 1;
    c[1].id.features.flip = 0;
}

void b2CollidePolygons(b2Manifold *m, const b2Shape *pA, const b2XForm *xfA,
                       const b2Shape *pB, const b2XForm *xfB)
{
    m->pointCount = 0;
    int32_t edgeA = 0;
    fx16 sepA = find_max_separation(&edgeA, pA, xfA, pB, xfB);
    if (sepA > 0) return;
    int32_t edgeB = 0;
    fx16 sepB = find_max_separation(&edgeB, pB, xfB, pA, xfA);
    if (sepB > 0) return;

    const b2Shape *p1, *p2;
    const b2XForm *xf1, *xf2;
    int32_t edge1;
    uint8_t flip;
    const fx16 k_relativeTol = 0xfae1;   /* 0.98f  */
    const fx16 k_absoluteTol = 66;       /* 0.001f */
    if (sepB > M(k_relativeTol, sepA) + k_absoluteTol) {
        p1 = pB; p2 = pA; xf1 = xfB; xf2 = xfA; edge1 = edgeB; flip = 1;
    } else {
        p1 = pA; p2 = pB; xf1 = xfA; xf2 = xfB; edge1 = edgeA; flip = 0;
    }

    ClipVertex incident[2];
    find_incident_edge(incident, p1, xf1, edge1, p2, xf2);

    int32_t count1 = p1->vertexCount;
    b2Vec2 v11 = p1->vertices[edge1];
    b2Vec2 v12 = edge1 + 1 < count1 ? p1->vertices[edge1 + 1] : p1->vertices[0];
    b2Vec2 sideNormal = mmul(&xf1->R, vsub(v12, v11));
    b2Vec2_Normalize(&sideNormal);
    b2Vec2 frontNormal = vcross_vs(sideNormal, FX_ONE);
    v11 = xmul(xf1, v11);
    v12 = xmul(xf1, v12);
    fx16 frontOffset = vdot(frontNormal, v11);
    fx16 sideOffset1 = -vdot(sideNormal, v11);
    fx16 sideOffset2 = vdot(sideNormal, v12);

    ClipVertex cp1[2], cp2[2];
    if (clip_segment(cp1, incident, vneg(sideNormal), sideOffset1) < 2) return;
    if (clip_segment(cp2, cp1, sideNormal, sideOffset2) < 2) return;

    m->normal = flip ? vneg(frontNormal) : frontNormal;
    int32_t pointCount = 0;
    for (int32_t i = 0; i < B2_MAX_MANIFOLD_POINTS; ++i) {
        fx16 separation = vdot(frontNormal, cp2[i].v) - frontOffset;
        if (separation <= 0) {
            b2ManifoldPoint *cp = &m->points[pointCount++];
            cp->separation = separation;
            cp->localPoint1 = xmulT(xfA, cp2[i].v);
            cp->localPoint2 = xmulT(xfB, cp2[i].v);
            cp->id = cp2[i].id;
            cp->id.features.flip = flip;
        }
    }
    m->pointCount = pointCount;
}

/* --------------------------------------------------------------- distance */
/* Shape adaptor for the GJK loop: a polygon or a single point. */
typedef struct { const b2Shape *poly; const b2XForm *xf; b2Vec2 point; } Support;

static b2Vec2 sup_first(const Support *s) { return s->poly ? poly_first_vertex(s->poly, s->xf) : s->point; }
static b2Vec2 sup_support(const Support *s, b2Vec2 d) { return s->poly ? poly_support(s->poly, s->xf, d) : s->point; }

static int32_t process_two(b2Vec2 *x1, b2Vec2 *x2, b2Vec2 *p1s, b2Vec2 *p2s, b2Vec2 *pts)
{
    b2Vec2 r = vneg(pts[1]);
    b2Vec2 d = vsub(pts[0], pts[1]);
    fx16 length = b2Vec2_Normalize(&d);
    fx16 lambda = vdot(r, d);
    if (lambda <= 0 || length < EPS) {
        *x1 = p1s[1]; *x2 = p2s[1];
        p1s[0] = p1s[1]; p2s[0] = p2s[1]; pts[0] = pts[1];
        return 1;
    }
    lambda = DV(lambda, length);
    *x1 = vadd(p1s[1], vmul(lambda, vsub(p1s[0], p1s[1])));
    *x2 = vadd(p2s[1], vmul(lambda, vsub(p2s[0], p2s[1])));
    return 2;
}

static int32_t process_three(b2Vec2 *x1, b2Vec2 *x2, b2Vec2 *p1s, b2Vec2 *p2s, b2Vec2 *pts)
{
    b2Vec2 a = pts[0], b = pts[1], c = pts[2];
    b2Vec2 ab = vsub(b, a), ac = vsub(c, a), bc = vsub(c, b);
    fx16 tn = -vdot(a, ac), td = vdot(c, ac);
    fx16 un = -vdot(b, bc), ud = vdot(c, bc);

    if (td <= 0 && ud <= 0) {
        *x1 = p1s[2]; *x2 = p2s[2];
        p1s[0] = p1s[2]; p2s[0] = p2s[2]; pts[0] = pts[2];
        return 1;
    }

    fx16 n = vcross(ab, ac);
    n = n < 0 ? -FX_ONE : (n > 0 ? FX_ONE : 0);
    fx16 vc = M(n, vcross(a, b));
    fx16 va = M(n, vcross(b, c));
    if (va <= 0 && un >= 0 && ud >= 0 && un + ud > 0) {
        fx16 lambda = DV(un, un + ud);
        *x1 = vadd(p1s[1], vmul(lambda, vsub(p1s[2], p1s[1])));
        *x2 = vadd(p2s[1], vmul(lambda, vsub(p2s[2], p2s[1])));
        p1s[0] = p1s[2]; p2s[0] = p2s[2]; pts[0] = pts[2];
        return 2;
    }
    fx16 vb = M(n, vcross(c, a));
    if (vb <= 0 && tn >= 0 && td >= 0 && tn + td > 0) {
        fx16 lambda = DV(tn, tn + td);
        *x1 = vadd(p1s[0], vmul(lambda, vsub(p1s[2], p1s[0])));
        *x2 = vadd(p2s[0], vmul(lambda, vsub(p2s[2], p2s[0])));
        p1s[1] = p1s[2]; p2s[1] = p2s[2]; pts[1] = pts[2];
        return 2;
    }
    fx16 denom = DV(FX_ONE, va + vb + vc);
    *x1 = vmul(denom, vadd(vadd(vmul(va, p1s[0]), vmul(vb, p1s[1])), vmul(vc, p1s[2])));
    *x2 = vmul(denom, vadd(vadd(vmul(va, p2s[0]), vmul(vb, p2s[1])), vmul(vc, p2s[2])));
    return 3;
}

static bool in_points(b2Vec2 w, const b2Vec2 *pts, int32_t count)
{
    const fx16 k_tolerance = 100 * EPS;
    for (int32_t i = 0; i < count; ++i) {
        b2Vec2 d = vabs(vsub(w, pts[i]));
        b2Vec2 m = vmax(vabs(w), vabs(pts[i]));
        if (d.x < M(k_tolerance, m.x + FX_ONE) && d.y < M(k_tolerance, m.y + FX_ONE)) return true;
    }
    return false;
}

static fx16 distance_generic(b2Vec2 *x1, b2Vec2 *x2, const Support *s1, const Support *s2)
{
    b2Vec2 p1s[3], p2s[3], pts[3];
    int32_t pointCount = 0;
    *x1 = sup_first(s1);
    *x2 = sup_first(s2);
    fx16 vSqr = 0;
    for (int32_t iter = 0; iter < 20; ++iter) {
        b2Vec2 v = vsub(*x2, *x1);
        b2Vec2 w1 = sup_support(s1, v);
        b2Vec2 w2 = sup_support(s2, vneg(v));
        vSqr = vdot(v, v);
        b2Vec2 w = vsub(w2, w1);
        fx16 vw = vdot(v, w);
        if (vSqr - vw <= M(655 /* 0.01f */, vSqr) || in_points(w, pts, pointCount)) {
            if (pointCount == 0) { *x1 = w1; *x2 = w2; }
            return fx_sqrt(vSqr);
        }
        switch (pointCount) {
        case 0:
            p1s[0] = w1; p2s[0] = w2; pts[0] = w;
            *x1 = p1s[0]; *x2 = p2s[0];
            ++pointCount;
            break;
        case 1:
            p1s[1] = w1; p2s[1] = w2; pts[1] = w;
            pointCount = process_two(x1, x2, p1s, p2s, pts);
            break;
        case 2:
            p1s[2] = w1; p2s[2] = w2; pts[2] = w;
            pointCount = process_three(x1, x2, p1s, p2s, pts);
            break;
        }
        if (pointCount == 3) return 0;

        fx16 maxSqr = -B2_FLT_MAX;
        for (int32_t i = 0; i < pointCount; ++i) maxSqr = fx_max(maxSqr, vdot(pts[i], pts[i]));
        /* 5.0 * B2_FLT_EPSILON * maxSqr: [exe 0x44775f] mul(mul(0x50000, 5), maxSqr),
           tested as vSqr <= that (jg continues the loop) */
        if (vSqr <= M(M(FX(5), EPS), maxSqr)) {
            v = vsub(*x2, *x1);
            vSqr = vdot(v, v);
            return fx_sqrt(vSqr);
        }
    }
    return fx_sqrt(vSqr);
}

static fx16 distance_cc(b2Vec2 *x1, b2Vec2 *x2, const b2Shape *c1, const b2XForm *xf1,
                        const b2Shape *c2, const b2XForm *xf2)
{
    b2Vec2 p1 = xmul(xf1, c1->localPosition);
    b2Vec2 p2 = xmul(xf2, c2->localPosition);
    b2Vec2 d = vsub(p2, p1);
    fx16 dSqr = vdot(d, d);
    fx16 r1 = c1->radius - b2_toiSlop;
    fx16 r2 = c2->radius - b2_toiSlop;
    fx16 r = r1 + r2;
    if (dSqr > M(r, r)) {
        fx16 dLen = b2Vec2_Normalize(&d);
        *x1 = vadd(p1, vmul(r1, d));
        *x2 = vsub(p2, vmul(r2, d));
        return dLen - r;
    } else if (dSqr > M(EPS, EPS)) {
        b2Vec2_Normalize(&d);
        *x1 = vadd(p1, vmul(r1, d));
        *x2 = *x1;
        return 0;
    }
    *x1 = p1;
    *x2 = *x1;
    return 0;
}

static fx16 distance_pc(b2Vec2 *x1, b2Vec2 *x2, const b2Shape *poly, const b2XForm *xf1,
                        const b2Shape *circle, const b2XForm *xf2)
{
    Support s1 = { poly, xf1, {0, 0} };
    Support s2 = { NULL, NULL, xmul(xf2, circle->localPosition) };
    fx16 distance = distance_generic(x1, x2, &s1, &s2);
    fx16 r = circle->radius - b2_toiSlop;
    if (distance > r) {
        distance -= r;
        b2Vec2 d = vsub(*x2, *x1);
        b2Vec2_Normalize(&d);
        *x2 = vsub(*x2, vmul(r, d));
    } else {
        distance = 0;
        *x2 = *x1;
    }
    return distance;
}

fx16 b2Distance(b2Vec2 *x1, b2Vec2 *x2, const b2Shape *s1, const b2XForm *xf1,
                const b2Shape *s2, const b2XForm *xf2)
{
    if (s1->type == e_circleShape && s2->type == e_circleShape)
        return distance_cc(x1, x2, s1, xf1, s2, xf2);
    if (s1->type == e_polygonShape && s2->type == e_circleShape)
        return distance_pc(x1, x2, s1, xf1, s2, xf2);
    if (s1->type == e_circleShape && s2->type == e_polygonShape)
        return distance_pc(x2, x1, s2, xf2, s1, xf1);
    if (s1->type == e_polygonShape && s2->type == e_polygonShape) {
        Support a = { s1, xf1, {0, 0} }, b = { s2, xf2, {0, 0} };
        return distance_generic(x1, x2, &a, &b);
    }
    return 0;
}

/* ----------------------------------------------------------------- sweeps */
void sweep_get_xform(const b2Sweep *sw, b2XForm *xf, fx16 t)
{
    if (FX_ONE - sw->t0 > EPS) {
        fx16 alpha = DV(t - sw->t0, FX_ONE - sw->t0);
        xf->position = vadd(vmul(FX_ONE - alpha, sw->c0), vmul(alpha, sw->c));
        fx16 angle = M(FX_ONE - alpha, sw->a0) + M(alpha, sw->a);
        mat_set_angle(&xf->R, angle);
    } else {
        xf->position = sw->c;
        mat_set_angle(&xf->R, sw->a);
    }
    xf->position = vsub(xf->position, mmul(&xf->R, sw->localCenter));
}

void sweep_advance(b2Sweep *sw, fx16 t)
{
    if (sw->t0 < t && FX_ONE - sw->t0 > EPS) {
        fx16 alpha = DV(t - sw->t0, FX_ONE - sw->t0);
        sw->c0 = vadd(vmul(FX_ONE - alpha, sw->c0), vmul(alpha, sw->c));
        sw->a0 = M(FX_ONE - alpha, sw->a0) + M(alpha, sw->a);
        sw->t0 = t;
    }
}

/* ---------------------------------------------------------- time of impact */
fx16 b2TimeOfImpact(const b2Shape *s1, const b2Sweep *sw1, const b2Shape *s2, const b2Sweep *sw2)
{
    fx16 r1 = s1->sweepRadius, r2 = s2->sweepRadius;
    fx16 t0 = sw1->t0;
    b2Vec2 v1 = vsub(sw1->c, sw1->c0);
    b2Vec2 v2_ = vsub(sw2->c, sw2->c0);
    fx16 omega1 = sw1->a - sw1->a0;
    fx16 omega2 = sw2->a - sw2->a0;
    fx16 alpha = 0;
    b2Vec2 p1, p2;
    int32_t iter = 0;
    fx16 targetDistance = 0;
    const fx16 tol = M(0x0ccd /* 0.05f */, b2_toiSlop);

    for (;;) {
        fx16 t = M(FX_ONE - alpha, t0) + alpha;
        b2XForm xf1, xf2;
        sweep_get_xform(sw1, &xf1, t);
        sweep_get_xform(sw2, &xf2, t);
        fx16 distance = b2Distance(&p1, &p2, s1, &xf1, s2, &xf2);
        if (iter == 0) {
            if (distance > M(FX(2), b2_toiSlop))
                targetDistance = M(0x18000 /* 1.5f */, b2_toiSlop);
            else
                targetDistance = fx_max(tol, distance - M(K_HALF, b2_toiSlop));
        }
        if (distance - targetDistance < tol || iter == 20) break;

        b2Vec2 normal = vsub(p2, p1);
        b2Vec2_Normalize(&normal);
        fx16 bound = vdot(normal, vsub(v1, v2_)) + M(fx_abs(omega1), r1) + M(fx_abs(omega2), r2);
        if (fx_abs(bound) < EPS) { alpha = FX_ONE; break; }
        fx16 newAlpha = alpha + DV(distance - targetDistance, bound);
        if (newAlpha < 0 || FX_ONE < newAlpha) { alpha = FX_ONE; break; }
        if (newAlpha < M(FX_ONE + 100 * EPS, alpha)) break;
        alpha = newAlpha;
        ++iter;
    }
    return alpha;
}
