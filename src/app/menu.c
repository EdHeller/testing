/*
 * menu.c - "point me at your install" screen and the stage select list.
 */
#include "app.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ------------------------------------------------------------------ */
/* No game data                                                        */
/* ------------------------------------------------------------------ */

static void SDLCALL folder_picked(void *userdata, const char *const *filelist, int filter)
{
    App *a = (App *)userdata;
    (void)filter;
    if (!filelist || !filelist[0]) return;
    snprintf(a->pickPath, sizeof a->pickPath, "%s", filelist[0]);
    SDL_SetAtomicInt(&a->pickReady, 1);
}

void nodata_key(App *a, SDL_Keycode k)
{
    if (k == SDLK_ESCAPE) a->quit = true;
    if (k == SDLK_B) SDL_ShowOpenFolderDialog(folder_picked, a, a->win, NULL, false);
}

void nodata_frame(App *a)
{
    if (SDL_GetAtomicInt(&a->pickReady)) {
        SDL_SetAtomicInt(&a->pickReady, 0);
        if (app_open_gamedata(a, a->pickPath)) { app_set_screen(a, SCR_SELECT); return; }
    }
    SDL_Renderer *r = a->ren;
    ui_fill(r, (SDL_FRect){ 0, 0, APP_W, APP_H }, 0x141a24ff);
    float y = 60;
    ui_text(a, 40, y, 0xffd060ff, "COROPATA PORT - game data needed"); y += 24;
    ui_text(a, 40, y, 0xe0e0e0ff, "This program ships none of the game's assets. It runs"); y += 12;
    ui_text(a, 40, y, 0xe0e0e0ff, "from YOUR installed copy of Coropata (the folder that"); y += 12;
    ui_text(a, 40, y, 0xe0e0e0ff, "contains coropata.exe and data/packfile*.pac)."); y += 24;

    ui_text(a, 40, y, 0xff8080ff, "Could not open game data:"); y += 12;
    /* wrap the error to ~68 columns */
    const char *e = a->gdError[0] ? a->gdError : "no folder given";
    char line[80];
    while (*e) {
        size_t n = strlen(e);
        if (n > 68) n = 68;
        memcpy(line, e, n); line[n] = 0;
        ui_text(a, 56, y, 0xffb0b0ff, line); y += 12;
        e += n;
    }
    y += 16;
#ifdef SDL_PLATFORM_ANDROID
    /* no folder picker here: Android's gives content:// links, not paths */
    ui_text(a, 40, y, 0xe0e0e0ff, "Copy the game data to this phone, over USB from a computer, into:"); y += 16;
    ui_textf(a, 56, y, 0xc0d0ffff, "%s", files_root()); y += 16;
    ui_text(a, 56, y, 0xc0d0ffff, "* as  assets/   (the folder coroextract exports), or"); y += 12;
    ui_text(a, 56, y, 0xc0d0ffff, "* as  COROPATA/ (your install: coropata.exe and data/)"); y += 12;
    ui_text(a, 56, y, 0xc0d0ffff, "then start the app again."); y += 24;
    if (ui_button(a, 2, (SDL_FRect){ 56, y, 80, 20 }, "Quit")) a->quit = true;
#else
    ui_text(a, 40, y, 0xe0e0e0ff, "Point me at your Coropata install folder (or an assets folder):"); y += 16;
    ui_text(a, 56, y, 0xc0d0ffff, "* drag the folder (or coropata.exe) onto this window"); y += 12;
    ui_text(a, 56, y, 0xc0d0ffff, "* or start:  coropata /path/to/COROPATA"); y += 12;
    ui_text(a, 56, y, 0xc0d0ffff, "* or set CORO_GAME_DIR=/path/to/COROPATA"); y += 12;
    ui_text(a, 56, y, 0xc0d0ffff, "* or press B / click Browse"); y += 12;
    ui_text(a, 56, y, 0xc0d0ffff, "* or put an assets/ folder made by coroextract beside the program"); y += 24;
    if (ui_button(a, 1, (SDL_FRect){ 56, y, 120, 20 }, "Browse...")) nodata_key(a, SDLK_B);
    if (ui_button(a, 2, (SDL_FRect){ 190, y, 80, 20 }, "Quit")) a->quit = true;
#endif
    y += 40;
    ui_textf(a, 40, y, 0x8090a0ff, "Settings file: %s", a->cfgPath[0] ? a->cfgPath : "(none)");
}

/* ------------------------------------------------------------------ */
/* Stage select                                                        */
/* ------------------------------------------------------------------ */

#define SEL_ROWS 36
#define SEL_ROW_H 11
#define SEL_X 8
#define SEL_Y 36

