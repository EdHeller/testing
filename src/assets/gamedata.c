/*
 * gamedata.c - access to the user's installed Coropata data (DW_PACK files).
 *
 * data/filelist.lst (Japanese) or data/filelist_us.lst (English) is the
 * index the game uses (exe table 0x4b0998, loader 0x45eba0). Once
 * decompressed it is a DW_PACK-style blob:
 *     0x00  "DW_PACK\0"
 *     0x08  u32 0
 *     0x0c  u32 (363; not the entry count, unused here)
 *     0x10  65536 buckets * { u32 firstEntry (0xffffffff = empty), u32 count }
 *           bucket = CRC-16/XMODEM(name as stored, e.g. "tex\\foo.img")
 * 0x80010  N * 264-byte entries { char name[260]; u32 ref }, sorted by bucket
 *           ref = (packNumber << 16) | entryIndexInPack
 * N = (size - 0x80010) / 264.
 *
 * packNumber selects data/packfileNNNNN.pac ("%05d"). In the shipped data
 * the Japanese list points only into pack 0; the English list points 66
 * entries (csv text, demo scripts, title/menu textures) into pack 1.
 * Packs 2-8 and filelist_full*.lst are leftovers the PC exe never opens.
 */
#include "assets.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#else
#include <dirent.h>
#endif

#define FL_HASH_OFF   0x10u
#define FL_ENTRY_OFF  0x80010u
#define FL_ENTRY_SIZE 264u
#define FL_NAME_LEN   260u

#define PK_HDR        0x14u
#define PK_ENTRY_SIZE 0x120u
#define PK_NAME_LEN   264u

#define GD_MAX_PACKS  100
#define GD_PATH       1024

typedef struct PackDir {
    char path[GD_PATH];
    uint32_t count;
    uint8_t *dir;          /* count * 0x120 bytes of directory */
} PackDir;

typedef struct GdEntry {
    char name[FL_NAME_LEN];   /* normalised: lowercase, '\\' separators */
    uint16_t pack, index;
    uint32_t csize, usize, flags, offset;
} GdEntry;

struct GameData {
    GdLang lang;
    bool folder;               /* an editable assets folder, not an install */
    char datadir[GD_PATH];     /* data/ of the install, or the assets folder */
    int nentries;
    GdEntry *entries;          /* filelist order (sorted by CRC bucket) */
    uint32_t (*buckets)[2];    /* 65536 {first, count} */
    int *sorted;               /* entry indices sorted by name, for gd_name */
    char **listnames;          /* '/'-separated names in sorted order */
    PackDir packs[GD_MAX_PACKS];
};

static uint32_t rd32(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }
static uint16_t rd16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }

static void seterr(char *err, size_t errsz, const char *fmt, const char *a, const char *b)
{
    if (err && errsz) snprintf(err, errsz, fmt, a ? a : "", b ? b : "");
}

/* CRC-16/XMODEM: poly 0x1021, init 0, MSB first, no reflection. */
static uint16_t crc16_xmodem(const char *s)
{
    uint16_t crc = 0;
    for (; *s; s++) {
        crc ^= (uint16_t)((uint8_t)*s << 8);
        for (int i = 0; i < 8; i++)
            crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
    }
    return crc;
}

static void normalise(const char *in, char *out, size_t outsz)
{
    size_t j = 0;
    while (*in == '/' || *in == '\\') in++;
    if (in[0] == '.' && (in[1] == '/' || in[1] == '\\')) in += 2;
    for (; *in && j + 1 < outsz; in++) {
        char c = *in;
        if (c == '/') c = '\\';
        out[j++] = (char)tolower((unsigned char)c);
    }
    out[j] = 0;
}

/* Find `name` inside directory `dir` ignoring case; writes full path. */
static bool find_ci(const char *dir, const char *name, char *out, size_t outsz)
{
    if ((size_t)snprintf(out, outsz, "%s/%s", dir, name) >= outsz) return false;
#ifdef _WIN32
    /* Windows names ignore case already; fopen cannot open a folder, so
       ask for the attributes instead */
    return GetFileAttributesA(out) != INVALID_FILE_ATTRIBUTES;
#else
    FILE *f = fopen(out, "rb");
    if (f) { fclose(f); return true; }
    DIR *d = opendir(dir);
    if (!d) return false;
    struct dirent *de;
    bool found = false;
    while ((de = readdir(d)) != NULL) {
        const char *a = de->d_name, *b = name;
        while (*a && *b && tolower((unsigned char)*a) == tolower((unsigned char)*b)) { a++; b++; }
        if (!*a && !*b) {
            found = (size_t)snprintf(out, outsz, "%s/%s", dir, de->d_name) < outsz;
            break;
        }
    }
    closedir(d);
    return found;
#endif
}

