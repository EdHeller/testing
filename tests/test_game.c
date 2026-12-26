/*
 * test_game - game-logic golden traces: runs stages with the game logic on
 * (sim_game_start + sim_step) and compares, after every frame, a digest of
 * every body in the world (creation/destruction included), Himawari's state
 * word, the step at which the stage counted as cleared and the 16 game
 * event counters with traces recorded from coropata.exe running its own
 * game loop (tools/golden/game_trace.py; format described there).
 *
 * Kept apart from the 192 physics goldens (test_golden): those replay pure
 * Box2D, these run the whole game frame.
 *
 * usage: test_game [-v] [--dump STEP] [--stage-file PATH] [trace ...]
 * --stage-file loads the stage from PATH instead of the game data (traces
 * of stages with parts placed, e.g. to check a solver solution)
 * Traces default to the ones listed in tests/data/game_index.txt ("<file>
 * exact" must match bit for bit, "<file> track" only reports). Needs the
 * user's game data (CORO_GAME_DIR) to load the stages; passes as skipped
 * when it is not set.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>
#include "b2/b2.h"
#include "b2/b2_internal.h"
#include "game/sim.h"
#include "assets/assets.h"

static int verbose;
static int dump_step = -1;
static const char *stage_file;   /* --stage-file PATH */
static GameData *gd;

static FILE *open_data(const char *name)
{
    char path[4096];
    FILE *f;
    const char *env = getenv("CORO_TEST_DATA");
    if (env) {
        snprintf(path, sizeof path, "%s/%s", env, name);
        if ((f = fopen(path, "r"))) return f;
    }
    snprintf(path, sizeof path, "%s", __FILE__);
    char *slash = strrchr(path, '/');
    if (slash) {
        snprintf(slash + 1, sizeof path - (size_t)(slash + 1 - path), "data/%s", name);
        if ((f = fopen(path, "r"))) return f;
    }
    const char *rel[] = { "tests/data/", "../tests/data/", "../../tests/data/", "data/" };
    for (size_t i = 0; i < sizeof rel / sizeof rel[0]; i++) {
        snprintf(path, sizeof path, "%s%s", rel[i], name);
        if ((f = fopen(path, "r"))) return f;
    }
    return NULL;
}

static uint64_t fnv_word(uint64_t h, uint32_t v)
{
    for (int k = 0; k < 4; k++) {
        h ^= (v >> (8 * k)) & 0xff;
        h *= 0x100000001b3ull;
    }
    return h;
}

static uint64_t world_digest(b2World *w, int *nb)
{
    uint64_t h = 0xcbf29ce484222325ull;
    int n = 0;
    for (b2Body *b = b2World_GetBodyList(w); b; b = b2Body_GetNext(b)) {
        h = fnv_word(h, (uint32_t)b->sweep.c.x);
        h = fnv_word(h, (uint32_t)b->sweep.c.y);
        h = fnv_word(h, (uint32_t)b->sweep.a);
        h = fnv_word(h, (uint32_t)b->linearVelocity.x);
        h = fnv_word(h, (uint32_t)b->linearVelocity.y);
        h = fnv_word(h, (uint32_t)b->angularVelocity);
        h = fnv_word(h, (uint32_t)(b->flags & (BODY_FROZEN | BODY_SLEEP)));
        n++;
    }
    *nb = n;
    return h;
}

static void dump_world(Sim *s)
{
    int k = 0;
    for (b2Body *b = b2World_GetBodyList(s->world); b; b = b2Body_GetNext(b), k++) {
        SimPart *p = sim_part_of_body(s, b);
        printf("b %d %d %d %d %d %d %d %d   type %d\n", k, b->sweep.c.x, b->sweep.c.y, b->sweep.a,
               b->linearVelocity.x, b->linearVelocity.y, b->angularVelocity,
               b->flags & (BODY_FROZEN | BODY_SLEEP), p ? (int)p->obj.type : -1);
    }
    int mood = 0, energy = 0, st = 0;
    if (sim_game_himawari(s, &mood, &energy, &st))
        printf("hima state %#x mood %d energy %d\n", st, mood, energy);
}

typedef struct {
    int total, matched;
    char where[256];
} Result;

