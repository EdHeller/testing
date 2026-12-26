/* b2_broadphase.c - sweep-and-prune broadphase and pair manager.
 * C port of Box2D 2.0.1 (zlib licence, see LICENSE-Box2D.txt). */
#include <stdlib.h>
#include <string.h>
#include "b2_internal.h"

/* ============================================================ pair manager */
static uint32_t pair_hash(uint32_t id1, uint32_t id2)
{
    uint32_t key = (id2 << 16) | id1;
    key = ~key + (key << 15);
    key = key ^ (key >> 12);
    key = key + (key << 2);
    key = key ^ (key >> 4);
    key = key * 2057;
    key = key ^ (key >> 16);
    return key;
}

static void pm_init(b2PairManager *pm, b2BroadPhase *bp, b2PairCallback cb)
{
    for (int32_t i = 0; i < B2_TABLE_CAPACITY; ++i) pm->hashTable[i] = B2_NULL_PAIR;
    pm->freePair = 0;
    for (int32_t i = 0; i < B2_MAX_PAIRS; ++i) {
        pm->pairs[i].proxyId1 = B2_NULL_PROXY;
        pm->pairs[i].proxyId2 = B2_NULL_PROXY;
        pm->pairs[i].userData = NULL;
        pm->pairs[i].status = 0;
        pm->pairs[i].next = (uint16_t)(i + 1);
    }
    pm->pairs[B2_MAX_PAIRS - 1].next = B2_NULL_PAIR;
    pm->pairCount = 0;
    pm->pairBufferCount = 0;
    pm->broadPhase = bp;
    pm->callback = cb;
}

static b2Pair *pm_find_h(b2PairManager *pm, int32_t id1, int32_t id2, uint32_t hash)
{
    int32_t index = pm->hashTable[hash];
    while (index != B2_NULL_PAIR &&
           !(pm->pairs[index].proxyId1 == id1 && pm->pairs[index].proxyId2 == id2))
        index = pm->pairs[index].next;
    return index == B2_NULL_PAIR ? NULL : &pm->pairs[index];
}

static b2Pair *pm_find(b2PairManager *pm, int32_t id1, int32_t id2)
{
    if (id1 > id2) { int32_t t = id1; id1 = id2; id2 = t; }
    return pm_find_h(pm, id1, id2, pair_hash((uint32_t)id1, (uint32_t)id2) & B2_TABLE_MASK);
}

static b2Pair *pm_add_pair(b2PairManager *pm, int32_t id1, int32_t id2)
{
    if (id1 > id2) { int32_t t = id1; id1 = id2; id2 = t; }
    uint32_t hash = pair_hash((uint32_t)id1, (uint32_t)id2) & B2_TABLE_MASK;
    b2Pair *pair = pm_find_h(pm, id1, id2, hash);
    if (pair) return pair;
    uint16_t idx = pm->freePair;
    pair = &pm->pairs[idx];
    pm->freePair = pair->next;
    pair->proxyId1 = (uint16_t)id1;
    pair->proxyId2 = (uint16_t)id2;
    pair->status = 0;
    pair->userData = NULL;
    pair->next = pm->hashTable[hash];
    pm->hashTable[hash] = idx;
    ++pm->pairCount;
    return pair;
}

static void *pm_remove_pair(b2PairManager *pm, int32_t id1, int32_t id2)
{
    if (id1 > id2) { int32_t t = id1; id1 = id2; id2 = t; }
    uint32_t hash = pair_hash((uint32_t)id1, (uint32_t)id2) & B2_TABLE_MASK;
    uint16_t *node = &pm->hashTable[hash];
    while (*node != B2_NULL_PAIR) {
        b2Pair *p = &pm->pairs[*node];
        if (p->proxyId1 == id1 && p->proxyId2 == id2) {
            uint16_t idx = *node;
            *node = p->next;
            void *ud = p->userData;
            p->next = pm->freePair;
            p->proxyId1 = B2_NULL_PROXY;
            p->proxyId2 = B2_NULL_PROXY;
            p->userData = NULL;
            p->status = 0;
            pm->freePair = idx;
            --pm->pairCount;
            return ud;
        }
        node = &p->next;
    }
    return NULL;
}

static void pm_buffer(b2PairManager *pm, b2Pair *pair)
{
    if (!(pair->status & PAIR_BUFFERED)) {
        pair->status |= PAIR_BUFFERED;
        pm->pairBuffer[pm->pairBufferCount].proxyId1 = pair->proxyId1;
        pm->pairBuffer[pm->pairBufferCount].proxyId2 = pair->proxyId2;
        ++pm->pairBufferCount;
    }
}

