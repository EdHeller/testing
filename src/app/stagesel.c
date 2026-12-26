/*
 * stagesel.c - the game's stage select (exe scene: init 0x4330c0, update
 * 0x433790, row text 0x433cf0, draw 0x4346d0; BGM 1).
 *
 * The list is the story order (0x4b07b0, story_entry): stages, and
 * cutscenes as 0x1000 | script. 0x440c60 gives 243 entries; entry 0 (the
 * prologue) is never shown, page p shows entries 4p+1 .. 4p+4, so there are
 * 243 / 4 + 1 = 61 pages.
 *
 * Layout (BgMain_SS001, texture 100; X0 = ((W/2 - 128) / 8) * 8):
 *  - BgSub_Ti_001 (128x128) tiled over the screen, scrolled one pixel a
 *    frame left and down (0x4b45f0 += 1, 0x4b45f4 -= 1); BgSub0_000's top
 *    band (0, 8, W x 16) at (0, 0); the "stage select" bar (0, 136, 256x30)
 *    at (0, 16) and its end (200, 136, 55x30) at (255, 16); the strip
 *    (0, 166, 256x26) at (X0, 46).
 *  - Four rows, 26x4 tiles at (X0 + 24, 72 + 32 i): normal (0, 32), under
 *    the pointer (0, 64), chosen (0, 96).
 *  - Arrows, 4x4 tiles at (X0 + 56, 40) and (X0 + 168, 40): left (0, 0) /
 *    red (32, 0), right (64, 0) / red (96, 0), grey (224, 0) and (224, 32)
 *    at the first and last page; pressed in (X0 + 56 or X0 + 168, 45, 32x27).
 *    Held, they turn a page a frame after 16 frames.
 *  - Back, 6x3 tiles at (W - 48, 16): (128, 0), red (176, 0).
 *  - A crown (208, 40, 16x16) at (X0 + 8, 80 + 32 i) by a cleared stage
 *    (or a cutscene up to the furthest open entry).
 *  - Text (0x4663b0, white) on a layer at (X0, 48): the page "01/61"
 *    (textresource row 52) centred at x 128, y 5; per row, the left label at
 *    (28, 35 + 32 i) and the title at (76, 35 + 32 i). Stage: " 001"
 *    (row 53) and its title; past stage 128 "□01"; a cutscene: " DEMO "
 *    (row 55) and "Chap.n" (rows 56..) with the part (demostr column 2);
 *    a locked entry: the number and dashes (row 54).
 *  - Entries after the furthest open stage (0x440f00: the stage after the
 *    highest cleared one, 1..128) are locked.
 *  - Clicking a row chooses it (SE 3, light green); clicking the chosen row
 *    starts it (SE 1): after 15 frames the music and the screen fade, then
 *    the stage (0x440c70 + the game scene). Back (SE 2) returns to the
 *    title. The page starts at the saved entry's.
 */
#include "app.h"
#include "play_internal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define TEX_SS 100
#define TEX_PATTERN 51
#define TEX_SUB 49

#define FADE_FRAMES 16
#define LEAVE_AT 15

static struct {
    int state;               /* 0 fade in, 1 choose, 2 leaving to a stage, 3 leaving to the title */
    int t;
    float bright, fadeTo;
    double acc;
    int page, npages;
    int chosen;              /* list index of the chosen row, -1 none */
    int scrollU, scrollV;
    int hold;                /* frames an arrow has been held, + left / - right */
    /* text from the game data, reloaded when the data changes */
    const void *gd;
    char *rowText[8];        /* textresource rows 52..59 */
    char **demoPart;         /* demostr column 2 per script */
    int ndemo;
    char *chapFinal;         /* row 61 */
} S;

static int list_len(void) { return story_len() - 1; }   /* 243 with the trailing extras */

static void free_text(void)
{
    for (int i = 0; i < 8; i++) { free(S.rowText[i]); S.rowText[i] = NULL; }
    for (int i = 0; i < S.ndemo; i++) free(S.demoPart[i]);
    free(S.demoPart);
    S.demoPart = NULL;
    S.ndemo = 0;
    free(S.chapFinal);
    S.chapFinal = NULL;
}

static void load_text(App *a)
{
    if (S.gd == a->gd) return;
    free_text();
    S.gd = a->gd;
    for (int i = 0; i < 8; i++) S.rowText[i] = textres_line(a->gd, 52 + i);
    S.chapFinal = textres_line(a->gd, 61);
    size_t sz;
    uint8_t *d = gd_read(a->gd, "data/demostr_u.csv", &sz);
    if (!d) d = gd_read(a->gd, "data/demostr.csv", &sz);
    Csv csv;
    if (d && csv_parse_utf16(d, sz, &csv)) {
        S.demoPart = (char **)calloc((size_t)csv.nrows + 1, sizeof *S.demoPart);
        if (S.demoPart) {
            S.ndemo = csv.nrows;
            for (int i = 0; i < csv.nrows; i++)
                if (csv.rows[i].nfields > 1) S.demoPart[i] = SDL_strdup(csv.rows[i].fields[1]);
        }
        csv_free(&csv);
    }
    free(d);
}

