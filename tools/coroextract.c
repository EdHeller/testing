/*
 * coroextract - inspect and unpack the data of an installed Coropata.
 *
 *   coroextract [-u] GAMEDIR list
 *   coroextract [-u] GAMEDIR cat NAME > file
 *   coroextract [-u] GAMEDIR extract OUTDIR [--pam]   (--pam: also write
 *                                                     every .img as .pam)
 *   coroextract [-u] GAMEDIR img NAME OUT.pam         (RGBA, top-down)
 *   coroextract [-u] GAMEDIR stage ID                 (text dump)
 *   coroextract [-u] GAMEDIR csv NAME                 (UTF-8 dump)
 *   coroextract GAMEDIR sfx OUTDIR                    (the sound effects of
 *                                                     SOUND_S.xwb as .wav)
 *   coroextract GAMEDIR export OUTDIR                 (an editable assets
 *                                                     folder the port can run
 *                                                     from: see export())
 *
 * -u selects the English data (filelist_us.lst); default is Japanese.
 * GAMEDIR is the folder holding data/ (or data/ itself).
 */
#include "assets/assets.h"
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#ifdef _WIN32
#include <direct.h>
#include <wchar.h>
#define MKDIR(p) _mkdir(p)
/* only these two from kernel32 */
__declspec(dllimport) int __stdcall MultiByteToWideChar(unsigned cp, unsigned long fl, const char *s, int n, wchar_t *w, int nw);
__declspec(dllimport) int __stdcall WideCharToMultiByte(unsigned cp, unsigned long fl, const wchar_t *w, int nw, char *s, int n, const char *d, int *u);
#define CP_UTF8 65001
#else
#include <iconv.h>
#define MKDIR(p) mkdir(p, 0777)
#endif

static int usage(void)
{
    fprintf(stderr,
            "usage: coroextract [-u] GAMEDIR list\n"
            "       coroextract [-u] GAMEDIR cat NAME\n"
            "       coroextract [-u] GAMEDIR extract OUTDIR [--pam]\n"
            "       coroextract [-u] GAMEDIR img NAME OUT.pam\n"
            "       coroextract [-u] GAMEDIR stage ID\n"
            "       coroextract [-u] GAMEDIR csv NAME\n"
            "       coroextract GAMEDIR sfx OUTDIR\n"
            "       coroextract GAMEDIR export OUTDIR\n");
    return 2;
}

static bool mkdirs_for(const char *path)
{
    char tmp[2048];
    snprintf(tmp, sizeof tmp, "%s", path);
    for (char *p = tmp + 1; *p; p++) {
        if (*p == '/') {
            *p = 0;
            if (MKDIR(tmp) != 0 && errno != EEXIST) return false;
            *p = '/';
        }
    }
    return true;
}

static bool write_file(const char *path, const void *data, size_t n)
{
    if (!mkdirs_for(path)) return false;
    FILE *f = fopen(path, "wb");
    if (!f) return false;
    bool ok = fwrite(data, 1, n, f) == n;
    return fclose(f) == 0 && ok;
}

static bool write_pam(const char *path, const Image *im)
{
    if (!mkdirs_for(path)) return false;
    FILE *f = fopen(path, "wb");
    if (!f) return false;
    fprintf(f, "P7\nWIDTH %d\nHEIGHT %d\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n", im->w, im->h);
    bool ok = fwrite(im->rgba, 4, (size_t)im->w * im->h, f) == (size_t)im->w * im->h;
    return fclose(f) == 0 && ok;
}

static bool ends_with(const char *s, const char *suf)
{
    size_t a = strlen(s), b = strlen(suf);
    return a >= b && strcmp(s + a - b, suf) == 0;
}