static int cmp_int(const void *x, const void *y) { return *(const int *)x - *(const int *)y; }

void select_enter(App *a)
{
    music_play(MUSIC_MENU);   /* the menus' music (0x432248, 0x433711) */
    free(a->selIds);
    a->selIds = NULL;
    a->nselIds = 0;
    int *custom = NULL;
    int nc = files_list_custom_ids(a, &custom);
    int cap = STAGE_LAST_SHIPPED + nc + 1;
    a->selIds = (int *)malloc(sizeof(int) * (size_t)cap);
    if (!a->selIds) { free(custom); return; }
    for (int id = STAGE_FIRST; id <= STAGE_LAST_SHIPPED; id++) a->selIds[a->nselIds++] = id;
    for (int i = 0; i < nc; i++)
        if (custom[i] > STAGE_LAST_SHIPPED) a->selIds[a->nselIds++] = custom[i];
    free(custom);
    qsort(a->selIds, (size_t)a->nselIds, sizeof(int), cmp_int);
    /* drop duplicates */
    int w = 0;
    for (int i = 0; i < a->nselIds; i++)
        if (w == 0 || a->selIds[w - 1] != a->selIds[i]) a->selIds[w++] = a->selIds[i];
    a->nselIds = w;
    if (a->selCursor >= a->nselIds) a->selCursor = a->nselIds - 1;
    if (a->selCursor < 0) a->selCursor = 0;
}

bool app_open_stage(App *a, int id)
{
    Stage st;
    bool fromOv = false;
    if (!files_load_stage(a, id, a->useOverrides, &st, &fromOv)) {
        app_status(a, "Could not load stage %03d", id);
        return false;
    }
    if (a->haveStage) stage_free(&a->stage);
    a->stage = st;
    a->haveStage = true;
    a->stageId = id;
    a->stageFromOverride = fromOv;
    a->stageFile[0] = 0;
    return true;
}

static void select_play(App *a)
{
    if (a->nselIds <= 0) return;
    sfx_play(SE_DECIDE);
    if (app_open_stage(a, a->selIds[a->selCursor])) {
        editor_reset_history(a);
        app_start_stage(a);
    }
}

static void select_edit(App *a)
{
    if (a->nselIds <= 0) return;
    if (app_open_stage(a, a->selIds[a->selCursor])) {
        editor_reset_history(a);
        app_set_screen(a, SCR_EDIT);
    }
}

static void clamp_scroll(App *a)
{
    if (a->selCursor < 0) a->selCursor = 0;
    if (a->selCursor >= a->nselIds) a->selCursor = a->nselIds - 1;
    if (a->selCursor < a->selScroll) a->selScroll = a->selCursor;
    if (a->selCursor >= a->selScroll + SEL_ROWS) a->selScroll = a->selCursor - SEL_ROWS + 1;
    if (a->selScroll > a->nselIds - SEL_ROWS) a->selScroll = a->nselIds - SEL_ROWS;
    if (a->selScroll < 0) a->selScroll = 0;
}

static void toggle_lang(App *a)
{
    GdLang nl = a->lang == GD_LANG_JP ? GD_LANG_US : GD_LANG_JP;
    a->lang = nl;
    if (!app_open_gamedata(a, a->gameDir)) app_status(a, "Language switch failed");
    files_save_config(a);
}

void select_key(App *a, SDL_Keycode k, SDL_Keymod mod)
{
    (void)mod;
    switch (k) {
    case SDLK_UP: a->selCursor--; break;
    case SDLK_DOWN: a->selCursor++; break;
    case SDLK_PAGEUP: a->selCursor -= SEL_ROWS; break;
    case SDLK_PAGEDOWN: a->selCursor += SEL_ROWS; break;
    case SDLK_HOME: a->selCursor = 0; break;
    case SDLK_END: a->selCursor = a->nselIds - 1; break;
    case SDLK_RETURN: case SDLK_KP_ENTER: case SDLK_P: select_play(a); return;
    case SDLK_E: select_edit(a); return;
    case SDLK_N: editor_new_stage(a); return;
    case SDLK_L: toggle_lang(a); break;
    case SDLK_O:
        a->useOverrides = !a->useOverrides;
        files_save_config(a);
        app_status(a, "Edited-stage overrides %s", a->useOverrides ? "ON" : "OFF");
        break;
    case SDLK_ESCAPE: a->quit = true; return;
    default: break;
    }
    clamp_scroll(a);
}

