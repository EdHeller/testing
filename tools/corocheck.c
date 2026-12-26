/*
 * corocheck - compares the port's physics with a run of the real game.
 *
 * Record a run of the original game with `corowatch --log FILE` (place your
 * parts, press Start, let it play). corocheck then loads the same stage
 * from your install, adds the same parts with exactly the values the game
 * stored, plays it in the port and compares Himawari on every step the
 * log holds: her raw position (1/4096 px), her state word, mood and energy.
 * It reports the first step that differs, or that every step matched.
 *
 * usage: corocheck [GAMEDIR] LOG [--run N] [-v]
 *   GAMEDIR  the Coropata install; left out, the game_dir saved in
 *            coropata.cfg next to corocheck (by the port) is used
 *   --run N  check only run N of the log (default: every run)
 *   -v       print every compared step
 * Exit code: 0 all runs match, 1 a run differs, 2 bad input.
 *
 * The game's step counter is one ahead of the port's step: counter C is the
 * state after port step C - 1. Steps the logger missed are skipped.
 */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "assets/assets.h"
#include "game/game.h"
#include "game/parts.h"
#include "game/sim.h"

#define MAX_PARTS 20

typedef struct {
    uint32_t counter, state;
    int32_t x, y;
    int mood, energy;
    bool haveEnergy;          /* logs from before energy was recorded lack it */
} LogStep;

typedef struct {
    int number, stage;
    StageObj parts[MAX_PARTS];
    int nparts;
    LogStep *steps;
    int nsteps, cap;
    char end[256];
} LogRun;

static GameData *gd;
static int verbose;

static void add_step(LogRun *r, const LogStep *s)
{
    if (r->nsteps == r->cap) {
        r->cap = r->cap ? r->cap * 2 : 1024;
        r->steps = realloc(r->steps, sizeof *r->steps * (size_t)r->cap);
        if (!r->steps) { fputs("out of memory\n", stderr); exit(2); }
    }
    r->steps[r->nsteps++] = *s;
}

/* read every run in the log; returns how many */
static int read_log(const char *path, LogRun **out)
{
    FILE *f = fopen(path, "r");
    if (!f) return -1;
    LogRun *runs = NULL;
    int n = 0;
    char line[256];
    while (fgets(line, sizeof line, f)) {
        LogRun *r = n ? &runs[n - 1] : NULL;
        int num, stage;
        if (sscanf(line, "run %d stage %d", &num, &stage) == 2) {
            runs = realloc(runs, sizeof *runs * (size_t)(n + 1));
            if (!runs) { fputs("out of memory\n", stderr); exit(2); }
            r = &runs[n++];
            memset(r, 0, sizeof *r);
            r->number = num;
            r->stage = stage;
        } else if (r && !strncmp(line, "part ", 5)) {
            unsigned type, angle, flags, param, param2;
            int x, y;
            if (sscanf(line + 5, "%u %d %d %u %x %u %u", &type, &x, &y, &angle, &flags, &param, &param2) == 7 &&
                r->nparts < MAX_PARTS) {
                StageObj *o = &r->parts[r->nparts++];
                memset(o, 0, sizeof *o);
                o->type = type;
                o->x = x;
                o->y = y;
                o->angle = (uint16_t)angle;
                /* bit 0 mirrors a part; the others are the editor's own
                   marks (selected, held, ...) and do not reach the physics */
                o->flags = flags & 1u;
                o->param = param;
                o->param2 = param2;
            }
        } else if (r && !strncmp(line, "step ", 5)) {
            LogStep s;
            int k = sscanf(line + 5, "%u %d %d %x %d %d", &s.counter, &s.x, &s.y, &s.state, &s.mood, &s.energy);
            s.haveEnergy = k == 6;
            if (k >= 5) add_step(r, &s);
        } else if (r && !strncmp(line, "end ", 4)) {
            snprintf(r->end, sizeof r->end, "%s", line + 4);
            r->end[strcspn(r->end, "\r\n")] = 0;
        }
    }
    fclose(f);
    *out = runs;
    return n;
}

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

static const char *type_name(uint32_t type)
{
    return type < PART_COUNT && g_partInfo[type].id ? g_partInfo[type].id : "?";
}