static const char kReadme[] =
    "Coropata port - editable assets folder\n"
    "======================================\n"
    "\n"
    "Made by `coroextract GAMEDIR export DIR` from your own copy of the game.\n"
    "The port runs from this folder instead of the install: start it with this\n"
    "folder (or the folder that holds it) as GAMEDIR, or put it next to\n"
    "coropata.exe as assets/, where the port looks first. Keep this file: it\n"
    "is how the port knows the folder.\n"
    "\n"
    "Layout\n"
    "  index.txt     every file name the game asks for (one per line)\n"
    "  common/       files the same in both languages\n"
    "  us/, jp/      the English and Japanese versions of the rest; a file\n"
    "                is looked for in the language's folder, then in common/\n"
    "  sound/bgm/    the 13 music tracks, 16-bit WAV; loops.txt gives each\n"
    "                track's loop start and length in frames at 44100 Hz\n"
    "                (1 s = 44100), whatever the file's own rate; a track\n"
    "                missing from it loops whole\n"
    "  sound/se/     the 49 sound effects, 16-bit WAV\n"
    "\n"
    "Editing\n"
    "  *.png  the textures (tex/). Keep the size and where things are on the\n"
    "         sheet: the game cuts sprites out by pixel position. Any PNG\n"
    "         works (paletted, grey, RGB, RGBA); it is read as RGBA.\n"
    "  *.csv  the text tables, UTF-8. Fields with commas or line breaks stay\n"
    "         in double quotes. The row order matters: change words, not rows.\n"
    "  *.wav  any WAV that SDL reads (PCM 8/16/24/32-bit, float; any rate);\n"
    "         music is converted to 44100 Hz stereo when it loads.\n"
    "  *.txt  data/demo/: the cutscene scripts as text, one command a line\n"
    "         (the main port plays the .dat beside each; the local readable\n"
    "         source plays the .txt)\n"
    "  *.dat  stage, cutscene and font data, in the game's binary formats\n"
    "         (docs/FORMATS.md in the source). Stages are easier to change\n"
    "         in the port's level editor.\n"
    "  A .img file next to a .png is not used; the .png wins.\n"
    "\n"
    "Delete a file to fall back to the common/ copy where there is one.\n"
    "These files are the game's own: keep them to yourself.\n";

/* ---- cutscene scripts as text ----
   data/demo/scriptNNN.dat is bytecode: an opcode byte, then 16-bit
   arguments; opcode 0 (text) is followed by a NUL-ended Shift-JIS string.
   The export also writes scriptNNN.txt beside it: one command a line, the
   text in UTF-8, for reading and editing (the local readable source plays
   the .txt; this port plays the .dat). */

static const struct { const char *name; int nargs; } kScriptOps[25] = {
    { "text", -1 }, { "actor", 1 }, { "textmode", 1 }, { "style", 1 }, { "create", 3 },
    { "delete", 0 }, { "flag", 2 }, { "anim", 1 }, { "waitanim", 1 }, { "move", 3 },
    { "waitmove", 0 }, { "face", 1 }, { "fade", 2 }, { "fadetop", 2 }, { "waitfade", 0 },
    { "var", 2 }, { "scroll", 3 }, { "waitclick", 0 }, { "wait", 1 }, { "bg", 1 },
    { "nextframe", 0 }, { "bgm", 1 }, { "se", 1 }, { "preload", 20 }, { "end", 0 },
};

static bool sjis_to_utf8(const char *in, char *out, size_t n)
{
    out[0] = 0;
#ifdef _WIN32
    wchar_t w[1024];
    int k = MultiByteToWideChar(932, 0, in, -1, w, 1024);
    return k > 0 && WideCharToMultiByte(CP_UTF8, 0, w, -1, out, (int)n, NULL, NULL) > 0;
#else
    iconv_t cd = iconv_open("UTF-8", "CP932");
    if (cd == (iconv_t)-1) return false;
    char *ip = (char *)in, *op = out;
    size_t il = strlen(in), ol = n - 1;
    size_t r = iconv(cd, &ip, &il, &op, &ol);
    *op = 0;
    iconv_close(cd);
    return r != (size_t)-1 && il == 0;
#endif
}

static bool script_to_text(const uint8_t *d, size_t n, const char *path)
{
    if (!mkdirs_for(path)) return false;
    FILE *f = fopen(path, "wb");
    if (!f) return false;
    bool ok = true;
    fprintf(f, "# Cutscene script: one command a line (see docs/CUTSCENES.md).\n");
    size_t pc = 0;
    while (ok && pc < n) {
        int op = d[pc++];
        if (op > 24) { ok = false; break; }
        fputs(kScriptOps[op].name, f);
        if (op == 0) {
            size_t len = strnlen((const char *)d + pc, n - pc);
            char sj[1024], u8[4096];
            snprintf(sj, sizeof sj, "%.*s", (int)(len < 1023 ? len : 1023), (const char *)d + pc);
            pc += len + 1;
            if (!sjis_to_utf8(sj, u8, sizeof u8)) { ok = false; break; }
            fputs(" \"", f);
            for (const char *c = u8; *c; c++) {
                if (*c == '\n') fputs("\\n", f);
                else if (*c == '"' || *c == '\\') { fputc('\\', f); fputc(*c, f); }
                else if (*c == '\r') fputs("\\r", f);
                else fputc(*c, f);
            }
            fputc('"', f);
        }
        for (int k = 0; k < kScriptOps[op].nargs; k++) {
            if (pc + 2 > n) { ok = false; break; }
            fprintf(f, " %d", (int16_t)(d[pc] | (d[pc + 1] << 8)));
            pc += 2;
        }
        fputc('\n', f);
    }
    return fclose(f) == 0 && ok;
}

