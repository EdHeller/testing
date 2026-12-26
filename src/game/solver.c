/*
 * solver.c - placement search over the ported game (see solver.h).
 *
 * Every candidate is checked for legality first (no overlap with any other
 * part, exact shapes with 1 px slack, inside the stage) and then run with
 * the game logic until the stage clears, Himawari is lost or the step limit
 * is hit. Runs that do not clear are scored by progress so the search can
 * climb towards a solution:
 *
 *   score = 1000 * (clear-condition counters raised: only those the test reads)
 *         + 800 * closeness of the parts the clear test wants touching
 *           (closest gap between their bounding boxes over the run, 0 px
 *           counts 1, 400 px or more counts 0; averaged over the pairs)
 *         + 600 * closeness of Himawari to what she must handle, when the
 *           test counts a throw (the parts she holds and throws, desc flag
 *           0x10) or eating (that food), measured the same way
 *         + furthest distance Himawari got from her start (px; halved when
 *           the stage has touch goals) + steps she survived / 10
 *   and for counters that need a particular thing to happen:
 *         + 500 * closeness of something moving to each star not yet
 *           taken (stars), Himawari to a Fuji-2 (riding), a dart to a
 *           balloon (popping);
 *         + light, when a candle or rocket must be lit (400) or a fuse
 *           could be (150, with a flashlight about): fire reaching a fuse
 *           or wick in the run, the flashlights being on (else Himawari
 *           near one), and a probe with every flashlight forced on: lit,
 *           or how near fire and correctly-heading beams come to the spots
 *           that would light; + 300 per rocket fuse lit.
 *
 * Search, for a budget of runs:
 *   1. nothing placed;
 *   2. "anchor" spots: on top of and beside every part of the stage and
 *      along Himawari's walking line, at the part's default angle, turned
 *      90 degrees and tilted 22.5 degrees either way (only parts the
 *      player may turn; the others are tried unflipped and flipped when
 *      the game allows flipping them);
 *   3. one part: then the whole 4 px grid (the game's placement grid);
 *      several parts: random anchor/grid combinations, aimed light
 *      setups (light_aim: a lens, mirror or flashlight placed so a focused
 *      beam reaches a fuse or wick), then hill climbing
 *      from the best scored one (move one part by 4..32 px, turn it, or
 *      re-pick its spot), restarting when it stalls. Turning
 *      and flipping follow the game's per-part rules (part_can_rotate,
 *      part_can_flip), so every answer can be put down in the game.
 */
#include "solver.h"
#include "game.h"
#include "parts.h"
#include "placement.h"
#include "sim.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint32_t rng_next(uint32_t *s) { *s = *s * 1664525u + 1013904223u; return *s >> 8; }

static void add_places(Stage *st, const SolvePlace *pl, int np)
{
    for (int i = 0; i < np; i++) {
        StageObj o;
        memset(&o, 0, sizeof o);
        o.type = (uint32_t)pl[i].type;
        o.x = pl[i].x;
        o.y = pl[i].y;
        o.angle = pl[i].angle;
        o.flags = pl[i].flip ? 1u : 0u;
        o.param = g_partInfo[pl[i].type].desc[8];
        stage_add_obj(st, &o);
    }
}

static void stage_size(const Stage *st, int *w, int *h)
{
    (void)st;
    *w = STAGE_W;     /* every stage plays in the same area */
    *h = STAGE_H;
}

bool solver_overlaps(const Stage *base, const SolvePlace *pl, int np)
{
    int W, H;
    stage_size(base, &W, &H);
    for (int i = 0; i < np; i++)
        if (pl[i].x < PLACE_MIN * 4096 - 0x8000 || pl[i].y < PLACE_MIN * 4096 - 0x8000 ||
            pl[i].x > PLACE_MAX_X * 4096 + 0x8000 || pl[i].y > PLACE_MAX_Y * 4096 + 0x8000) return true;   /* outside the drag area */
    /* the game's own test (placement.c) for each placed part against
       everything else */
    Stage st;
    if (!sim_stage_copy(&st, base)) return true;
    add_places(&st, pl, np);
    bool bad = false;
    for (int i = base->nobj; i < st.nobj && !bad; i++)
        if (place_blocked(st.objs, st.nobj, i)) bad = true;
    stage_free(&st);
    return bad;
}

/* closest bounding-box gap (px) between any part of type a and any of type
   b, for each goal pair, kept as the minimum over the run */
static void goal_gaps(Sim *sim, int (*goals)[2], int ngoal, double *gap)
{
    for (int g = 0; g < ngoal; g++)
        for (int i = 0; i < sim->nparts; i++) {
            SimPart *pi = &sim->parts[i];
            if ((int)pi->obj.type != goals[g][0] || pi->gone) continue;
            double a0, b0, a1, b1;
            if (!sim_part_bounds(sim, i, &a0, &b0, &a1, &b1)) continue;
            for (int j = 0; j < sim->nparts; j++) {
                SimPart *pj = &sim->parts[j];
                if (j == i || (int)pj->obj.type != goals[g][1] || pj->gone) continue;
                double c0, d0, c1, d1;
                if (!sim_part_bounds(sim, j, &c0, &d0, &c1, &d1)) continue;
                double dx = c0 > a1 ? c0 - a1 : a0 > c1 ? a0 - c1 : 0;
                double dy = d0 > b1 ? d0 - b1 : b0 > d1 ? b0 - d1 : 0;
                double d = sqrt(dx * dx + dy * dy);
                if (d < gap[g]) gap[g] = d;
            }
        }
}

/* part types Himawari must reach for the counters the clear test reads:
   the throw counter is raised only at the end of her hold-and-throw state
   (HS_HOLD + 2 in himawari.c), which she enters for
   parts with desc flag 0x10 (e.g. the radish); eating needs that food.
   Returns a 0/1 table indexed by type. */
static bool handle_targets(uint32_t want, uint8_t *tbl)
{
    bool any = false;
    memset(tbl, 0, PART_COUNT);
    for (int t = 0; t < PART_COUNT; t++) {
        if (t == PT_HIMAWARI) continue;
        uint32_t df = game_desc_flags(t);
        bool on = ((want >> GC_THROW) & 1) && (df & 0x10);
        on |= ((want >> GC_EAT_RICEBALL) & 1) && t == PT_RICEBALL;
        on |= ((want >> GC_EAT_CANDY) & 1) && t == PT_CANDY;
        on |= ((want >> GC_EAT_CAKE) & 1) && t == PT_CAKE;
        on |= ((want >> GC_FUJI2_RIDE) & 1) && t == PT_FUJI2;       /* she boards it */
        tbl[t] = on;
        any |= on;
    }
    return any;
}

/* closest bounding-box gap (px) from Himawari to a part marked in tbl */
static double hima_gap(Sim *sim, const uint8_t *tbl)
{
    double best = 1e9, a0 = 0, b0 = 0, a1 = 0, b1 = 0;
    int h = -1;
    for (int i = 0; i < sim->nparts && h < 0; i++)
        if (sim->parts[i].obj.type == PT_HIMAWARI && !sim->parts[i].gone) h = i;
    if (h < 0 || !sim_part_bounds(sim, h, &a0, &b0, &a1, &b1)) return best;
    for (int j = 0; j < sim->nparts; j++) {
        SimPart *pj = &sim->parts[j];
        if (pj->gone || pj->obj.type >= PART_COUNT || !tbl[pj->obj.type]) continue;
        double c0, d0, c1, d1;
        if (!sim_part_bounds(sim, j, &c0, &d0, &c1, &d1)) continue;
        double dx = c0 > a1 ? c0 - a1 : a0 > c1 ? a0 - c1 : 0;
        double dy = d0 > b1 ? d0 - b1 : b0 > d1 ? b0 - d1 : 0;
        double d = sqrt(dx * dx + dy * dy);
        if (d < best) best = d;
    }
    return best;
}

