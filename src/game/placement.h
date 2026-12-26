/*
 * placement.h - where the player may put a part down, as the original game
 * decides it (coropata.exe 0x441ea0, called from the drag code 0x43fd6a and
 * after every rotate / flip button press 0x43be00).
 *
 * The game does not test the physics shapes here. Every part type has its
 * own list of simple placement shapes (polygons and circles, place_shapes.c),
 * and a spot is refused when any shape of the part overlaps any shape of
 * any other object on the stage, the stage's own objects and Himawari
 * included. Himawari's list is her body (14 x 32 px) plus a circle for her
 * head, so nothing can be put down on top of her.
 *
 * All arithmetic is the game's 16.16 fixed point, so the answers match the
 * original exactly.
 */
#ifndef CORO_PLACEMENT_H
#define CORO_PLACEMENT_H

#include "assets/assets.h"
#include "parts.h"

#include <stdbool.h>
#include <stdint.h>

/* the fixed lists, indexed by part type; NULL for the types whose list
   is built from their size (see place_shape_list) */
extern const int32_t *const g_placeShapes[PART_COUNT];

/* The placement shape list of an object (its fixed list, or one built
   from its size into buf, which needs 11 words). NULL when it has none. */
const int32_t *place_shape_list(const StageObj *o, int32_t buf[11]);

/* Do two objects' placement shapes overlap? (0x441f20) */
bool place_objects_overlap(const StageObj *a, const StageObj *b);

/* Is object k of these n refused where it is, because it overlaps any of
   the others? (0x441ea0) */
bool place_blocked(const StageObj *objs, int n, int k);

#endif