/* name -> out path; .img becomes .png */
static void export_path(char *out, size_t outsz, const char *root, const char *sub, const char *name)
{
    size_t n = strlen(name);
    if (ends_with(name, ".img")) snprintf(out, outsz, "%s/%s/%.*s.png", root, sub, (int)(n - 4), name);
    else snprintf(out, outsz, "%s/%s/%s", root, sub, name);
}

static bool export_entry(const char *root, const char *sub, const char *name, const uint8_t *d, size_t sz)
{
    char out[2048];
    export_path(out, sizeof out, root, sub, name);
    if (!mkdirs_for(out)) return false;
    if (ends_with(name, ".img")) {
        Image im;
        if (!img_decode(d, sz, true, &im)) return false;
        bool ok = img_write_png(out, &im);
        img_free(&im);
        return ok;
    }
    if (ends_with(name, ".csv") && sz >= 2 && d[0] == 0xff && d[1] == 0xfe) {
        size_t n;
        uint8_t *u = utf16le_to_utf8(d, sz, &n);
        bool ok = u && write_file(out, u, n);
        free(u);
        return ok;
    }
    if (!write_file(out, d, sz)) return false;
    if (strncmp(name, "data/demo/script", 16) == 0 && ends_with(name, ".dat")) {
        snprintf(out + strlen(out) - 4, 5, ".txt");
        if (!script_to_text(d, sz, out)) { fprintf(stderr, "coroextract: cannot turn %s into text\n", name); return false; }
    }
    return true;
}

static int cmp_name(const void *a, const void *b) { return strcmp(*(char *const *)a, *(char *const *)b); }

/* Both languages' entries (a file the same in both goes to common/), the
   music and the sound effects, a README and index.txt. */
