/*
 * corosolve - plays stages headlessly with the ported game logic and logs
 * which part placements clear them, so the runs can be repeated.
 *
 * The search lives in src/game/solver.c (shared with the game). It is a
 * search agent, not a learned model: for every stage it tries
 * placements of the stage's inventory parts on the game's 4 px placement
 * grid (exe 0x43fcaa), runs the game until the stage clears, Himawari is
 * lost, or the step limit is reached, and writes one line per stage:
 *
 *   stage <TAB> CLEAR|FAIL|UNKNOWN <TAB> step <TAB> trials <TAB> placements
 *
 * placements: "type@x,y,angle" joined by ';' (x, y in pixels, angle 0..65535;
 * ",1" after the angle for a flipped part), "-" when the stage clears with
 * nothing placed. UNKNOWN: the stage's clear condition is not ported yet.
 * --replay re-runs a log and reports any line whose result changed (exit
 * status 1), for regression testing, and any line that turns or flips a
 * part the game does not let the player turn or flip.
 *
 * Running longer:
 *   --trials N    runs per search round (default 3000)
 *   --steps N     game steps one run may take (default 1800 = 60 s)
 *   --rounds N    search rounds per stage, each from a new seed (default 1)
 *   --forever     keep starting rounds until the stage clears (Ctrl+C stops)
 *   --minutes M   give up on a stage after M minutes (with --rounds/--forever)
 *   --jobs N      rounds run N at a time on N threads (default: one per
 *                 processor); the first to clear the stage stops the others
 *
 * usage: corosolve GAMEDIR [--stages A-B] [--trials N] [--steps N]
 *                  [--rounds N | --forever] [--minutes M] [--jobs N]
 *                  [--seed N] [--out FILE] [--replay FILE] [-v]
 */
#include "assets/assets.h"
#include "game/parts.h"
#include "game/sim.h"
#include "game/solver.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOUSER   /* winuser.h names PT_PEN too */
#include <windows.h>
#else
#include <pthread.h>
#include <unistd.h>
#endif

static GameData *gd;
static int maxSteps = 1800;     /* 60 s of game time */
static int verbose;
static uint32_t seed = 1;
static long rounds = 1;         /* 0 = until cleared */
static double minutes;          /* 0 = no time limit */

static bool load_stage(int id, Stage *st)
{
    char path[64];
    snprintf(path, sizeof path, "data/stage/stagedata%03d.dat", id);
    size_t n;
    uint8_t *d = gd_read(gd, path, &n);
    if (!d) return false;
    memset(st, 0, sizeof *st);
    bool ok = stage_load(d, n, st);
    free(d);
    return ok;
}

/* ---- several search rounds at once (--jobs) ----
   Every worker takes the next round number of the same stage (so round k
   always uses the same seed, whichever worker runs it) until one clears
   the stage, the rounds or the minutes run out. */
#ifdef _WIN32
typedef CRITICAL_SECTION Lock;
static void lock_init(Lock *l) { InitializeCriticalSection(l); }
static void lock_on(Lock *l) { EnterCriticalSection(l); }
static void lock_off(Lock *l) { LeaveCriticalSection(l); }
static int cpu_count(void) { SYSTEM_INFO si; GetSystemInfo(&si); return (int)si.dwNumberOfProcessors; }
#else
typedef pthread_mutex_t Lock;
static void lock_init(Lock *l) { pthread_mutex_init(l, NULL); }
static void lock_on(Lock *l) { pthread_mutex_lock(l); }
static void lock_off(Lock *l) { pthread_mutex_unlock(l); }
static int cpu_count(void) { long n = sysconf(_SC_NPROCESSORS_ONLN); return n > 0 ? (int)n : 1; }
#endif

static int jobs;                /* 0 = one per processor */

typedef struct Job {
    const Stage *st;
    int id, trials;
    Lock lock;
    long nextRound, totalRuns;
    volatile int found;
    time_t start;
    SolveResult best;
} Job;