/* ---- light: flashlight beams, lenses and what fire lights ----
   Only fire lights a fuse or a candle: a lens-focused beam (the focus
   sensor two units, 32 px, past the hit point), a lit candle's flame or a
   flying rocket's exhaust (fire_shape, behaviour.c). A bare beam does
   nothing. A lens with angle L hit by a beam heading a focuses when
   a - L is in (0x1000, 0x7000), towards L + 0x4000, or in
   (0x9000, 0xf000), towards L - 0x4000; a mirror with angle m sends a
   beam heading a on at 2m - 0x8000 - a. Angles are the game's 0..0xffff
   turn, direction (sin a, -cos a) (screen y grows downwards). */

typedef struct LPt { double x, y; } LPt;
typedef struct LSeg { double x0, y0, x1, y1; uint16_t a; } LSeg;
/* a beam arriving at (x, y) heading inside (lo, hi) lights a target */
typedef struct LAim { double x, y; uint16_t lo, hi; } LAim;

static double ds_rad(uint16_t a) { return a * (2.0 * M_PI / 65536.0); }
static double dir_x(uint16_t a) { return sin(ds_rad(a)); }
static double dir_y(uint16_t a) { return -cos(ds_rad(a)); }
static uint16_t ds_of(double dx, double dy) { return (uint16_t)(long)lround(atan2(dx, -dy) * 65536.0 / (2.0 * M_PI)); }
static uint16_t body_ds(const b2Body *b) { return (uint16_t)(long)lround(b2Body_GetAngle(b) / 65536.0 * 65536.0 / (2.0 * M_PI)); }
static bool in_window(uint16_t a, uint16_t lo, uint16_t hi) { return (uint16_t)(a - lo) > 0 && (uint16_t)(a - lo) < (uint16_t)(hi - lo); }

static bool shape_centre(b2Shape *s, double *x, double *y)
{
    if (!s) return false;
    b2Body *b = b2Shape_GetBody(s);
    if (!b) return false;
    b2AABB ab;
    b2Shape_ComputeAABB(s, b2Body_GetXForm(b), &ab);
    *x = (ab.lowerBound.x + ab.upperBound.x) / 2.0 / 4096.0;
    *y = (ab.lowerBound.y + ab.upperBound.y) / 2.0 / 4096.0;
    return true;
}

static bool part_live(const SimPart *p) { return !p->gone && p->phys.nbodies > 0 && p->phys.bodies[0]; }

/* unlit fuses (bomb, rocket) and unlit candle wicks */
static int light_targets(Sim *sim, LPt *out, int max)
{
    int n = 0;
    for (int i = 0; i < sim->nparts && n < max; i++) {
        SimPart *p = &sim->parts[i];
        if (!part_live(p)) continue;
        b2Shape *s = NULL;
        if ((p->obj.type == PT_BOMB || p->obj.type == PT_ROCKET) && (p->v[1] & 0xff) == 0) s = p->shape[0];
        else if (p->obj.type == PT_CANDLE && !p->shape[1]) s = p->shape[2];
        if (s && shape_centre(s, &out[n].x, &out[n].y)) n++;
    }
    return n;
}

/* the fire shapes there are now */
static int fire_points(Sim *sim, LPt *out, int max)
{
    int n = 0;
    for (int i = 0; i < sim->nparts && n < max; i++) {
        SimPart *p = &sim->parts[i];
        if (!part_live(p)) continue;
        b2Shape *s = NULL;
        if (p->obj.type == PT_FLASHLIGHT) s = p->shape[4];
        else if (p->obj.type == PT_CANDLE) s = p->shape[1];
        else if (p->obj.type == PT_ROCKET) s = p->shape[2];
        if (s && shape_centre(s, &out[n].x, &out[n].y)) n++;
    }
    return n;
}

/* the beams of the flashlights that are on */
static int light_segs(Sim *sim, LSeg *out, int max)
{
    int n = 0;
    for (int i = 0; i < sim->nparts && n < max; i++) {
        SimPart *p = &sim->parts[i];
        if (p->obj.type != PT_FLASHLIGHT || !part_live(p) || FLASH_ON(p) != 1) continue;
        int k = (int)(FLASH_BEAM_SEGS(p) & 0xff);
        for (int j = 0; j < k && j < 10 && n < max; j++) {
            LSeg s = { p->beam[j][0] / 4096.0, p->beam[j][1] / 4096.0, p->beam[j][2] / 4096.0, p->beam[j][3] / 4096.0, 0 };
            if (fabs(s.x1 - s.x0) + fabs(s.y1 - s.y0) < 0.5) continue;
            s.a = ds_of(s.x1 - s.x0, s.y1 - s.y0);
            out[n++] = s;
        }
    }
    return n;
}

/* Where a beam must arrive at each lens in the stage to put its focus on a
   target: the hit point 32 px back from the target, across the lens, when
   that point lies on the lens glass (9 px either side of its centre). */
static int lens_aims(Sim *sim, const LPt *t, int nt, LAim *out, int max)
{
    int n = 0;
    for (int i = 0; i < sim->nparts; i++) {
        SimPart *p = &sim->parts[i];
        if (p->obj.type != PT_LENS || !part_live(p)) continue;
        b2Body *b = p->phys.bodies[0];
        uint16_t L = body_ds(b);
        double cx = b2Body_GetPosition(b).x / 4096.0, cy = b2Body_GetPosition(b).y / 4096.0;
        for (int k = 0; k < nt; k++)
            for (int side = 0; side < 2 && n < max; side++) {
                uint16_t L2 = (uint16_t)(side ? L - 0x4000 : L + 0x4000);
                double qx = t[k].x - 32 * dir_x(L2), qy = t[k].y - 32 * dir_y(L2);
                double rx = qx - cx, ry = qy - cy;
                double along = rx * dir_x(L) + ry * dir_y(L), across = rx * dir_x(L2) + ry * dir_y(L2);
                if (fabs(along) > 9 || fabs(across) > 8) continue;
                out[n++] = (LAim){ qx, qy, (uint16_t)(L + (side ? 0x9000 : 0x1000)), (uint16_t)(L + (side ? 0xf000 : 0x7000)) };
            }
    }
    return n;
}

static double seg_dist(double px, double py, const LSeg *s)
{
    double dx = s->x1 - s->x0, dy = s->y1 - s->y0, l2 = dx * dx + dy * dy;
    double t = l2 > 0 ? ((px - s->x0) * dx + (py - s->y0) * dy) / l2 : 0;
    t = t < 0 ? 0 : t > 1 ? 1 : t;
    double ex = s->x0 + t * dx - px, ey = s->y0 + t * dy - py;
    return sqrt(ex * ex + ey * ey);
}

