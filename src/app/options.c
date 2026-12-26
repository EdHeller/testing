/*
 * options.c - the Options screen: music and sound effect volume, the top
 * ticker's scroll speed and the language of the game's text and art.
 *
 * The PC game has no options screen (its title sheet carries an unused
 * Options button from the DS); this one is the port's own, drawn in the
 * game's blue with the buttons' lettering (label.c). It opens over whatever screen is showing
 * (F2, the in-game MENU's fourth button, or the stage list's button), the
 * screen below stands still while it is open, and closing it saves
 * coropata.cfg. During a stage it also has a Solve row: run the stored
 * solution, or search for one, without the keyboard (H/Enter, G).
 */
#include "app.h"
#include "play_internal.h"

#include <stdio.h>

enum { ROW_MUSIC, ROW_SFX, ROW_TEXT, ROW_LANG, ROW_SOLVE, ROW_BACK, NROWS };

/* layout in game px; the panel is drawn at the play screen's zoom (or
   smaller, to fit a narrow window) so its buttons are the size of the
   MENU's */
#define PANEL_W 264.0f
#define ROW_Y0 38.0f          /* middle of the first slider row */
#define ROW_DY 21.0f
#define LANG_Y 94.0f          /* top of the language buttons */
#define SOLVE_Y 128.0f        /* top of the Solve / Search buttons */
#define ROW_GAP 34.0f         /* one button row */
#define TRACK_X 122.0f        /* from the panel's left */
#define TRACK_W 82.0f
#define BTN_H 28.0f
#define TEXT_PX 10            /* row lettering, game px */
#define TEXT_SPEED_MIN 25
#define TEXT_SPEED_MAX 300
#define COL_PANEL 0x5ab5ffff  /* the play screen's columns */
#define COL_EDGE 0xffffffff
#define COL_SHADOW 0x1d4f94ff
#define COL_LINE 0x29639cff   /* the MENU buttons' dark border */
#define COL_HOT 0xff7b63ff    /* the MENU buttons' red */
#define INK_BLUE 0x18529cff   /* lettering outline on blue, as the button art */
#define INK_RED 0xd62108ff    /* and on red */

static struct {
    bool open;
    int row;                  /* keyboard focus */
    int drag;                 /* slider being dragged, -1 none */
} O = { .drag = -1 };

static bool jp(const App *a) { return a->lang == GD_LANG_JP; }

static const char *label(const App *a, int row)
{
    static const char *const en[NROWS] = { "Music", "Sound effects", "Text speed", "Language", "Solution", "Back" };
    static const char *const ja[NROWS] = { "\xe3\x81\x8a\xe3\x82\x93\xe3\x81\x8c\xe3\x81\x8f",            /* おんがく */
                                           "\xe3\x81\x93\xe3\x81\x86\xe3\x81\x8b\xe3\x81\x8a\xe3\x82\x93", /* こうかおん */
                                           "\xe6\x96\x87\xe5\xad\x97\xe3\x81\xae\xe9\x80\x9f\xe3\x81\x95", /* 文字の速さ */
                                           "\xe3\x81\x93\xe3\x81\xa8\xe3\x81\xb0",                         /* ことば */
                                           "\xe3\x81\x93\xe3\x81\x9f\xe3\x81\x88",                         /* こたえ */
                                           "\xe3\x82\x82\xe3\x81\xa9\xe3\x82\x8b" };                       /* もどる */
    return jp(a) ? ja[row] : en[row];
}

/* the Solve row: only on the play screen with a numbered stage */
static bool solve_row(const App *a)
{
    return a->screen == SCR_PLAY && !a->playFromEditor && a->haveStage &&
           !a->stageFile[0] && a->stageId > 0;
}

static float back_y(const App *a) { return solve_row(a) ? SOLVE_Y + ROW_GAP : SOLVE_Y; }
static float panel_h(const App *a) { return back_y(a) + 38.0f; }

static float U;              /* window px per game px this frame */
static float PX, PY;          /* panel's top left, window px */

static SDL_FRect R(float x, float y, float w, float h) { return (SDL_FRect){ PX + x * U, PY + y * U, w * U, h * U }; }

static void text(App *a, float x, float y, int px, uint32_t ink, int align, const char *t)
{
    label_draw(a, PX + x * U, PY + y * U, U, px, t, ink, align);
}

/* a box in the buttons' style: white rim, dark line, face */
static void box(App *a, SDL_FRect r, uint32_t fill)
{
    ui_fill(a->ren, (SDL_FRect){ r.x - 2 * U, r.y - 2 * U, r.w + 4 * U, r.h + 4 * U }, COL_EDGE);
    ui_fill(a->ren, (SDL_FRect){ r.x - U, r.y - U, r.w + 2 * U, r.h + 2 * U }, COL_LINE);
    ui_fill(a->ren, r, fill);
}

/* ---------------- values ---------------- */