static void pm_add_buffered(b2PairManager *pm, int32_t id1, int32_t id2)
{
    b2Pair *pair = pm_add_pair(pm, id1, id2);
    pm_buffer(pm, pair);
    pair->status &= ~PAIR_REMOVED;
}

static void pm_remove_buffered(b2PairManager *pm, int32_t id1, int32_t id2)
{
    b2Pair *pair = pm_find(pm, id1, id2);
    if (!pair) return;
    pm_buffer(pm, pair);
    pair->status |= PAIR_REMOVED;
}

static void pm_commit(b2PairManager *pm)
{
    int32_t removeCount = 0;
    b2Proxy *proxies = pm->broadPhase->proxyPool;
    for (int32_t i = 0; i < pm->pairBufferCount; ++i) {
        b2Pair *pair = pm_find(pm, pm->pairBuffer[i].proxyId1, pm->pairBuffer[i].proxyId2);
        pair->status &= ~PAIR_BUFFERED;
        b2Proxy *p1 = &proxies[pair->proxyId1];
        b2Proxy *p2 = &proxies[pair->proxyId2];
        if (pair->status & PAIR_REMOVED) {
            if (pair->status & PAIR_FINAL)
                pm->callback.PairRemoved(pm->callback.ctx, p1->userData, p2->userData, pair->userData);
            pm->pairBuffer[removeCount].proxyId1 = pair->proxyId1;
            pm->pairBuffer[removeCount].proxyId2 = pair->proxyId2;
            ++removeCount;
        } else if (!(pair->status & PAIR_FINAL)) {
            pair->userData = pm->callback.PairAdded(pm->callback.ctx, p1->userData, p2->userData);
            pair->status |= PAIR_FINAL;
        }
    }
    for (int32_t i = 0; i < removeCount; ++i)
        pm_remove_pair(pm, pm->pairBuffer[i].proxyId1, pm->pairBuffer[i].proxyId2);
    pm->pairBufferCount = 0;
}

/* ============================================================== broadphase */
typedef struct { uint16_t lower[2], upper[2]; } BoundValues;

static inline bool bound_is_lower(const b2Bound *b) { return (b->value & 1) == 0; }
static inline bool bound_is_upper(const b2Bound *b) { return (b->value & 1) == 1; }

static int32_t binary_search(const b2Bound *bounds, int32_t count, uint16_t value)
{
    int32_t low = 0, high = count - 1;
    while (low <= high) {
        int32_t mid = (low + high) >> 1;
        if (bounds[mid].value > value) high = mid - 1;
        else if (bounds[mid].value < value) low = mid + 1;
        else return (uint16_t)mid;
    }
    return low;
}

b2BroadPhase *bp_create(const b2AABB *worldAABB, b2PairCallback cb)
{
    b2BroadPhase *bp = calloc(1, sizeof *bp);
    if (!bp) return NULL;
    pm_init(&bp->pairManager, bp, cb);
    bp->worldAABB = *worldAABB;
    bp->proxyCount = 0;
    b2Vec2 d = vsub(worldAABB->upperBound, worldAABB->lowerBound);
    bp->quantizationFactor.x = DV(FX(B2_BP_MAX), d.x);
    bp->quantizationFactor.y = DV(FX(B2_BP_MAX), d.y);
    for (int32_t i = 0; i < B2_MAX_PROXIES; ++i) {
        b2Proxy *p = &bp->proxyPool[i];
        p->lowerBounds[0] = i < B2_MAX_PROXIES - 1 ? (uint16_t)(i + 1) : B2_NULL_PROXY; /* SetNext */
        p->timeStamp = 0;
        p->overlapCount = B2_INVALID;
        p->userData = NULL;
    }
    bp->freeProxy = 0;
    bp->timeStamp = 1;
    bp->queryResultCount = 0;
    return bp;
}

void bp_destroy(b2BroadPhase *bp) { free(bp); }

bool bp_in_range(const b2BroadPhase *bp, const b2AABB *aabb)
{
    b2Vec2 d = vmax(vsub(aabb->lowerBound, bp->worldAABB.upperBound),
                    vsub(bp->worldAABB.lowerBound, aabb->upperBound));
    return fx_max(d.x, d.y) < 0;
}

static bool test_overlap_bv(const b2BroadPhase *bp, const BoundValues *b, const b2Proxy *p)
{
    for (int axis = 0; axis < 2; ++axis) {
        const b2Bound *bounds = bp->bounds[axis];
        if (b->lower[axis] > bounds[p->upperBounds[axis]].value) return false;
        if (b->upper[axis] < bounds[p->lowerBounds[axis]].value) return false;
    }
    return true;
}

