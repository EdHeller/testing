/*
 * test_assets.c - checks the asset layer against the user's installed game.
 *
 * Needs the game folder: CORO_GAME_DIR=/path/to/COROPATA (the folder with
 * data/). Expected hashes were produced by independent Python decoders.
 */
#include "assets/assets.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <sys/stat.h>
#ifdef _WIN32
#include <direct.h>
#define MKDIR(p) _mkdir(p)
#define RMDIR(p) _rmdir(p)
#else
#include <unistd.h>
#define MKDIR(p) mkdir(p, 0777)
#define RMDIR(p) rmdir(p)
#endif

static int g_fail, g_pass;
/* CORO_GAME_DIR is an exported assets folder: textures come back as
   direct-colour LUK_TIMG, so only their pixels are compared */
static bool g_folder;
#define CHECK(cond, ...) do { if (cond) g_pass++; else { g_fail++; \
    printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

static uint64_t fnv1a(const void *p, size_t n)
{
    const uint8_t *b = p;
    uint64_t h = 0xcbf29ce484222325ull;
    for (size_t i = 0; i < n; i++) h = (h ^ b[i]) * 0x100000001b3ull;
    return h;
}

typedef struct { const char *name; size_t size; uint64_t hash; } Known;

static void test_known(GameData *gd, const char *tag, const Known *k, int n)
{
    for (int i = 0; i < n; i++) {
        size_t sz = 0;
        uint8_t *d = gd_read(gd, k[i].name, &sz);
        CHECK(d != NULL, "[%s] read %s", tag, k[i].name);
        if (!d) continue;
        size_t nl = strlen(k[i].name);
        if (g_folder && nl > 4 && strcmp(k[i].name + nl - 4, ".img") == 0) { free(d); continue; }
        CHECK(sz == k[i].size, "[%s] %s size %zu != %zu", tag, k[i].name, sz, k[i].size);
        CHECK(fnv1a(d, sz) == k[i].hash, "[%s] %s hash %016llx", tag, k[i].name, (unsigned long long)fnv1a(d, sz));
        free(d);
    }
}

typedef struct { const char *name; int w, h, bpp; uint64_t hash; } KnownImg;

static void test_images(GameData *gd)
{
    static const KnownImg imgs[] = {
        { "tex/bgmain_bg000.img", 512, 512, 8, 0x82871c961d7fa6c5ull },
        { "tex/parts_001to063.img", 512, 512, 8, 0x35c99189d472612dull },
        { "tex/parts_046_tatami.img", 32, 32, 4, 0x75547f8020c2e0c3ull },   /* 4 bpp: high nibble = even pixel */
        { "tex/parts_074_wall_2.img", 8, 8, 4, 0x2e61a3133dae6625ull },
    };
    for (size_t i = 0; i < sizeof imgs / sizeof imgs[0]; i++) {
        size_t sz;
        uint8_t *d = gd_read(gd, imgs[i].name, &sz);
        CHECK(d != NULL, "read %s", imgs[i].name);
        if (!d) continue;
        Image im;
        bool ok = img_decode(d, sz, true, &im);
        CHECK(ok, "decode %s", imgs[i].name);
        if (ok) {
            CHECK(im.w == imgs[i].w && im.h == imgs[i].h && (g_folder || im.bpp == imgs[i].bpp),
                  "%s dims %dx%d bpp %d", imgs[i].name, im.w, im.h, im.bpp);
            uint64_t h = fnv1a(im.rgba, (size_t)im.w * im.h * 4);
            CHECK(h == imgs[i].hash, "%s pixels hash %016llx", imgs[i].name, (unsigned long long)h);
            img_free(&im);
        }
        free(d);
    }
    /* every texture must decode */
    int nimg = 0, bad = 0;
    for (int i = 0; i < gd_count(gd); i++) {
        const char *n = gd_name(gd, i);
        size_t len = strlen(n);
        if (len < 4 || strcmp(n + len - 4, ".img") != 0) continue;
        size_t sz;
        uint8_t *d = gd_read(gd, n, &sz);
        Image im;
        if (d && img_decode(d, sz, true, &im)) { nimg++; img_free(&im); }
        else { bad++; printf("  bad image %s\n", n); }
        free(d);
    }
    CHECK(bad == 0 && nimg >= 100, "decoded %d images, %d failed", nimg, bad);
    /* the direct RGBA texture */
    size_t sz;
    uint8_t *d = gd_read(gd, "tex/textdummy.img", &sz);
    Image im;
    CHECK(d && img_decode(d, sz, false, &im) && im.bpp == 32 && im.w == 256 && im.rgba[0] == 0x00ffffffu,
          "textdummy direct RGBA");
    if (d) img_free(&im);
    free(d);
}