/* 0 match, 1 diverged, 2 skipped, -1 error */
static int run_trace(const char *name, Result *r)
{
    char path[400];
    snprintf(path, sizeof path, "game/%.300s", name);
    memset(r, 0, sizeof *r);
    FILE *f = open_data(path);
    if (!f) { snprintf(r->where, sizeof r->where, "cannot open %.200s", path); return -1; }
    int stage = -1;
    char line[1024];
    Sim sim;
    bool have = false;
    int rc = 0;
    while (fgets(line, sizeof line, f)) {
        if (line[0] == '#' || line[0] == '\n') continue;
        if (sscanf(line, "stage %d", &stage) == 1) {
            char name2[64];
            snprintf(name2, sizeof name2, "data/stage/stagedata%03d.dat", stage);
            size_t size = 0;
            uint8_t *data = NULL;
            if (stage_file) {
                /* --stage-file: a stage written elsewhere (e.g. with parts placed) */
                FILE *sf = fopen(stage_file, "rb");
                if (sf) {
                    fseek(sf, 0, SEEK_END);
                    long len = ftell(sf);
                    fseek(sf, 0, SEEK_SET);
                    data = malloc(len > 0 ? (size_t)len : 1);
                    if (data && fread(data, 1, (size_t)len, sf) == (size_t)len) size = (size_t)len;
                    fclose(sf);
                }
            } else {
                data = gd_read(gd, name2, &size);
            }
            Stage st;
            if (!data || !stage_load(data, size, &st)) {
                free(data);
                snprintf(r->where, sizeof r->where, "cannot load %s", name2);
                rc = -1;
                break;
            }
            free(data);
            have = sim_init(&sim, &st) && sim_game_start(&sim, stage);
            stage_free(&st);
            if (!have) { snprintf(r->where, sizeof r->where, "sim_game_start failed"); rc = -1; break; }
            continue;
        }
        if (sscanf(line, "steps %d", &r->total) == 1) continue;
        if (!strncmp(line, "end", 3)) break;
        if (line[0] != 'g' || !have) continue;
        int step, nb, hst, clr, c[16];
        char hex[32];
        if (sscanf(line, "g %d %31s %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d",
                   &step, hex, &nb, &hst, &clr, &c[0], &c[1], &c[2], &c[3], &c[4], &c[5], &c[6],
                   &c[7], &c[8], &c[9], &c[10], &c[11], &c[12], &c[13], &c[14], &c[15]) != 21) continue;
        uint64_t want = strtoull(hex, NULL, 16);
        sim_step(&sim);
        int mynb = 0;
        uint64_t got = world_digest(sim.world, &mynb);
        int myst = 0;
        sim_game_himawari(&sim, NULL, NULL, &myst);
        if (step == dump_step) dump_world(&sim);
        const char *what = NULL;
        if (got != want) what = "bodies";
        if (mynb != nb) what = "body count";
        if (myst != hst && hst != 0) what = "himawari state";
        if ((int)sim_game_cleared(&sim) != clr) what = "clear";
        for (int k = 0; k < 16 && !what; k++)
            if (sim_game_counter(&sim, k) != c[k]) what = "counters";
        if (what) {
            snprintf(r->where, sizeof r->where,
                     "step %d: %s (bodies %d/%d, himawari %#x/%#x, clear %u/%d)",
                     step, what, mynb, nb, (unsigned)myst, (unsigned)hst,
                     sim_game_cleared(&sim), clr);
            rc = 1;
            break;
        }
        r->matched = step;
    }
    fclose(f);
    if (have) sim_free(&sim);
    return rc;
}

int main(int argc, char **argv)
{
    char names[256][128];
    int exact[256];
    int n = 0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-v")) { verbose = 1; continue; }
        if (!strcmp(argv[i], "--dump") && i + 1 < argc) { dump_step = atoi(argv[++i]); continue; }
        if (!strcmp(argv[i], "--stage-file") && i + 1 < argc) { stage_file = argv[++i]; continue; }
        if (n < 256) { snprintf(names[n], sizeof names[n], "%s", argv[i]); exact[n++] = 1; }
    }
    const char *dir = getenv("CORO_GAME_DIR");
    if (!dir) { printf("test_game: CORO_GAME_DIR not set, skipped\n"); return 0; }
    char gerr[512];
    gd = gd_open(dir, GD_LANG_US, gerr, sizeof gerr);
    if (!gd) { printf("test_game: %s\n", gerr); return 1; }
    if (n == 0) {
        FILE *idx = open_data("game_index.txt");
        if (!idx) { fprintf(stderr, "test_game: game_index.txt not found\n"); return 1; }
        char line[512];
        while (fgets(line, sizeof line, idx) && n < 256) {
            char file[128], mode[32] = "exact";
            if (line[0] == '#' || sscanf(line, "%127s %31s", file, mode) < 1) continue;
            snprintf(names[n], sizeof names[n], "%s", file);
            exact[n++] = strcmp(mode, "track") != 0;
        }
        fclose(idx);
    }
    int fails = 0, matched = 0;
    long ok = 0, all = 0;
    for (int i = 0; i < n; i++) {
        Result r;
        int rc = run_trace(names[i], &r);
        ok += rc == 0 ? r.total : r.matched;
        all += r.total;
        if (rc == 0) {
            matched++;
            if (verbose) printf("  match    %-20s %d/%d frames\n", names[i], r.total, r.total);
        } else {
            printf("  %s %-20s %d/%d frames exact; first divergence: %s\n",
                   exact[i] ? "FAIL   " : "diverge", names[i], r.matched, r.total, r.where);
            if (exact[i] || rc < 0) fails++;
        }
    }
    printf("test_game: %d/%d game traces match exactly, %ld/%ld frames before first divergence%s\n",
           matched, n, ok, all, fails ? " - FAILED" : "");
    gd_close(gd);
    return fails ? 1 : 0;
}