static double nearest(const LPt *a, int na, const LPt *b, int nb)
{
    double best = 1e9;
    for (int i = 0; i < na; i++)
        for (int j = 0; j < nb; j++) {
            double d = hypot(a[i].x - b[j].x, a[i].y - b[j].y);
            if (d < best) best = d;
        }
    return best;
}

/* how close a beam comes, heading the right way, to a spot that lights */
static double aim_gap(const LSeg *s, int ns, const LAim *aim, int na)
{
    double best = 1e9;
    for (int i = 0; i < ns; i++)
        for (int k = 0; k < na; k++) {
            if (!in_window(s[i].a, aim[k].lo, aim[k].hi)) continue;
            double d = seg_dist(aim[k].x, aim[k].y, &s[i]);
            if (d < best) best = d;
        }
    return best;
}

static double closeness(double d, double range) { return d >= range ? 0 : d <= 0 ? 1 : 1.0 - d / range; }

/* The stage with the placements, every flashlight switched on, a few steps
   on: is a fuse or wick lit, and how near do fire and beams come. */
typedef struct LightProbe { bool lit; double fireGap, aimGap; } LightProbe;

static void light_probe(const Stage *st, int id, LightProbe *pr)
{
    pr->lit = false; pr->fireGap = pr->aimGap = 1e9;
    Sim sim;
    memset(&sim, 0, sizeof sim);
    if (sim_init(&sim, st) && sim_game_start(&sim, id)) {
        LPt t[16], f[16];
        int nt0 = light_targets(&sim, t, 16);
        for (int i = 0; i < sim.nparts; i++)
            if (sim.parts[i].obj.type == PT_FLASHLIGHT) FLASH_ON(&sim.parts[i]) = 1;
        for (int s = 0; s < 4; s++) {
            sim_step(&sim);
            for (int i = 0; i < sim.nparts; i++)
                if (sim.parts[i].obj.type == PT_FLASHLIGHT) FLASH_ON(&sim.parts[i]) = 1;
        }
        int nt = light_targets(&sim, t, 16);
        if (nt < nt0) pr->lit = true;
        int nf = fire_points(&sim, f, 16);
        pr->fireGap = nearest(f, nf, t, nt);
        LSeg sg[64];
        LAim aim[64];
        int ns = light_segs(&sim, sg, 64), na = lens_aims(&sim, t, nt, aim, 64);
        pr->aimGap = aim_gap(sg, ns, aim, na);
    }
    sim_free(&sim);
}

int solver_run(const Stage *base, int id, const SolvePlace *pl, int np, int maxSteps,
               int *step, double *score)
{
    Stage st;
    *step = 0;
    if (score) *score = 0;
    if (!sim_stage_copy(&st, base)) return 0;
    add_places(&st, pl, np);
    Sim sim;
    memset(&sim, 0, sizeof sim);
    int res = 0;
    double startX = 0, far = 0, counters = 0, goalTerm = 0;
    bool haveStart = false;
    int alive = 0, goals[8][2], ngoal = 0;
    double gap[8], handleGap = 1e9;
    uint8_t handle[PART_COUNT];
    bool haveHandle = false;
    /* stars, light (see light_probe) */
    enum { MAXS = 16, MAXT = 256 };
    double starGap[MAXS], sx0[MAXT], sy0[MAXT];
    int nstar = 0, starIdx[MAXS];
    uint32_t want = 0;
    double fireW = 0, fireGap = 1e9, flashGap = 1e9;
    bool flashOn = false, haveFlash = false;
    LightProbe probe = { false, 1e9, 1e9 };
    int rocketsLit = 0;
    if (sim_init(&sim, &st) && sim_game_start(&sim, id)) {
        if (!sim_game_clear_known(&sim)) res = -1;
        if (score) {
            ngoal = sim_game_goals(&sim, goals, 8);
            want = sim_game_want_counters(&sim);
            haveHandle = handle_targets(want, handle);
            /* a balloon pops only on a dart */
            if (((want >> GC_BALLOON_POP) & 1) && ngoal < 8) { goals[ngoal][0] = PT_DART; goals[ngoal][1] = PT_BALLOON; ngoal++; }
            for (int i = 0; i < sim.nparts && i < MAXT; i++) {
                double x0, y0, x1, y1;
                sx0[i] = sy0[i] = -1e9;
                if (sim_part_bounds(&sim, i, &x0, &y0, &x1, &y1)) { sx0[i] = (x0 + x1) / 2; sy0[i] = (y0 + y1) / 2; }
                if (((want >> GC_STAR) & 1) && sim.parts[i].obj.type == PT_STARMARKER && nstar < MAXS) {
                    starIdx[nstar] = i; starGap[nstar] = 1e9; nstar++;
                }
                if (sim.parts[i].obj.type == PT_FLASHLIGHT) haveFlash = true;
            }
            LPt t[16];
            int nt = light_targets(&sim, t, 16);
            if ((want >> GC_CANDLE) & 1 || (want >> GC_ROCKET) & 1) fireW = 400;
            else if (nt && haveFlash) fireW = 150;    /* a fuse may be the way */
            if (fireW > 0 && haveFlash) light_probe(&st, id, &probe);
        }
        for (int g = 0; g < 8; g++) gap[g] = 1e9;
        for (int s = 1; s <= maxSteps && res == 0; s++) {
            sim_step(&sim);
            *step = s;
            if (sim_game_cleared(&sim)) { res = 1; break; }
            if (ngoal && (s & 3) == 0) goal_gaps(&sim, goals, ngoal, gap);
            if (haveHandle && (s & 3) == 0) {
                double d = hima_gap(&sim, handle);
                if (d < handleGap) handleGap = d;
            }
            if (fireW > 0 && (s & 3) == 0) {
                LPt t[16], f[16];
                int nt = light_targets(&sim, t, 16), nf = fire_points(&sim, f, 16);
                double d = nearest(f, nf, t, nt);
                if (d < fireGap) fireGap = d;
                for (int i = 0; i < sim.nparts; i++) {
                    SimPart *p = &sim.parts[i];
                    if (p->obj.type != PT_FLASHLIGHT || !part_live(p)) continue;
                    if (FLASH_ON(p) == 1) flashOn = true;
                }
                if (!flashOn && haveFlash) {
                    uint8_t fl[PART_COUNT];
                    memset(fl, 0, sizeof fl);
                    fl[PT_FLASHLIGHT] = 1;
                    double g = hima_gap(&sim, fl);
                    if (g < flashGap) flashGap = g;
                }
            }
            /* a star counts when any solid thing touches it: how near
               something that moves comes to each star not yet taken */
            if (nstar && (s & 7) == 0)
                for (int k = 0; k < nstar; k++) {
                    SimPart *sp = &sim.parts[starIdx[k]];
                    double a0, b0, a1, b1;
                    if (STAR_COLLECTED(sp) != 0) { starGap[k] = 0; continue; }
                    if (!sim_part_bounds(&sim, starIdx[k], &a0, &b0, &a1, &b1)) continue;
                    for (int j = 0; j < sim.nparts && j < MAXT; j++) {
                        if (j == starIdx[k] || sim.parts[j].gone || sim.parts[j].obj.type == PT_STARMARKER) continue;
                        double c0, d0, c1, d1;
                        if (!sim_part_bounds(&sim, j, &c0, &d0, &c1, &d1)) continue;
                        if (sim.parts[j].obj.type != PT_HIMAWARI &&
                            fabs((c0 + c1) / 2 - sx0[j]) < 3 && fabs((d0 + d1) / 2 - sy0[j]) < 3) continue;
                        double dx = c0 > a1 ? c0 - a1 : a0 > c1 ? a0 - c1 : 0;
                        double dy = d0 > b1 ? d0 - b1 : b0 > d1 ? b0 - d1 : 0;
                        double d = sqrt(dx * dx + dy * dy);
                        if (d < starGap[k]) starGap[k] = d;
                    }
                }
            bool any = false, live = false;
            for (int i = 0; i < sim.nparts; i++) {
                SimPart *p = &sim.parts[i];
                if (p->obj.type != PT_HIMAWARI) continue;
                any = true;
                if (p->gone || p->phys.nbodies < 1 || !p->phys.bodies[0]) continue;
                live = true;
                double x = b2Body_GetPosition(p->phys.bodies[0]).x / 4096.0;
                if (!haveStart) { startX = x; haveStart = true; }
                if (fabs(x - startX) > far) far = fabs(x - startX);
            }
            if (any && (!live || sim_game_counter(&sim, 5) > 0)) break;
            alive = s;
        }
        for (int c = 0; c < 16; c++)
            /* only the events the clear test reads: another (Himawari
               slipping, say) is no progress, and once scored as such it
               led the search away from the goal */
            if (c != 5 && ((want >> c) & 1) && sim_game_counter(&sim, c) > 0) counters += sim_game_counter(&sim, c);
        if ((want >> GC_ROCKET) & 1)
            for (int i = 0; i < sim.nparts; i++)
                if (sim.parts[i].obj.type == PT_ROCKET && (sim.parts[i].v[1] & 0xff) != 0) rocketsLit++;
    }
    for (int g = 0; g < ngoal; g++) {
        double d = gap[g] < 0 ? 0 : gap[g] > 400 ? 400 : gap[g];
        goalTerm += 800.0 * (1.0 - d / 400.0) / ngoal;
    }
    if (haveHandle) {
        double d = handleGap > 400 ? 400 : handleGap;
        goalTerm += 600.0 * (1.0 - d / 400.0);
    }
    for (int k = 0; k < nstar; k++) goalTerm += 500.0 * closeness(starGap[k], 300) / nstar;
    if (fireW > 0) {
        /* fire reaching a fuse or wick in the run; the flashlights being
           switched on (else Himawari near one: she presses its switch);
           and with them all on (the probe): lit, or fire and beams near */
        goalTerm += fireW * closeness(fireGap, 200);
        if (haveFlash) goalTerm += fireW * 0.25 * (flashOn ? 1 : closeness(flashGap, 400));
        goalTerm += fireW * 0.6 * (probe.lit ? 1 : 0.5 * closeness(probe.fireGap, 200) + 0.5 * closeness(probe.aimGap, 200));
        goalTerm += 300.0 * rocketsLit;
    }
    if (score) *score = 1000 * counters + goalTerm + (ngoal ? far / 2 : far) + alive / 10.0;
    sim_free(&sim);
    stage_free(&st);
    return res;
}