static void test_stages(GameData *gd, const char *tag)
{
    int n = 0, rt = 0;
    long objs = 0;
    for (int id = 0; id <= 200; id++) {
        char name[64];
        snprintf(name, sizeof name, "data/stage/stagedata%03d.dat", id);
        size_t sz;
        uint8_t *d = gd_read(gd, name, &sz);
        if (!d) continue;
        n++;
        Stage st;
        bool ok = stage_load(d, sz, &st);
        CHECK(ok, "[%s] stage_load %s", tag, name);
        if (ok) {
            objs += st.nobj;
            CHECK(st.ninfo == 8 && st.info[0] > 0 && st.info[1] > 0, "[%s] %s info", tag, name);
            size_t osz;
            uint8_t *o = stage_save(&st, &osz);
            if (o && osz == sz && memcmp(o, d, sz) == 0) rt++;
            else printf("  [%s] %s round-trip differs (%zu vs %zu bytes)\n", tag, name, o ? osz : 0, sz);
            free(o);
            /* edit round-trip: add, reload, remove */
            StageObj extra = { 7, 100 << 12, 200 << 12, 0x4000, 2, 3, 0 };
            int idx = stage_add_obj(&st, &extra);
            CHECK(idx == st.nobj - 1, "[%s] add_obj index", tag);
            o = stage_save(&st, &osz);
            Stage st2;
            CHECK(o && stage_load(o, osz, &st2) && st2.nobj == st.nobj &&
                  memcmp(&st2.objs[idx], &extra, sizeof extra) == 0, "[%s] %s edited reload", tag, name);
            free(o);
            stage_free(&st2);
            stage_remove_obj(&st, idx);
            o = stage_save(&st, &osz);
            CHECK(o && osz == sz && memcmp(o, d, sz) == 0, "[%s] %s add+remove round-trip", tag, name);
            free(o);
            stage_free(&st);
        }
        free(d);
    }
    printf("[%s] %d stages, %ld objects, %d byte-exact round-trips\n", tag, n, objs, rt);
    CHECK(n == 192, "[%s] expected 192 stage files, got %d", tag, n);
    CHECK(rt == n, "[%s] %d/%d stages round-trip", tag, rt, n);

    Stage e;
    stage_init(&e, 1000, 600);
    size_t esz;
    uint8_t *eb = stage_save(&e, &esz);
    Stage e2;
    CHECK(eb && esz == 0x20 + 4 * (8 + 1 + 1) && stage_load(eb, esz, &e2) && e2.info[0] == 1000 &&
          e2.info[1] == 600 && e2.info[2] == -1 && e2.ncond == 0 && e2.nobj == 0, "empty stage");
    free(eb);
    stage_free(&e2);
    stage_free(&e);
}

static void test_stageinfo(GameData *gd, const char *tag, const char *title1, const char *bg2)
{
    StageInfo *si;
    int n = stageinfo_load(gd, &si);
    CHECK(n == 193, "[%s] stageinfo count %d", tag, n);
    int okids = 1;
    for (int i = 0; i < n; i++) if (si[i].id != i) okids = 0;
    CHECK(okids, "[%s] stage ids 0..192", tag);
    if (n > 192) {
        CHECK(strcmp(si[1].title, title1) == 0, "[%s] stage 1 title '%s'", tag, si[1].title);
        CHECK(strcmp(si[2].background, bg2) == 0, "[%s] stage 2 bg '%s'", tag, si[2].background);
        CHECK(si[192].clearCond == 192 && strcmp(si[192].bgm, "HIMAWARI") == 0, "[%s] stage 192", tag);
        CHECK(strchr(si[1].goal, '\n') != NULL, "[%s] multi-line goal", tag);
        CHECK(si[0].title[0] == 0, "[%s] stage 0 has no title", tag);
    }
    stageinfo_free(si, n);
}