static void *job_worker(void *arg)
{
    Job *j = (Job *)arg;
    SolveResult r;
    for (;;) {
        lock_on(&j->lock);
        long round = j->nextRound;
        double spent = difftime(time(NULL), j->start) / 60.0;
        bool stop = j->found || (rounds != 0 && round >= rounds) || (minutes > 0 && spent >= minutes);
        if (!stop) j->nextRound++;
        lock_off(&j->lock);
        if (stop) break;
        SolveOpts o = { j->trials, maxSteps, seed + (uint32_t)j->id * 7919u + (uint32_t)round * 104729u,
                        &j->found, NULL };
        solver_solve(j->st, j->id, &o, &r);
        lock_on(&j->lock);
        j->totalRuns += r.trials;
        if (r.result != 0 && j->best.result == 0) { j->best = r; j->found = 1; }
        else if (j->best.result == 0 && r.score > j->best.score) j->best = r;
        if (rounds != 1 && r.result == 0)
            fprintf(stderr, "stage %d: round %ld, %ld runs, %.1f min, best score %.1f\n",
                    j->id, round + 1, j->totalRuns, difftime(time(NULL), j->start) / 60.0, j->best.score);
        lock_off(&j->lock);
    }
    return NULL;
}

#ifdef _WIN32
static DWORD WINAPI job_worker_w(LPVOID a) { job_worker(a); return 0; }
#endif

static int solve(int id, int trials, FILE *out)
{
    Stage st;
    if (!load_stage(id, &st)) return 0;
    SolveResult r;
    Job *j = (Job *)calloc(1, sizeof *j);
    if (!j) { stage_free(&st); return 0; }
    j->st = &st;
    j->id = id;
    j->trials = trials;
    j->best.score = -1;
    j->start = time(NULL);
    lock_init(&j->lock);
    /* the game's lazily built tables, filled on this thread first */
    int s_;
    solver_run(&st, id, NULL, 0, 30, &s_, NULL);
    int n = jobs > 0 ? jobs : cpu_count();
    if (rounds > 0 && n > rounds) n = (int)rounds;
    if (n < 1) n = 1;
    if (n > 64) n = 64;
    if (n == 1) job_worker(j);
    else {
#ifdef _WIN32
        HANDLE th[64];
        for (int k = 0; k < n; k++) th[k] = CreateThread(NULL, 0, job_worker_w, j, 0, NULL);
        for (int k = 0; k < n; k++) if (th[k]) { WaitForSingleObject(th[k], INFINITE); CloseHandle(th[k]); }
#else
        pthread_t th[64];
        bool ok[64];
        for (int k = 0; k < n; k++) ok[k] = pthread_create(&th[k], NULL, job_worker, j) == 0;
        for (int k = 0; k < n; k++) if (ok[k]) pthread_join(th[k], NULL);
#endif
    }
    SolveResult best = j->best;
    long totalRuns = j->totalRuns;
    free(j);
    r = best;
    r.trials = totalRuns > 0x7fffffff ? 0x7fffffff : (int)totalRuns;
    char buf[512];
    if (r.result == 1) solver_format(buf, sizeof buf, r.pl, r.np);
    else snprintf(buf, sizeof buf, "-");
    fprintf(out, "%d\t%s\t%d\t%d\t%s\n", id, r.result > 0 ? "CLEAR" : r.result < 0 ? "UNKNOWN" : "FAIL",
            r.result > 0 ? r.step : 0, r.trials, buf);
    fflush(out);
    if (verbose) {
        fprintf(stderr, "stage %d: inventory", id);
        for (int k = 0; k < st.ncond; k++)
            fprintf(stderr, " %ux%u", (unsigned)st.cond[k].value, (unsigned)(st.cond[k].flag & 0xff));
        if (r.result != 1) {
            solver_format(buf, sizeof buf, r.pl, r.np);
            fprintf(stderr, "  best score %.1f: %s", r.score, buf);
        }
        fprintf(stderr, "\n");
    }
    stage_free(&st);
    return r.result > 0;
}