void solver_format(char *buf, size_t n, const SolvePlace *pl, int np)
{
    if (np == 0) { snprintf(buf, n, "-"); return; }
    size_t k = 0;
    buf[0] = 0;
    for (int i = 0; i < np && k < n; i++)
        k += (size_t)snprintf(buf + k, n - k, "%s%d@%.6f,%.6f,%u%s", i ? ";" : "", pl[i].type,
                              pl[i].x / 4096.0, pl[i].y / 4096.0, pl[i].angle, pl[i].flip ? ",1" : "");
}

int solver_parse(const char *s, SolvePlace *pl, int max)
{
    int np = 0;
    if (!s || !strcmp(s, "-")) return 0;
    while (*s && np < max) {
        double x, y; unsigned a, f = 0; int t;
        int got = sscanf(s, "%d@%lf,%lf,%u,%u", &t, &x, &y, &a, &f);
        if (got >= 4 && t >= 0 && t < PART_COUNT) {
            pl[np].flip = got == 5 && f;
            pl[np].type = t;
            pl[np].x = (int32_t)(x * 4096 + (x < 0 ? -0.5 : 0.5));
            pl[np].y = (int32_t)(y * 4096 + (y < 0 ? -0.5 : 0.5));
            pl[np].angle = (uint16_t)a;
            np++;
        }
        const char *c = strchr(s, ';');
        if (!c) break;
        s = c + 1;
    }
    return np;
}

/* ---- candidate spots ---- */

typedef struct Spot { int32_t x, y; } Spot;

static int collect_anchors(const Stage *st, Spot *out, int max)
{
    int W, H, n = 0;
    stage_size(st, &W, &H);
    Sim sim;
    memset(&sim, 0, sizeof sim);
    if (!sim_init(&sim, st)) return 0;
    for (int i = 0; i < sim.nparts && n < max; i++) {
        double x0, y0, x1, y1;
        if (!sim_part_bounds(&sim, i, &x0, &y0, &x1, &y1)) continue;
        bool hima = sim.parts[i].obj.type == PT_HIMAWARI;
        /* on top (several heights) and beside, every 8 px */
        for (double x = x0 - 24; x <= x1 + 24 && n < max; x += 8)
            for (int dy = 4; dy <= (hima ? 64 : 40) && n < max; dy += 12)
                out[n++] = (Spot){ sim_px_to_raw(x), sim_px_to_raw(y0 - dy) };
        for (double y = y0; y <= y1 + 16 && n < max; y += 8) {
            out[n++] = (Spot){ sim_px_to_raw(x0 - 10), sim_px_to_raw(y) };
            if (n < max) out[n++] = (Spot){ sim_px_to_raw(x1 + 10), sim_px_to_raw(y) };
        }
        /* Himawari's walking line, both ways, to the stage edges */
        if (hima)
            for (double x = 0; x < W && n < max; x += 8)
                out[n++] = (Spot){ sim_px_to_raw(x), sim_px_to_raw(y1 + 4) };
    }
    sim_free(&sim);
    int k = 0;
    for (int i = 0; i < n; i++)
        if (out[i].x >= 0 && out[i].y >= 0 && out[i].x < W * 4096 && out[i].y < H * 4096) out[k++] = out[i];
    return k;
}

/* Spots along where things go: play the stage with the given placements
   and, every 8 steps, note where each part that has moved (more than 4 px
   from its start) and Himawari are: above, below and beside them. A part
   put there meets the moving thing on its way. Spots repeat on an 8 px
   grid only once. */
