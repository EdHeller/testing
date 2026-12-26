/*
 * game.h - internal interface of the gameplay layer (part behaviours,
 * Himawari, the contact listener, spawning/destroying parts, stage clear
 * conditions). The public entry points are in sim.h (sim_game_*).
 *
 * Everything here follows coropata.exe's running scene (state 4 of the
 * game scene 0x430fe0); addresses are given where each piece lives in the
 * exe. See docs/GAMEPLAY.md.
 */
#ifndef CORO_GAME_H
#define CORO_GAME_H

#include "sim.h"
#include "anim.h"
#include "../fx.h"

#define GAME_MAX_REC 256          /* the exe's record lists hold 0x100 */
#define GAME_MAX_SPAWN 512        /* parts created while running */
#define GAME_NCOUNTERS 16

/* Game event counters (exe 0x4bc3c0, bumped by 0x436ba0). */
enum {
    GC_STAR = 0, GC_THROW = 1, GC_EAT_RICEBALL = 2, GC_EAT_CANDY = 3,
    GC_EAT_CAKE = 4, GC_COLLAPSE = 5, GC_SLIP = 6, GC_FUJI2_RIDE = 7,
    GC_GEOTAIL = 8, GC_CANDLE = 9, GC_ROCKET = 10, GC_BALLOON_POP = 11,
    GC_BUBBLE = 12, GC_WATERMELON = 13, GC_BOMB = 14, GC_FUJI2 = 15
};

/* Himawari's globals (exe 0x4b16e0..0x4b17bc, 0x4bab80..). One per game:
   the exe keeps them in statics, so only one Himawari behaves at a time. */
typedef struct Himawari {
    SimPart *obj;
    b2Body *body, *wheel;         /* 0x4b1710, 0x4b16fc */
    b2Joint *joint;               /* 0x4b1778 */
    b2Shape *sFeet;               /* 0x4b1780 sensor under the feet */
    b2Shape *sPoly, *sHead;       /* 0x4b16e4, 0x4b1798 */
    b2Shape *sWheel;              /* 0x4b17b4 */
    b2Shape *sReach, *sNear;      /* 0x4b171c, 0x4b1730 */
    b2Shape *sTouch;              /* 0x4b1764 */
    b2Shape *sHand;               /* 0x4b16e8 */
    b2Shape *sSwitch;             /* 0x4b16e0 */
    int32_t state;                /* 0x4b1728 */
    int32_t animOn;               /* 0x4b172c */
    int32_t poseWant, pose;       /* 0x4b1734, 0x4b1760 */
    int32_t t;                    /* 0x4b1770 */
    uint16_t seCount;             /* 0x4b1740 frames to her next footstep / sound */
    int32_t air;                  /* 0x4b1754 frames since the wheel touched */
    int32_t land;                 /* 0x4b1704 */
    int32_t facing;               /* 0x4b1718: 0 = mirrored (flags bit 0) */
    int32_t motorSpeed, maxTorque;/* 0x4b1768, 0x4b16f8 */
    int16_t mood, energy;         /* 0x4b17b0, 0x4b1784 (0..1500) */
    int32_t moodLv, energyLv;     /* 0x4b1714, 0x4b173c */
    int32_t tilt;                 /* 0x4b17a8 target angle */
    int32_t upright;              /* 0x4b1794 */
    b2Body *held, *heldSeen;      /* 0x4b178c, 0x4b16f0 */
    int32_t heldType;             /* 0x4b176c (0x51 = none) */
    int32_t carryType;            /* 0x4b17a0 desc of the carried sprite, -1 none */
    uint16_t targetId, lastId;    /* 0x4b17bc, 0x4b1750 */
    int32_t nextState;            /* 0x4b1738 */
    uint8_t slip, slipDir;        /* 0x4b1466, 0x4b1465 */
    b2Vec2 groundVel, groundVelPrev; /* 0x4bab94, 0x4bab80 */
    fx16 maxImpulse;              /* 0x4b1758 */
    int32_t butterfly, butterflyDir; /* 0x4b1788, 0x4b1790 */
    int32_t pushBox, pushT;       /* 0x4b179c, 0x4b17a4 */
    int32_t handFree;             /* 0x4b1744 */
    int32_t grabNow;              /* 0x4b1774 */
    int32_t t17ac, t16f4, t174c, t1720, t175c, t177c;
    /* motion history (0x42bec0): 32 frames of (dpos, dangle, dvel) */
    int idx;                      /* 0x4b1708 */
    int32_t ring[32][5];          /* 0x4babc0 */
    b2Vec2 sumAbsPos;             /* 0x4baba8 */
    int32_t sumAbsAng;            /* 0x4b1748 */
    b2Vec2 sumAbsVel;             /* 0x4bae4c */
    b2Vec2 sumPos;                /* 0x4bae54 */
    int32_t sumAng;               /* 0x4b1724 */
    b2Vec2 sumVel;                /* 0x4bab88 */
    b2Vec2 avgPos;                /* 0x4bae40 */
    int32_t avgAng;               /* 0x4b17b8 */
    b2Vec2 avgVel;                /* 0x4bae5c */
    b2Vec2 prevPos;               /* 0x4baba0 */
    int32_t prevAng;              /* 0x4b1700 */
    b2Vec2 pos;                   /* 0x4babb0 last recorded position */
} Himawari;