static int replay(const char *file)
{
    FILE *f = fopen(file, "r");
    if (!f) { fprintf(stderr, "cannot open %s\n", file); return 2; }
    char line[1024];
    int bad = 0, n = 0;
    while (fgets(line, sizeof line, f)) {
        int id, step, tried;
        char res[16], places[900];
        if (line[0] == '#' || sscanf(line, "%d\t%15s\t%d\t%d\t%899s", &id, res, &step, &tried, places) != 5) continue;
        if (strcmp(res, "CLEAR")) continue;
        Stage st;
        if (!load_stage(id, &st)) continue;
        SolvePlace pl[SOLVE_MAXP];
        int np = solver_parse(places, pl, SOLVE_MAXP);
        if (!solver_follows_rules(pl, np))
            printf("stage %d: turns or flips a part the game does not allow\n", id);
        if (solver_overlaps(&st, pl, np))
            printf("stage %d: puts a part where the game does not allow it\n", id);
        int s2;
        int r = solver_run(&st, id, pl, np, maxSteps, &s2, NULL);
        n++;
        if (r != 1 || s2 != step) {
            printf("stage %d: expected CLEAR at step %d, got %s at step %d\n", id, step, r > 0 ? "CLEAR" : "FAIL", s2);
            bad++;
        } else if (verbose) printf("stage %d: CLEAR at step %d (same)\n", id, s2);
        stage_free(&st);
    }
    fclose(f);
    printf("replay: %d/%d stage solutions reproduce\n", n - bad, n);
    return bad ? 1 : 0;
}

int main(int argc, char **argv)
{
    const char *dir = NULL, *outFile = NULL, *replayFile = NULL;
    int a = 1, b = 192, trials = 3000;
    for (int i = 1; i < argc; i++) {
        const char *s = argv[i];
        bool more = i + 1 < argc;
        if (!strcmp(s, "--stages") && more) {
            if (sscanf(argv[++i], "%d-%d", &a, &b) == 1) b = a;
        } else if (!strcmp(s, "--trials") && more) trials = atoi(argv[++i]);
        else if (!strcmp(s, "--steps") && more) maxSteps = atoi(argv[++i]);
        else if (!strcmp(s, "--rounds") && more) rounds = atol(argv[++i]);
        else if (!strcmp(s, "--forever")) rounds = 0;
        else if (!strcmp(s, "--minutes") && more) minutes = atof(argv[++i]);
        else if (!strcmp(s, "--seed") && more) seed = (uint32_t)strtoul(argv[++i], NULL, 0);
        else if (!strcmp(s, "--out") && more) outFile = argv[++i];
        else if (!strcmp(s, "--replay") && more) replayFile = argv[++i];
        else if (!strcmp(s, "--jobs") && more) jobs = atoi(argv[++i]);
        else if (!strcmp(s, "-v")) verbose = 1;
        else if (s[0] != '-') dir = s;
        else { fprintf(stderr, "unknown option %s\n", s); return 2; }
    }
    if (!dir) dir = getenv("CORO_GAME_DIR");
    if (!dir) {
        fprintf(stderr, "usage: corosolve GAMEDIR [--stages A-B] [--trials N] [--steps N] [--seed N]\n"
                        "                 [--rounds N | --forever] [--minutes M] [--jobs N]\n"
                        "                 [--out FILE] [--replay FILE] [-v]\n");
        return 2;
    }
    char err[512];
    gd = gd_open(dir, GD_LANG_US, err, sizeof err);
    if (!gd) { fprintf(stderr, "%s\n", err); return 2; }
    if (replayFile) return replay(replayFile);
    FILE *out = outFile ? fopen(outFile, "w") : stdout;
    if (!out) { fprintf(stderr, "cannot write %s\n", outFile); return 2; }
    fprintf(out, "# corosolve stages %d-%d trials %d steps %d rounds %ld minutes %g seed %u\n",
            a, b, trials, maxSteps, rounds, minutes, seed);
    fprintf(out, "# stage\tresult\tstep\ttrials\tplacements(type@x,y,angle)\n");
    int ok = 0, n = 0;
    for (int id = a; id <= b; id++) {
        ok += solve(id, trials, out);
        n++;
        if (out != stdout) fprintf(stderr, "stage %d done (%d/%d cleared)\n", id, ok, n);
    }
    if (out != stdout) fclose(out);
    fprintf(stderr, "corosolve: %d/%d stages cleared\n", ok, n);
    gd_close(gd);
    return 0;
}
