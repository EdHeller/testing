/*
 * stage.c - stagedataNNN.dat reader/writer and the stage list CSV.
 *
 * Layout (all u32 little-endian, see docs/FORMATS.md):
 *   0x00 idxInfo, idxCond, idxObj   word indices relative to 0x20
 *   0x0c reserved[5] = 0xffffffff
 *   0x20 + idxInfo*4: info words (8 in shipped stages: width, height, 6 * -1)
 *   0x20 + idxCond*4: n, n * { value, flag }
 *   0x20 + idxObj*4:  n, n * { type, x, y, angle, flags, param, param2 }
 * Shipped files: idxInfo = 0, idxCond = 8, idxObj = 9 + 2*ncond, and the
 * object table runs to the end of the file. stage_save() writes the same
 * layout, so loading and saving an untouched stage reproduces it exactly.
 */
#include "assets.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define STAGE_HDR 0x20u
#define STAGE_OBJ_WORDS 7u

static uint32_t rd32(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }
static void wr32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24); }

bool stage_load(const uint8_t *data, size_t size, Stage *out)
{
    memset(out, 0, sizeof *out);
    if (!data || size < STAGE_HDR + 8 || (size & 3)) return false;
    size_t nw = (size - STAGE_HDR) / 4;        /* words after the header */
    const uint8_t *w = data + STAGE_HDR;
    uint32_t iInfo = rd32(data), iCond = rd32(data + 4), iObj = rd32(data + 8);
    if (iInfo >= nw || iCond >= nw || iObj >= nw) return false;

    /* info block ends at whichever section follows it */
    uint32_t infoEnd = (uint32_t)nw;
    if (iCond > iInfo && iCond < infoEnd) infoEnd = iCond;
    if (iObj > iInfo && iObj < infoEnd) infoEnd = iObj;
    uint32_t ninfo = infoEnd - iInfo;
    if (ninfo < 2 || ninfo > STAGE_MAX_INFO) return false;
    out->ninfo = (int)ninfo;
    for (uint32_t k = 0; k < ninfo; k++) out->info[k] = (int32_t)rd32(w + (iInfo + k) * 4);

    uint32_t nc = rd32(w + iCond * 4);
    if (nc > STAGE_MAX_COND || iCond + 1 + 2 * nc > nw) return false;
    out->ncond = (int)nc;
    for (uint32_t k = 0; k < nc; k++) {
        out->cond[k].value = rd32(w + (iCond + 1 + 2 * k) * 4);
        out->cond[k].flag = rd32(w + (iCond + 2 + 2 * k) * 4);
    }

    uint32_t no = rd32(w + iObj * 4);
    if (no > (uint32_t)(nw / STAGE_OBJ_WORDS) || iObj + 1 + STAGE_OBJ_WORDS * (size_t)no > nw) return false;
    out->nobj = (int)no;
    out->objs = calloc(no ? no : 1, sizeof(StageObj));
    if (!out->objs) return false;
    for (uint32_t k = 0; k < no; k++) {
        const uint8_t *o = w + (iObj + 1 + STAGE_OBJ_WORDS * k) * 4;
        StageObj *so = &out->objs[k];
        so->type = rd32(o);
        so->x = (int32_t)rd32(o + 4);
        so->y = (int32_t)rd32(o + 8);
        so->angle = (uint16_t)rd32(o + 12);
        so->flags = rd32(o + 16);
        so->param = rd32(o + 20);
        so->param2 = rd32(o + 24);
    }
    return true;
}

uint8_t *stage_save(const Stage *st, size_t *size)
{
    if (!st || st->ninfo < 2 || st->ninfo > STAGE_MAX_INFO || st->ncond < 0 ||
        st->ncond > STAGE_MAX_COND || st->nobj < 0)
        return NULL;
    uint32_t iInfo = 0, iCond = (uint32_t)st->ninfo, iObj = iCond + 1 + 2 * (uint32_t)st->ncond;
    size_t words = iObj + 1 + STAGE_OBJ_WORDS * (size_t)st->nobj;
    size_t n = STAGE_HDR + words * 4;
    uint8_t *buf = malloc(n);
    if (!buf) return NULL;
    wr32(buf, iInfo);
    wr32(buf + 4, iCond);
    wr32(buf + 8, iObj);
    for (int k = 0; k < 5; k++) wr32(buf + 12 + 4 * k, 0xffffffffu);
    uint8_t *w = buf + STAGE_HDR;
    for (int k = 0; k < st->ninfo; k++) wr32(w + (iInfo + (uint32_t)k) * 4, (uint32_t)st->info[k]);
    wr32(w + iCond * 4, (uint32_t)st->ncond);
    for (int k = 0; k < st->ncond; k++) {
        wr32(w + (iCond + 1 + 2 * (uint32_t)k) * 4, st->cond[k].value);
        wr32(w + (iCond + 2 + 2 * (uint32_t)k) * 4, st->cond[k].flag);
    }
    wr32(w + iObj * 4, (uint32_t)st->nobj);
    for (int k = 0; k < st->nobj; k++) {
        uint8_t *o = w + (iObj + 1 + STAGE_OBJ_WORDS * (uint32_t)k) * 4;
        const StageObj *so = &st->objs[k];
        wr32(o, so->type);
        wr32(o + 4, (uint32_t)so->x);
        wr32(o + 8, (uint32_t)so->y);
        wr32(o + 12, so->angle);
        wr32(o + 16, so->flags);
        wr32(o + 20, so->param);
        wr32(o + 24, so->param2);
    }
    if (size) *size = n;
    return buf;
}