static int export_assets(const char *dir, const char *root)
{
    char err[512], path[2048], bank[1024];
    GameData *gd[2] = { gd_open(dir, GD_LANG_JP, err, sizeof err), NULL };
    if (gd[0]) gd[1] = gd_open(dir, GD_LANG_US, err, sizeof err);
    if (!gd[0] || !gd[1]) { fprintf(stderr, "coroextract: %s\n", err); gd_close(gd[0]); return 1; }
    if (gd_is_folder(gd[0])) { fprintf(stderr, "coroextract: %s is already an assets folder\n", dir); gd_close(gd[0]); gd_close(gd[1]); return 1; }

    int total = gd_count(gd[0]) + gd_count(gd[1]), nn = 0;
    const char **names = malloc(sizeof(char *) * (size_t)(total + 1));
    if (!names) return 1;
    for (int l = 0; l < 2; l++)
        for (int i = 0; i < gd_count(gd[l]); i++) names[nn++] = gd_name(gd[l], i);
    qsort(names, (size_t)nn, sizeof *names, cmp_name);

    int rc = 0, ncommon = 0, nlang = 0;
    snprintf(path, sizeof path, "%s/index.txt", root);
    if (!mkdirs_for(path)) { fprintf(stderr, "coroextract: cannot create %s\n", root); free(names); return 1; }
    FILE *idx = fopen(path, "wb");
    if (!idx) { fprintf(stderr, "coroextract: cannot write %s\n", path); free(names); return 1; }
    fprintf(idx, "# every file the port reads from this folder; see %s\n", GD_ASSETS_MARKER);
    for (int i = 0; i < nn; i++) {
        if (i && strcmp(names[i], names[i - 1]) == 0) continue;
        const char *name = names[i];
        fprintf(idx, "%s\n", name);
        size_t sz[2] = { 0, 0 };
        uint8_t *d[2] = { gd_read(gd[0], name, &sz[0]), gd_read(gd[1], name, &sz[1]) };
        bool ok = true;
        if (d[0] && d[1] && sz[0] == sz[1] && memcmp(d[0], d[1], sz[0]) == 0) {
            ok = export_entry(root, "common", name, d[0], sz[0]);
            ncommon++;
        } else {
            if (d[0]) { ok = export_entry(root, "jp", name, d[0], sz[0]) && ok; nlang++; }
            if (d[1]) { ok = export_entry(root, "us", name, d[1], sz[1]) && ok; nlang++; }
        }
        if (!ok || (!d[0] && !d[1])) { fprintf(stderr, "coroextract: failed on %s\n", name); rc = 1; }
        free(d[0]);
        free(d[1]);
    }
    fclose(idx);
    free(names);

    /* music, with its loop points */
    int nbgm = 0, nse = 0;
    if (!gd_loose_path(gd[0], "SOUND.xwb", bank, sizeof bank)) { fprintf(stderr, "coroextract: no SOUND.xwb\n"); rc = 1; }
    else {
        snprintf(path, sizeof path, "%s/sound/bgm/loops.txt", root);
        FILE *lf = mkdirs_for(path) ? fopen(path, "wb") : NULL;
        if (!lf) { fprintf(stderr, "coroextract: cannot write %s\n", path); rc = 1; }
        else fprintf(lf, "# file  loop-start  loop-length   (frames at 44100 Hz; no line: the whole track loops)\n");
        for (int i = 0; i < BGM_COUNT; i++) {
            XwbWave w;
            if (!xwb_load_wave(bank, i, &w, err, sizeof err)) { fprintf(stderr, "coroextract: music %d: %s\n", i, err); rc = 1; continue; }
            snprintf(path, sizeof path, "%s/sound/bgm/%s.wav", root, bgm_name(i));
            if (!wav_write(path, &w)) { fprintf(stderr, "coroextract: cannot write %s\n", path); rc = 1; }
            else nbgm++;
            if (lf && w.loopLength) fprintf(lf, "%s.wav %u %u\n", bgm_name(i), w.loopStart, w.loopLength);
            xwb_wave_free(&w);
        }
        if (lf) fclose(lf);
    }
    if (!gd_loose_path(gd[0], "SOUND_S.xwb", bank, sizeof bank)) { fprintf(stderr, "coroextract: no SOUND_S.xwb\n"); rc = 1; }
    else for (int i = 0; i < SFX_COUNT; i++) {
        XwbWave w;
        if (!xwb_load_wave(bank, i, &w, err, sizeof err)) { fprintf(stderr, "coroextract: effect %d: %s\n", i, err); rc = 1; continue; }
        snprintf(path, sizeof path, "%s/sound/se/%s.wav", root, sfx_name(i));
        if (!mkdirs_for(path) || !wav_write(path, &w)) { fprintf(stderr, "coroextract: cannot write %s\n", path); rc = 1; }
        else nse++;
        xwb_wave_free(&w);
    }

    /* the marker last, so a folder that stopped half way is not taken for a whole one */
    snprintf(path, sizeof path, "%s/%s", root, GD_ASSETS_MARKER);
    if (rc == 0 && !write_file(path, kReadme, sizeof kReadme - 1)) { fprintf(stderr, "coroextract: cannot write %s\n", path); rc = 1; }
    fprintf(stderr, "exported %d shared and %d language files, %d music tracks, %d sound effects to %s%s\n",
            ncommon, nlang, nbgm, nse, root, rc ? " (with errors: no marker written)" : "");
    gd_close(gd[0]);
    gd_close(gd[1]);
    return rc;
}