/* the stage after the highest cleared one, 1..128 (0x440f00) */
static int open_stage(const App *a)
{
    int s = 128;
    while (s >= 0 && !app_stage_cleared(a, s)) s--;
    s++;
    return s < 1 ? 1 : s > 128 ? 128 : s;
}

static int index_of(int entry)
{
    for (int i = 0; i < story_len(); i++)
        if (story_entry(i) == entry) return i;
    return 0;
}

/* the furthest list index that can be picked (0x4bc3a0) */
static int open_index(const App *a)
{
    int o = open_stage(a);
    if (o == 128 && app_stage_cleared(a, 128)) return 0xb2;
    int i = index_of(o);
    return i < 1 ? 1 : i;
}

/* ------------------------------------------------------------------ */

void stagesel_enter(App *a)
{
    int keepGd = 0;
    (void)keepGd;
    S.state = 0;
    S.t = 0;
    S.bright = 1;
    S.fadeTo = 0;
    S.acc = 0;
    S.hold = 0;
    S.npages = list_len() / 4 + 1;
    int cur = index_of(a->contStage > 0 ? a->contStage : 1);
    if (cur < 1) cur = 1;
    S.page = (cur - 1) >> 2;
    S.chosen = cur;
    load_text(a);
    app_set_screen(a, SCR_STAGESEL);
    music_play(MUSIC_MENU);   /* 0x433711 */
}

static void fade_tick(void)
{
    float step = 1.0f / FADE_FRAMES;
    if (S.bright < S.fadeTo) { S.bright += step; if (S.bright > S.fadeTo) S.bright = S.fadeTo; }
    else if (S.bright > S.fadeTo) { S.bright -= step; if (S.bright < S.fadeTo) S.bright = S.fadeTo; }
}

static float X0(void) { return (float)(((int)frame_w() / 2 - 128) / 8 * 8); }

static void piece(App *a, int tex, float u, float v, float w, float h, float x, float y)
{
    SDL_Texture *t = view_tex(a, tex);
    if (!t) return;
    float z = frame_zoom();
    SDL_RenderTexture(a->ren, t, &(SDL_FRect){ u, v, w, h },
                      &(SDL_FRect){ frame_x0() + x * z, frame_y0() + y * z, w * z, h * z });
}

static bool mouse_in(App *a, float x, float y, float w, float h)
{
    float z = frame_zoom();
    float mx = (a->ui.mx - frame_x0()) / z, my = (a->ui.my - frame_y0()) / z;
    return mx >= x && mx < x + w && my >= y && my < y + h;
}

static void text_at(App *a, float x, float y, const char *s)
{
    if (!s || !*s) return;
    float z = frame_zoom(), rx, ry;
    SDL_GetRenderScale(a->ren, &rx, &ry);
    SDL_SetRenderScale(a->ren, rx * z, ry * z);
    font_draw_game(a, (frame_x0() / z) + x, (frame_y0() / z) + y, 0xffffffff, s, TEXT_BUBBLE);
    SDL_SetRenderScale(a->ren, rx, ry);
}

static float text_w(App *a, const char *s) { return s ? font_width_game(a, s, TEXT_BUBBLE) : 0; }

/* write v into the last run of digits in s[0..len), right to left; ASCII
   or full-width digits (U+FF10..FF19, as the Japanese templates use) */
static void digits_in(char *s, int len, int v)
{
    int i = len - 1;
    bool seen = false;
    while (i >= 0) {
        unsigned char c = (unsigned char)s[i];
        if (c >= '0' && c <= '9') { s[i] = (char)('0' + v % 10); v /= 10; seen = true; i--; continue; }
        if (i >= 2 && (unsigned char)s[i - 2] == 0xef && (unsigned char)s[i - 1] == 0xbc && c >= 0x90 && c <= 0x99) {
            s[i] = (char)(0x90 + v % 10);
            v /= 10;
            seen = true;
            i -= 3;
            continue;
        }
        if (seen) break;
        i--;
    }
}

static void put_number(char *out, size_t n, const char *tmpl, int v)
{
    snprintf(out, n, "%s", tmpl ? tmpl : "000");
    digits_in(out, (int)strlen(out), v);
}