/* Fixed -> uint16 conversion: integer part of a non-negative 16.16 value. */
static inline uint16_t q16(fx16 f) { return (uint16_t)(f >> 16); }

static void compute_bounds(const b2BroadPhase *bp, uint16_t *lower, uint16_t *upper, const b2AABB *aabb)
{
    b2Vec2 lo = bp->worldAABB.lowerBound, hi = bp->worldAABB.upperBound;
    b2Vec2 minV = vmax(lo, vmin(aabb->lowerBound, hi));
    b2Vec2 maxV = vmax(lo, vmin(aabb->upperBound, hi));
    lower[0] = q16(M(bp->quantizationFactor.x, minV.x - lo.x)) & (B2_BP_MAX - 1);
    upper[0] = q16(M(bp->quantizationFactor.x, maxV.x - lo.x)) | 1;
    lower[1] = q16(M(bp->quantizationFactor.y, minV.y - lo.y)) & (B2_BP_MAX - 1);
    upper[1] = q16(M(bp->quantizationFactor.y, maxV.y - lo.y)) | 1;
}

static void increment_timestamp(b2BroadPhase *bp)
{
    if (bp->timeStamp == B2_BP_MAX) {
        for (int32_t i = 0; i < B2_MAX_PROXIES; ++i) bp->proxyPool[i].timeStamp = 0;
        bp->timeStamp = 1;
    } else {
        ++bp->timeStamp;
    }
}

static void increment_overlap(b2BroadPhase *bp, int32_t proxyId)
{
    b2Proxy *p = &bp->proxyPool[proxyId];
    if (p->timeStamp < bp->timeStamp) {
        p->timeStamp = bp->timeStamp;
        p->overlapCount = 1;
    } else {
        p->overlapCount = 2;
        bp->queryResults[bp->queryResultCount++] = (uint16_t)proxyId;
    }
}

static void query_axis(b2BroadPhase *bp, int32_t *lowerOut, int32_t *upperOut,
                       uint16_t lowerValue, uint16_t upperValue,
                       b2Bound *bounds, int32_t boundCount, int axis)
{
    int32_t lowerQ = binary_search(bounds, boundCount, lowerValue);
    int32_t upperQ = binary_search(bounds, boundCount, upperValue);
    for (int32_t i = lowerQ; i < upperQ; ++i)
        if (bound_is_lower(&bounds[i])) increment_overlap(bp, bounds[i].proxyId);
    if (lowerQ > 0) {
        int32_t i = lowerQ - 1;
        int32_t s = bounds[i].stabbingCount;
        while (s) {
            if (bound_is_lower(&bounds[i])) {
                b2Proxy *p = &bp->proxyPool[bounds[i].proxyId];
                if (lowerQ <= p->upperBounds[axis]) {
                    increment_overlap(bp, bounds[i].proxyId);
                    --s;
                }
            }
            --i;
        }
    }
    *lowerOut = lowerQ;
    *upperOut = upperQ;
}

static void reindex(b2BroadPhase *bp, b2Bound *bounds, int axis, int32_t from, int32_t to)
{
    for (int32_t index = from; index < to; ++index) {
        b2Proxy *p = &bp->proxyPool[bounds[index].proxyId];
        if (bound_is_lower(&bounds[index])) p->lowerBounds[axis] = (uint16_t)index;
        else p->upperBounds[axis] = (uint16_t)index;
    }
}

