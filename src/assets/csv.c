/*
 * csv.c - UTF-16LE CSV reader (the game's .csv text tables).
 *
 * Files start with a BOM (FF FE). Records end with CR LF; fields are
 * separated by ',' and may be wrapped in double quotes; a quoted field may
 * contain bare LF line breaks (multi-line UI text) and "" for a quote.
 * Output strings are UTF-8 with CR LF inside quotes folded to LF.
 * An empty line becomes a row with one empty field; a trailing line break
 * at the end of the file does not create an extra row.
 */
#include "assets.h"
#include <stdlib.h>
#include <string.h>

typedef struct { char *p; size_t n, cap; } Str;

static bool str_putc(Str *s, char c)
{
    if (s->n + 1 >= s->cap) {
        size_t nc = s->cap ? s->cap * 2 : 64;
        char *np = realloc(s->p, nc);
        if (!np) return false;
        s->p = np; s->cap = nc;
    }
    s->p[s->n++] = c;
    return true;
}

static bool str_putcp(Str *s, uint32_t cp)
{
    if (cp < 0x80) return str_putc(s, (char)cp);
    if (cp < 0x800) return str_putc(s, (char)(0xc0 | (cp >> 6))) && str_putc(s, (char)(0x80 | (cp & 0x3f)));
    if (cp < 0x10000) return str_putc(s, (char)(0xe0 | (cp >> 12))) && str_putc(s, (char)(0x80 | ((cp >> 6) & 0x3f))) &&
                             str_putc(s, (char)(0x80 | (cp & 0x3f)));
    return str_putc(s, (char)(0xf0 | (cp >> 18))) && str_putc(s, (char)(0x80 | ((cp >> 12) & 0x3f))) &&
           str_putc(s, (char)(0x80 | ((cp >> 6) & 0x3f))) && str_putc(s, (char)(0x80 | (cp & 0x3f)));
}

static char *str_take(Str *s)
{
    if (!s->p && !str_putc(s, 0)) return NULL;
    s->p[s->n] = 0;
    char *r = s->p;
    s->p = NULL; s->n = s->cap = 0;
    return r;
}

typedef struct { CsvRow row; int cap; } RowB;

static bool row_add(RowB *r, char *field)
{
    if (!field) return false;
    if (r->row.nfields >= r->cap) {
        int nc = r->cap ? r->cap * 2 : 8;
        char **nf = realloc(r->row.fields, sizeof(char *) * (size_t)nc);
        if (!nf) { free(field); return false; }
        r->row.fields = nf; r->cap = nc;
    }
    r->row.fields[r->row.nfields++] = field;
    return true;
}

static bool csv_add(Csv *c, int *cap, RowB *r)
{
    if (c->nrows >= *cap) {
        int nc = *cap ? *cap * 2 : 64;
        CsvRow *nr = realloc(c->rows, sizeof(CsvRow) * (size_t)nc);
        if (!nr) return false;
        c->rows = nr; *cap = nc;
    }
    c->rows[c->nrows++] = r->row;
    r->row.nfields = 0; r->row.fields = NULL; r->cap = 0;
    return true;
}

bool csv_parse_utf16(const uint8_t *data, size_t size, Csv *out)
{
    memset(out, 0, sizeof *out);
    if (!data) return false;
    size_t n = size / 2, i = 0;
    /* decode UTF-16LE into code points on the fly */
    uint32_t *cps = malloc(sizeof(uint32_t) * (n + 1));
    if (!cps) return false;
    size_t m = 0;
    for (size_t k = 0; k < n; k++) {
        uint32_t u = data[2 * k] | (data[2 * k + 1] << 8);
        if (u >= 0xd800 && u < 0xdc00 && k + 1 < n) {
            uint32_t u2 = data[2 * k + 2] | (data[2 * k + 3] << 8);
            if (u2 >= 0xdc00 && u2 < 0xe000) { u = 0x10000 + ((u - 0xd800) << 10) + (u2 - 0xdc00); k++; }
        }
        cps[m++] = u;
    }
    if (m && cps[0] == 0xfeff) i = 1;

    int cap = 0;
    RowB row = { { 0, NULL }, 0 };
    Str fld = { 0 };
    bool ok = true;
    while (ok && i < m) {
        /* parse one record */
        for (;;) {
            /* one field */
            bool quoted = false;
            if (i < m && cps[i] == '"') { quoted = true; i++; }
            while (i < m) {
                uint32_t c = cps[i];
                if (quoted) {
                    if (c == '"') {
                        if (i + 1 < m && cps[i + 1] == '"') { ok = ok && str_putc(&fld, '"'); i += 2; continue; }
                        quoted = false; i++; continue;
                    }
                    if (c == '\r' && i + 1 < m && cps[i + 1] == '\n') { i++; continue; }
                    ok = ok && str_putcp(&fld, c);
                    i++;
                } else {
                    if (c == ',' || c == '\n' || c == '\r') break;
                    ok = ok && str_putcp(&fld, c);
                    i++;
                }
            }
            ok = ok && row_add(&row, str_take(&fld));
            if (i < m && cps[i] == ',') { i++; continue; }
            break;
        }
        /* end of record */
        if (i < m && cps[i] == '\r') i++;
        if (i < m && cps[i] == '\n') i++;
        ok = ok && csv_add(out, &cap, &row);
    }
    free(cps);
    free(fld.p);
    if (row.row.fields) {
        for (int k = 0; k < row.row.nfields; k++) free(row.row.fields[k]);
        free(row.row.fields);
    }
    if (!ok) { csv_free(out); return false; }
    return true;
}