static bool is_dir(const char *path)
{
#ifndef _WIN32
    DIR *d = opendir(path);
    if (d) { closedir(d); return true; }
    return false;
#else
    DWORD a = GetFileAttributesA(path);
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
#endif
}

static uint8_t *read_file(const char *path, size_t *size)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    if (fseek(f, 0, SEEK_END) != 0) { fclose(f); return NULL; }
    long n = ftell(f);
    if (n < 0) { fclose(f); return NULL; }
    rewind(f);
    uint8_t *buf = malloc((size_t)n + 1);
    if (!buf) { fclose(f); return NULL; }
    if (n && fread(buf, 1, (size_t)n, f) != (size_t)n) { free(buf); fclose(f); return NULL; }
    fclose(f);
    *size = (size_t)n;
    return buf;
}

static bool load_pack(GameData *gd, int pk, char *err, size_t errsz)
{
    PackDir *p = &gd->packs[pk];
    if (p->dir) return true;
    char name[32];
    snprintf(name, sizeof name, "packfile%05d.pac", pk);
    if (!find_ci(gd->datadir, name, p->path, sizeof p->path)) {
        seterr(err, errsz, "missing %s in %s (the game data is incomplete)", name, gd->datadir);
        return false;
    }
    FILE *f = fopen(p->path, "rb");
    uint8_t hdr[PK_HDR];
    if (!f || fread(hdr, 1, PK_HDR, f) != PK_HDR || memcmp(hdr, "DW_PACK", 8) != 0) {
        if (f) fclose(f);
        seterr(err, errsz, "%s is not a DW_PACK file%s", p->path, NULL);
        return false;
    }
    p->count = rd32(hdr + 0x0c);
    if (rd32(hdr + 0x10) != (uint32_t)pk || p->count > 65536) {
        fclose(f);
        seterr(err, errsz, "%s: unexpected pack header%s", p->path, NULL);
        return false;
    }
    p->dir = malloc((size_t)p->count * PK_ENTRY_SIZE + 1);
    if (!p->dir || fread(p->dir, PK_ENTRY_SIZE, p->count, f) != p->count) {
        fclose(f);
        free(p->dir); p->dir = NULL;
        seterr(err, errsz, "%s: truncated directory%s", p->path, NULL);
        return false;
    }
    fclose(f);
    return true;
}

static const GdEntry *g_sort_entries;   /* qsort context (gd_open is not called concurrently) */
static int cmp_idx(const void *a, const void *b)
{
    return strcmp(g_sort_entries[*(const int *)a].name, g_sort_entries[*(const int *)b].name);
}

/* ---------------- editable assets folder ---------------- */

static bool ends_with(const char *s, const char *suf)
{
    size_t a = strlen(s), b = strlen(suf);
    return a >= b && strcmp(s + a - b, suf) == 0;
}

/* The file serving entry `name` ('/'-separated, lowercase): the language's
   folder first, then common/; a .img is looked for as .png. */
static bool folder_file(const GameData *gd, const char *name, char *out, size_t outsz)
{
    char rel[FL_NAME_LEN + 8];
    size_t n = strlen(name);
    if (n >= FL_NAME_LEN) return false;
    if (ends_with(name, ".img")) snprintf(rel, sizeof rel, "%.*s.png", (int)(n - 4), name);
    else snprintf(rel, sizeof rel, "%s", name);
    const char *sub[2] = { gd->lang == GD_LANG_US ? "us" : "jp", "common" };
    for (int k = 0; k < 2; k++) {
        if ((size_t)snprintf(out, outsz, "%s/%s/%s", gd->datadir, sub[k], rel) >= outsz) return false;
        FILE *f = fopen(out, "rb");
        if (f) { fclose(f); return true; }
    }
    return false;
}

static int cmp_str(const void *a, const void *b)
{
    return strcmp(*(char *const *)a, *(char *const *)b);
}

/* names come from index.txt (one per line, '#' starts a comment); those
   with no file for this language are left out */
