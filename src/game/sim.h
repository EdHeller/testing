/*
 * sim.h - one running stage: a Box2D world set up like the original game
 * plus the physics of every placed part. No SDL dependency.
 *
 * World setup mirrors coropata.exe 0x405d50:
 *   worldAABB (-28,-28)-(56,56) m, gravity (0, +20) m/s^2 (y points down),
 *   doSleep = true, the game's contact filter.
 * One step mirrors 0x405f80: b2World_Step(world, 0x889 (1/30 s), 5).
 *
 * Coordinates: stage values are DS fx32 pixels (20.12), which are used raw
 * as Box2D 16.16 metres, so 1 m == 16 px and px = raw / 4096.
 */
#ifndef CORO_SIM_H
#define CORO_SIM_H

#include <stdint.h>
#include <stdbool.h>
#include "../b2/b2.h"
#include "../assets/assets.h"
#include "parts.h"
#include "anim.h"

#define SIM_TIMESTEP    ((fx16)0x889)   /* 1/30 s as the exe passes it */
#define SIM_ITERATIONS  5
#define SIM_HZ          30

/* Conversions between raw 16.16 / fx32 values and pixels. */
#define SIM_RAW_PER_PX  4096
static inline double sim_raw_to_px(int32_t raw) { return raw / 4096.0; }
static inline int32_t sim_px_to_raw(double px)
{
    double r = px * 4096.0;
    return (int32_t)(r >= 0 ? r + 0.5 : r - 0.5);
}

typedef struct SimPart {
    int index;          /* index into Sim.stage.objs (-1: spawned while running) */
    StageObj obj;       /* the object as it was created */
    PartPhys phys;      /* bodies/joints (empty when nothing was created) */
    bool hasPhysics;
    /* ---- game logic (sim_game_start); unused by the plain physics sim ---- */
    bool gone;          /* destroyed by the game (fell out, picked up, popped...) */
    bool dying;         /* unlinked this frame; bodies go at the end of the frame */
    uint16_t id;        /* exe obj+0x70 */
    uint32_t flags;     /* exe obj+0x6c (bit 0 mirror, 0x20 = remove) */
    uint32_t key;       /* frame-order key (exe 0x441200) */
    int next;           /* next part in frame order, -1 = end */
    Anim anim;          /* the part's sprite clock (obj+0x58) */
    Anim anim2;         /* second sprite (Himawari: carried item, obj+0x7c) */
    /* part fields of the exe object from +0x74 on: shape[(off-0x74)/4] and
       v[(off-0x74)/4] (one meaning per offset), b73 = byte +0x73 */
    b2Shape *shape[16];
    int32_t v[16];
    uint8_t b73;
    /* flashlight (25) beam, for drawing: segment i from (beam[i][0], [1])
       to ([2], [3]) (exe +0x88 / +0xb0 / +0xd8 / +0x100), and the lens
       focus line (+0x128..+0x134) */
    int32_t beam[10][4];
    int32_t focus[4];
} SimPart;

struct Game;

typedef struct Sim {
    b2World *world;
    Stage stage;        /* deep copy owned by the sim */
    int nparts;
    SimPart *parts;     /* nparts entries; body userData points here */
    uint32_t steps;     /* steps since the last (re)build */
    int cap;            /* allocated entries of parts[] (>= nparts) */
    struct Game *game;  /* non-NULL while game logic runs (sim_game_start) */
} Sim;

/* Builds the world from a copy of `stage`. Returns false on allocation
   failure (the Sim is then left empty but safe to free). */
bool sim_init(Sim *sim, const Stage *stage);
void sim_free(Sim *sim);
/* Throws the world away and rebuilds it from the stored stage. */
void sim_reset(Sim *sim);
/* Replaces the stored stage (deep copy) and rebuilds. */
bool sim_set_stage(Sim *sim, const Stage *stage);
void sim_step(Sim *sim);

/* The SimPart a body belongs to (NULL for the ground body / foreign bodies). */
SimPart *sim_part_of_body(Sim *sim, b2Body *b);

/* Topmost part (highest stage index wins, i.e. drawn last) whose shapes
   contain the point. x, y in raw fx32 pixel units. Parts with no physics
   are hit within `fallback_radius_px` of their anchor. Returns the part
   index (== stage object index) or -1. Sensors are only considered when
   nothing solid is hit. */
int sim_part_at(Sim *sim, int32_t x, int32_t y, double fallback_radius_px);

/* Axis-aligned bounds (pixels) of a part's shapes in their current pose.
   Returns false if the part has no shapes. */
bool sim_part_bounds(Sim *sim, int part, double *x0, double *y0, double *x1, double *y1);