static void test_huff_edge(void)
{
    /* single-leaf tree: bit 0 then symbol 'A' -> all output 'A' */
    uint8_t src[2] = { 0x20, 0x80 };   /* 0 01000001 ... */
    uint8_t dst[5];
    CHECK(huff_decompress(src, 2, dst, 5) == 5 && memcmp(dst, "AAAAA", 5) == 0, "single-symbol huffman");
    /* two leaves: tree 1 0 'a' 0 'b', then codes 0 1 1 0 -> "abba" */
    {
        uint8_t bits[64]; int nb = 0;
        const char *pat = "1" "0" "01100001" "0" "01100010" "0110";
        for (const char *p = pat; *p; p++) bits[nb++] = (uint8_t)(*p - '0');
        uint8_t enc[8] = { 0 };
        for (int i = 0; i < nb; i++) if (bits[i]) enc[i >> 3] |= (uint8_t)(0x80 >> (i & 7));
        uint8_t out[4];
        CHECK(huff_decompress(enc, (size_t)((nb + 7) / 8), out, 4) == 4 && memcmp(out, "abba", 4) == 0,
              "two-symbol huffman");
    }
}

static void test_csv(void)
{
    const char *src = "a,\"b\nc\",\"d\"\"e\"\r\n\r\n,,\r\n1,\xe3\x81\x82\r\n";
    /* encode as UTF-16LE with BOM (only ASCII + U+3042 used) */
    uint8_t buf[256]; size_t n = 0;
    buf[n++] = 0xff; buf[n++] = 0xfe;
    for (const char *p = src; *p; p++) {
        uint32_t c = (uint8_t)*p;
        if (c == 0xe3) { c = 0x3042; p += 2; }
        buf[n++] = (uint8_t)c; buf[n++] = (uint8_t)(c >> 8);
    }
    Csv csv;
    bool ok = csv_parse_utf16(buf, n, &csv);
    CHECK(ok && csv.nrows == 4, "csv rows %d", ok ? csv.nrows : -1);
    if (ok && csv.nrows == 4) {
        CHECK(csv.rows[0].nfields == 3 && strcmp(csv.rows[0].fields[1], "b\nc") == 0 &&
              strcmp(csv.rows[0].fields[2], "d\"e") == 0, "csv quoting");
        CHECK(csv.rows[1].nfields == 1 && csv.rows[1].fields[0][0] == 0, "csv empty line");
        CHECK(csv.rows[2].nfields == 3, "csv empty fields");
        CHECK(strcmp(csv.rows[3].fields[1], "\xe3\x81\x82") == 0, "csv utf8");
    }
    csv_free(&csv);
}

static void put_file(const char *path, const void *d, size_t n)
{
    FILE *f = fopen(path, "wb");
    if (f) { fwrite(d, 1, n, f); fclose(f); }
}

/* The editable assets folder, built here from made-up files: no game data
   needed. */