static GameData *folder_open(GameData *gd, char *err, size_t errsz)
{
    char path[GD_PATH + 16];
    snprintf(path, sizeof path, "%s/index.txt", gd->datadir);
    size_t sz;
    char *txt = (char *)read_file(path, &sz);
    if (!txt) { seterr(err, errsz, "%s: cannot read%s", path, ""); free(gd); return NULL; }
    txt[sz] = 0;
    int cap = 0;
    for (char *p = txt; *p; p++) if (*p == '\n') cap++;
    gd->listnames = calloc((size_t)cap + 2, sizeof(char *));
    if (!gd->listnames) { free(txt); free(gd); return NULL; }
    for (char *line = txt, *next; line && *line; line = next) {
        next = strchr(line, '\n');
        if (next) *next++ = 0;
        char n[FL_NAME_LEN], file[GD_PATH * 2];
        normalise(line, n, sizeof n);
        size_t k = strlen(n);
        while (k && isspace((unsigned char)n[k - 1])) n[--k] = 0;
        if (!k || n[0] == '#' || gd->nentries > cap) continue;
        for (char *c = n; *c; c++) if (*c == '\\') *c = '/';
        if (!folder_file(gd, n, file, sizeof file)) continue;
        gd->listnames[gd->nentries] = malloc(k + 1);
        if (!gd->listnames[gd->nentries]) break;
        memcpy(gd->listnames[gd->nentries++], n, k + 1);
    }
    free(txt);
    if (gd->nentries == 0) {
        seterr(err, errsz, "%s lists no files for this language%s", path, "");
        gd_close(gd);
        return NULL;
    }
    qsort(gd->listnames, (size_t)gd->nentries, sizeof(char *), cmp_str);
    return gd;
}

static uint8_t *folder_read(GameData *gd, const char *path, size_t *size)
{
    char n[FL_NAME_LEN], file[GD_PATH * 2];
    normalise(path, n, sizeof n);
    for (char *c = n; *c; c++) if (*c == '\\') *c = '/';
    if (!folder_file(gd, n, file, sizeof file)) return NULL;
    size_t sz;
    uint8_t *d = read_file(file, &sz);
    if (!d) return NULL;
    d[sz] = 0;
    uint8_t *conv = NULL;
    if (ends_with(n, ".img") && !(sz >= 8 && memcmp(d, "LUK_TIMG", 8) == 0))
        conv = img_from_png(d, sz, &sz);
    else if (ends_with(n, ".csv") && !(sz >= 2 && d[0] == 0xff && d[1] == 0xfe))
        conv = utf8_to_utf16le(d, sz, &sz);
    else {
        if (size) *size = sz;
        return d;
    }
    free(d);
    if (conv && size) *size = sz;
    return conv;
}

bool gd_is_folder(const GameData *gd) { return gd && gd->folder; }
const char *gd_root(const GameData *gd) { return gd ? gd->datadir : ""; }