/* True when a solid shape of the part overlaps a solid shape of another
   part by more than tol_px (placement legality). */
bool sim_part_overlaps(Sim *sim, int part, double tol_px);

/* The order (stage object indices) in which the game creates the parts'
   physics; order[] must hold st->nobj entries. sim_init uses it. */
void sim_spawn_order(const Stage *st, int *order);

/* ------------------------------------------------------------------ */
/* Game logic (docs/GAMEPLAY.md)                                       */
/* ------------------------------------------------------------------ */
/* Rebuilds the world from the stored stage and switches the game logic on:
   every sim_step then runs one frame of the exe's running scene (contact
   listener reset, world step, contact handlers, clear test, every part's
   frame function in the game's order, out-of-bounds/removal manager).
   stageId selects the clear condition (stagedata_u.csv column 3 == id).
   Returns false on allocation failure. */
bool sim_game_start(Sim *sim, int stageId);
/* Back to the plain physics sim (rebuilds the world). */
void sim_game_stop(Sim *sim);
bool sim_game_running(const Sim *sim);
/* Himawari's mood and energy (0..1500) while the game runs; false otherwise */
bool sim_hima_stats(const Sim *sim, int *mood, int *energy);
/* Himawari's body position in px while the game runs; false otherwise */
bool sim_hima_pos(const Sim *sim, double *x, double *y);
/* Step at which the stage's clear condition first held (0 = not yet). */
uint32_t sim_game_cleared(const Sim *sim);
/* false when the stage's clear condition is not ported */
bool sim_game_clear_known(const Sim *sim);
/* Event counters (exe 0x4bc3c0); n = 0..15, see game.h GC_*. */
int sim_game_counter(const Sim *sim, int n);
/* The game's ropes (iron ball strings, balloon strings, ...): how many
   there are, and the points of rope i in px (returns the count, <= max). */
int sim_rope_count(const Sim *sim);
int sim_rope_points(const Sim *sim, int i, double *xs, double *ys, int max);
/* Port-only, for the solver: the (a, b) part-type touch pairs the stage's
   clear test checks (part of type a touching one of type b). */
int sim_game_goals(Sim *sim, int (*pairs)[2], int max);
/* Port-only, for the solver: bit k set when the clear test reads event
   counter k (GC_*; Himawari's collapse check is left out). Valid after
   sim_game_goals. */
uint32_t sim_game_want_counters(const Sim *sim);

/* Himawari's state (0x4b1728): the high byte is what she is doing, the low
   byte the step within it (HS_SWITCH + 1 is the second step of pressing a
   switch). */
enum {
    HS_WALK     = 0x100,
    HS_AIRBORNE = 0x200,
    HS_STAND    = 0x300,   /* standing still (anim 6) */
    HS_BANANA   = 0x400,   /* stepped on a banana */
    HS_KICK     = 0x500,
    HS_REACH    = 0x600,   /* reach for an object, lift it, throw it */
    HS_NOTICE   = 0x700,   /* noticed something */
    HS_HIT      = 0x800,
    HS_SWITCH   = 0x900,   /* press a switch */
    HS_EAT      = 0xa00,
    HS_HOLD     = 0xb00,   /* hold something up */
    HS_COLLAPSE = 0xc00,
    HS_RIDE     = 0xd00,   /* ride Fuji-2 */
    HS_SLIP     = 0xe00,   /* slipping on a hazard */
};

/* Renderer view of one part (index into Sim.parts). */
typedef struct SimPartView {
    int type;
    bool gone;              /* destroyed: draw nothing */
    bool mirrored;          /* flags bit 0 */
    int animSet, anim, cell;/* sprite set/animation/cell (-1 when none) */
    int32_t animTime;       /* 20.12 ticks into the animation */
    int carrySet, carryAnim, carryCell;  /* second sprite (Himawari's carried item) */
    int state;              /* main state word: Himawari 0x100.. (see GAMEPLAY.md),
                               banana 0/1/2, balloon 0 float / 1-2 popped, ... */
    bool popped;            /* balloons: burst */
    int nropes;             /* strings to draw (balloon string etc.) */
    double rope[2][4];      /* x0,y0,x1,y1 in pixels */
} SimPartView;
bool sim_part_view(const Sim *sim, int part, SimPartView *out);
/* Himawari's mood / stamina (0..1500), false when there is none. */
bool sim_game_himawari(const Sim *sim, int *mood, int *energy, int *state);

/* Deep copy helpers for Stage (used by the editor's undo stack too). */
bool sim_stage_copy(Stage *dst, const Stage *src);

#endif
