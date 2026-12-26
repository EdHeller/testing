/*
 * anim.c - sprite animation clock, see anim.h.
 */
#include "anim.h"

#include <string.h>

static const AnimSeq *seq_of(const Anim *a, int anim)
{
    if (a->set < 0 || a->set >= ANIM_NSETS) return NULL;
    const AnimSet *s = &g_animSets[a->set];
    if (anim < 0 || anim >= s->count) return NULL;
    return &s->seq[anim];
}

/* totals as the exe precomputes them at start-up (0x461aa0) */
static void seq_totals(const AnimSeq *q, int32_t *len, int32_t *n, int32_t *loop)
{
    int32_t l = 0, k = 0;
    if (!q) { *len = 0; *n = 0; *loop = 0; return; }
    while (k < q->count && q->frames[k][0] >= 0) { l += q->frames[k][1]; k++; }
    *len = l;
    *n = k;
    *loop = (k < q->count && q->frames[k][0] == -1) ? 1 : 0;
}

/* The exe compares against (float)(len << 12) +- 0.5 truncated back to an
   integer, which is len << 12 for every length in the tables. */
static int32_t end_time(int32_t len) { return (int32_t)((uint32_t)len << 12); }

/* 0x4667d0 */
static void recompute(Anim *a, int anim)
{
    const AnimSeq *q = seq_of(a, anim);
    a->cur = (uint16_t)anim;
    seq_totals(q, &a->len, &a->nframes, &a->loop);
    if (a->time == 0 || a->len == 0) { a->frame = 0; a->sub = 0; return; }
    if (a->time >= end_time(a->len) && !a->loop) {
        a->frame = a->nframes - 1;
        a->sub = 0;
        return;
    }
    uint32_t r = ((uint32_t)a->time >> 12) % (uint32_t)a->len;
    int k = 0;
    while (q && k < q->count && q->frames[k][0] >= 0 && r >= (uint32_t)q->frames[k][1]) {
        r -= (uint32_t)q->frames[k][1];
        k++;
    }
    a->frame = k;
    a->sub = (int32_t)r;
}

void anim_create(Anim *a, int set, int anim)
{
    memset(a, 0, sizeof *a);
    a->on = true;
    a->set = (int16_t)set;
    recompute(a, anim);
}

void anim_free(Anim *a) { memset(a, 0, sizeof *a); }

void anim_set(Anim *a, int anim)
{
    if (!a->on) return;
    if (a->cur != (uint16_t)anim) {
        a->time = 0;
        recompute(a, anim);
    }
}

void anim_restart(Anim *a, int anim)
{
    if (!a->on) return;
    a->time = 0;
    if (a->cur != (uint16_t)anim) recompute(a, anim);
}

void anim_advance(Anim *a, int32_t dt)
{
    if (!a->on) return;
    a->time += dt;
    recompute(a, a->cur);
}

bool anim_playing(const Anim *a, int anim)
{
    if (!a->on) return false;
    if ((uint16_t)anim != a->cur) return true;
    if (a->time < 0) return false;
    return end_time(a->len) > a->time;
}

int anim_cell(const Anim *a)
{
    if (!a->on) return -1;
    const AnimSeq *q = seq_of(a, a->cur);
    if (!q || a->frame < 0 || a->frame >= q->count) return -1;
    int c = q->frames[a->frame][0];
    return c >= 0 ? c : -1;
}