static int trace_spots(const Stage *base, int id, const SolvePlace *pl, int np, int maxSteps,
                       Spot *out, int n, int max)
{
    Stage st;
    if (!sim_stage_copy(&st, base)) return n;
    add_places(&st, pl, np);
    Sim sim;
    memset(&sim, 0, sizeof sim);
    enum { MAXP = 256 };
    double sx[MAXP], sy[MAXP];
    uint8_t seen[(STAGE_W / 8 + 1) * (STAGE_H / 8 + 1)];
    memset(seen, 0, sizeof seen);
    for (int i = 0; i < n; i++) {
        int gx = out[i].x / 4096 / 8, gy = out[i].y / 4096 / 8;
        if (gx >= 0 && gy >= 0 && gx <= STAGE_W / 8 && gy <= STAGE_H / 8) seen[gy * (STAGE_W / 8 + 1) + gx] = 1;
    }
#define ADD_SPOT(px, py) do { \
        double x_ = (px), y_ = (py); \
        int gx_ = (int)(x_ / 8), gy_ = (int)(y_ / 8); \
        if (x_ >= 0 && y_ >= 0 && x_ < STAGE_W && y_ < STAGE_H && n < max && \
            !seen[gy_ * (STAGE_W / 8 + 1) + gx_]) { \
            seen[gy_ * (STAGE_W / 8 + 1) + gx_] = 1; \
            out[n++] = (Spot){ sim_px_to_raw(x_), sim_px_to_raw(y_) }; } \
    } while (0)
    if (sim_init(&sim, &st) && sim_game_start(&sim, id)) {
        int np0 = sim.nparts < MAXP ? sim.nparts : MAXP;
        for (int i = 0; i < np0; i++) {
            double x0, y0, x1, y1;
            sx[i] = sy[i] = -1e9;
            if (sim_part_bounds(&sim, i, &x0, &y0, &x1, &y1)) { sx[i] = (x0 + x1) / 2; sy[i] = (y0 + y1) / 2; }
        }
        for (int s = 1; s <= maxSteps && n < max; s++) {
            sim_step(&sim);
            if (sim_game_cleared(&sim)) break;
            if (s & 7) continue;
            for (int i = 0; i < sim.nparts && i < MAXP; i++) {
                double x0, y0, x1, y1;
                if (sim.parts[i].gone || !sim_part_bounds(&sim, i, &x0, &y0, &x1, &y1)) continue;
                double cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
                bool hima = sim.parts[i].obj.type == PT_HIMAWARI;
                if (!hima && fabs(cx - sx[i]) < 4 && fabs(cy - sy[i]) < 4) continue;
                ADD_SPOT(cx, y0 - 12);
                ADD_SPOT(cx, y1 + 10);
                ADD_SPOT(x0 - 14, cy);
                ADD_SPOT(x1 + 14, cy);
                if (hima) { ADD_SPOT(x0 - 30, y1 - 8); ADD_SPOT(x1 + 30, y1 - 8); }
            }
        }
    }
#undef ADD_SPOT
    sim_free(&sim);
    stage_free(&st);
    return n;
}

static const uint16_t k_turns[4] = { 0, 0x4000, 0x1000, 0xf000 };

bool solver_follows_rules(const SolvePlace *pl, int np)
{
    for (int i = 0; i < np; i++) {
        int t = pl[i].type;
        if (!part_can_rotate(t) && pl[i].angle != (uint16_t)g_partInfo[t].desc[7]) return false;
        if (!part_can_flip(t) && pl[i].flip) return false;
    }
    return true;
}

/* How many of the 4 starting orientations differ for a part type: turned
   by k_turns when it can rotate; otherwise unflipped and flipped (2) or
   just the default (1). */
static int orientations(int type)
{
    if (part_can_rotate(type)) return 4;
    return part_can_flip(type) ? 2 : 1;
}

/* Put a part in starting orientation o (0..3; see orientations()): the
   default angle plus a turn, or for a part that can't turn, flipped when o
   is odd and it may be flipped. */
static void orient(SolvePlace *p, int o)
{
    p->angle = (uint16_t)g_partInfo[p->type].desc[7];
    p->flip = 0;
    if (part_can_rotate(p->type)) p->angle = (uint16_t)(p->angle + k_turns[o & 3]);
    else if (part_can_flip(p->type)) p->flip = (uint8_t)(o & 1);
}

/* ---- aimed light: build a placement that should light a fuse or wick ----
   When a beam already passes near: a lens from the inventory put on it so
   its focus falls on a target T. Otherwise, working back from T: a lens at angle L focusing towards L2 must
   be hit 32 px back from T, across it (so a lens from the inventory goes
   there, at any of its 16 angles; a lens of the stage is used where its
   glass already lies on such a spot); then a beam has to arrive at that
   hit point heading inside the lens's window: either a flashlight from the
   inventory pointed at it from 40..160 px, or a mirror put on a beam of the
   stage (all flashlights on) at the point whose reflection passes through
   it, for each of the mirror's 16 angles (or, when no mirror spot reaches
   it, one turning a beam somewhere new). Positions then snap to the
   game's grid; the hill climb tunes the last few px. */

/* index in pl of a placed part of type t, or -1; picks one at random */
static int placed_of(const SolvePlace *pl, int np, int t, uint32_t *seed)
{
    int idx[SOLVE_MAXP], n = 0;
    for (int i = 0; i < np; i++) if (pl[i].type == t) idx[n++] = i;
    return n ? idx[rng_next(seed) % (uint32_t)n] : -1;
}

/* a slot for a part of type t: a placed one (sometimes) or a new one when
   the inventory has one left; -1 when neither */
static int slot_for(SolvePlace *pl, int *np, const int *inv, int ninv, int t, uint32_t *seed)
{
    int have = 0, used = 0;
    for (int i = 0; i < ninv; i++) have += inv[i] == t;
    for (int i = 0; i < *np; i++) used += pl[i].type == t;
    int at = placed_of(pl, *np, t, seed);
    if (used < have && *np < SOLVE_MAXP && (at < 0 || (rng_next(seed) & 1))) {
        memset(&pl[*np], 0, sizeof pl[0]);
        pl[*np].type = t;
        return (*np)++;
    }
    return at;
}

static void put_at(SolvePlace *p, int t, double x, double y, uint16_t ang)
{
    p->type = t;
    p->x = sim_px_to_raw(x);
    p->y = sim_px_to_raw(y);
    part_snap_centred(t, &p->x, &p->y);
    p->angle = part_can_rotate(t) ? ang : (uint16_t)g_partInfo[t].desc[7];
    p->flip = 0;
}