void csv_free(Csv *csv)
{
    if (!csv) return;
    for (int r = 0; r < csv->nrows; r++) {
        for (int f = 0; f < csv->rows[r].nfields; f++) free(csv->rows[r].fields[f]);
        free(csv->rows[r].fields);
    }
    free(csv->rows);
    csv->rows = NULL;
    csv->nrows = 0;
}

/* ---------------- UTF-16LE <-> UTF-8 (assets folder) ---------------- */

uint8_t *utf16le_to_utf8(const uint8_t *data, size_t size, size_t *outsize)
{
    Str s = { 0 };
    size_t n = size / 2, k = 0;
    bool ok = true;
    if (n && data[0] == 0xff && data[1] == 0xfe) k = 1;
    for (; ok && k < n; k++) {
        uint32_t u = data[2 * k] | (data[2 * k + 1] << 8);
        if (u >= 0xd800 && u < 0xdc00 && k + 1 < n) {
            uint32_t u2 = data[2 * k + 2] | (data[2 * k + 3] << 8);
            if (u2 >= 0xdc00 && u2 < 0xe000) { u = 0x10000 + ((u - 0xd800) << 10) + (u2 - 0xdc00); k++; }
        }
        ok = str_putcp(&s, u);
    }
    size_t len = s.n;
    char *r = ok ? str_take(&s) : NULL;
    if (!ok) free(s.p);
    if (r && outsize) *outsize = len;
    return (uint8_t *)r;
}

uint8_t *utf8_to_utf16le(const uint8_t *data, size_t size, size_t *outsize)
{
    size_t i = 0, o = 0;
    if (size >= 3 && data[0] == 0xef && data[1] == 0xbb && data[2] == 0xbf) i = 3;
    uint8_t *out = malloc(2 * (size + 2) + 2);   /* at most 2 output bytes per input byte */
    if (!out) return NULL;
    out[o++] = 0xff; out[o++] = 0xfe;
    while (i < size) {
        uint32_t c = data[i], cp;
        int extra = c < 0x80 ? 0 : (c >> 5) == 6 ? 1 : (c >> 4) == 14 ? 2 : (c >> 3) == 30 ? 3 : -1;
        if (extra < 0 || i + (size_t)extra >= size) { cp = 0xfffd; i++; }
        else {
            cp = extra == 0 ? c : extra == 1 ? (c & 0x1f) : extra == 2 ? (c & 0x0f) : (c & 0x07);
            bool bad = false;
            for (int e = 1; e <= extra; e++) {
                uint8_t b = data[i + (size_t)e];
                if ((b & 0xc0) != 0x80) { bad = true; break; }
                cp = (cp << 6) | (b & 0x3f);
            }
            if (bad) { cp = 0xfffd; i++; } else i += (size_t)extra + 1;
        }
        if (cp >= 0x10000) {
            cp -= 0x10000;
            uint32_t hi = 0xd800 + (cp >> 10), lo = 0xdc00 + (cp & 0x3ff);
            out[o++] = (uint8_t)hi; out[o++] = (uint8_t)(hi >> 8);
            out[o++] = (uint8_t)lo; out[o++] = (uint8_t)(lo >> 8);
        } else {
            out[o++] = (uint8_t)cp; out[o++] = (uint8_t)(cp >> 8);
        }
    }
    out[o] = 0; out[o + 1] = 0;
    if (outsize) *outsize = o;
    return out;
}
