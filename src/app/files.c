/*
 * files.c - config file, user stage folder ("mods"), stage load/save.
 *
 * Edited stages are written in the game's own stagedataNNN.dat format.
 * They live in:
 *   <exe dir>/mods/stages/   if that folder exists (portable install), else
 *   <SDL pref path>/stages/  (e.g. ~/.local/share/coropata-port/coropata/stages)
 * A file there named stagedataNNN.dat overrides shipped stage NNN when
 * overrides are enabled; ids above 192 are custom stages.
 *
 * On Android "beside the program" (files_root) is the app's folder in
 * shared storage, Android/data/<package>/files/, which a computer reaches
 * over USB: the assets folder, coropata.cfg and solutions.tsv go there. A
 * build with the game data packed in unpacks it there on first start
 * (files_android_unpack).
 */
#include "app.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>

static void join(char *out, size_t outsz, const char *dir, const char *name)
{
    size_t n = strlen(dir);
    const char *sep = (n && (dir[n - 1] == '/' || dir[n - 1] == '\\')) ? "" : "/";
    snprintf(out, outsz, "%s%s%s", dir, sep, name);
}

static bool dir_exists(const char *p)
{
    SDL_PathInfo info;
    return SDL_GetPathInfo(p, &info) && info.type == SDL_PATHTYPE_DIRECTORY;
}

/* the folder the program keeps its files in: the program's own folder, or
   on Android the app's folder in shared storage */
const char *files_root(void)
{
    static char root[1024];
    if (root[0]) return root;
#ifdef SDL_PLATFORM_ANDROID
    const char *ext = SDL_GetAndroidExternalStoragePath();
    if (!ext) ext = SDL_GetAndroidInternalStoragePath();
    if (ext) { snprintf(root, sizeof root, "%s/", ext); return root; }
#endif
    const char *base = SDL_GetBasePath();
    snprintf(root, sizeof root, "%s", base ? base : "");
    return root;
}

#ifdef SDL_PLATFORM_ANDROID
/* copy a file packed in the APK to dst (folders made as needed) */
static bool copy_from_apk(const char *src, const char *dst)
{
    SDL_IOStream *in = SDL_IOFromFile(src, "rb");
    if (!in) return false;
    char dir[1100];
    snprintf(dir, sizeof dir, "%s", dst);
    char *slash = strrchr(dir, '/');
    if (slash) { *slash = 0; SDL_CreateDirectory(dir); }
    SDL_IOStream *out = SDL_IOFromFile(dst, "wb");
    bool ok = out != NULL;
    static char buf[1 << 16];
    while (ok) {
        size_t n = SDL_ReadIO(in, buf, sizeof buf);
        if (n == 0) break;
        ok = SDL_WriteIO(out, buf, n) == n;
    }
    SDL_CloseIO(in);
    if (out && !SDL_CloseIO(out)) ok = false;
    return ok;
}

/* an update: add the APK's solution lines that the stored file lacks, at
   its end. Nothing there is changed or removed, so the player's own
   solutions stay (and load first, see load_solution). */
static void merge_from_apk(const char *src, const char *dst)
{
    size_t na = 0, nd = 0;
    char *apk = (char *)SDL_LoadFile(src, &na);
    if (!apk) return;
    char *have = (char *)SDL_LoadFile(dst, &nd);
    SDL_IOStream *out = NULL;
    char *save = NULL;
    for (char *line = SDL_strtok_r(apk, "\r\n", &save); line; line = SDL_strtok_r(NULL, "\r\n", &save)) {
        if (!*line || line[0] == '#') continue;
        bool found = false;
        size_t len = strlen(line);
        for (const char *p = have; p && (p = strstr(p, line)) != NULL; p += len) {
            bool start = p == have || p[-1] == '\n';
            bool end = p[len] == 0 || p[len] == '\n' || p[len] == '\r';
            if (start && end) { found = true; break; }
        }
        if (found) continue;
        if (!out) {
            out = SDL_IOFromFile(dst, "ab");
            if (!out) break;
            if (nd && have[nd - 1] != '\n') SDL_WriteIO(out, "\n", 1);
        }
        SDL_WriteIO(out, line, len);
        SDL_WriteIO(out, "\n", 1);
    }
    if (out) SDL_CloseIO(out);
    SDL_free(have);
    SDL_free(apk);
}

static void unpack_note(SDL_Renderer *ren, int done, int total)
{
    if (!ren) return;
    char t[80];
    snprintf(t, sizeof t, "Unpacking the game data... %d / %d", done, total);
    SDL_SetRenderDrawColor(ren, 0, 0, 0, 255);
    SDL_RenderClear(ren);
    SDL_SetRenderDrawColor(ren, 255, 255, 255, 255);
    SDL_RenderDebugText(ren, 16, 16, t);
    SDL_RenderPresent(ren);
}