static void test_folder(void)
{
    const char *root = "test_assets_folder.tmp";
    char p[256];
    const char *dirs[] = { "", "/common", "/common/tex", "/us", "/us/data", "/jp", "/jp/data" };
    for (int i = 0; i < 7; i++) { snprintf(p, sizeof p, "%s%s", root, dirs[i]); MKDIR(p); }
    snprintf(p, sizeof p, "%s/%s", root, GD_ASSETS_MARKER);
    put_file(p, "x\n", 2);
    snprintf(p, sizeof p, "%s/index.txt", root);
    const char *idx = "# comment\r\ntex/pic.img\r\ndata/words.csv\nData/Only_US.dat\n";
    put_file(p, idx, strlen(idx));

    uint32_t px[6] = { 0xff0000ffu, 0xff00ff00u, 0x80ff0000u, 0x00000000u, 0xffffffffu, 0x7f102030u };
    Image im = { 3, 2, px, 0, 32 };
    snprintf(p, sizeof p, "%s/common/tex/pic.png", root);
    CHECK(img_write_png(p, &im), "write png");
    const char *us = "\xef\xbb\xbf" "a,\"b\nc\"\n1,\xe3\x81\x82\n", *jp = "x\r\n";
    snprintf(p, sizeof p, "%s/us/data/words.csv", root); put_file(p, us, strlen(us));
    snprintf(p, sizeof p, "%s/jp/data/words.csv", root); put_file(p, jp, strlen(jp));
    snprintf(p, sizeof p, "%s/us/data/only_us.dat", root); put_file(p, "\x01\x02", 2);

    char err[512];
    GameData *gu = gd_open(root, GD_LANG_US, err, sizeof err), *gj = gd_open(root, GD_LANG_JP, err, sizeof err);
    CHECK(gu && gj, "open folder: %s", err);
    if (gu && gj) {
        CHECK(gd_is_folder(gu) && gd_count(gu) == 3 && gd_count(gj) == 2, "folder counts %d %d", gd_count(gu), gd_count(gj));
        CHECK(strcmp(gd_name(gu, 0), "data/only_us.dat") == 0 && strcmp(gd_name(gu, 2), "tex/pic.img") == 0, "folder names");
        CHECK(gd_exists(gu, "DATA\\Only_US.dat") && !gd_exists(gj, "data/only_us.dat"), "folder exists per language");
        size_t n;
        uint8_t *d = gd_read(gj, "tex/pic.img", &n);
        Image back;
        CHECK(d && img_decode(d, n, true, &back) && back.w == 3 && back.h == 2 &&
              memcmp(back.rgba, px, sizeof px) == 0, "png -> LUK_TIMG round trip");
        CHECK(d && memcmp(d + 32, &px[3], 4) == 0, "LUK_TIMG rows bottom-up");
        if (d) img_free(&back);
        free(d);
        d = gd_read(gu, "data/words.csv", &n);
        Csv csv;
        CHECK(d && n >= 2 && d[0] == 0xff && d[1] == 0xfe && csv_parse_utf16(d, n, &csv), "utf-8 csv served as utf-16");
        if (d && n >= 2 && d[0] == 0xff) {
            CHECK(csv.nrows == 2 && strcmp(csv.rows[0].fields[1], "b\nc") == 0 &&
                  strcmp(csv.rows[1].fields[1], "\xe3\x81\x82") == 0, "folder csv content");
            csv_free(&csv);
        }
        free(d);
        size_t n8;
        d = gd_read(gj, "data/words.csv", &n);
        uint8_t *u8 = d ? utf16le_to_utf8(d, n, &n8) : NULL;
        CHECK(u8 && n8 == 3 && memcmp(u8, "x\r\n", 3) == 0, "utf-16 back to utf-8");
        free(u8);
        free(d);
        CHECK(!gd_loose_path(gu, "SOUND.xwb", p, sizeof p), "no banks in a folder");
    }
    gd_close(gu);
    gd_close(gj);
    const char *files[] = { "/common/tex/pic.png", "/us/data/words.csv", "/jp/data/words.csv", "/us/data/only_us.dat",
                            "/index.txt", "/" GD_ASSETS_MARKER };
    for (int i = 0; i < 6; i++) { snprintf(p, sizeof p, "%s%s", root, files[i]); remove(p); }
    for (int i = 6; i >= 0; i--) { snprintf(p, sizeof p, "%s%s", root, dirs[i]); RMDIR(p); }
}