static void row_text(App *a, int idx, char *left, size_t nl, char *right, size_t nr)
{
    left[0] = right[0] = 0;
    int e = story_entry(idx);
    if (e < 0 || idx >= list_len() + 1) return;
    bool locked = idx > open_index(a);
    if (e & 0x1000) {
        int n = e & 0xfff;
        snprintf(left, nl, "%s", S.rowText[3] ? S.rowText[3] : "DEMO");
        if (locked) { snprintf(right, nr, "%s", S.rowText[2] ? S.rowText[2] : "-"); return; }
        int ch = (n == 70 ? 69 : n) / 10;   /* 0x434100: the last one counts as the final chapter */
        const char *cs = ch >= 1 && ch <= 5 ? S.rowText[3 + ch] : S.chapFinal;
        const char *part = n - 10 >= 0 && n - 10 < S.ndemo ? S.demoPart[n - 10] : NULL;
        snprintf(right, nr, "%s%s", cs ? cs : "", part ? part : "");
        return;
    }
    int pos129 = index_of(129);
    if (idx >= pos129) {
        char num[16];
        put_number(num, sizeof num, "00", idx - pos129 + 1);
        snprintf(left, nl, "\xe2\x96\xa1%s", num);   /* □ */
    } else {
        put_number(left, nl, S.rowText[1] ? S.rowText[1] : " 000", e);
    }
    if (locked) snprintf(right, nr, "%s", S.rowText[2] ? S.rowText[2] : "-");
    else snprintf(right, nr, "%s", files_stage_title(a, e) ? files_stage_title(a, e) : "");
}

static bool row_open(const App *a, int idx)
{
    return idx >= 1 && idx <= list_len() && story_entry(idx) >= 0 && idx <= open_index(a);
}

static void start_entry(App *a, int idx)
{
    int e = story_entry(idx);
    a->contStage = e & 0x1000 ? a->contStage : e;
    if (e & 0x1000) {
        /* a cutscene, then the stage after it when there is one */
        int next = story_entry(idx + 1);
        a->noDemo = false;
        if (next > 0 && !(next & 0x1000) && app_open_stage(a, next)) {
            app_note_stage_start(a);
            demo_enter(a, e & 0xfff, true);
        } else {
            a->demoToStageSel = true;
            demo_enter(a, e & 0xfff, false);
        }
        return;
    }
    if (!app_open_stage(a, e)) { stagesel_enter(a); return; }
    app_note_stage_start(a);
    play_enter(a, false);   /* the stage alone: its cutscene has a row of its own */
}

static void page_turn(int dir)
{
    int p = S.page + dir;
    if (p < 0 || p >= S.npages) return;
    S.page = p;
    sfx_play(3);
}

