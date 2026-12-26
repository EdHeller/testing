/*
 * corowatch.c - shows where the parts are in the real game while it runs.
 *
 * Run the original coropata.exe, then run corowatch in a console window.
 * It finds the game's process, reads its part records (read only: it never
 * writes to the game) and prints, a few times a second:
 *   - every part you placed, with its exact stage position and angle;
 *   - with --all, the stage's own parts too;
 *   - while a stage plays, Himawari's position, state, mood and step.
 * Positions are in stage pixels, the same units as the port's K overlay,
 * so a layout from the real game can be rebuilt exactly in the port.
 *
 * With --log FILE it instead records every run of a stage: the stage
 * number, the parts you placed exactly as the game stores them, and
 * Himawari's raw position, state and mood on every physics step. corocheck
 * replays such a log in the port and reports the first step that differs.
 *
 * usage: corowatch [--all] [--once]
 *        corowatch --log FILE
 *
 * Log format (text, one item per line):
 *   run N stage S                      a stage started playing
 *   part TYPE X Y ANGLE FLAGS PARAM PARAM2   a placed part (raw record values)
 *   step COUNTER X Y STATE MOOD ENERGY Himawari after a physics step
 *                                      (COUNTER = the game's step counter,
 *                                      which is the port's step + 1)
 *   end REASON                         the run stopped
 *
 * Windows only. Addresses are for the Steam build of coropata.exe (PE time
 * stamp 0x6941fc2c); another build gets a warning, as its addresses may
 * differ.
 *
 * Game memory used (addresses for the exe's preferred base 0x400000; the
 * tool adds the base it actually loaded at):
 *   0x4b1a70  part records, 0x5f of 32 bytes: u32 type (0x51 = free slot),
 *             s32 x, s32 y (fx32, 4096 = 1 px), u16 angle (65536 = 360 deg),
 *             u32 flags, u32 param, u32 param2, task pointer. The slot
 *             picker (0x441a10) puts stage parts (flag 2) in slots 0..74
 *             and the player's parts in slots 75..94.
 *   0x4b1710  Himawari's b2Body (position at +4/+8, fx32 px)
 *   0x4b1728  her state word, 0x4b17b0 her mood (s16, 250 per note),
 *   0x4b1784  her energy (s16, 0..1500; the bar shows energy * 96 / 1500),
 *   0x4b17ac  Himawari's age in steps: zeroed when she is created (0x42c9e5),
 *             +1 each step (0x42f30a). Used as the step counter. (0x4b175c,
 *             which also counts steps, is reset by her state code, 0x42d59c.)
 *   0x4bc528  the stage being played (u16; read by 0x440c20)
 */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

/* corowatch_names.c: kept apart, as the port's part names clash with windows.h */
const char *corowatch_type_name(uint32_t type);
bool corowatch_type_known(uint32_t type);

#define EXE_BASE     0x400000u
#define EXE_STAMP    0x6941fc2cu
#define REC_ADDR     0x4b1a70u
#define REC_COUNT    0x5f
#define REC_FREE     0x51
#define REC_PLAYER   75          /* first slot for the player's parts */
#define HIMA_BODY    0x4b1710u
#define HIMA_STATE   0x4b1728u
#define HIMA_MOOD    0x4b17b0u
#define HIMA_ENERGY  0x4b1784u
#define STEP_COUNTER 0x4b17acu
#define STAGE_ID     0x4bc528u

typedef struct {
    uint32_t type;
    int32_t x, y;
    uint16_t angle, pad;
    uint32_t flags, param, param2, task;
} PartRecord;

#ifdef _WIN32
#include <windows.h>
#include <tlhelp32.h>
#include <mmsystem.h>

typedef struct {
    HANDLE proc;
    uint32_t base;
} Game;

/* the game's process id and the address its exe loaded at */
static bool find_game(DWORD *pid, uint32_t *base)
{
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snap == INVALID_HANDLE_VALUE) return false;
    PROCESSENTRY32 pe = { .dwSize = sizeof pe };
    bool found = false;
    for (BOOL ok = Process32First(snap, &pe); ok; ok = Process32Next(snap, &pe)) {
        if (_stricmp(pe.szExeFile, "coropata.exe") == 0) { *pid = pe.th32ProcessID; found = true; break; }
    }
    CloseHandle(snap);
    if (!found) return false;

    *base = EXE_BASE;
    snap = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, *pid);
    if (snap != INVALID_HANDLE_VALUE) {
        MODULEENTRY32 me = { .dwSize = sizeof me };
        for (BOOL ok = Module32First(snap, &me); ok; ok = Module32Next(snap, &me)) {
            if (_stricmp(me.szModule, "coropata.exe") == 0) { *base = (uint32_t)(uintptr_t)me.modBaseAddr; break; }
        }
        CloseHandle(snap);
    }
    return true;
}