static bool light_aim(const Stage *base, int id, SolvePlace *pl, int *np, const int *inv, int ninv,
                      uint32_t *seed)
{
    bool haveLens = false, haveMirror = false, haveFlash = false;
    for (int i = 0; i < ninv; i++) {
        haveLens |= inv[i] == PT_LENS;
        haveMirror |= inv[i] == PT_MIRROR;
        haveFlash |= inv[i] == PT_FLASHLIGHT;
    }
    if (!haveLens && !haveMirror && !haveFlash) return false;
    /* the stage as it is, all flashlights on: targets, beams, lens spots */
    Stage st;
    if (!sim_stage_copy(&st, base)) return false;
    add_places(&st, pl, *np);
    Sim sim;
    memset(&sim, 0, sizeof sim);
    LPt t[16];
    LSeg sg[64];
    LAim aim[64];
    int nt = 0, ns = 0, na = 0;
    if (sim_init(&sim, &st) && sim_game_start(&sim, id)) {
        for (int s = 0; s < 2; s++) {
            for (int i = 0; i < sim.nparts; i++)
                if (sim.parts[i].obj.type == PT_FLASHLIGHT) FLASH_ON(&sim.parts[i]) = 1;
            sim_step(&sim);
        }
        nt = light_targets(&sim, t, 16);
        ns = light_segs(&sim, sg, 64);
        na = lens_aims(&sim, t, nt, aim, 64);
    }
    sim_free(&sim);
    stage_free(&st);
    if (nt == 0) return false;

    /* 0. a lens straight onto a beam there is, where its focus falls on a
          target: for each beam, lens angle and side, the hit point is 32 px
          back from the target; it has to lie within 7 px of the beam (the
          focus and the fuse or wick are each a few px across) */
    if (haveLens && ns > 0 && (rng_next(seed) & 1)) {
        typedef struct LC { double x, y; uint16_t L; } LC;
        LC lc[128];
        int nl = 0;
        for (int i = 0; i < ns; i++) {
            double ux = dir_x(sg[i].a), uy = dir_y(sg[i].a);
            double len = hypot(sg[i].x1 - sg[i].x0, sg[i].y1 - sg[i].y0);
            for (int k = 0; k < nt; k++)
                for (int q = 0; q < 32 && nl < 128; q++) {
                    uint16_t L = (uint16_t)(g_partInfo[PT_LENS].desc[7] + 0x1000 * (q >> 1));
                    int side = q & 1;
                    uint16_t d = (uint16_t)(sg[i].a - L);
                    if (side ? !(d > 0x9000 && d < 0xf000) : !(d > 0x1000 && d < 0x7000)) continue;
                    uint16_t L2 = (uint16_t)(side ? L - 0x4000 : L + 0x4000);
                    double hx = t[k].x - 32 * dir_x(L2), hy = t[k].y - 32 * dir_y(L2);
                    double along = (hx - sg[i].x0) * ux + (hy - sg[i].y0) * uy;
                    double perp = fabs((hx - sg[i].x0) * uy - (hy - sg[i].y0) * ux);
                    if (along < 16 || along > len - 2 || perp > 7) continue;
                    double px = sg[i].x0 + along * ux, py = sg[i].y0 + along * uy;
                    lc[nl++] = (LC){ px + 3 * dir_x(L2), py + 3 * dir_y(L2), L };
                }
        }
        int k = nl ? slot_for(pl, np, inv, ninv, PT_LENS, seed) : -1;
        if (k >= 0) {
            LC c = lc[rng_next(seed) % (uint32_t)nl];
            put_at(&pl[k], PT_LENS, c.x, c.y, c.L);
            return true;
        }
    }

    /* 1. the spot a beam must reach: a new lens by a target, or a lens of
          the stage (or one already placed) whose glass is in place */
    LAim want;
    bool got = false;
    if (haveLens && (na == 0 || (rng_next(seed) % 3) != 0)) {
        int k = slot_for(pl, np, inv, ninv, PT_LENS, seed);
        if (k >= 0) {
            LPt T = t[rng_next(seed) % (uint32_t)nt];
            uint16_t L = (uint16_t)(g_partInfo[PT_LENS].desc[7] + 0x1000 * (rng_next(seed) % 16));
            int side = (int)(rng_next(seed) & 1);
            uint16_t L2 = (uint16_t)(side ? L - 0x4000 : L + 0x4000);
            double qx = T.x - 32 * dir_x(L2), qy = T.y - 32 * dir_y(L2);
            /* the glass is 3 px thick each side: its centre a little on */
            put_at(&pl[k], PT_LENS, qx + 3 * dir_x(L2), qy + 3 * dir_y(L2), L);
            want = (LAim){ qx, qy, (uint16_t)(L + (side ? 0x9000 : 0x1000)), (uint16_t)(L + (side ? 0xf000 : 0x7000)) };
            got = true;
        }
    }
    if (!got && na > 0) { want = aim[rng_next(seed) % (uint32_t)na]; got = true; }
    if (!got) return false;

    /* 2. a beam to it: a flashlight pointed at it, or a mirror on a beam */
    bool useFlash = haveFlash && (!haveMirror || ns == 0 || (rng_next(seed) & 1));
    if (useFlash) {
        uint16_t dirs[16];
        int nd = 0;
        for (int k = 0; k < 16; k++) {
            uint16_t a = (uint16_t)(0x1000 * k);
            if (in_window(a, want.lo, want.hi)) dirs[nd++] = a;
        }
        int k = nd ? slot_for(pl, np, inv, ninv, PT_FLASHLIGHT, seed) : -1;
        if (k < 0) return true;
        uint16_t a = dirs[rng_next(seed) % (uint32_t)nd];
        double D = 40 + rng_next(seed) % 121;
        put_at(&pl[k], PT_FLASHLIGHT, want.x - D * dir_x(a), want.y - D * dir_y(a), a);
        return true;
    }
    if (!haveMirror || ns == 0) return true;
    typedef struct MC { double x, y; uint16_t m; } MC;
    MC mc[256];
    int nm = 0;
    for (int i = 0; i < ns; i++) {
        double ux = dir_x(sg[i].a), uy = dir_y(sg[i].a);
        double len = hypot(sg[i].x1 - sg[i].x0, sg[i].y1 - sg[i].y0);
        for (int k = 0; k < 16 && nm < 256; k++) {
            uint16_t m = (uint16_t)(g_partInfo[PT_MIRROR].desc[7] + 0x1000 * k);
            if ((uint16_t)(m - 0x4000 - sg[i].a) > 0x8000) continue;      /* its back */
            uint16_t a2 = (uint16_t)(2 * m - 0x8000 - sg[i].a);
            if (!in_window(a2, want.lo, want.hi)) continue;
            double wx = dir_x(a2), wy = dir_y(a2);
            /* S + t u = Q - r w */
            double det = ux * (-wy) - (-wx) * uy;
            if (fabs(det) < 1e-6) continue;
            double bx = want.x - sg[i].x0, by = want.y - sg[i].y0;
            double tt = (bx * (-wy) - (-wx) * by) / det;
            double rr = (ux * by - uy * bx) / det;
            if (tt < 12 || tt > len - 4 || rr < 20) continue;
            mc[nm++] = (MC){ sg[i].x0 + tt * ux, sg[i].y0 + tt * uy, m };
        }
    }
    /* none reaches it straight (or now and then anyway): a mirror at a
       random spot and angle on a beam, turning the light somewhere new
       for a second mirror (the next call) to pick up */
    if (nm == 0 || (rng_next(seed) % 4) == 0) {
        const LSeg *g = &sg[rng_next(seed) % (uint32_t)ns];
        double len = hypot(g->x1 - g->x0, g->y1 - g->y0);
        if (len < 30) return true;
        double tt = 12 + (double)(rng_next(seed) % (uint32_t)(len - 24));
        uint16_t m;
        do m = (uint16_t)(g_partInfo[PT_MIRROR].desc[7] + 0x1000 * (rng_next(seed) % 16));
        while ((uint16_t)(m - 0x4000 - g->a) > 0x8000 || (uint16_t)(m - 0x4000 - g->a) == 0);
        mc[0] = (MC){ g->x0 + tt * dir_x(g->a), g->y0 + tt * dir_y(g->a), m };
        nm = 1;
    }
    int k = slot_for(pl, np, inv, ninv, PT_MIRROR, seed);
    if (k < 0) return true;
    MC c = mc[rng_next(seed) % (uint32_t)nm];
    /* the beam meets the mirror's face, 2.5 px in front of its centre */
    put_at(&pl[k], PT_MIRROR, c.x - 2.5 * dir_x(c.m), c.y - 2.5 * dir_y(c.m), c.m);
    return true;
}