GameData *gd_open(const char *dir, GdLang lang, char *err, size_t errsz)
{
    if (err && errsz) err[0] = 0;
    if (!dir || !*dir) { seterr(err, errsz, "no game folder given%s%s", NULL, NULL); return NULL; }
    GameData *gd = calloc(1, sizeof *gd);
    if (!gd) return NULL;
    gd->lang = lang;

    char path[GD_PATH], sub[GD_PATH];
    /* an assets folder, or a folder with one called assets inside */
    if (find_ci(dir, GD_ASSETS_MARKER, path, sizeof path) ||
        (find_ci(dir, "assets", sub, sizeof sub) && is_dir(sub) && find_ci(sub, GD_ASSETS_MARKER, path, sizeof path))) {
        char *slash = strrchr(path, '/');
        if (slash) *slash = 0;
        snprintf(gd->datadir, sizeof gd->datadir, "%s", path);
        gd->folder = true;
        return folder_open(gd, err, errsz);
    }

    const char *listname = lang == GD_LANG_US ? "filelist_us.lst" : "filelist.lst";
    /* dir may be the install folder (contains data/) or data/ itself */
    bool ok = false;
    if (find_ci(dir, "data", sub, sizeof sub) && is_dir(sub) && find_ci(sub, listname, path, sizeof path)) {
        snprintf(gd->datadir, sizeof gd->datadir, "%s", sub);
        ok = true;
    } else if (find_ci(dir, listname, path, sizeof path)) {
        snprintf(gd->datadir, sizeof gd->datadir, "%s", dir);
        ok = true;
    }
    if (!ok) {
        seterr(err, errsz, "could not find data/%s under \"%s\": point this at your Coropata install folder", listname, dir);
        free(gd);
        return NULL;
    }

    size_t fsz = 0;
    uint8_t *raw = read_file(path, &fsz);
    if (!raw || fsz < 16) {
        seterr(err, errsz, "cannot read %s%s", path, NULL);
        free(raw); free(gd);
        return NULL;
    }
    uint32_t csize = rd32(raw + 4), usize = rd32(raw + 8), flags = rd32(raw + 12);
    if (rd32(raw) != 0 || (size_t)csize + 16 > fsz || usize < FL_ENTRY_OFF || usize > (64u << 20)) {
        seterr(err, errsz, "%s: unrecognised filelist header%s", path, NULL);
        free(raw); free(gd);
        return NULL;
    }
    uint8_t *fl = malloc(usize);
    if (!fl) { free(raw); free(gd); return NULL; }
    if (flags & 1) {
        if (huff_decompress(raw + 16, csize, fl, usize) < 0) {
            seterr(err, errsz, "%s: corrupt compressed data%s", path, NULL);
            free(fl); free(raw); free(gd);
            return NULL;
        }
    } else {
        if (csize < usize) { seterr(err, errsz, "%s: truncated%s", path, NULL); free(fl); free(raw); free(gd); return NULL; }
        memcpy(fl, raw + 16, usize);
    }
    free(raw);
    if (memcmp(fl, "DW_PACK", 8) != 0 || (usize - FL_ENTRY_OFF) % FL_ENTRY_SIZE != 0) {
        seterr(err, errsz, "%s: not a DW_PACK file list%s", path, NULL);
        free(fl); free(gd);
        return NULL;
    }

    gd->nentries = (int)((usize - FL_ENTRY_OFF) / FL_ENTRY_SIZE);
    gd->entries = calloc((size_t)gd->nentries + 1, sizeof *gd->entries);
    gd->buckets = malloc(65536 * sizeof *gd->buckets);
    if (!gd->entries || !gd->buckets) { free(fl); gd_close(gd); return NULL; }
    for (int b = 0; b < 65536; b++) {
        gd->buckets[b][0] = rd32(fl + FL_HASH_OFF + b * 8);
        gd->buckets[b][1] = rd32(fl + FL_HASH_OFF + b * 8 + 4);
    }

    /* Resolve every entry into its pack; this doubles as the ownership
       check: every referenced pack must exist and agree with the list. */
    for (int i = 0; i < gd->nentries; i++) {
        const uint8_t *e = fl + FL_ENTRY_OFF + (size_t)i * FL_ENTRY_SIZE;
        GdEntry *ge = &gd->entries[i];
        char stored[FL_NAME_LEN + 1];
        memcpy(stored, e, FL_NAME_LEN);
        stored[FL_NAME_LEN] = 0;
        normalise(stored, ge->name, sizeof ge->name);
        uint32_t ref = rd32(e + FL_NAME_LEN);
        ge->pack = (uint16_t)(ref >> 16);
        ge->index = (uint16_t)ref;
        if (ge->pack >= GD_MAX_PACKS) {
            seterr(err, errsz, "%s: entry %s refers to an impossible pack", path, stored);
            free(fl); gd_close(gd);
            return NULL;
        }
        if (!load_pack(gd, ge->pack, err, errsz)) { free(fl); gd_close(gd); return NULL; }
        PackDir *p = &gd->packs[ge->pack];
        if (ge->index >= p->count) {
            seterr(err, errsz, "%s does not contain %s (wrong game version?)", p->path, stored);
            free(fl); gd_close(gd);
            return NULL;
        }
        const uint8_t *pe = p->dir + (size_t)ge->index * PK_ENTRY_SIZE;
        char pname[PK_NAME_LEN + 1], pnorm[PK_NAME_LEN + 1];
        memcpy(pname, pe + 8, PK_NAME_LEN);
        pname[PK_NAME_LEN] = 0;
        normalise(pname, pnorm, sizeof pnorm);
        if (strcmp(pnorm, ge->name) != 0 || rd16(pe + 6) != ge->pack) {
            seterr(err, errsz, "pack/file list mismatch for %s in %s (mixed game versions?)", stored, p->path);
            free(fl); gd_close(gd);
            return NULL;
        }
        ge->csize = rd32(pe + 8 + PK_NAME_LEN);
        ge->usize = rd32(pe + 8 + PK_NAME_LEN + 4);
        ge->flags = rd32(pe + 8 + PK_NAME_LEN + 8);
        ge->offset = rd32(pe + 8 + PK_NAME_LEN + 12);
    }
    free(fl);

    gd->sorted = malloc(sizeof(int) * ((size_t)gd->nentries + 1));
    gd->listnames = calloc((size_t)gd->nentries + 1, sizeof(char *));
    if (!gd->sorted || !gd->listnames) { gd_close(gd); return NULL; }
    for (int i = 0; i < gd->nentries; i++) gd->sorted[i] = i;
    g_sort_entries = gd->entries;
    qsort(gd->sorted, (size_t)gd->nentries, sizeof(int), cmp_idx);
    for (int i = 0; i < gd->nentries; i++) {
        const char *n = gd->entries[gd->sorted[i]].name;
        char *s = malloc(strlen(n) + 1);
        if (!s) { gd_close(gd); return NULL; }
        for (size_t k = 0; ; k++) { s[k] = n[k] == '\\' ? '/' : n[k]; if (!n[k]) break; }
        gd->listnames[i] = s;
    }
    return gd;
}