void stage_init(Stage *st, int32_t mood, int32_t energy)
{
    memset(st, 0, sizeof *st);
    st->ninfo = 8;
    for (int k = 0; k < STAGE_MAX_INFO; k++) st->info[k] = -1;
    st->info[0] = mood;
    st->info[1] = energy;
}

void stage_free(Stage *st)
{
    if (!st) return;
    free(st->objs);
    st->objs = NULL;
    st->nobj = 0;
}

int stage_add_obj(Stage *st, const StageObj *o)
{
    StageObj *n = realloc(st->objs, sizeof(StageObj) * ((size_t)st->nobj + 1));
    if (!n) return -1;
    st->objs = n;
    st->objs[st->nobj] = *o;
    return st->nobj++;
}

void stage_remove_obj(Stage *st, int index)
{
    if (!st || index < 0 || index >= st->nobj) return;
    memmove(&st->objs[index], &st->objs[index + 1], sizeof(StageObj) * (size_t)(st->nobj - index - 1));
    st->nobj--;
}

/* ---------------- stage list ---------------- */

static char *dupstr(const char *s)
{
    if (!s) s = "";
    size_t n = strlen(s) + 1;
    char *r = malloc(n);
    if (r) memcpy(r, s, n);
    return r;
}

static bool parse_int(const char *s, int *v)
{
    if (!s || !*s) return false;
    char *end;
    long x = strtol(s, &end, 10);
    if (*end) return false;
    *v = (int)x;
    return true;
}

int stageinfo_load(GameData *gd, StageInfo **out)
{
    *out = NULL;
    size_t sz;
    uint8_t *d = gd_read(gd, "data/stage/stagedata_u.csv", &sz);
    if (!d) return 0;
    Csv csv;
    bool ok = csv_parse_utf16(d, sz, &csv);
    free(d);
    if (!ok) return 0;

    int maxid = -1;
    for (int r = 0; r < csv.nrows; r++) {
        int id;
        if (csv.rows[r].nfields > 0 && parse_int(csv.rows[r].fields[0], &id) && id >= 0 && id < 100000 && id > maxid)
            maxid = id;
    }
    int count = maxid + 1;
    StageInfo *list = count ? calloc((size_t)count, sizeof *list) : NULL;
    if (count && !list) { csv_free(&csv); return 0; }
    for (int i = 0; i < count; i++) list[i].id = -1;
    for (int r = 0; r < csv.nrows; r++) {
        const CsvRow *row = &csv.rows[r];
        int id;
        if (row->nfields < 1 || !parse_int(row->fields[0], &id) || id < 0 || id >= count) continue;
        StageInfo *si = &list[id];
        if (si->id >= 0) continue;   /* keep the first definition */
        si->id = id;
        si->title = text_fix(dupstr(row->nfields > 1 ? row->fields[1] : ""));
        si->goal = text_fix(dupstr(row->nfields > 2 ? row->fields[2] : ""));
        if (!(row->nfields > 3 && parse_int(row->fields[3], &si->clearCond))) si->clearCond = 0;
        si->background = dupstr(row->nfields > 4 ? row->fields[4] : "");
        si->bgm = dupstr(row->nfields > 5 ? row->fields[5] : "");
    }
    for (int i = 0; i < count; i++)        /* gaps: empty strings, id = -1 */
        if (list[i].id < 0) {
            list[i].title = dupstr("");
            list[i].goal = dupstr("");
            list[i].background = dupstr("");
            list[i].bgm = dupstr("");
        }
    csv_free(&csv);
    *out = list;
    return count;
}

char *textres_line(GameData *gd, int row)
{
    size_t sz;
    uint8_t *d = gd_read(gd, "data/textresource_u.csv", &sz);
    if (!d) d = gd_read(gd, "data/textresource.csv", &sz);
    if (!d) return NULL;
    Csv csv;
    bool ok = csv_parse_utf16(d, sz, &csv);
    free(d);
    if (!ok) return NULL;
    char *s = row >= 0 && row < csv.nrows && csv.rows[row].nfields > 0 ? dupstr(csv.rows[row].fields[0]) : NULL;
    csv_free(&csv);
    return s;
}

char **csv_lines_load(GameData *gd, const char *path, int *count)
{
    *count = 0;
    size_t sz;
    uint8_t *d = gd_read(gd, path, &sz);
    if (!d) return NULL;
    Csv csv;
    bool ok = csv_parse_utf16(d, sz, &csv);
    free(d);
    if (!ok) return NULL;
    char **out = calloc((size_t)csv.nrows + 1, sizeof *out);
    if (out) {
        for (int r = 0; r < csv.nrows; r++)
            out[r] = text_fix(dupstr(csv.rows[r].nfields > 0 ? csv.rows[r].fields[0] : ""));
        *count = csv.nrows;
    }
    csv_free(&csv);
    return out;
}

void csv_lines_free(char **lines, int count)
{
    if (!lines) return;
    for (int i = 0; i < count; i++) free(lines[i]);
    free(lines);
}

void stageinfo_free(StageInfo *list, int count)
{
    if (!list) return;
    for (int i = 0; i < count; i++) {
        free(list[i].title);
        free(list[i].goal);
        free(list[i].background);
        free(list[i].bgm);
    }
    free(list);
}
