/*
 * filter.h - the contact filter Coropata's world uses.
 *
 * Verified in coropata.exe: the world created at 0x405d50 never calls
 * SetContactFilter. Its b2World::m_contactFilter (world+0x19260) keeps the
 * constructor's value, &b2_defaultFilter (0x4afc74, vtable 0x4956fc,
 * ShouldCollide 0x44f0d0). That is the stock Box2D 2.0.1 rule:
 *   same non-zero groupIndex -> collide iff group > 0;
 *   otherwise (mask1 & cat2) && (cat1 & mask2).
 * The object 0x4af888 that 0x405d50 installs is the game's contact
 * *listener* (world+0x19264, vtable 0x495508: Add 0x406810,
 * Persist 0x406860, Remove 0x405b30 (empty), Result 0x406a00). It drives
 * gameplay reactions and is not part of collision filtering.
 *
 * So all per-part collision behaviour comes from each shape's filter data
 * (categoryBits / maskBits / groupIndex) set by the part creators
 * (see parts.c and docs/PARTS.md). No body or shape userData is needed.
 */
#ifndef CORO_FILTER_H
#define CORO_FILTER_H

#include <stdbool.h>
#include "../b2/b2.h"

bool game_should_collide(void *ctx, b2Shape *s1, b2Shape *s2);

/* Pass to b2World_SetContactFilter (equivalent to installing none). */
extern const b2ContactFilter g_gameContactFilter;

#endif