static bool rd(const Game *g, uint32_t addr, void *out, size_t n)
{
    SIZE_T got = 0;
    return ReadProcessMemory(g->proc, (LPCVOID)(uintptr_t)addr, out, n, &got) && got == n;
}

/* an address in the exe's own data, moved by where it loaded */
static uint32_t exe_addr(const Game *g, uint32_t addr) { return addr - EXE_BASE + g->base; }

static uint32_t pe_stamp(const Game *g)
{
    uint32_t lfanew = 0, stamp = 0;
    if (!rd(g, g->base + 0x3c, &lfanew, 4) || !rd(g, g->base + lfanew + 8, &stamp, 4)) return 0;
    return stamp;
}

static void print_part(int slot, const PartRecord *r)
{
    printf("  %-3d %-12s %8.2f, %8.2f   %6.1f deg%s\n", slot, corowatch_type_name(r->type),
           r->x / 4096.0, r->y / 4096.0, r->angle * 360.0 / 65536.0,
           !corowatch_type_known(r->type) ? "  (type unknown to the port)" : "");
}

/* one screenful; false once the game is gone */
static bool show(const Game *g, bool all)
{
    PartRecord rec[REC_COUNT];
    if (!rd(g, exe_addr(g, REC_ADDR), rec, sizeof rec)) return false;

    int placed = 0;
    printf("Your parts (stage pixels, as in the port's K overlay):\n");
    for (int i = REC_PLAYER; i < REC_COUNT; i++) {
        if (rec[i].type == REC_FREE) continue;
        print_part(i, &rec[i]);
        placed++;
    }
    if (!placed) printf("  (none placed)\n");

    if (all) {
        printf("\nStage parts:\n");
        for (int i = 0; i < REC_PLAYER; i++)
            if (rec[i].type != REC_FREE) print_part(i, &rec[i]);
    }

    uint32_t body = 0, state = 0, step = 0;
    int16_t mood = 0;
    int32_t pos[2] = { 0, 0 };
    rd(g, exe_addr(g, HIMA_BODY), &body, 4);
    if (body && rd(g, body + 4, pos, sizeof pos)) {
        rd(g, exe_addr(g, HIMA_STATE), &state, 4);
        rd(g, exe_addr(g, HIMA_MOOD), &mood, 2);
        rd(g, exe_addr(g, STEP_COUNTER), &step, 4);
        printf("\nHimawari %8.2f, %8.2f   state %#06x   mood %d (%d notes)   step %u\n",
               pos[0] / 4096.0, pos[1] / 4096.0, state, mood, mood / 250, step);
    }
    return true;
}

/* ---- --log: record every run, step by step ---- */

typedef struct {
    uint32_t counter, state;
    int32_t x, y;
    int16_t mood, energy;
} StepSample;

/* Himawari after the step the counter names; false while no stage plays */
static bool read_step(const Game *g, StepSample *s)
{
    uint32_t body = 0;
    if (!rd(g, exe_addr(g, HIMA_BODY), &body, 4) || !body) return false;
    int32_t pos[2];
    if (!rd(g, body + 4, pos, sizeof pos)) return false;
    s->x = pos[0];
    s->y = pos[1];
    rd(g, exe_addr(g, HIMA_STATE), &s->state, 4);
    rd(g, exe_addr(g, HIMA_MOOD), &s->mood, 2);
    rd(g, exe_addr(g, HIMA_ENERGY), &s->energy, 2);
    return true;
}

static uint32_t read_counter(const Game *g)
{
    uint32_t c = 0;
    rd(g, exe_addr(g, STEP_COUNTER), &c, 4);
    return c;
}

static void log_run_start(const Game *g, FILE *f, int run)
{
    uint16_t stage = 0;
    rd(g, exe_addr(g, STAGE_ID), &stage, 2);
    fprintf(f, "run %d stage %u\n", run, stage);
    PartRecord rec[REC_COUNT];
    int n = 0;
    if (rd(g, exe_addr(g, REC_ADDR), rec, sizeof rec)) {
        for (int i = REC_PLAYER; i < REC_COUNT; i++) {
            if (rec[i].type == REC_FREE) continue;
            fprintf(f, "part %u %d %d %u %#x %u %u\n", rec[i].type, rec[i].x, rec[i].y,
                    rec[i].angle, rec[i].flags, rec[i].param, rec[i].param2);
            n++;
        }
    }
    printf("Run %d: stage %u, %d part%s placed. Recording...\n", run, stage, n, n == 1 ? "" : "s");
}