void solver_solve(const Stage *st, int id, const SolveOpts *o, SolveResult *r)
{
    int budget = o->budget > 0 ? o->budget : 3000;
    int maxSteps = o->maxSteps > 0 ? o->maxSteps : 1800;
    uint32_t seed = o->seed ? o->seed : 1;
    memset(r, 0, sizeof *r);
    int inv[SOLVE_MAXP], ninv = 0;
    for (int k = 0; k < st->ncond; k++)
        for (unsigned c = 0; c < (st->cond[k].flag & 0xff) && ninv < SOLVE_MAXP; c++)
            if (st->cond[k].value < PART_COUNT) inv[ninv++] = (int)st->cond[k].value;
    int W, H;
    stage_size(st, &W, &H);
    /* a light stage: a lens, mirror or flashlight to place, and a bomb,
       rocket or candle in the stage or the inventory */
    bool lightStage = false;
    {
        bool tool = false, target = false;
        for (int i = 0; i < ninv; i++) {
            tool |= inv[i] == PT_LENS || inv[i] == PT_MIRROR || inv[i] == PT_FLASHLIGHT;
            target |= inv[i] == PT_BOMB || inv[i] == PT_ROCKET || inv[i] == PT_CANDLE;
        }
        for (int i = 0; i < st->nobj; i++)
            target |= st->objs[i].type == PT_BOMB || st->objs[i].type == PT_ROCKET || st->objs[i].type == PT_CANDLE;
        lightStage = tool && target;
    }

    SolvePlace pl[SOLVE_MAXP], best[SOLVE_MAXP];
    memset(pl, 0, sizeof pl);
    memset(best, 0, sizeof best);
    double bestScore = -1, sc;
    int step;
#define CANCELLED() (o->cancel && *o->cancel)
#define TRY(places, n) do { \
        r->trials++; \
        if (o->progress) *o->progress = r->trials; \
        int res_ = solver_run(st, id, places, n, maxSteps, &step, &sc); \
        if (res_ != 0) { \
            r->result = res_; r->step = step; r->np = n; \
            memcpy(r->pl, places, sizeof(SolvePlace) * (size_t)(n)); \
            return; \
        } \
        if (sc > bestScore) { bestScore = sc; memcpy(best, places, sizeof(SolvePlace) * (size_t)(n)); } \
    } while (0)

    TRY(pl, 0);
    if (ninv == 0) return;

    int nan = 0;
    enum { MAXAN = 12000 };
    Spot *an = malloc(sizeof(Spot) * MAXAN);
    if (an) nan = collect_anchors(st, an, MAXAN / 2);
    /* and where things go with nothing placed */
    if (an) nan = trace_spots(st, id, NULL, 0, maxSteps, an, nan, MAXAN * 3 / 4);

    /* place part i at a spot, snapped to the game's grid */
#define PUT(i, sx, sy, turn) do { \
        pl[i].type = inv[i]; pl[i].x = (sx); pl[i].y = (sy); \
        part_snap(inv[i], &pl[i].x, &pl[i].y); \
        orient(&pl[i], (turn)); \
    } while (0)

    if (ninv == 1) {
        /* anchors with each turn, then the full grid */
        for (int t = 0; t < orientations(inv[0]) && r->trials < budget; t++)
            for (int k = 0; k < nan && r->trials < budget; k++) {
                if (CANCELLED()) goto done;
                PUT(0, an[k].x, an[k].y, t);
                if (solver_overlaps(st, pl, 1)) continue;
                TRY(pl, 1);
            }
        int gw = W / 4, gh = H / 4;
        for (int t = 0; t < 2 && t < orientations(inv[0]) && r->trials < budget; t++)
            for (long c = 0; c < (long)gw * gh && r->trials < budget; c++) {
                if (CANCELLED()) goto done;
                PUT(0, (int32_t)(c % gw) * 4 * 4096, (int32_t)(c / gw) * 4 * 4096, t);
                if (solver_overlaps(st, pl, 1)) continue;
                TRY(pl, 1);
            }
        goto done;
    }

    /* several parts. The game does not ask for every part to be used, so
       candidates hold any subset of the inventory:
       A. each part type alone at shuffled anchor/grid spots, keeping the
          best scored single placements;
       B. pairs and the greedy chain of those best singles;
       C. hill climbing over subsets: move a part 4..32 px, turn it, move
          it to another spot, add an unused part or drop one; restart from
          another good single when it stalls. */
    {
        enum { KEEP = 24 };
        typedef struct Cand { int np; SolvePlace pl[SOLVE_MAXP]; double sc; } Cand;
        Cand top[KEEP];
        int ntop = 0;
        int bestN = 0;
        int attempts = 0;
        /* distinct inventory slots by type */
        int types[SOLVE_MAXP], ntypes = 0;
        for (int i = 0; i < ninv; i++) {
            bool seen = false;
            for (int j = 0; j < ntypes; j++) seen |= types[j] == inv[i];
            if (!seen) types[ntypes++] = inv[i];
        }
#define PUTT(dst, t, sx, sy, turn) do { \
        (dst).type = (t); (dst).x = (sx); (dst).y = (sy); \
        part_snap((t), &(dst).x, &(dst).y); \
        orient(&(dst), (turn)); \
    } while (0)
#define TRYN(places, n) do { \
        double before_ = bestScore; \
        TRY(places, n); \
        if (bestScore > before_) bestN = (n); \
    } while (0)
#define KEEPTOP(places, n, score_) do { \
        int w_ = -1; \
        if (ntop < KEEP) w_ = ntop++; \
        else { w_ = 0; for (int q_ = 1; q_ < KEEP; q_++) if (top[q_].sc < top[w_].sc) w_ = q_; \
               if (top[w_].sc >= (score_)) w_ = -1; } \
        if (w_ >= 0) { top[w_].np = (n); top[w_].sc = (score_); \
                       memcpy(top[w_].pl, places, sizeof(SolvePlace) * (size_t)(n)); } \
    } while (0)

        /* A: singles */
        int phaseA = budget * 2 / 5;
        uint32_t *order = malloc(sizeof(uint32_t) * (size_t)(nan > 0 ? nan : 1));
        for (int k = 0; k < nan && order; k++) order[k] = (uint32_t)k;
        for (int k = nan - 1; k > 0 && order; k--) {
            uint32_t j = rng_next(&seed) % (uint32_t)(k + 1), t = order[k];
            order[k] = order[j]; order[j] = t;
        }
        for (int k = 0; r->trials < phaseA && attempts < budget * 20; k++) {
            if (CANCELLED()) { free(order); goto done; }
            attempts++;
            int t = types[k % ntypes];
            int32_t x, y;
            int idx = k / ntypes;
            if (order && nan > 0 && idx < nan * 2) { Spot sp = an[order[idx % nan]]; x = sp.x; y = sp.y; }
            else { x = (int32_t)(rng_next(&seed) % (uint32_t)W) * 4096; y = (int32_t)(rng_next(&seed) % (uint32_t)H) * 4096; }
            PUTT(pl[0], t, x, y, (int)(idx < nan ? (idx & 1) : rng_next(&seed) % 4));
            if (solver_overlaps(st, pl, 1)) continue;
            TRYN(pl, 1);
            KEEPTOP(pl, 1, sc);
        }
        free(order);
        /* A2: aimed light. When the inventory holds a lens, mirror or
           flashlight and something can be lit (a fuse or a wick), build
           setups that bring a focused beam to it (light_aim), from nothing
           and from good singles. */
        int phaseA2 = r->trials + (lightStage ? budget / 8 : 0);
        for (int k = 0; lightStage && r->trials < phaseA2 && attempts < budget * 30; k++) {
            if (CANCELLED()) goto done;
            attempts++;
            Cand c;
            memset(&c, 0, sizeof c);
            if ((k & 1) && ntop > 0) c = top[rng_next(&seed) % (uint32_t)ntop];
            int reps = 1 + (int)(rng_next(&seed) % 2);
            bool any = false;
            for (int q = 0; q < reps; q++) any |= light_aim(st, id, c.pl, &c.np, inv, ninv, &seed);
            if (!any || c.np == 0 || solver_overlaps(st, c.pl, c.np)) continue;
            TRYN(c.pl, c.np);
            KEEPTOP(c.pl, c.np, sc);
        }
        /* where things go once the best singles are down: more spots */
        {
            int ord[KEEP];
            for (int q = 0; q < ntop; q++) ord[q] = q;
            for (int q = 1; q < ntop; q++)
                for (int w = q; w > 0 && top[ord[w]].sc > top[ord[w - 1]].sc; w--) {
                    int t_ = ord[w]; ord[w] = ord[w - 1]; ord[w - 1] = t_;
                }
            for (int q = 0; q < ntop && q < 4 && an && !CANCELLED(); q++)
                nan = trace_spots(st, id, top[ord[q]].pl, top[ord[q]].np, maxSteps, an, nan, MAXAN);
        }

        /* inventory left over by a candidate: slot list of unused types */