void select_frame(App *a)
{
    SDL_Renderer *r = a->ren;
    Ui *ui = &a->ui;
    ui_fill(r, (SDL_FRect){ 0, 0, APP_W, APP_H }, 0x141a24ff);
    ui_text(a, SEL_X, 14, 0xffd060ff, "SELECT STAGE");
    if (ui_button(a, 9100, (SDL_FRect){ APP_W - 110, 8, 100, 18 }, "Options (F2)")) options_show(a);
    ui_textf(a, 120, 14, 0x9fb0c8ff, "lang %s  overrides %s  (%s)",
             a->lang == GD_LANG_JP ? "JP" : "US", a->useOverrides ? "on" : "off", a->modDir);

    SDL_FRect list = { SEL_X - 2, SEL_Y - 2, 300, SEL_ROWS * SEL_ROW_H + 4 };
    ui_frame(r, list, 0x40506aff);
    if (ui_in(ui, list) && ui->wheel != 0) {
        a->selScroll -= (int)(ui->wheel * 3);
        if (a->selScroll > a->nselIds - SEL_ROWS) a->selScroll = a->nselIds - SEL_ROWS;
        if (a->selScroll < 0) a->selScroll = 0;
        ui->wheel = 0;
    }
    for (int row = 0; row < SEL_ROWS; row++) {
        int i = a->selScroll + row;
        if (i >= a->nselIds) break;
        int id = a->selIds[i];
        SDL_FRect rr = { SEL_X, SEL_Y + row * SEL_ROW_H, 296, SEL_ROW_H };
        bool over = ui_in(ui, rr);
        if (i == a->selCursor) ui_fill(r, rr, 0x34507aff);
        else if (over) ui_fill(r, rr, 0x243248ff);
        if (over && ui->pressed[1] && !ui->consumed) {
            ui->consumed = true;
            if (i == a->selCursor) { select_play(a); return; }
            a->selCursor = i;
        }
        bool ov = files_have_override(a, id);
        const char *title = files_stage_title(a, id);
        char buf[160];
        if (id > STAGE_LAST_SHIPPED) snprintf(buf, sizeof buf, "%03d %c Custom stage", id, ov ? '*' : ' ');
        else snprintf(buf, sizeof buf, "%03d %c %s", id, ov ? '*' : ' ', title && *title ? title : "");
        ui_text(a, rr.x + 2, rr.y + 2, ov && a->useOverrides ? 0xa0ffa0ff : 0xe8e8e8ff, buf);
    }

    /* details */
    float dx = 320, dy = 36;
    if (a->nselIds > 0) {
        int id = a->selIds[a->selCursor];
        const char *title = files_stage_title(a, id);
        ui_textf(a, dx, dy, 0xffffffff, "Stage %03d", id); dy += 14;
        if (title) { ui_text(a, dx, dy, 0xffd060ff, title); dy += 16; }
        for (int i = 0; i < a->ninfo; i++) {
            if (a->info[i].id != id) continue;
            if (a->info[i].goal) { ui_text(a, dx, dy, 0xd0d8e8ff, a->info[i].goal); dy += 5 * FONT_LINE_H; }
            ui_textf(a, dx, dy, 0x8fa0b8ff, "clear #%d  bg %s  bgm %s", a->info[i].clearCond,
                     a->info[i].background ? a->info[i].background : "-",
                     a->info[i].bgm ? a->info[i].bgm : "-");
            dy += 14;
        }
        if (files_have_override(a, id))
            ui_text(a, dx, dy, 0xa0ffa0ff, a->useOverrides ? "* using your edited version" : "* edited version exists (off)");
        dy += 20;
    }
    float bx = dx, by = 300;
    if (ui_button(a, 10, (SDL_FRect){ bx, by, 96, 20 }, "Play [Enter]")) { select_play(a); return; }
    if (ui_button(a, 11, (SDL_FRect){ bx + 104, by, 96, 20 }, "Edit [E]")) { select_edit(a); return; }
    by += 26;
    if (ui_button(a, 12, (SDL_FRect){ bx, by, 96, 20 }, "New [N]")) { editor_new_stage(a); return; }
    if (ui_button(a, 13, (SDL_FRect){ bx + 104, by, 96, 20 }, a->lang == GD_LANG_JP ? "Lang JP [L]" : "Lang US [L]")) toggle_lang(a);
    by += 26;
    if (ui_button(a, 14, (SDL_FRect){ bx, by, 200, 20 }, a->useOverrides ? "Edited stages: ON [O]" : "Edited stages: OFF [O]"))
        select_key(a, SDLK_O, 0);
    by += 26;
    if (ui_button(a, 15, (SDL_FRect){ bx, by, 96, 20 }, "Quit [Esc]")) a->quit = true;

    ui_text(a, SEL_X, APP_H - 14, 0x8090a0ff, "Up/Down select  Enter play  E edit  N new  L language  O overrides");
}