/* Verlet rope of the iron ball and the hanging board (exe class at
   0x45a6a0, 0x2c bytes). The game draws it, but scissors cut a rope by
   intersecting a segment with its points, so its motion is ported too. */
typedef struct GameRope {
    int n;                        /* +0x00 point count */
    fx16 *x, *y, *ox, *oy, *vx, *vy; /* +0x04.. positions, previous, velocity */
    fx16 grav;                    /* +0x1c added to vy each step */
    fx16 seg;                     /* +0x20 rest length of one link */
    uint8_t iters;                /* +0x24 relaxation passes */
    uint8_t relax;                /* +0x25 1..4, pull of the straight fit */
    fx16 len2;                    /* +0x28 squared end distance at creation */
} GameRope;
#define GAME_MAX_ROPES 64

#include "part_slots.h"

typedef struct Game {
    Sim *sim;
    int stageId;
    int clearCond;
    int16_t counters[GAME_NCOUNTERS];
    int16_t hold;                 /* 0x4bc3e0: frames a clear touch has held */
    /* contact listener records (0x4b4aa8, 0x4b7ab8, 0x4b9ec0) */
    int npersist, nresult, ntouch;
    b2ContactPoint persist[GAME_MAX_REC];
    b2ContactResult result[GAME_MAX_REC];
    b2ContactPoint touch[GAME_MAX_REC];
    b2ContactListener listener;
    uint16_t nextId;              /* 0x4b17d4 */
    int head;                     /* first part in frame order, -1 none */
    int16_t mood0, energy0;       /* stage start values (0x4b170c, 0x4b16ec) */
    Himawari hima;
    bool haveHima;
    GameRope *ropes[GAME_MAX_ROPES]; /* a part keeps index + 1 */
    int nropes;
    int cleared;                  /* step at which the clear test passed, 0 = not */
    /* port-only, for the solver: the (a, b) part-type touch pairs the clear
       test has asked about; while collecting, the test sees Himawari as fine
       and every touch as made so it reaches all of its touch checks */
    uint8_t goal[8][2];
    int ngoal;
    uint32_t wantCounters;        /* bit k: the test reads event counter k */
    bool collecting;
    uint32_t frames;
    /* impact sound (0x406100 / 0x406260 / 0x4063f0): bodies that made a new
       contact this step and the normal impulse they took */
    struct { b2Body *body; fx16 impulse; } impact[32];
    int nimpact;
    /* port-only: sound effects asked for (0x470500) since the front end
       last took them; the simulation never reads these */
    uint8_t sounds[16];
    int nsounds;
} Game;

/* the SE numbers the part code plays (the exe's pushes to 0x470500) */
enum {
    SE_BOMB = 21, SE_FUJI2_START = 22, SE_GEOTAIL = 23, SE_BALLOON = 24,
    SE_EGG = 25, SE_MELON = 26, SE_FLOOR_BREAK = 27, SE_STAR = 28,
    SE_ROCKET = 29, SE_SWITCH = 30, SE_CANDLE = 31, SE_CATAPULT = 32,
    SE_SCISSORS = 33, SE_JACKBOX = 34, SE_PUNCHER = 35, SE_SPRING = 36,
    SE_BUBBLE = 37, SE_FUJI2_ENGINE = 43, SE_BRIDGE = 44,
    /* Himawari */
    SE_THROW = 8, SE_HIT = 9, SE_EAT = 10, SE_BANANA = 11, SE_KICK = 12,
    SE_SLIP = 13, SE_COLLAPSE = 14, SE_HOLD_UP = 15, SE_NOTICE = 16, SE_STEP = 17,
};
/* 0x470500: ask for sound effect n (played by the front end, if any) */
static inline void game_sound(Game *g, int n)
{
    if (g->nsounds < (int)sizeof g->sounds) g->sounds[g->nsounds++] = (uint8_t)n;
}