uint16_t bp_create_proxy(b2BroadPhase *bp, const b2AABB *aabb, void *userData)
{
    uint16_t proxyId = bp->freeProxy;
    b2Proxy *proxy = &bp->proxyPool[proxyId];
    bp->freeProxy = proxy->lowerBounds[0];
    proxy->overlapCount = 0;
    proxy->userData = userData;

    int32_t boundCount = 2 * bp->proxyCount;
    uint16_t lowerValues[2], upperValues[2];
    compute_bounds(bp, lowerValues, upperValues, aabb);

    for (int axis = 0; axis < 2; ++axis) {
        b2Bound *bounds = bp->bounds[axis];
        int32_t lowerIndex, upperIndex;
        query_axis(bp, &lowerIndex, &upperIndex, lowerValues[axis], upperValues[axis], bounds, boundCount, axis);
        memmove(bounds + upperIndex + 2, bounds + upperIndex, (size_t)(boundCount - upperIndex) * sizeof(b2Bound));
        memmove(bounds + lowerIndex + 1, bounds + lowerIndex, (size_t)(upperIndex - lowerIndex) * sizeof(b2Bound));
        ++upperIndex;
        bounds[lowerIndex].value = lowerValues[axis];
        bounds[lowerIndex].proxyId = proxyId;
        bounds[upperIndex].value = upperValues[axis];
        bounds[upperIndex].proxyId = proxyId;
        bounds[lowerIndex].stabbingCount = lowerIndex == 0 ? 0 : bounds[lowerIndex - 1].stabbingCount;
        bounds[upperIndex].stabbingCount = bounds[upperIndex - 1].stabbingCount;
        for (int32_t index = lowerIndex; index < upperIndex; ++index) ++bounds[index].stabbingCount;
        reindex(bp, bounds, axis, lowerIndex, boundCount + 2);
    }
    ++bp->proxyCount;
    for (int32_t i = 0; i < bp->queryResultCount; ++i)
        pm_add_buffered(&bp->pairManager, proxyId, bp->queryResults[i]);
    pm_commit(&bp->pairManager);
    bp->queryResultCount = 0;
    increment_timestamp(bp);
    return proxyId;
}

void bp_destroy_proxy(b2BroadPhase *bp, int32_t proxyId)
{
    b2Proxy *proxy = &bp->proxyPool[proxyId];
    int32_t boundCount = 2 * bp->proxyCount;
    for (int axis = 0; axis < 2; ++axis) {
        b2Bound *bounds = bp->bounds[axis];
        int32_t lowerIndex = proxy->lowerBounds[axis];
        int32_t upperIndex = proxy->upperBounds[axis];
        uint16_t lowerValue = bounds[lowerIndex].value;
        uint16_t upperValue = bounds[upperIndex].value;
        memmove(bounds + lowerIndex, bounds + lowerIndex + 1, (size_t)(upperIndex - lowerIndex - 1) * sizeof(b2Bound));
        memmove(bounds + upperIndex - 1, bounds + upperIndex + 1, (size_t)(boundCount - upperIndex - 1) * sizeof(b2Bound));
        reindex(bp, bounds, axis, lowerIndex, boundCount - 2);
        for (int32_t index = lowerIndex; index < upperIndex - 1; ++index) --bounds[index].stabbingCount;
        query_axis(bp, &lowerIndex, &upperIndex, lowerValue, upperValue, bounds, boundCount - 2, axis);
    }
    for (int32_t i = 0; i < bp->queryResultCount; ++i)
        pm_remove_buffered(&bp->pairManager, proxyId, bp->queryResults[i]);
    pm_commit(&bp->pairManager);
    bp->queryResultCount = 0;
    increment_timestamp(bp);

    proxy->userData = NULL;
    proxy->overlapCount = B2_INVALID;
    proxy->lowerBounds[1] = B2_INVALID;
    proxy->upperBounds[0] = B2_INVALID;
    proxy->upperBounds[1] = B2_INVALID;
    proxy->lowerBounds[0] = bp->freeProxy;   /* SetNext */
    bp->freeProxy = (uint16_t)proxyId;
    --bp->proxyCount;
}

static inline void swap_bounds(b2Bound *a, b2Bound *b) { b2Bound t = *a; *a = *b; *b = t; }

