/*
 * test_parts - creates every part type with src/game/parts.c and compares
 * the resulting Box2D bodies/shapes/joints with the state coropata.exe
 * produced for the same placement (tests/data/parts_expected.txt, recorded
 * in the emulator by tools/re/parts/sweep.py + gen_parts.py).
 *
 * usage: test_parts [parts_expected.txt] [-v]
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "game/parts.h"
#include "game/filter.h"
#include "b2/b2_internal.h"

static FILE *open_data(int argc, char **argv, const char *name)
{
    char path[4096];
    FILE *f;
    if (argc > 1 && argv[1][0] != '-') return fopen(argv[1], "r");
    const char *env = getenv("CORO_TEST_DATA");
    if (env) {
        snprintf(path, sizeof path, "%s/%s", env, name);
        if ((f = fopen(path, "r"))) return f;
    }
    snprintf(path, sizeof path, "%s", __FILE__);
    char *slash = strrchr(path, '/');
    if (slash) {
        snprintf(slash + 1, sizeof path - (size_t)(slash + 1 - path), "data/%s", name);
        if ((f = fopen(path, "r"))) return f;
    }
    snprintf(path, sizeof path, "tests/data/%s", name);
    return fopen(path, "r");
}

static int verbose, nfail_fields;
static char ctx[128];

static void chk(const char *what, int idx, long long got, long long want)
{
    if (got == want) return;
    nfail_fields++;
    if (verbose || nfail_fields <= 40)
        printf("  %s: %s[%d] got %lld want %lld\n", ctx, what, idx, got, want);
}

/* parse the numbers after a keyword */
static int nums(const char *s, long long *v, int max)
{
    int n = 0;
    char *end;
    while (n < max) {
        long long x = strtoll(s, &end, 10);
        if (end == s) break;
        v[n++] = x;
        s = end;
    }
    return n;
}

static b2World *make_world(void)
{
    b2AABB aabb;
    aabb.lowerBound = b2V(-28 * 65536, -28 * 65536);
    aabb.upperBound = b2V(56 * 65536, 56 * 65536);
    b2World *w = b2World_Create(&aabb, b2V(0, 20 * 65536), true);
    b2World_SetContactFilter(w, &g_gameContactFilter);
    return w;
}

/* shapes of body b in creation order (the body list is LIFO) */
static int body_shapes(b2Body *b, b2Shape **out, int max)
{
    int n = 0, i;
    for (b2Shape *s = b->shapeList; s && n < max; s = s->next) out[n++] = s;
    for (i = 0; i < n / 2; i++) { b2Shape *t = out[i]; out[i] = out[n - 1 - i]; out[n - 1 - i] = t; }
    return n;
}