void stagesel_frame(App *a, double dt)
{
    load_text(a);
    float W = frame_w(), x0 = X0();
    Ui *ui = &a->ui;
    bool choosing = S.state == 1;
    bool leftOn = S.page > 0, rightOn = S.page < S.npages - 1;
    bool inLeft = mouse_in(a, x0 + 56, 45, 32, 27), inRight = mouse_in(a, x0 + 168, 45, 32, 27);
    bool inBack = mouse_in(a, W - 48, 16, 48, 24);
    int hotRow = -1;
    for (int i = 0; i < 4; i++)
        if (mouse_in(a, x0 + 24, 72 + 32 * i, 208, 32)) hotRow = i;

    if (choosing && ui->pressed[1]) {
        if (inLeft && leftOn) { page_turn(-1); S.hold = 1; }
        else if (inRight && rightOn) { page_turn(1); S.hold = -1; }
        else if (inBack) { sfx_play(SE_CANCEL); S.state = 3; S.t = 0; }
        else if (hotRow >= 0) {
            int idx = S.page * 4 + 1 + hotRow;
            if (row_open(a, idx)) {
                if (S.chosen == idx) { sfx_play(SE_DECIDE); S.state = 2; S.t = 0; }
                else { S.chosen = idx; sfx_play(3); }
            }
        }
    }
    if (!ui->down[1]) S.hold = 0;

    S.acc += dt;
    for (int n = 0; S.acc >= 1.0 / 30 && n < 4; n++) {
        S.acc -= 1.0 / 30;
        fade_tick();
        S.scrollU++;
        S.scrollV--;
        if (S.state == 0 && S.bright == S.fadeTo) S.state = 1;
        if (S.state == 1 && S.hold) {
            if (S.hold > 0) S.hold++; else S.hold--;
            int h = S.hold > 0 ? S.hold : -S.hold;
            if (h > 16) {
                if (S.hold > 0 && inLeft) page_turn(-1);
                else if (S.hold < 0 && inRight) page_turn(1);
            }
        }
        if (S.state >= 2) {
            if (++S.t == LEAVE_AT + 1) { music_fade_out(15); S.fadeTo = 1; }
            if (S.t > LEAVE_AT + 1 && S.bright >= 1) {
                if (S.state == 2) start_entry(a, S.chosen);
                else title_enter(a);
                return;
            }
        }
    }
    if (S.acc > 1.0 / 30) S.acc = 1.0 / 30;

    /* ---- draw ---- */
    float z = frame_zoom();
    ui_fill(a->ren, (SDL_FRect){ 0, 0, APP_W, APP_H }, 0x000000ff);
    SDL_Texture *pt = view_tex(a, TEX_PATTERN);
    if (pt) {
        int u = ((S.scrollU & 0xff) % 128), v = (((S.scrollV & 0xff)) % 128);
        for (float y = -(float)v; y < FRAME_H + 2; y += 128)
            for (float x = -(float)u; x < W + 2; x += 128)
                SDL_RenderTexture(a->ren, pt, NULL, &(SDL_FRect){ frame_x0() + x * z, frame_y0() + y * z, 128 * z, 128 * z });
    }
    for (float x = 0; x < W; x += 256) piece(a, TEX_SUB, 0, 8, x + 256 > W ? W - x : 256, 16, x, 0);
    piece(a, TEX_SS, 0, 136, 256, 30, 0, 16);
    piece(a, TEX_SS, 200, 136, 55, 30, 255, 16);
    piece(a, TEX_SS, 0, 166, 256, 26, x0, 46);

    for (int i = 0; i < 4; i++) {
        int idx = S.page * 4 + 1 + i;
        float v = idx == S.chosen ? 96 : (choosing && hotRow == i && row_open(a, idx)) ? 64 : 32;
        if (S.state == 2 && idx == S.chosen) v = 96;
        piece(a, TEX_SS, 0, v, 208, 32, x0 + 24, 72 + 32 * i);
    }
    piece(a, TEX_SS, leftOn ? (choosing && inLeft ? 32 : 0) : 224, 0, 32, 32, x0 + 56, 40);
    piece(a, TEX_SS, rightOn ? (choosing && inRight ? 96 : 64) : 224, rightOn ? 0 : 32, 32, 32, x0 + 168, 40);
    piece(a, TEX_SS, choosing && inBack ? 176 : 128, 0, 48, 24, W - 48, 16);

    /* crowns and text */
    char buf[64], left[64], right[256];
    /* "PP/NN" (row 52): the page, then the number of pages */
    snprintf(buf, sizeof buf, "%s", S.rowText[0] ? S.rowText[0] : "00/00");
    {
        char *slash = strchr(buf, '/');
        if (slash) {
            digits_in(slash, (int)strlen(slash), S.npages);
            digits_in(buf, (int)(slash - buf), S.page + 1);
        }
    }
    text_at(a, x0 + 128 - text_w(a, buf) / 2, 48 + 5, buf);
    for (int i = 0; i < 4; i++) {
        int idx = S.page * 4 + 1 + i;
        int e = story_entry(idx);
        if (idx > list_len() || e < 0) continue;
        bool crown = (e & 0x1000) ? idx <= open_index(a) : app_stage_cleared(a, e);
        if (crown) piece(a, TEX_SS, 208, 40, 16, 16, x0 + 8, 80 + 32 * i);
        row_text(a, idx, left, sizeof left, right, sizeof right);
        text_at(a, x0 + 28, 48 + 35 + 32 * i, left);
        text_at(a, x0 + 76, 48 + 35 + 32 * i, right);
    }
    if (S.bright > 0)
        ui_fill(a->ren, (SDL_FRect){ 0, 0, APP_W, APP_H }, (uint32_t)(S.bright * 255 + 0.5f));
}

void stagesel_key(App *a, SDL_Keycode k)
{
    if (S.state != 1) return;
    switch (k) {
    case SDLK_LEFT: if (S.page > 0) page_turn(-1); break;
    case SDLK_RIGHT: if (S.page < S.npages - 1) page_turn(1); break;
    case SDLK_UP: case SDLK_DOWN: {
        int idx = S.chosen + (k == SDLK_UP ? -1 : 1);
        if (row_open(a, idx)) { S.chosen = idx; S.page = (idx - 1) >> 2; sfx_play(3); }
        break;
    }
    case SDLK_RETURN: case SDLK_KP_ENTER: case SDLK_SPACE:
        if (row_open(a, S.chosen)) { sfx_play(SE_DECIDE); S.state = 2; S.t = 0; }
        break;
    case SDLK_ESCAPE: case SDLK_BACKSPACE: sfx_play(SE_CANCEL); S.state = 3; S.t = 0; break;
    case SDLK_L: app_set_screen(a, SCR_SELECT); break;   /* the port's full stage list */
    default: break;
    }
}