static int value(const App *a, int row)
{
    switch (row) {
    case ROW_MUSIC: return (int)(music_volume() * 100 + 0.5f);
    case ROW_SFX: return (int)(sfx_volume() * 100 + 0.5f);
    case ROW_TEXT: return (int)(a->textSpeed * 100 + 0.5f);
    default: return 0;
    }
}

static void set_value(App *a, int row, int v)
{
    switch (row) {
    case ROW_MUSIC: music_set_volume((v < 0 ? 0 : v > 100 ? 100 : v) / 100.0f); break;
    case ROW_SFX: sfx_set_volume((v < 0 ? 0 : v > 100 ? 100 : v) / 100.0f); break;
    case ROW_TEXT:
        if (v < TEXT_SPEED_MIN) v = TEXT_SPEED_MIN;
        if (v > TEXT_SPEED_MAX) v = TEXT_SPEED_MAX;
        a->textSpeed = v / 100.0f;
        break;
    default: break;
    }
}

static void slider_range(int row, int *lo, int *hi, int *step)
{
    *lo = row == ROW_TEXT ? TEXT_SPEED_MIN : 0;
    *hi = row == ROW_TEXT ? TEXT_SPEED_MAX : 100;
    *step = row == ROW_TEXT ? 25 : 5;
}

static void nudge(App *a, int row, int dir)
{
    int lo, hi, step;
    slider_range(row, &lo, &hi, &step);
    set_value(a, row, value(a, row) + dir * step * (row == ROW_TEXT ? 1 : 2));
    if (row == ROW_SFX) sfx_play(SE_DECIDE);   /* hear the new level */
}

/* the game's text and art in the other language: reopen the game data */
static void set_lang(App *a, GdLang l)
{
    if (a->lang == l) return;
    GdLang old = a->lang;
    a->lang = l;
    if (!app_open_gamedata(a, a->gameDir)) {
        a->lang = old;
        app_open_gamedata(a, a->gameDir);
        app_status(a, "Language switch failed");
        return;
    }
    /* reopening restarted the sound banks */
    if (a->screen == SCR_PLAY) play_music(a, true);
    else if (a->screen == SCR_SELECT) music_play(MUSIC_MENU);
    else if (a->screen == SCR_TITLE) music_play(MUSIC_TITLE);
    else if (a->screen == SCR_STAGESEL) music_play(MUSIC_MENU);
    sfx_play(SE_DECIDE);
}

/* ---------------- open / close ---------------- */

bool options_is_open(void) { return O.open; }

void options_show(App *a)
{
    if (O.open || !a->gd) return;
    O.open = true;
    O.row = ROW_MUSIC;
    O.drag = -1;
    sfx_play(SE_DECIDE);
}

static void close_options(App *a);

/* Solve / Search: close the panel first, so the run is in view */
static void do_solve(App *a, bool search)
{
    close_options(a);
    if (search) search_from_menu(a);
    else solve_from_menu(a);
}

static void close_options(App *a)
{
    O.open = false;
    O.drag = -1;
    files_save_config(a);
    sfx_play(SE_DECIDE);
}

void options_key(App *a, SDL_Keycode k)
{
    switch (k) {
    case SDLK_ESCAPE: case SDLK_F2: close_options(a); break;
    case SDLK_UP:
        O.row = (O.row + NROWS - 1) % NROWS;
        if (O.row == ROW_SOLVE && !solve_row(a)) O.row--;
        break;
    case SDLK_DOWN: case SDLK_TAB:
        O.row = (O.row + 1) % NROWS;
        if (O.row == ROW_SOLVE && !solve_row(a)) O.row++;
        break;
    case SDLK_LEFT: case SDLK_RIGHT: {
        int dir = k == SDLK_LEFT ? -1 : 1;
        if (O.row <= ROW_TEXT) nudge(a, O.row, dir);
        else if (O.row == ROW_LANG) set_lang(a, dir < 0 ? GD_LANG_US : GD_LANG_JP);
        break;
    }
    case SDLK_RETURN: case SDLK_KP_ENTER: case SDLK_SPACE:
        if (O.row == ROW_LANG) set_lang(a, a->lang == GD_LANG_JP ? GD_LANG_US : GD_LANG_JP);
        else if (O.row == ROW_SOLVE) do_solve(a, false);
        else if (O.row == ROW_BACK) close_options(a);
        break;
    default: break;
    }
}

/* ---------------- frame ---------------- */

