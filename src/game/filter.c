/* filter.c - see filter.h: the game uses Box2D's default contact filter. */
#include "filter.h"

bool game_should_collide(void *ctx, b2Shape *s1, b2Shape *s2)
{
    (void)ctx;
    return b2DefaultShouldCollide(s1, s2);
}

const b2ContactFilter g_gameContactFilter = { 0, game_should_collide };
