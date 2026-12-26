/*
 * play_solver.c - the in-game solver (key G) and stored solutions (key H).
 *
 * G searches the current stage in background threads (one per processor
 * but one) with the shared solver (src/game/solver.c), round after round
 * from new seeds, until it
 * finds a clear or G is pressed again; a solution found is put down as
 * placed parts and appended to solutions.tsv next to the program. H loads
 * the stage's first stored line that keeps the game's turn and flip rules
 * (corosolve's format, docs/SOLVER.md).
 */
#include "play_internal.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ---- in-game solver (key G) and stored solutions (key H) ----
   G searches the current stage in a background thread with the shared
   solver (src/game/solver.c); a solution found is put down as placed parts
   and appended to solutions.tsv next to the program. H loads the stage's
   line from solutions.tsv (corosolve's format). */
#define SOLVE_MAX_THREADS 16
static struct {
    SDL_Thread *th[SOLVE_MAX_THREADS];
    int nth;
    SDL_AtomicInt done;            /* workers finished */
    SDL_AtomicInt nextRound;       /* next round number to hand out */
    SDL_AtomicInt rounds;          /* rounds finished without a clear */
    SDL_AtomicInt runs;            /* runs in those rounds */
    SDL_Mutex *lock;
    volatile int cancel;           /* G again, or one worker cleared it */
    volatile int progress[SOLVE_MAX_THREADS];
    Stage st;
    int id;
    SolveResult r;                 /* the clear, or the best scored round */
    bool any;
    char msg[160];
    int msgT;
} g_solver;

/* runs in one search round; G keeps starting new rounds (each from a new
   seed) on every processor until one clears the stage or G is pressed
   again. Round k always uses the same seed, whichever thread runs it. */
#define SOLVE_ROUND_RUNS 20000

static int solve_thread(void *u)
{
    int k = (int)(intptr_t)u;
    SolveResult r;
    while (!g_solver.cancel) {
        int round = SDL_AddAtomicInt(&g_solver.nextRound, 1);
        g_solver.progress[k] = 0;
        SolveOpts o = { .budget = SOLVE_ROUND_RUNS, .maxSteps = 1800,
                        .seed = (uint32_t)g_solver.id * 7919u + 1 + (uint32_t)round * 104729u,
                        .cancel = &g_solver.cancel, .progress = &g_solver.progress[k] };
        solver_solve(&g_solver.st, g_solver.id, &o, &r);
        g_solver.progress[k] = 0;
        SDL_LockMutex(g_solver.lock);
        if (r.result != 0 && (g_solver.r.result == 0 || !g_solver.any)) {
            g_solver.r = r;
            g_solver.any = true;
            g_solver.cancel = 1;
        } else if (r.result == 0) {
            SDL_AddAtomicInt(&g_solver.rounds, 1);
            SDL_AddAtomicInt(&g_solver.runs, r.trials);
            if (!g_solver.any) { g_solver.r = r; g_solver.any = true; }
        }
        SDL_UnlockMutex(g_solver.lock);
        if (r.result != 0) break;
    }
    SDL_AddAtomicInt(&g_solver.done, 1);
    return 0;
}

static int solver_runs(void)
{
    int n = SDL_GetAtomicInt(&g_solver.runs);
    for (int k = 0; k < g_solver.nth; k++) n += g_solver.progress[k];
    return n;
}

static void solutions_path(char *buf, size_t n)
{
    snprintf(buf, n, "%s%s", files_root(), "solutions.tsv");
}

static void solver_say(const char *fmt, int a1, int a2)
{
    snprintf(g_solver.msg, sizeof g_solver.msg, fmt, a1, a2);
    g_solver.msgT = 240;
}

static void apply_solution(App *a, const SolvePlace *pl, int np)
{
    g_play.nplaced = 0;
    g_play.ghost = -1;
    for (int i = 0; i < np && g_play.nplaced < MAX_PLACED; i++) {
        StageObj o;
        memset(&o, 0, sizeof o);
        o.type = (uint32_t)pl[i].type;
        o.x = pl[i].x;
        o.y = pl[i].y;
        o.angle = pl[i].angle;
        o.flags = pl[i].flip ? 1u : 0u;
        o.param = g_partInfo[pl[i].type].desc[8];
        g_play.placed[g_play.nplaced++] = o;
    }
    g_play.cur = g_play.drag = g_play.ghost = -1;
    g_play.running = false;
    play_rebuild(a);
}

void solve_stop(void)
{
    if (!g_solver.nth) return;
    g_solver.cancel = 1;
    for (int k = 0; k < g_solver.nth; k++) SDL_WaitThread(g_solver.th[k], NULL);
    g_solver.nth = 0;
    stage_free(&g_solver.st);
}

void solve_start(App *a)
{
    if (g_solver.nth) { solve_stop(); solver_say("Solver stopped", 0, 0); return; }
    if (!a->haveStage || a->stageFile[0] || a->stageId <= 0) { solver_say("The solver needs a numbered stage", 0, 0); return; }
    if (!sim_stage_copy(&g_solver.st, &a->stage)) return;
    if (!g_solver.lock) g_solver.lock = SDL_CreateMutex();
    g_solver.id = a->stageId;
    g_solver.cancel = 0;
    g_solver.any = false;
    memset(&g_solver.r, 0, sizeof g_solver.r);
    SDL_SetAtomicInt(&g_solver.done, 0);
    SDL_SetAtomicInt(&g_solver.nextRound, 0);
    SDL_SetAtomicInt(&g_solver.rounds, 0);
    SDL_SetAtomicInt(&g_solver.runs, 0);
    /* warm the lazily built tables on this thread first */
    int st_;
    solver_run(&g_solver.st, g_solver.id, NULL, 0, 30, &st_, NULL);
    /* one worker per processor, leaving one for the game */
    int n = SDL_GetNumLogicalCPUCores() - 1;
    if (n < 1) n = 1;
    if (n > SOLVE_MAX_THREADS) n = SOLVE_MAX_THREADS;
    for (int k = 0; k < n; k++) {
        g_solver.progress[k] = 0;
        g_solver.th[g_solver.nth] = SDL_CreateThread(solve_thread, "solver", (void *)(intptr_t)k);
        if (g_solver.th[g_solver.nth]) g_solver.nth++;
    }
    if (!g_solver.nth) { stage_free(&g_solver.st); solver_say("Could not start the solver", 0, 0); }
}

void solve_poll(App *a)
{
    if (!g_solver.nth || SDL_GetAtomicInt(&g_solver.done) < g_solver.nth) return;
    for (int k = 0; k < g_solver.nth; k++) SDL_WaitThread(g_solver.th[k], NULL);
    g_solver.nth = 0;
    stage_free(&g_solver.st);
    if (g_solver.r.result == 1 && g_solver.id == a->stageId) {
        apply_solution(a, g_solver.r.pl, g_solver.r.np);
        solver_say("Solved in %d runs (clears at step %d) - Enter to watch", solver_runs() + g_solver.r.trials, g_solver.r.step);
        char path[1024], buf[512];
        solutions_path(path, sizeof path);
        solver_format(buf, sizeof buf, g_solver.r.pl, g_solver.r.np);
        FILE *f = fopen(path, "a");
        if (f) { fprintf(f, "%d\tCLEAR\t%d\t%d\t%s\n", g_solver.id, g_solver.r.step, g_solver.r.trials, buf); fclose(f); }
    } else if (g_solver.r.result < 0) {
        solver_say("This stage's clear condition is not known", 0, 0);
    } else {
        solver_say("Stopped after %d runs without a solution", solver_runs(), 0);
    }
}

/* a stage cleared by hand: add the parts as placed to solutions.tsv (tried
   count 0 marks it as the player's), unless that same solution is already
   there; H then loads it, as the newest stored solution */
void remember_solution(App *a)
{
    if (!a->haveStage || a->stageFile[0] || a->stageId <= 0 || g_play.nplaced <= 0) return;
    SolvePlace pl[SOLVE_MAXP];
    int np = 0;
    for (int i = 0; i < g_play.nplaced && np < SOLVE_MAXP; i++) {
        const StageObj *o = &g_play.placed[i];
        pl[np++] = (SolvePlace){ (int)o->type, o->x, o->y, o->angle, (uint8_t)(o->flags & 1) };
    }
    char path[1024], buf[512], line[1024];
    solutions_path(path, sizeof path);
    solver_format(buf, sizeof buf, pl, np);
    FILE *f = fopen(path, "r");
    if (f) {
        while (fgets(line, sizeof line, f)) {
            int id, step, tried;
            char res[16], places[900];
            if (line[0] == '#' || sscanf(line, "%d\t%15s\t%d\t%d\t%899s", &id, res, &step, &tried, places) != 5) continue;
            if (id != a->stageId || strcmp(res, "CLEAR")) continue;
            /* compare as the program writes it: a stored line may spell
               things another way (a flip of 0 written out, say) */
            SolvePlace q[SOLVE_MAXP];
            char norm[512];
            int nq = solver_parse(places, q, SOLVE_MAXP);
            if (nq <= 0) continue;
            solver_format(norm, sizeof norm, q, nq);
            if (!strcmp(norm, buf)) { fclose(f); return; }
        }
        fclose(f);
    }
    f = fopen(path, "a");
    if (!f) return;
    fprintf(f, "%d\tCLEAR\t%u\t0\t%s\n", a->stageId, (unsigned)a->sim.steps, buf);
    fclose(f);
}

bool load_solution(App *a)
{
    char path[1024], line[1024];
    solutions_path(path, sizeof path);
    FILE *f = fopen(path, "r");
    if (!f) { solver_say("No solutions.tsv next to the program", 0, 0); return false; }
    bool found = false, bestMine = false;
    SolvePlace best[SOLVE_MAXP];
    int nbest = 0, bestStep = 0;
    while (fgets(line, sizeof line, f)) {
        int id, step, tried;
        char res[16], places[900];
        if (line[0] == '#' || sscanf(line, "%d\t%15s\t%d\t%d\t%899s", &id, res, &step, &tried, places) != 5) continue;
        if (id != a->stageId || strcmp(res, "CLEAR")) continue;
        SolvePlace pl[SOLVE_MAXP];
        int np = solver_parse(places, pl, SOLVE_MAXP);
        if (!solver_follows_rules(pl, np)) continue;   /* turns or flips a part the game won't */
        if (solver_overlaps(&a->stage, pl, np)) continue; /* a part sits where the game won't drop it */
        /* the player's own solutions (tried 0) come first, then the
           newest usable line wins: so a stage solved by hand loads the
           player's solution even when a newer build added solver lines */
        if (found && bestMine && tried != 0) continue;
        memcpy(best, pl, sizeof pl);
        nbest = np;
        bestStep = step;
        bestMine = tried == 0;
        found = true;
    }
    fclose(f);
    if (!found) { solver_say("No stored solution for this stage - G to search", 0, 0); return false; }
    apply_solution(a, best, nbest);
    solver_say(bestMine ? "Your solution loaded (clears at step %d) - Enter to watch"
                        : "Stored solution loaded (clears at step %d) - Enter to watch", bestStep, 0);
    return true;
}

/* the Options screen's Solve button: load the stored solution and run it,
   so a touch screen needs no keys (H then Enter) */
void solve_from_menu(App *a)
{
    if (solver_busy()) solve_stop();
    if (!load_solution(a)) {
        solver_say("No stored solution for this stage - try Search", 0, 0);
        return;
    }
    play_start(a);
    solver_say("Playing the stored solution", 0, 0);
}

/* the Options screen's Search button: the solver (G), or stop it */
void search_from_menu(App *a)
{
    solve_start(a);
    if (solver_busy()) solver_say("Searching for a solution - press Search again to stop", 0, 0);
}

void draw_solver(App *a)
{
    char tmp[200];
    const char *m = NULL;
    if (g_solver.nth) {
        snprintf(tmp, sizeof tmp, "Solving... %d runs  (G or Options > Search: stop)",
                 solver_runs());
        m = tmp;
    }
    else if (g_solver.msgT > 0) { g_solver.msgT--; m = g_solver.msg; }
    if (!m) return;
    float w = ui_text_width(a, m);
    ui_fill(a->ren, (SDL_FRect){ a->view.x + 4, a->view.y + 4, w + 12, 18 }, 0x000000b0);
    ui_text(a, a->view.x + 10, a->view.y + 8, 0xffe080ff, m);
}

bool solver_busy(void) { return g_solver.nth > 0; }