/* First start on Android: put the stored solutions beside the program (on
   later starts, add any new ones from an updated APK), and
   when this build has the game data packed in (gamedata.lst lists it,
   gamedata/ holds it), unpack it to the assets folder. Files already there
   are kept, so a player's own assets folder and solutions stay. */
void files_android_unpack(SDL_Renderer *ren)
{
    char dst[1100];
    SDL_PathInfo pi;
    snprintf(dst, sizeof dst, "%ssolutions.tsv", files_root());
    if (!SDL_GetPathInfo(dst, &pi)) copy_from_apk("solutions.tsv", dst);
    else merge_from_apk("solutions.tsv", dst);
    snprintf(dst, sizeof dst, "%sassets/%s", files_root(), GD_ASSETS_MARKER);
    if (SDL_GetPathInfo(dst, &pi)) return;
    size_t n = 0;
    char *list = (char *)SDL_LoadFile("gamedata.lst", &n);
    if (!list) return;
    int total = 0;
    for (size_t i = 0; i < n; i++) if (list[i] == '\n') total++;
    int done = 0;
    char *save = NULL;
    for (char *line = SDL_strtok_r(list, "\r\n", &save); line; line = SDL_strtok_r(NULL, "\r\n", &save)) {
        if (!*line || !strcmp(line, GD_ASSETS_MARKER)) continue;   /* the marker last */
        char src[1100];
        snprintf(src, sizeof src, "gamedata/%s", line);
        snprintf(dst, sizeof dst, "%sassets/%s", files_root(), line);
        copy_from_apk(src, dst);
        if (++done % 25 == 0) unpack_note(ren, done, total);
    }
    snprintf(dst, sizeof dst, "%sassets/%s", files_root(), GD_ASSETS_MARKER);
    copy_from_apk("gamedata/" GD_ASSETS_MARKER, dst);
    SDL_free(list);
}
#endif

void files_init_paths(App *a)
{
    const char *base = files_root();
    char portable[1024];
    a->cfgPath[0] = 0;
    a->modDir[0] = 0;
    if (base) {
        join(a->cfgPath, sizeof a->cfgPath, base, "coropata.cfg");
        join(portable, sizeof portable, base, "mods/stages");
        if (dir_exists(portable)) snprintf(a->modDir, sizeof a->modDir, "%s", portable);
    }
    if (!a->modDir[0]) {
        char *pref = SDL_GetPrefPath(APP_ORG, APP_NAME);
        if (pref) {
            join(a->modDir, sizeof a->modDir, pref, "stages");
            SDL_free(pref);
        } else {
            snprintf(a->modDir, sizeof a->modDir, "mods/stages");
        }
    }
}

static void trim(char *s)
{
    size_t n = strlen(s);
    while (n && isspace((unsigned char)s[n - 1])) s[--n] = 0;
    size_t i = 0;
    while (s[i] && isspace((unsigned char)s[i])) i++;
    if (i) memmove(s, s + i, n - i + 1);
}

static bool read_cfg(App *a, const char *path, char *dir, size_t dirsz)
{
    FILE *f = fopen(path, "r");
    if (!f) return false;
    char line[1200];
    bool gotDir = false;
    while (fgets(line, sizeof line, f)) {
        char *eq = strchr(line, '=');
        if (!eq || line[0] == '#') continue;
        *eq = 0;
        char *k = line, *v = eq + 1;
        trim(k); trim(v);
        if (!strcmp(k, "game_dir") && *v) { snprintf(dir, dirsz, "%s", v); gotDir = true; }
        else if (!strcmp(k, "lang")) a->lang = (!strcmp(v, "jp") || !strcmp(v, "ja")) ? GD_LANG_JP : GD_LANG_US;
        else if (!strcmp(k, "use_overrides")) a->useOverrides = atoi(v) != 0;
        else if (!strcmp(k, "continue_stage")) a->contStage = atoi(v);
        else if (!strcmp(k, "cleared")) {
            /* hex, two digits a byte, stage id 0 in the low bit of the first */
            for (int i = 0; i < 32 && v[2 * i] && v[2 * i + 1]; i++) {
                char h[3] = { v[2 * i], v[2 * i + 1], 0 };
                a->cleared[i] = (uint8_t)strtol(h, NULL, 16);
            }
        }
        else if (!strcmp(k, "music_volume")) music_set_volume((float)atof(v) / 100.0f);
        else if (!strcmp(k, "sfx_volume")) sfx_set_volume((float)atof(v) / 100.0f);
        else if (!strcmp(k, "text_speed")) { float t = (float)atof(v) / 100.0f; a->textSpeed = t < 0.25f ? 0.25f : t > 3 ? 3 : t; }
    }
    fclose(f);
    return gotDir;
}

bool files_load_config(App *a, char *dir, size_t dirsz)
{
    if (a->cfgPath[0] && read_cfg(a, a->cfgPath, dir, dirsz)) return true;
    char *pref = SDL_GetPrefPath(APP_ORG, APP_NAME);
    bool ok = false;
    if (pref) {
        char p[1024];
        join(p, sizeof p, pref, "coropata.cfg");
        ok = read_cfg(a, p, dir, dirsz);
        SDL_free(pref);
    }
    return ok;
}