void options_frame(App *a)
{
    if (!O.open) return;
    Ui *ui = &a->ui;
    const float PANEL_H = panel_h(a), BACK_Y = back_y(a);
    U = APP_H / 208.0f;                       /* the play screen's zoom */
    if (U * (PANEL_W + 8) > APP_W) U = APP_W / (PANEL_W + 8);
    if (U * (PANEL_H + 8) > APP_H) U = APP_H / (PANEL_H + 8);
    PX = SDL_roundf((APP_W - PANEL_W * U) / 2);
    PY = SDL_roundf((APP_H - PANEL_H * U) / 2);
    ui_fill(a->ren, (SDL_FRect){ 0, 0, APP_W, APP_H }, 0x00000090);
    box(a, R(0, 0, PANEL_W, PANEL_H), COL_PANEL);
    const char *title = jp(a) ? "\xe3\x82\xaa\xe3\x83\x97\xe3\x82\xb7\xe3\x83\xa7\xe3\x83\xb3" : "OPTIONS";   /* オプション */
    text(a, PANEL_W / 2, 15, 14, INK_BLUE, 1, title);
    for (int row = 0; row < NROWS; row++) {
        bool focus = row == O.row;
        if (row == ROW_BACK) {
            SDL_FRect r = R((PANEL_W - 153) / 2, BACK_Y, 153, BTN_H);
            bool hot = ui_in(ui, r);
            game_button(a, r, U, hot || focus, label(a, row));
            if (hot && ui->pressed[1]) { O.row = row; close_options(a); return; }
            continue;
        }
        if (row == ROW_SOLVE) {
            if (!solve_row(a)) continue;
            text(a, 10, SOLVE_Y + BTN_H / 2 - 2, TEXT_PX, focus ? INK_RED : INK_BLUE, 0, label(a, row));
            static const char *const en[2] = { "Solve", "Search" };
            static const char *const ja[2] = { "\xe3\x81\xa8\xe3\x81\x8f",                  /* とく */
                                               "\xe3\x81\x95\xe3\x81\x8c\xe3\x81\x99" };  /* さがす */
            for (int i = 0; i < 2; i++) {
                SDL_FRect r = R(PANEL_W - 166 + i * 80, SOLVE_Y, 78, BTN_H);
                bool hot = ui_in(ui, r);
                bool on = i == 1 && solver_busy();    /* lit while it searches */
                game_button(a, r, U, on || hot || (focus && i == 0), jp(a) ? ja[i] : en[i]);
                if (hot && ui->pressed[1]) { O.row = row; do_solve(a, i == 1); return; }
            }
            continue;
        }
        float y = row == ROW_LANG ? LANG_Y + BTN_H / 2 - 2 : ROW_Y0 + row * ROW_DY;
        text(a, 10, y, TEXT_PX, focus ? INK_RED : INK_BLUE, 0, label(a, row));
        if (row == ROW_LANG) {
            static const char *const names[2] = { "English", "\xe6\x97\xa5\xe6\x9c\xac\xe8\xaa\x9e" };   /* 日本語 */
            for (int i = 0; i < 2; i++) {
                GdLang l = i ? GD_LANG_JP : GD_LANG_US;
                SDL_FRect r = R(PANEL_W - 166 + i * 80, LANG_Y, 78, BTN_H);
                bool on = a->lang == l, hot = ui_in(ui, r);
                game_button(a, r, U, on || hot, names[i]);
                if (hot && ui->pressed[1]) { O.row = row; set_lang(a, l); }
            }
            continue;
        }
        /* a slider */
        int lo, hi, step;
        slider_range(row, &lo, &hi, &step);
        SDL_FRect track = R(TRACK_X, y - 2, TRACK_W, 4);
        SDL_FRect grab = R(TRACK_X - 6, y - ROW_DY / 2, TRACK_W + 12, ROW_DY);
        if (ui->pressed[1] && ui_in(ui, grab)) { O.drag = row; O.row = row; }
        if (O.drag == row) {
            if (ui->down[1]) {
                float t = (ui->mx - track.x) / track.w;
                if (t < 0) t = 0;
                if (t > 1) t = 1;
                int v = lo + (int)(t * (hi - lo) / step + 0.5f) * step;
                if (v != value(a, row)) set_value(a, row, v);
            } else {
                O.drag = -1;
                if (row == ROW_SFX) sfx_play(SE_DECIDE);
            }
        }
        int v = value(a, row);
        float t = (float)(v - lo) / (float)(hi - lo);
        box(a, track, COL_SHADOW);
        ui_fill(a->ren, (SDL_FRect){ track.x, track.y, track.w * t, track.h }, 0xfff2a0ff);
        float kx = SDL_roundf((TRACK_X + TRACK_W * t - 3) * 2) / 2;
        box(a, R(kx, y - 7, 6, 14), O.drag == row || focus ? COL_HOT : COL_PANEL);
        char num[16];
        snprintf(num, sizeof num, "%d%%", v);
        text(a, PANEL_W - 10, y, TEXT_PX, INK_BLUE, 2, num);
    }
    const char *hint = jp(a) ? "F2 / Esc" : "F2 / Esc: close";
    text(a, PANEL_W - 6, PANEL_H - 6, 7, INK_BLUE, 2, hint);
    ui->consumed = true;
}
