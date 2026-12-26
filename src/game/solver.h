/*
 * solver.h - finds part placements that clear a stage, by running the
 * ported game logic headlessly (used by tools/corosolve and by the game's
 * "solve" button). A search, not a learned model; see docs/SOLVER.md.
 */
#ifndef CORO_SOLVER_H
#define CORO_SOLVER_H

#include "assets/assets.h"

#include <stdbool.h>
#include <stdint.h>

#define SOLVE_MAXP 8

/* One placed part: angle as in stage files; flip 1 = mirrored (the flip
   button). Parts that can't be turned keep their default angle. */
typedef struct SolvePlace { int type; int32_t x, y; uint16_t angle; uint8_t flip; } SolvePlace;

typedef struct SolveResult {
    int result;                 /* 1 clear, 0 not found, -1 clear condition unknown */
    int step;                   /* step the stage cleared on */
    int trials;                 /* runs made */
    int np;
    SolvePlace pl[SOLVE_MAXP];
    double score;                 /* best progress score (no clear) */
} SolveResult;

typedef struct SolveOpts {
    int budget;                 /* runs allowed (default 3000) */
    int maxSteps;               /* steps a run may take (default 1800 = 60 s) */
    uint32_t seed;
    volatile int *cancel;       /* set non-zero to stop early (may be NULL) */
    volatile int *progress;     /* runs made so far (may be NULL) */
} SolveOpts;

/* One run: the stage plus the placements. Returns 1 clear, 0 not, -1 the
   stage's clear condition is unknown; *step = steps run; *score = progress
   made when it did not clear (higher is better). */
int solver_run(const Stage *base, int id, const SolvePlace *pl, int np, int maxSteps,
               int *step, double *score);

/* True when a placed part lies outside the drag area or where the game
   would refuse it: its placement shapes overlap another object's,
   Himawari and the stage's own parts included (placement.h). */
/* True when every placement keeps the game's rules: a part that can't be
   turned sits at its default angle, one that can't be flipped is unflipped. */
bool solver_follows_rules(const SolvePlace *pl, int np);

bool solver_overlaps(const Stage *base, const SolvePlace *pl, int np);

/* Searches placements of the stage's inventory. */
void solver_solve(const Stage *st, int id, const SolveOpts *o, SolveResult *r);

/* "type@x,y,angle[,1];..." (or "-") <-> placements; ",1" marks a flipped
   part */
void solver_format(char *buf, size_t n, const SolvePlace *pl, int np);
int solver_parse(const char *s, SolvePlace *pl, int max);

#endif