int main(int argc, char **argv)
{
    FILE *f = open_data(argc, argv, "parts_expected.txt");
    char line[8192];
    int ncase = 0, nbad = 0, i;
    for (i = 1; i < argc; i++) if (!strcmp(argv[i], "-v")) verbose = 1;
    if (!f) { printf("parts_expected.txt not found\n"); return 1; }

    b2World *w = NULL;
    PartPhys pp;
    int bi = 0, si = 0, ji = 0, before = 0;
    int shape_next[PART_MAX_BODIES];
    long long v[256];
    while (fgets(line, sizeof line, f)) {
        if (line[0] == '#' || line[0] == '\n') continue;
        if (!strncmp(line, "case", 4)) {
            nums(line + 4, v, 6);
            snprintf(ctx, sizeof ctx, "type %lld flags %lld x %lld y %lld a %lld p %lld",
                     v[0], v[1], v[2], v[3], v[4], v[5]);
            w = make_world();
            part_create_physics(w, (int)v[0], (int32_t)v[2], (int32_t)v[3], (uint16_t)v[4],
                                (uint32_t)v[5], (uint32_t)v[1], &pp, &pp);
            bi = si = ji = 0;
            memset(shape_next, 0, sizeof shape_next);
            before = nfail_fields;
            ncase++;
        } else if (!strncmp(line, "body", 4)) {
            int n = nums(line + 4, v, 13);
            (void)n;
            if (bi >= pp.nbodies) { chk("body-missing", bi, 0, 1); bi++; continue; }
            b2Body *b = pp.bodies[bi];
            long long got[13] = { b->xf.position.x, b->xf.position.y, b->sweep.c0.x, b->sweep.c0.y,
                                  b->xf.R.col1.x, b->xf.R.col1.y, b->sweep.a,
                                  b->sweep.localCenter.x, b->sweep.localCenter.y,
                                  b->mass, b->invMass, b->I, b->invI };
            static const char *nm[13] = { "pos.x", "pos.y", "c0.x", "c0.y", "R.c1.x", "R.c1.y", "a",
                                          "lc.x", "lc.y", "mass", "invMass", "I", "invI" };
            for (i = 0; i < 13; i++) chk(nm[i], bi, got[i], v[i]);
            bi++;
        } else if (!strncmp(line, "shape", 5)) {
            int n = nums(line + 5, v, 256);
            int b = (int)v[0];
            b2Shape *list[64];
            if (b < 0 || b >= pp.nbodies) { chk("shape-body", si++, b, -99); continue; }
            int cnt = body_shapes(pp.bodies[b], list, 64);
            if (shape_next[b] >= cnt) { chk("shape-missing", si++, 0, 1); continue; }
            b2Shape *s = list[shape_next[b]++];
            long long hd[9] = { s->type, s->sweepRadius, s->density, s->friction, s->restitution,
                                s->filter.categoryBits, s->filter.maskBits, s->filter.groupIndex, s->isSensor };
            static const char *hn[9] = { "type", "sweepRadius", "density", "friction", "restitution",
                                         "cat", "mask", "group", "sensor" };
            for (i = 0; i < 9; i++) chk(hn[i], si, hd[i], v[1 + i]);
            if (v[1] == 0) {
                chk("lpos.x", si, s->localPosition.x, v[10]);
                chk("lpos.y", si, s->localPosition.y, v[11]);
                chk("radius", si, s->radius, v[12]);
            } else {
                int k = (int)v[10];
                chk("vcount", si, s->vertexCount, k);
                chk("centroid.x", si, s->centroid.x, v[11]);
                chk("centroid.y", si, s->centroid.y, v[12]);
                for (i = 0; i < k && i < s->vertexCount && 13 + 6 * k <= n; i++) {
                    chk("v.x", si, s->vertices[i].x, v[13 + 2 * i]);
                    chk("v.y", si, s->vertices[i].y, v[14 + 2 * i]);
                    chk("n.x", si, s->normals[i].x, v[13 + 2 * k + 2 * i]);
                    chk("n.y", si, s->normals[i].y, v[14 + 2 * k + 2 * i]);
                    chk("cv.x", si, s->coreVertices[i].x, v[13 + 4 * k + 2 * i]);
                    chk("cv.y", si, s->coreVertices[i].y, v[14 + 4 * k + 2 * i]);
                }
            }
            si++;
        } else if (!strncmp(line, "joint", 5)) {
            nums(line + 5, v, 7);
            if (ji >= pp.njoints) { chk("joint-missing", ji++, 0, 1); continue; }
            b2Joint *j = pp.joints[ji];
            b2Vec2 a1 = b2Joint_GetAnchor1(j), a2 = b2Joint_GetAnchor2(j);
            chk("jtype", ji, b2Joint_GetType(j), v[0]);
            chk("anchor1.x", ji, a1.x, v[3]); chk("anchor1.y", ji, a1.y, v[4]);
            chk("anchor2.x", ji, a2.x, v[5]); chk("anchor2.y", ji, a2.y, v[6]);
            ji++;
        } else if (!strncmp(line, "end", 3)) {
            chk("nbodies", 0, pp.nbodies, bi);
            chk("njoints", 0, pp.njoints, ji);
            if (nfail_fields != before) nbad++;
            part_destroy_physics(w, &pp);
            b2World_Destroy(w);
            w = NULL;
        }
    }
    fclose(f);
    printf("test_parts: %d/%d cases match (%d field mismatches)\n", ncase - nbad, ncase, nfail_fields);
    return nbad ? 1 : 0;
}