void gd_close(GameData *gd)
{
    if (!gd) return;
    for (int i = 0; i < GD_MAX_PACKS; i++) free(gd->packs[i].dir);
    if (gd->listnames)
        for (int i = 0; i < gd->nentries; i++) free(gd->listnames[i]);
    free(gd->listnames);
    free(gd->sorted);
    free(gd->entries);
    free(gd->buckets);
    free(gd);
}

static const GdEntry *lookup(GameData *gd, const char *path)
{
    if (!gd || !path) return NULL;
    char n[FL_NAME_LEN];
    normalise(path, n, sizeof n);
    const uint32_t *b = gd->buckets[crc16_xmodem(n)];
    if (b[0] == 0xffffffffu) return NULL;
    for (uint32_t k = 0; k < b[1]; k++) {
        uint32_t i = b[0] + k;
        if (i >= (uint32_t)gd->nentries) break;
        if (strcmp(gd->entries[i].name, n) == 0) return &gd->entries[i];
    }
    return NULL;
}

bool gd_exists(GameData *gd, const char *path)
{
    if (gd && gd->folder) {
        char n[FL_NAME_LEN], file[GD_PATH * 2];
        normalise(path, n, sizeof n);
        for (char *c = n; *c; c++) if (*c == '\\') *c = '/';
        return folder_file(gd, n, file, sizeof file);
    }
    return lookup(gd, path) != NULL;
}

bool gd_loose_path(GameData *gd, const char *name, char *out, size_t outsz)
{
    return gd && !gd->folder && find_ci(gd->datadir, name, out, outsz);
}

bool gd_locate(GameData *gd, const char *path, char *packPath, size_t packPathSize,
               long *dirRecord, long *dataBase)
{
    if (gd && gd->folder) return false;
    const GdEntry *e = lookup(gd, path);
    if (!e) return false;
    const PackDir *p = &gd->packs[e->pack];
    snprintf(packPath, packPathSize, "%s", p->path);
    *dirRecord = (long)(PK_HDR + (size_t)e->index * PK_ENTRY_SIZE);
    *dataBase = (long)(PK_HDR + (size_t)p->count * PK_ENTRY_SIZE);
    return true;
}

uint8_t *gd_read(GameData *gd, const char *path, size_t *size)
{
    if (gd && gd->folder) return folder_read(gd, path, size);
    const GdEntry *e = lookup(gd, path);
    if (!e) return NULL;
    const PackDir *p = &gd->packs[e->pack];
    FILE *f = fopen(p->path, "rb");
    if (!f) return NULL;
    long base = (long)(PK_HDR + (size_t)p->count * PK_ENTRY_SIZE);
    uint8_t *src = malloc((size_t)e->csize + 1);
    uint8_t *dst = malloc((size_t)e->usize + 1);
    bool ok = src && dst && fseek(f, base + (long)e->offset, SEEK_SET) == 0 &&
              fread(src, 1, e->csize, f) == e->csize;
    fclose(f);
    if (ok) {
        if (e->flags & 1)
            ok = huff_decompress(src, e->csize, dst, e->usize) >= 0;
        else if (e->csize >= e->usize)
            memcpy(dst, src, e->usize);
        else
            ok = false;
    }
    free(src);
    if (!ok) { free(dst); return NULL; }
    dst[e->usize] = 0;   /* convenience terminator, not counted in size */
    if (size) *size = e->usize;
    return dst;
}

int gd_count(GameData *gd) { return gd ? gd->nentries : 0; }

const char *gd_name(GameData *gd, int i)
{
    if (!gd || i < 0 || i >= gd->nentries) return NULL;
    return gd->listnames[i];
}
