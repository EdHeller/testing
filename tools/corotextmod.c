/*
 * corotextmod.c - a small mod for the user's own Coropata install: puts a
 * space where the English stage text breaks a line straight between two
 * words, so text shown on one line (the scrolling errand ticker) reads
 * "the arrow. When" instead of "the arrow.When".
 *
 *   corotextmod GAMEDIR            apply (keeps packfileNNNNN.pac.bak)
 *   corotextmod GAMEDIR --check    only count what would change
 *   corotextmod GAMEDIR --restore  put the backed-up pack back
 *
 * How: data/stage/stagedata_u.csv (UTF-16 CSV, Huffman packed) is read
 * from its pack, changed, compressed again in the same format, appended to
 * the end of that pack, and the file's directory record (csize, usize,
 * offset; flags stay 1 = Huffman) is pointed at the new copy. The file
 * list and every other entry are untouched. The old copy stays in the
 * pack, unused. Running it again changes nothing (the spaces are there).
 *
 * Directory record (0x120 bytes, see src/assets/gamedata.c):
 *   +0x110 u32 csize, +0x114 u32 usize, +0x118 u32 flags, +0x11c u32 offset
 *   (offset counts from the end of the directory). The exe reads csize
 *   bytes and, with flags 1, Huffman-decodes them to usize (0x45fa50).
 */
#include "assets/assets.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define TEXT_FILE "data/stage/stagedata_u.csv"
#define REC_CSIZE 0x110
#define REC_USIZE 0x114
#define REC_FLAGS 0x118
#define REC_OFFSET 0x11c

static void put32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24); }
static uint16_t u16at(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }
static bool is_space16(uint16_t c) { return c == ' ' || c == '\n' || c == '\r' || c == '\t' || c == 0x3000; }

/* UTF-16LE text: inside a quoted CSV field, "word\nword" -> "word \nword".
   Returns the new size; out must hold 2 * n bytes. */
static size_t add_spaces(const uint8_t *in, size_t n, uint8_t *out, int *added)
{
    size_t w = 0;
    bool quoted = false;
    *added = 0;
    for (size_t i = 0; i + 1 < n; i += 2) {
        uint16_t c = u16at(in + i);
        if (c == '"') quoted = !quoted;   /* "" inside a field toggles twice */
        if (quoted && c == '\n' && i >= 2 && i + 3 < n) {
            uint16_t prev = u16at(in + i - 2), next = u16at(in + i + 2);
            /* a Japanese line needs no space; only Latin text runs together */
            if (!is_space16(prev) && !is_space16(next) && prev < 0x3000 && next < 0x3000) {
                out[w++] = ' ';
                out[w++] = 0;
                (*added)++;
            }
        }
        out[w++] = in[i];
        out[w++] = in[i + 1];
    }
    return w;
}

static bool copy_file(const char *from, const char *to)
{
    FILE *a = fopen(from, "rb");
    if (!a) return false;
    FILE *b = fopen(to, "wb");
    if (!b) { fclose(a); return false; }
    static uint8_t buf[1 << 16];
    size_t k;
    bool ok = true;
    while ((k = fread(buf, 1, sizeof buf, a)) > 0) ok &= fwrite(buf, 1, k, b) == k;
    ok &= !ferror(a);
    fclose(a);
    ok &= fclose(b) == 0;
    return ok;
}

static bool exists(const char *p) { FILE *f = fopen(p, "rb"); if (f) fclose(f); return f != NULL; }

int main(int argc, char **argv)
{
    if (argc < 2 || !strcmp(argv[1], "-h") || !strcmp(argv[1], "--help")) {
        fprintf(stderr, "usage: corotextmod GAMEDIR [--check | --restore]\n"
                        "Adds a space at line breaks between English words in the stage text\n"
                        "of your Coropata install. A backup of the changed pack is kept.\n");
        return 2;
    }
    bool check = argc > 2 && !strcmp(argv[2], "--check");
    bool restore = argc > 2 && !strcmp(argv[2], "--restore");

    char err[512] = "";
    GameData *gd = gd_open(argv[1], GD_LANG_US, err, sizeof err);
    if (!gd) { fprintf(stderr, "%s\n", err); return 1; }
    if (gd_is_folder(gd)) {
        fprintf(stderr, "%s is an assets folder: edit its us/%s (UTF-8) directly\n", argv[1], TEXT_FILE);
        gd_close(gd);
        return 1;
    }
    char pack[1024], bak[1100];
    long rec = 0, base = 0;
    if (!gd_locate(gd, TEXT_FILE, pack, sizeof pack, &rec, &base)) {
        fprintf(stderr, "%s not found in this install\n", TEXT_FILE);
        gd_close(gd);
        return 1;
    }
    snprintf(bak, sizeof bak, "%s.bak", pack);

    if (restore) {
        gd_close(gd);
        if (!exists(bak)) { fprintf(stderr, "no backup %s\n", bak); return 1; }
        if (!copy_file(bak, pack)) { fprintf(stderr, "could not restore %s\n", pack); return 1; }
        remove(bak);
        printf("restored %s\n", pack);
        return 0;
    }

    size_t n = 0;
    uint8_t *text = gd_read(gd, TEXT_FILE, &n);
    gd_close(gd);
    if (!text) { fprintf(stderr, "could not read %s\n", TEXT_FILE); return 1; }
    uint8_t *spaced = malloc(2 * n + 2);
    int added = 0;
    size_t m = add_spaces(text, n, spaced, &added);
    free(text);
    printf("%d line break%s between words without a space\n", added, added == 1 ? "" : "s");
    if (check || added == 0) { free(spaced); return 0; }

    size_t cap = m + 1024;
    uint8_t *packed = malloc(cap), *verify = malloc(m + 1);
    size_t c = huff_compress(spaced, m, packed, cap);
    if (!c || huff_decompress(packed, c, verify, m) != (int)m || memcmp(verify, spaced, m)) {
        fprintf(stderr, "compression self-check failed; nothing changed\n");
        return 1;
    }
    free(verify);
    free(spaced);

    if (!exists(bak) && !copy_file(pack, bak)) { fprintf(stderr, "could not write backup %s\n", bak); return 1; }
    FILE *f = fopen(pack, "r+b");
    if (!f || fseek(f, 0, SEEK_END)) { fprintf(stderr, "cannot open %s for writing\n", pack); return 1; }
    long end = ftell(f);
    long pad = (4 - end % 4) % 4;   /* keep entries 4-byte aligned */
    static const uint8_t zero[4] = { 0 };
    uint8_t r[16];
    bool ok = fwrite(zero, 1, (size_t)pad, f) == (size_t)pad && fwrite(packed, 1, c, f) == c;
    put32(r + 0, (uint32_t)c);
    put32(r + 4, (uint32_t)m);
    put32(r + 8, 1);
    put32(r + 12, (uint32_t)(end + pad - base));
    ok = ok && fseek(f, rec + REC_CSIZE, SEEK_SET) == 0 && fwrite(r, 1, 16, f) == 16;
    ok &= fclose(f) == 0;
    free(packed);
    if (!ok) {
        fprintf(stderr, "writing %s failed; restoring the backup\n", pack);
        copy_file(bak, pack);
        return 1;
    }
    printf("patched %s (backup: %s)\n", pack, bak);
    return 0;
}