#define UNUSED(c, out, nout) do { \
        int used_[SOLVE_MAXP] = {0}; (nout) = 0; \
        for (int q_ = 0; q_ < (c).np; q_++) \
            for (int s_ = 0; s_ < ninv; s_++) \
                if (!used_[s_] && inv[s_] == (c).pl[q_].type) { used_[s_] = 1; break; } \
        for (int s_ = 0; s_ < ninv; s_++) if (!used_[s_]) (out)[(nout)++] = inv[s_]; \
    } while (0)

        /* B: pairs of good singles (any types the inventory allows) */
        int phaseB = budget * 3 / 5;
        for (int i = 0; i < ntop && r->trials < phaseB; i++)
            for (int j = i + 1; j < ntop && r->trials < phaseB; j++) {
                if (CANCELLED()) goto done;
                Cand c = top[i];
                int fr[SOLVE_MAXP], nfr;
                UNUSED(c, fr, nfr);
                bool ok = false;
                for (int q = 0; q < nfr; q++) ok |= fr[q] == top[j].pl[0].type;
                if (!ok) continue;
                c.pl[c.np++] = top[j].pl[0];
                if (solver_overlaps(st, c.pl, c.np)) continue;
                TRYN(c.pl, c.np);
                KEEPTOP(c.pl, c.np, sc);
            }

        /* C: hill climbing over subsets */
        Cand cur;
        memset(&cur, 0, sizeof cur);
        cur.np = bestN; memcpy(cur.pl, best, sizeof cur.pl); cur.sc = bestScore;
        int stall = 0, restarts = 0;
        while (r->trials < budget && attempts < budget * 40) {
            if (CANCELLED()) goto done;
            attempts++;
            Cand c = cur;
            int fr[SOLVE_MAXP], nfr;
            UNUSED(c, fr, nfr);
            int kind = (int)(rng_next(&seed) % (lightStage ? 10 : 8));
            if (c.np == 0) kind = lightStage && (rng_next(&seed) & 1) ? 8 : 6;
            int i = c.np > 0 ? (int)(rng_next(&seed) % (uint32_t)c.np) : 0;
            if (kind <= 2) {
                static const int d[4] = { 4, 8, 16, 32 };
                int dd = d[rng_next(&seed) % 4];
                c.pl[i].x += (int32_t)((rng_next(&seed) % 3) - 1) * dd * 4096;
                c.pl[i].y += (int32_t)((rng_next(&seed) % 3) - 1) * dd * 4096;
            } else if (kind == 3) {
                /* turn one step, or flip: whichever the part allows */
                bool turn = part_can_rotate(c.pl[i].type), flip = part_can_flip(c.pl[i].type);
                if (turn && flip) turn = rng_next(&seed) % 3 != 0;
                if (turn) c.pl[i].angle = (uint16_t)(c.pl[i].angle + ((rng_next(&seed) & 1) ? 0x1000 : 0xf000));
                else if (flip) c.pl[i].flip ^= 1;
                else continue;
            } else if (kind <= 5 && nan > 0) {
                Spot sp = an[rng_next(&seed) % (uint32_t)nan];
                PUTT(c.pl[i], c.pl[i].type, sp.x, sp.y, (int)(rng_next(&seed) % 4));
            } else if (kind == 6 && nfr > 0) {
                int t = fr[rng_next(&seed) % (uint32_t)nfr];
                int32_t x, y;
                if (nan > 0 && (rng_next(&seed) % 4)) { Spot sp = an[rng_next(&seed) % (uint32_t)nan]; x = sp.x; y = sp.y; }
                else { x = (int32_t)(rng_next(&seed) % (uint32_t)W) * 4096; y = (int32_t)(rng_next(&seed) % (uint32_t)H) * 4096; }
                PUTT(c.pl[c.np], t, x, y, (int)(rng_next(&seed) % 4));
                c.np++;
            } else if (kind == 7 && c.np > 1) {
                c.pl[i] = c.pl[--c.np];
            } else if (kind >= 8) {
                if (!light_aim(st, id, c.pl, &c.np, inv, ninv, &seed) || c.np == 0) continue;
            } else continue;
            if (solver_overlaps(st, c.pl, c.np)) continue;
            double before = bestScore;
            TRYN(c.pl, c.np);
            c.sc = sc;
            /* annealing: a worse candidate is taken now and then, less
               often as the budget runs out, so the climb can leave a
               local best */
            double temp = 5 + 200.0 * (1.0 - (double)r->trials / budget);
            if (sc >= cur.sc || (double)(rng_next(&seed) & 0xffff) / 65536.0 < exp((sc - cur.sc) / temp)) cur = c;
            stall = bestScore > before ? 0 : stall + 1;
            if (stall > 120) {
                stall = 0;
                restarts++;
                if (ntop > 0 && (restarts & 1)) cur = top[rng_next(&seed) % (uint32_t)ntop];
                else { cur.np = bestN; memcpy(cur.pl, best, sizeof cur.pl); cur.sc = bestScore * 0.9; }
            }
        }
        r->np = bestN;
        r->score = bestScore;
        memcpy(r->pl, best, sizeof(SolvePlace) * (size_t)bestN);
        free(an);
        return;
#undef PUTT
#undef TRYN
#undef KEEPTOP
#undef UNUSED
    }
done:
    free(an);
    r->np = ninv;
    r->score = bestScore;
    memcpy(r->pl, best, sizeof(SolvePlace) * (size_t)ninv);
#undef TRY
#undef PUT
#undef CANCELLED
}