static bool write_cfg(App *a, const char *path)
{
    FILE *f = fopen(path, "w");
    if (!f) return false;
    fprintf(f, "# coropata port settings\n");
    fprintf(f, "game_dir=%s\n", a->gameDir);
    fprintf(f, "lang=%s\n", a->lang == GD_LANG_JP ? "jp" : "us");
    fprintf(f, "use_overrides=%d\n", a->useOverrides ? 1 : 0);
    fprintf(f, "music_volume=%d\n", (int)(music_volume() * 100 + 0.5f));
    fprintf(f, "sfx_volume=%d\n", (int)(sfx_volume() * 100 + 0.5f));
    fprintf(f, "text_speed=%d\n", (int)(a->textSpeed * 100 + 0.5f));
    fprintf(f, "continue_stage=%d\n", a->contStage);
    fprintf(f, "cleared=");
    for (int i = 0; i < 32; i++) fprintf(f, "%02x", a->cleared[i]);
    fprintf(f, "\n");
    fclose(f);
    return true;
}

void files_save_config(App *a)
{
    if (a->headless) return;
    if (a->cfgPath[0] && write_cfg(a, a->cfgPath)) return;
    char *pref = SDL_GetPrefPath(APP_ORG, APP_NAME);
    if (pref) {
        char p[1024];
        join(p, sizeof p, pref, "coropata.cfg");
        write_cfg(a, p);
        SDL_free(pref);
    }
}

bool files_override_path(App *a, int id, char *out, size_t outsz)
{
    char name[64];
    snprintf(name, sizeof name, "stagedata%03d.dat", id);
    join(out, outsz, a->modDir, name);
    return true;
}

bool files_have_override(App *a, int id)
{
    char p[1100];
    files_override_path(a, id, p, sizeof p);
    SDL_PathInfo info;
    return SDL_GetPathInfo(p, &info) && info.type == SDL_PATHTYPE_FILE;
}

bool files_load_stage_file(const char *path, Stage *out)
{
    size_t size = 0;
    void *data = SDL_LoadFile(path, &size);
    if (!data) return false;
    bool ok = stage_load((const uint8_t *)data, size, out);
    SDL_free(data);
    return ok;
}

bool files_load_stage(App *a, int id, bool allowOverride, Stage *out, bool *fromOverride)
{
    if (fromOverride) *fromOverride = false;
    if (allowOverride && files_have_override(a, id)) {
        char p[1100];
        files_override_path(a, id, p, sizeof p);
        if (files_load_stage_file(p, out)) {
            if (fromOverride) *fromOverride = true;
            return true;
        }
    }
    if (!a->gd) return false;
    char name[64];
    snprintf(name, sizeof name, "data/stage/stagedata%03d.dat", id);
    size_t size = 0;
    uint8_t *data = gd_read(a->gd, name, &size);
    if (!data) return false;
    bool ok = stage_load(data, size, out);
    free(data);
    return ok;
}

bool files_save_stage_file(const char *path, const Stage *st)
{
    size_t size = 0;
    uint8_t *data = stage_save(st, &size);
    if (!data) return false;
    FILE *f = fopen(path, "wb");
    bool ok = false;
    if (f) {
        ok = fwrite(data, 1, size, f) == size;
        ok = (fclose(f) == 0) && ok;
    }
    free(data);
    return ok;
}

bool files_save_override(App *a, int id, const Stage *st, char *outPath, size_t outsz)
{
    SDL_CreateDirectory(a->modDir);   /* creates parents too */
    char p[1100];
    files_override_path(a, id, p, sizeof p);
    if (outPath) snprintf(outPath, outsz, "%s", p);
    return files_save_stage_file(p, st);
}

int files_list_custom_ids(App *a, int **ids)
{
    *ids = NULL;
    int count = 0;
    char **names = SDL_GlobDirectory(a->modDir, "stagedata*.dat", SDL_GLOB_CASEINSENSITIVE, &count);
    if (!names) return 0;
    int n = 0;
    int *out = (int *)malloc(sizeof(int) * (size_t)(count + 1));
    for (int i = 0; out && i < count; i++) {
        const char *s = names[i];
        const char *slash = strrchr(s, '/');
        if (slash) s = slash + 1;
        int id = 0;
        if (sscanf(s, "stagedata%d.dat", &id) == 1 || sscanf(s, "STAGEDATA%d.DAT", &id) == 1) {
            if (id > 0 && id <= STAGE_ID_MAX) out[n++] = id;
        }
    }
    SDL_free(names);
    *ids = out;
    return n;
}

const char *files_stage_title(App *a, int id)
{
    for (int i = 0; i < a->ninfo; i++)
        if (a->info[i].id == id) return a->info[i].title;
    return NULL;
}