/* --- game.c --- */
/* 0x4413f0: create a part while running (thrown objects, ...). Returns the
   new part or NULL when out of room. */
SimPart *game_spawn(Game *g, int type, int32_t x, int32_t y, uint16_t angle, uint32_t flags);
/* 0x40ff10: ask the manager to remove the part at the end of the frame. */
static inline void game_kill(SimPart *p) { if (p) p->flags |= 0x20u; }
/* 0x436ba0 */
static inline void game_count(Game *g, int n) { if (n >= 0 && n < GAME_NCOUNTERS) g->counters[n]++; }
/* The part a shape belongs to (NULL for the ground). */
SimPart *game_part_of_shape(Game *g, b2Shape *s);
/* desc flags word (descriptor +0x18) */
uint32_t game_desc_flags(int type);
/* Whether the player may turn or flip a part they put down (exe 0x43be00
   hides the buttons): descriptor flag 2 = no rotate buttons, flag 1 = no
   flip button. The same rule holds on every stage. */
static inline bool part_can_rotate(int type) { return !(game_desc_flags(type) & 2); }
static inline bool part_can_flip(int type) { return !(game_desc_flags(type) & 1); }
/* rounding 16.16 multiply of the game code (0x40f930) */
static inline fx16 game_mul(fx16 a, fx16 b)
{
    return (fx16)(((int64_t)a * b + 0x8000) >> 16);
}
static inline fx16 game_len2(b2Vec2 v) { return game_mul(v.x, v.x) + game_mul(v.y, v.y); }
static inline fx16 game_abs(fx16 a) { return a < 0 ? -a : a; }

/* ropes (game.c). rope_new returns index + 1 (0 when out of room). */
int rope_new(Game *g, fx16 x0, fx16 y0, fx16 x1, fx16 y1, fx16 grav, fx16 seg, int iters);
GameRope *rope_get(Game *g, int id);
int rope_copy(Game *g, int src, int from, int to);
void rope_delete(Game *g, int id);
/* 0x45adf0: one verlet step; pinA / pinB hold the first / last point */
void rope_step(GameRope *r, bool pinA, fx16 ax, fx16 ay, bool pinB, fx16 bx, fx16 by);
/* 0x45b290: follow both ends (straight fit while taut, verlet when slack) */
void rope_follow(GameRope *r, fx16 ax, fx16 ay, fx16 bx, fx16 by);
/* 0x45b5f0: first link crossed by the segment seg[4] = x1,y1,x2,y2, or -1 */
int rope_hit(const GameRope *r, const fx16 seg[4]);
/* 0x40f730: every uncut iron-ball / hanging-board rope the segment crosses
   is marked cut at that link */
void game_cut_ropes(Game *g, const fx16 seg[4]);

/* --- himawari.c --- */
void hima_init(Game *g, SimPart *p);
void hima_frame(Game *g, SimPart *p);
void hima_persist(Game *g, SimPart *p, const b2ContactPoint *c);
void hima_result(Game *g, SimPart *p, const b2ContactResult *r);

/* --- behaviour.c: per-type frame fn (obj+0x34) and contact handlers --- */
typedef void (*PartFrameFn)(Game *g, SimPart *p);
typedef void (*PartPersistFn)(Game *g, SimPart *p, const b2ContactPoint *c);
typedef void (*PartResultFn)(Game *g, SimPart *p, const b2ContactResult *r);
typedef struct PartBehaviour {
    PartFrameFn frame;
    PartPersistFn persist;        /* obj+0x60 */
    PartResultFn result;          /* obj+0x64 */
    void (*init)(Game *g, SimPart *p);   /* game state the create callback sets */
    void (*destroy)(Game *g, SimPart *p);/* body destruction order (+0x30) */
    bool ported;                  /* frame/handlers follow the exe */
} PartBehaviour;
extern const PartBehaviour g_partBehaviour[PART_COUNT];

/* --- clear.c --- */
/* Stage clear test (exe 0x49b310[cond]); returns 1 when cleared.
   *known is set false for conditions that are not ported. */
int game_clear_test(Game *g, int cond, bool *known);

#endif