void bp_move_proxy(b2BroadPhase *bp, int32_t proxyId, const b2AABB *aabb)
{
    if (proxyId == B2_NULL_PROXY || B2_MAX_PROXIES <= proxyId) return;
    if (aabb->upperBound.x - aabb->lowerBound.x < 0 || aabb->upperBound.y - aabb->lowerBound.y < 0) return;

    int32_t boundCount = 2 * bp->proxyCount;
    b2Proxy *proxy = &bp->proxyPool[proxyId];
    BoundValues nv, ov;
    compute_bounds(bp, nv.lower, nv.upper, aabb);
    for (int axis = 0; axis < 2; ++axis) {
        ov.lower[axis] = bp->bounds[axis][proxy->lowerBounds[axis]].value;
        ov.upper[axis] = bp->bounds[axis][proxy->upperBounds[axis]].value;
    }

    for (int axis = 0; axis < 2; ++axis) {
        b2Bound *bounds = bp->bounds[axis];
        int32_t lowerIndex = proxy->lowerBounds[axis];
        int32_t upperIndex = proxy->upperBounds[axis];
        uint16_t lowerValue = nv.lower[axis];
        uint16_t upperValue = nv.upper[axis];
        int32_t deltaLower = lowerValue - bounds[lowerIndex].value;
        int32_t deltaUpper = upperValue - bounds[upperIndex].value;
        bounds[lowerIndex].value = lowerValue;
        bounds[upperIndex].value = upperValue;

        if (deltaLower < 0) {   /* grow left */
            int32_t index = lowerIndex;
            while (index > 0 && lowerValue < bounds[index - 1].value) {
                b2Bound *bound = &bounds[index], *prev = bound - 1;
                int32_t prevId = prev->proxyId;
                b2Proxy *pp = &bp->proxyPool[prevId];
                ++prev->stabbingCount;
                if (bound_is_upper(prev)) {
                    if (test_overlap_bv(bp, &nv, pp)) pm_add_buffered(&bp->pairManager, proxyId, prevId);
                    ++pp->upperBounds[axis];
                    ++bound->stabbingCount;
                } else {
                    ++pp->lowerBounds[axis];
                    --bound->stabbingCount;
                }
                --proxy->lowerBounds[axis];
                swap_bounds(bound, prev);
                --index;
            }
        }
        if (deltaUpper > 0) {   /* grow right */
            int32_t index = upperIndex;
            while (index < boundCount - 1 && bounds[index + 1].value <= upperValue) {
                b2Bound *bound = &bounds[index], *next = bound + 1;
                int32_t nextId = next->proxyId;
                b2Proxy *np = &bp->proxyPool[nextId];
                ++next->stabbingCount;
                if (bound_is_lower(next)) {
                    if (test_overlap_bv(bp, &nv, np)) pm_add_buffered(&bp->pairManager, proxyId, nextId);
                    --np->lowerBounds[axis];
                    ++bound->stabbingCount;
                } else {
                    --np->upperBounds[axis];
                    --bound->stabbingCount;
                }
                ++proxy->upperBounds[axis];
                swap_bounds(bound, next);
                ++index;
            }
        }
        if (deltaLower > 0) {   /* shrink left */
            int32_t index = lowerIndex;
            while (index < boundCount - 1 && bounds[index + 1].value <= lowerValue) {
                b2Bound *bound = &bounds[index], *next = bound + 1;
                int32_t nextId = next->proxyId;
                b2Proxy *np = &bp->proxyPool[nextId];
                --next->stabbingCount;
                if (bound_is_upper(next)) {
                    if (test_overlap_bv(bp, &ov, np)) pm_remove_buffered(&bp->pairManager, proxyId, nextId);
                    --np->upperBounds[axis];
                    --bound->stabbingCount;
                } else {
                    --np->lowerBounds[axis];
                    ++bound->stabbingCount;
                }
                ++proxy->lowerBounds[axis];
                swap_bounds(bound, next);
                ++index;
            }
        }
        if (deltaUpper < 0) {   /* shrink right */
            int32_t index = upperIndex;
            while (index > 0 && upperValue < bounds[index - 1].value) {
                b2Bound *bound = &bounds[index], *prev = bound - 1;
                int32_t prevId = prev->proxyId;
                b2Proxy *pp = &bp->proxyPool[prevId];
                --prev->stabbingCount;
                if (bound_is_lower(prev)) {
                    if (test_overlap_bv(bp, &ov, pp)) pm_remove_buffered(&bp->pairManager, proxyId, prevId);
                    ++pp->lowerBounds[axis];
                    --bound->stabbingCount;
                } else {
                    ++pp->upperBounds[axis];
                    ++bound->stabbingCount;
                }
                --proxy->upperBounds[axis];
                swap_bounds(bound, prev);
                --index;
            }
        }
    }
}

void bp_commit(b2BroadPhase *bp) { pm_commit(&bp->pairManager); }

int32_t bp_query(b2BroadPhase *bp, const b2AABB *aabb, void **userData, int32_t maxCount)
{
    uint16_t lowerValues[2], upperValues[2];
    compute_bounds(bp, lowerValues, upperValues, aabb);
    int32_t lo, hi;
    query_axis(bp, &lo, &hi, lowerValues[0], upperValues[0], bp->bounds[0], 2 * bp->proxyCount, 0);
    query_axis(bp, &lo, &hi, lowerValues[1], upperValues[1], bp->bounds[1], 2 * bp->proxyCount, 1);
    int32_t count = 0;
    for (int32_t i = 0; i < bp->queryResultCount && count < maxCount; ++i, ++count)
        userData[i] = bp->proxyPool[bp->queryResults[i]].userData;
    bp->queryResultCount = 0;
    increment_timestamp(bp);
    return count;
}