/* play one run in the port; true when every logged step matches */
static bool check_run(const LogRun *r)
{
    printf("Run %d, stage %d, %d part%s:\n", r->number, r->stage, r->nparts, r->nparts == 1 ? "" : "s");
    for (int i = 0; i < r->nparts; i++)
        printf("  %-12s %.4f, %.4f  angle %u\n", type_name(r->parts[i].type),
               r->parts[i].x / 4096.0, r->parts[i].y / 4096.0, r->parts[i].angle);
    if (!r->nsteps) { printf("  no steps recorded\n\n"); return true; }

    Stage st;
    if (!load_stage(r->stage, &st)) { printf("  cannot load stage %d from the install\n\n", r->stage); return false; }
    for (int i = 0; i < r->nparts; i++) stage_add_obj(&st, &r->parts[i]);

    Sim sim;
    if (!sim_init(&sim, &st) || !sim_game_start(&sim, r->stage)) {
        printf("  the port could not start this stage\n\n");
        return false;
    }

    int k = 0, compared = 0;
    uint32_t lastCounter = r->steps[r->nsteps - 1].counter;
    bool ok = true, left = false;
    for (uint32_t step = 0; step + 1 <= lastCounter && k < r->nsteps; step++) {
        sim_step(&sim);
        while (k < r->nsteps && r->steps[k].counter < step + 1) k++;
        if (k >= r->nsteps || r->steps[k].counter != step + 1) continue;   /* missed by the logger */

        const LogStep *g = &r->steps[k];
        int mood = 0, energy = 0, state = 0;
        double hx = 0, hy = 0;
        sim_game_himawari(&sim, &mood, &energy, &state);
        /* once she falls out of the world her part is removed; the game's
           logger then still reads her last place from the freed body, so
           only her state, mood and energy are compared from there on */
        bool gone = !sim_hima_pos(&sim, &hx, &hy);
        int32_t px = gone ? g->x : (int32_t)(hx * 4096.0), py = gone ? g->y : (int32_t)(hy * 4096.0);
        if (gone && !left) {
            printf("  Himawari left the stage at port step %u (y %.1f px in the game).\n", step, g->y / 4096.0);
            left = true;
        }
        compared++;
        bool same = px == g->x && py == g->y && (uint32_t)state == g->state && mood == g->mood &&
                    (!g->haveEnergy || energy == g->energy);
        if (verbose || !same)
            printf("  %s step %u: game %.4f, %.4f state %#x mood %d energy %d | port %.4f, %.4f state %#x mood %d energy %d\n",
                   same ? "  " : "DIFF", step, g->x / 4096.0, g->y / 4096.0, g->state, g->mood, g->energy,
                   px / 4096.0, py / 4096.0, (uint32_t)state, mood, energy);
        if (!same) {
            printf("  First difference at port step %u (game counter %u), after %d matching steps.\n",
                   step, g->counter, compared - 1);
            if (px != g->x || py != g->y)
                printf("  Position off by %+.4f, %+.4f px.\n", (px - g->x) / 4096.0, (py - g->y) / 4096.0);
            ok = false;
            break;
        }
    }
    if (ok) {
        const LogStep *e = &r->steps[r->nsteps - 1];
        printf("  All %d recorded steps match exactly.%s%s\n", compared, r->end[0] ? " Game run: " : "", r->end);
        printf("  At the last step (%u): mood %d (%d notes), energy %d.\n", e->counter - 1, e->mood, e->mood / 250,
               e->haveEnergy ? e->energy : -1);
    }
    if (sim_game_cleared(&sim)) printf("  The port cleared the stage.\n");
    printf("\n");
    sim_free(&sim);
    return ok;
}

/* game_dir from the port's coropata.cfg beside this program */
static bool cfg_game_dir(const char *argv0, char *out, size_t outsz)
{
    char path[1024];
    snprintf(path, sizeof path, "%s", argv0);
    char *slash = strrchr(path, '/'), *bslash = strrchr(path, '\\');
    if (bslash && (!slash || bslash > slash)) slash = bslash;
    if (slash) slash[1] = 0;
    else path[0] = 0;
    strncat(path, "coropata.cfg", sizeof path - strlen(path) - 1);
    FILE *f = fopen(path, "r");
    if (!f) return false;
    char line[1024];
    bool found = false;
    while (!found && fgets(line, sizeof line, f)) {
        if (strncmp(line, "game_dir=", 9)) continue;
        char *v = line + 9;
        v[strcspn(v, "\r\n")] = 0;
        if (*v) { snprintf(out, outsz, "%s", v); found = true; }
    }
    fclose(f);
    return found;
}

int main(int argc, char **argv)
{
    const char *dir = NULL, *log = NULL;
    char cfgDir[1200];
    int only = 0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--run") && i + 1 < argc) only = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-v")) verbose = 1;
        else if (!dir) dir = argv[i];
        else if (!log) log = argv[i];
    }
    if (dir && !log) {             /* one name: the log; the folder from coropata.cfg */
        log = dir;
        dir = cfg_game_dir(argv[0], cfgDir, sizeof cfgDir) ? cfgDir : NULL;
        if (!dir) { fprintf(stderr, "No game folder given and none saved in coropata.cfg next to corocheck.\n"); return 2; }
    }
    if (!dir || !log) {
        fprintf(stderr, "usage: corocheck [GAMEDIR] LOG [--run N] [-v]\n"
                        "  GAMEDIR  your Coropata folder (with coropata.exe and data);\n"
                        "           left out, the one the port saved in coropata.cfg\n"
                        "  LOG      a file written by corowatch --log\n");
        return 2;
    }
    char err[256];
    gd = gd_open(dir, GD_LANG_US, err, sizeof err);
    if (!gd) { fprintf(stderr, "%s\n", err); return 2; }

    LogRun *runs = NULL;
    int n = read_log(log, &runs);
    if (n < 0) { fprintf(stderr, "Cannot read %s.\n", log); return 2; }
    if (!n) { fprintf(stderr, "%s holds no runs.\n", log); return 2; }

    int checked = 0, bad = 0;
    for (int i = 0; i < n; i++) {
        if (only && runs[i].number != only) continue;
        checked++;
        if (!check_run(&runs[i])) bad++;
    }
    if (!checked) { fprintf(stderr, "No run %d in %s.\n", only, log); return 2; }
    printf("%d run%s checked: %s.\n", checked, checked == 1 ? "" : "s",
           bad ? "the port differs from the game" : "the port matches the game");
    return bad ? 1 : 0;
}
