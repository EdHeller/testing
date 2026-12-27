#include "host.h"
#include "nds.h"
#include <time.h>
#ifdef _WIN32
#include <windows.h>
#endif
extern uint32_t rtc_base[7];
extern void nds_frame(uint32_t keys, int touch, int tx, int ty);
extern int nds_init(const uint8_t *r, uint32_t n, const uint8_t *save, uint32_t sn);
static char save_file[1024]; static uint32_t rom_sum, frames; static int open_ok;

#ifdef _WIN32
static void wide(const char *s, wchar_t *o) { MultiByteToWideChar(CP_UTF8, 0, s, -1, o, 1024); }
FILE *h_fopen(const char *f, const char *m) { wchar_t a[1024], b[8]; wide(f, a); wide(m, b); return _wfopen(a, b); }
static int swap_in(const char *from, const char *to) { wchar_t a[1024], b[1024]; wide(from, a); wide(to, b); return MoveFileExW(a, b, MOVEFILE_REPLACE_EXISTING) != 0; }
#else
FILE *h_fopen(const char *f, const char *m) { return fopen(f, m); }
static int swap_in(const char *from, const char *to) { return rename(from, to) == 0; }
#endif
/* a file is written beside the old one and then takes its place, so a crash in between never costs a save */
static int put(const char *file, const void *head, size_t hn, const void *body, size_t bn) {
    char t[1100]; snprintf(t, sizeof t, "%s.new", file); FILE *f = h_fopen(t, "wb"); if (!f) return 0;
    int ok = fwrite(head, 1, hn, f) == hn && fwrite(body, 1, bn, f) == bn; ok = fclose(f) == 0 && ok;
    return ok && swap_in(t, file);
}
static void clock_now(void) {
    time_t t = time(0); struct tm *l = localtime(&t); if (!l) return;
    int v[7] = {l->tm_year % 100, l->tm_mon + 1, l->tm_mday, l->tm_wday, l->tm_hour, l->tm_min, l->tm_sec > 59 ? 59 : l->tm_sec};
    for (int i = 0; i < 7; i++) rtc_base[i] = (uint32_t)(v[i] / 10 * 16 + v[i] % 10);
}
const char *h_open(const char *romf, const char *save) {
    if (open_ok) h_flush();
    open_ok = 0;
    FILE *f = h_fopen(romf, "rb"); if (!f) return "The ROM file cannot be opened.";
    fseek(f, 0, SEEK_END); long n = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *b = n >= 0x8000 && n <= 0x20000000 ? malloc((size_t)n) : 0; size_t got = b ? fread(b, 1, (size_t)n, f) : 0; fclose(f);
    if (!b || got != (size_t)n) { free(b); return "The ROM file cannot be read."; }
    if (memcmp(b + 12, "ADQE", 4)) { const char *w = !memcmp(b, "PK", 2) || !memcmp(b, "7z", 2) || !memcmp(b, "Rar", 3) ? "This is a packed file. Unpack it first and choose the .nds file." : "This is not Dragon Quest Heroes: Rocket Slime (USA)."; free(b); return w; }
    uint32_t at[8]; memcpy(at, b + 0x20, 32); if ((uint64_t)at[0] + at[3] > (uint64_t)n || (uint64_t)at[4] + at[7] > (uint64_t)n) { free(b); return "The ROM file is damaged (too short)."; }
    rom_sum = 2166136261u; for (long i = 0; i < n; i++) rom_sum = (rom_sum ^ b[i]) * 16777619u;
    static uint8_t sv[0x2000]; size_t sn = 0; snprintf(save_file, sizeof save_file, "%s", save); f = h_fopen(save, "rb"); if (f) { sn = fread(sv, 1, sizeof sv, f); fclose(f); }
    clock_now(); free(rom); rom = 0; int bad = nds_init(b, (uint32_t)n, sn ? sv : 0, (uint32_t)sn); free(b);
    if (bad) return "Not enough memory.";
    frames = 0; open_ok = 1; return 0;
}
void h_frame(uint32_t keys, int touch, int x, int y, int draw) {
    if ((keys & (K_LEFT | K_RIGHT)) == (K_LEFT | K_RIGHT)) keys &= ~(uint32_t)(K_LEFT | K_RIGHT);                   /* a real pad cannot do this */
    if ((keys & (K_UP | K_DOWN)) == (K_UP | K_DOWN)) keys &= ~(uint32_t)(K_UP | K_DOWN);
    no_picture = !draw; nds_frame(keys, touch, x, y); no_picture = 0; if (++frames % 60 == 0) h_flush();
}
const uint32_t *h_picture(void) { return &fb[0][0]; }
const int16_t *h_sound(int *n) { *n = snd_n; return snd_buf; }
void h_flush(void) { if (open_ok && g.save_dirty) { g.save_dirty = 0; if (!put(save_file, "", 0, g.save, sizeof g.save)) g.save_dirty = 1; } }
int h_store(const char *file) { uint32_t h[4] = {0x31415352, 1, sizeof g, rom_sum}; return open_ok && put(file, h, sizeof h, &g, sizeof g); }
int h_load(const char *file) {
    uint32_t h[4]; FILE *f = open_ok ? h_fopen(file, "rb") : 0; if (!f) return 0;
    NDS *t = malloc(sizeof *t); int ok = t && fread(h, 1, sizeof h, f) == sizeof h && h[0] == 0x31415352 && h[1] == 1 && h[2] == sizeof g && h[3] == rom_sum && fread(t, 1, sizeof *t, f) == sizeof *t; fclose(f);
    if (ok) { g = *t; g.save_dirty = 1; vram_remap(); }
    free(t); return ok;
}