int main(void)
{
    const char *dir = getenv("CORO_GAME_DIR");

    test_huff_edge();
    test_csv();
    test_folder();
    if (!dir) {
        /* the rest reads the user's installed game */
        printf("test_assets: CORO_GAME_DIR not set, game-data checks skipped (%d passed, %d failed)\n", g_pass, g_fail);
        return g_fail != 0;
    }

    char err[512];
    clock_t t0 = clock();
    GameData *jp = gd_open(dir, GD_LANG_JP, err, sizeof err);
    if (!jp) { printf("SKIP/FAIL: cannot open game data: %s\n", err); return 1; }
    GameData *us = gd_open(dir, GD_LANG_US, err, sizeof err);
    CHECK(us != NULL, "open US: %s", err);
    if (!us) return 1;
    g_folder = gd_is_folder(jp);
    if (g_folder) printf("assets folder: texture bytes not compared, only their pixels\n");
    printf("opened in %.1f ms: JP %d entries, US %d entries\n",
           (double)(clock() - t0) * 1000.0 / CLOCKS_PER_SEC, gd_count(jp), gd_count(us));

    CHECK(gd_count(jp) == 357 && gd_count(us) == 357, "entry counts");
    CHECK(strcmp(gd_name(jp, 0), "data/demo/script000.dat") == 0, "first name %s", gd_name(jp, 0));
    CHECK(gd_exists(jp, "TEX\\Parts_001to063.IMG") && gd_exists(jp, "/tex/parts_001to063.img"), "case/sep-insensitive lookup");
    CHECK(!gd_exists(jp, "tex/nope.img") && gd_read(jp, "tex/nope.img", NULL) == NULL, "missing file");
    CHECK(gd_open("/nonexistent", GD_LANG_JP, err, sizeof err) == NULL && err[0], "bad dir error: %s", err);

    static const Known common[] = {
        { "tex/bgmain_bg000.img", 263200, 0x56b289c6d550715full },
        { "tex/parts_001to063.img", 263200, 0x2eb68920adaae73cull },
        { "tex/parts_046_tatami.img", 608, 0x2637d672509aa956ull },
        { "data/stage/stagedata001.dat", 528, 0xe74c07d6d357f5edull },
        { "font16.dat", 324954, 0x3b5f6757d5ca5bbfull },
        { "tex/textdummy.img", 262176, 0xa0b20168c604177full },
    };
    static const Known jponly[] = { { "data/stage/stagedata_u.csv", 25232, 0x50b5d5df768c555dull } };
    static const Known usonly[] = {
        { "data/stage/stagedata_u.csv", 34920, 0x3133bd4916315446ull },
        { "tex/bgmain_ti000.img", 66592, 0x82afd189c60d44efull },
    };
    t0 = clock();
    test_known(jp, "JP", common, 6);
    test_known(us, "US", common, 6);
    test_known(jp, "JP", jponly, 1);
    test_known(us, "US", usonly, 2);

    /* every entry must decompress */
    for (int l = 0; l < 2; l++) {
        GameData *gd = l ? us : jp;
        size_t total = 0; int bad = 0;
        for (int i = 0; i < gd_count(gd); i++) {
            size_t sz;
            uint8_t *d = gd_read(gd, gd_name(gd, i), &sz);
            if (d) total += sz; else bad++;
            free(d);
        }
        CHECK(bad == 0, "[%s] %d entries failed", l ? "US" : "JP", bad);
        printf("[%s] all entries: %zu bytes\n", l ? "US" : "JP", total);
    }
    printf("full read+decompress: %.1f ms\n", (double)(clock() - t0) * 1000.0 / CLOCKS_PER_SEC);

    test_images(jp);
    test_stages(jp, "JP");
    test_stages(us, "US");
    test_stageinfo(jp, "JP", "\xe3\x81\x84\xe3\x81\xa3\xe3\x81\xa6\xe3\x81\x8d\xe3\x81\xbe\xef\xbd\x9e\xe3\x81\x99", "STORE");
    test_stageinfo(us, "US", "I'm Off!", "STORE");

    gd_close(jp);
    gd_close(us);
    printf("%d passed, %d failed\n", g_pass, g_fail);
    return g_fail ? 1 : 0;
}