static int log_runs(Game *g, const char *path)
{
    FILE *f = fopen(path, "a");
    if (!f) { fprintf(stderr, "Cannot write %s.\n", path); return 1; }
    fprintf(f, "# corowatch log, coropata.exe time stamp %#x\n", pe_stamp(g));
    printf("Logging to %s. Press Start in the game; Ctrl+C here to quit.\n", path);

    timeBeginPeriod(1);              /* 1 ms sleeps, so no step is missed */
    int run = 0;
    bool active = false;
    uint32_t last = 0, steps = 0, missed = 0;
    for (;;) {
        DWORD code;
        if (!GetExitCodeProcess(g->proc, &code) || code != STILL_ACTIVE) break;
        uint32_t c = read_counter(g);
        if (c == last) { Sleep(1); continue; }

        /* the game bumps the counter as a step begins: give the step a
           moment to finish, then make sure no further step slipped in */
        Sleep(2);
        StepSample s;
        bool playing = read_step(g, &s);
        uint32_t c2 = read_counter(g);

        if (active && (!playing || c < last)) {
            fprintf(f, "end %s (%u steps, %u missed)\n", playing ? "restarted" : "stopped", steps, missed);
            printf("Run %d ended: %u steps recorded%s.\n", run, steps, missed ? ", some missed" : "");
            fflush(f);
            active = false;
        }
        if (playing && !active && c <= 2) {
            log_run_start(g, f, ++run);
            active = true;
            steps = missed = 0;
        }
        if (active && playing) {
            if (c2 == c) {
                if (c > last + 1 && steps) missed += c - last - 1;
                fprintf(f, "step %u %d %d %#x %d %d\n", c, s.x, s.y, s.state, s.mood, s.energy);
                steps++;
            } else {
                missed++;           /* torn: this step's values are not kept */
            }
        }
        last = c;
    }
    if (active) fprintf(f, "end game closed (%u steps, %u missed)\n", steps, missed);
    fclose(f);
    timeEndPeriod(1);
    printf("The game has closed.\n");
    return 0;
}

int main(int argc, char **argv)
{
    bool all = false, once = false;
    const char *logPath = NULL;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--all")) all = true;
        else if (!strcmp(argv[i], "--once")) once = true;
        else if (!strcmp(argv[i], "--log") && i + 1 < argc) logPath = argv[++i];
        else {
            fprintf(stderr, "usage: corowatch [--all] [--once] | --log FILE\n"
                            "  Shows the exact positions of parts in the running coropata.exe.\n"
                            "  --all   list the stage's own parts too\n"
                            "  --once  print once and exit\n"
                            "  --log   record every stage run to FILE, for corocheck\n");
            return 2;
        }
    }

    DWORD pid = 0;
    Game g = { 0 };
    printf("Waiting for coropata.exe...\n");
    while (!find_game(&pid, &g.base)) {
        if (once) { fprintf(stderr, "coropata.exe is not running.\n"); return 1; }
        Sleep(1000);
    }
    g.proc = OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
    if (!g.proc) {
        fprintf(stderr, "Could not open coropata.exe (error %lu).\n", GetLastError());
        return 1;
    }
    uint32_t stamp = pe_stamp(&g);
    if (stamp != EXE_STAMP)
        printf("Warning: this coropata.exe (time stamp %#x) is not the build these addresses are for.\n\n", stamp);

    if (logPath) return log_runs(&g, logPath);
    if (once) return show(&g, all) ? 0 : 1;

    HANDLE out = GetStdHandle(STD_OUTPUT_HANDLE);
    for (;;) {
        /* redraw from the top left without clearing, so it doesn't flicker */
        CONSOLE_SCREEN_BUFFER_INFO info;
        if (GetConsoleScreenBufferInfo(out, &info)) {
            DWORD n;
            COORD home = { 0, 0 };
            FillConsoleOutputCharacterA(out, ' ', (DWORD)(info.dwSize.X * info.dwSize.Y), home, &n);
            SetConsoleCursorPosition(out, home);
        }
        printf("corowatch: coropata.exe (pid %lu)   Ctrl+C to quit\n\n", pid);
        if (!show(&g, all)) { printf("\nThe game has closed.\n"); break; }
        fflush(stdout);
        DWORD code;
        if (GetExitCodeProcess(g.proc, &code) && code != STILL_ACTIVE) { printf("\nThe game has closed.\n"); break; }
        Sleep(250);
    }
    CloseHandle(g.proc);
    return 0;
}

#else

int main(void)
{
    fprintf(stderr, "corowatch reads the running coropata.exe and only works on Windows.\n");
    return 1;
}

#endif