int main(int argc, char **argv)
{
    GdLang lang = GD_LANG_JP;
    int a = 1;
    if (a < argc && strcmp(argv[a], "-u") == 0) { lang = GD_LANG_US; a++; }
    if (argc - a < 2) return usage();
    const char *dir = argv[a], *cmd = argv[a + 1];
    char **args = argv + a + 2;
    int nargs = argc - a - 2;

    if (strcmp(cmd, "export") == 0) return nargs == 1 ? export_assets(dir, args[0]) : usage();

    char err[512];
    GameData *gd = gd_open(dir, lang, err, sizeof err);
    if (!gd) { fprintf(stderr, "coroextract: %s\n", err); return 1; }
    int rc = 0;

    if (strcmp(cmd, "list") == 0) {
        for (int i = 0; i < gd_count(gd); i++) {
            size_t sz = 0;
            uint8_t *d = gd_read(gd, gd_name(gd, i), &sz);
            printf("%9zu  %s\n", sz, gd_name(gd, i));
            free(d);
        }
    } else if (strcmp(cmd, "cat") == 0 && nargs == 1) {
        size_t sz;
        uint8_t *d = gd_read(gd, args[0], &sz);
        if (!d) { fprintf(stderr, "coroextract: %s not found\n", args[0]); rc = 1; }
        else { fwrite(d, 1, sz, stdout); free(d); }
    } else if (strcmp(cmd, "extract") == 0 && (nargs == 1 || nargs == 2)) {
        bool pam = nargs == 2 && strcmp(args[1], "--pam") == 0;
        int n = 0;
        for (int i = 0; i < gd_count(gd); i++) {
            const char *name = gd_name(gd, i);
            size_t sz;
            uint8_t *d = gd_read(gd, name, &sz);
            char out[2048];
            snprintf(out, sizeof out, "%s/%s", args[0], name);
            if (!d || !write_file(out, d, sz)) { fprintf(stderr, "coroextract: failed on %s\n", name); rc = 1; }
            else n++;
            if (d && pam && ends_with(name, ".img")) {
                Image im;
                if (img_decode(d, sz, true, &im)) {
                    snprintf(out, sizeof out, "%s/%.*s.pam", args[0], (int)strlen(name) - 4, name);
                    if (!write_pam(out, &im)) rc = 1;
                    img_free(&im);
                }
            }
            free(d);
        }
        fprintf(stderr, "extracted %d files to %s\n", n, args[0]);
    } else if (strcmp(cmd, "img") == 0 && nargs == 2) {
        size_t sz;
        uint8_t *d = gd_read(gd, args[0], &sz);
        Image im;
        if (!d || !img_decode(d, sz, true, &im)) { fprintf(stderr, "coroextract: cannot decode %s\n", args[0]); rc = 1; }
        else {
            printf("%s: %dx%d, %d bpp, %d colours\n", args[0], im.w, im.h, im.bpp, im.ncolors);
            if (!write_pam(args[1], &im)) rc = 1;
            img_free(&im);
        }
        free(d);
    } else if (strcmp(cmd, "stage") == 0 && nargs == 1) {
        char name[64];
        snprintf(name, sizeof name, "data/stage/stagedata%03d.dat", atoi(args[0]));
        size_t sz;
        uint8_t *d = gd_read(gd, name, &sz);
        Stage st;
        if (!d || !stage_load(d, sz, &st)) { fprintf(stderr, "coroextract: cannot load %s\n", name); rc = 1; }
        else {
            printf("%s: %d x %d px, info", name, st.info[0], st.info[1]);
            for (int i = 2; i < st.ninfo; i++) printf(" %d", st.info[i]);
            printf("\nconditions (%d):", st.ncond);
            for (int i = 0; i < st.ncond; i++) printf(" {%u, %u}", st.cond[i].value, st.cond[i].flag);
            printf("\nobjects (%d):\n  #   type        x        y  angle flags  param param2\n", st.nobj);
            for (int i = 0; i < st.nobj; i++) {
                const StageObj *o = &st.objs[i];
                printf("%3d %6u %8.2f %8.2f %6.1f %5u %6u %6u\n", i, o->type, o->x / 4096.0, o->y / 4096.0,
                       o->angle * 360.0 / 65536.0, o->flags, o->param, o->param2);
            }
            stage_free(&st);
        }
        free(d);
    } else if (strcmp(cmd, "csv") == 0 && nargs == 1) {
        size_t sz;
        uint8_t *d = gd_read(gd, args[0], &sz);
        Csv csv;
        if (!d || !csv_parse_utf16(d, sz, &csv)) { fprintf(stderr, "coroextract: cannot parse %s\n", args[0]); rc = 1; }
        else {
            for (int r = 0; r < csv.nrows; r++) {
                printf("%d:", r);
                for (int f = 0; f < csv.rows[r].nfields; f++) {
                    printf(" [");
                    for (const char *p = csv.rows[r].fields[f]; *p; p++) {
                        if (*p == '\n') printf("\\n"); else putchar(*p);
                    }
                    printf("]");
                }
                printf("\n");
            }
            csv_free(&csv);
        }
        free(d);
    } else if (strcmp(cmd, "sfx") == 0 && nargs == 1) {
        char bank[1024], out[2048];
        int n = 0;
        if (!gd_loose_path(gd, "SOUND_S.xwb", bank, sizeof bank)) { fprintf(stderr, "coroextract: no SOUND_S.xwb\n"); rc = 1; }
        for (int i = 0; !rc && i < SFX_COUNT; i++) {
            XwbWave w;
            snprintf(out, sizeof out, "%s/%s.wav", args[0], sfx_name(i));
            if (!xwb_load_wave(bank, i, &w, err, sizeof err)) { fprintf(stderr, "coroextract: wave %d: %s\n", i, err); rc = 1; continue; }
            if (!mkdirs_for(out) || !wav_write(out, &w)) { fprintf(stderr, "coroextract: cannot write %s\n", out); rc = 1; }
            else n++;
            xwb_wave_free(&w);
        }
        fprintf(stderr, "wrote %d sound effects to %s\n", n, args[0]);
    } else {
        rc = usage();
    }
    gd_close(gd);
    return rc;
}
