/*
 * play_frame.c - the PC build's frame around the stage, drawn from the
 * game's own UI textures (Bgmain_UI000, BgSub0_000, Sys_UIObj), and the
 * plain HUD used when testing a stage from the editor.
 */
#include "play_internal.h"
#include "game/cells.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* mouse on the PC frame's controls (frame coordinates in DS px) */
static bool in_box(float x, float y, float bx, float by, float bw, float bh)
{
    return x >= bx && x < bx + bw && y >= by && y < by + bh;
}

bool frame_click(App *a)
{
    if (!uses_pc_frame(a)) return false;
    Ui *ui = &a->ui;
    float z = frame_zoom(), x = (ui->mx - frame_x0()) / z, y = (ui->my - frame_y0()) / z;
    if (g_play.menu) {
        if (ui->pressed[1]) {
            for (int i = 0; i < 4; i++)
                if (in_box(x, y, menu_button_x(), 70 + i * 36, 153, 28)) {
                    g_play.menu = false;
                    if (i == 3) { options_show(a); return true; }   /* the port's fourth button */
                    sfx_play(SE_DECIDE);
                    if (i == 1) { g_play.nplaced = 0; g_play.cur = g_play.drag = g_play.ghost = -1; play_retry(a); play_music(a, true); sfx_play(SE_PART_REMOVE); }
                    else if (i == 2) { clear_reset(); solve_stop(); if (a->playFromEditor) play_leave(a); else title_enter(a); }
                    return true;
                }
            g_play.menu = false;
        }
        return true;   /* the menu takes the mouse */
    }
    if (g_play.zoomDrag) {
        if (!ui->down[1]) { g_play.zoomDrag = false; return true; }
        /* top = furthest out, bottom = closest; the slider value grows
           linearly down the track (0x463b86: knob y = 40 + value / 120 * 84) */
        float t = ((y - ZOOM_BOX_Y0) / COL_S - 8 - ZOOM_KNOB_TOP) / (ZOOM_KNOB_BOTTOM - ZOOM_KNOB_TOP);
        if (t < 0) t = 0;
        if (t > 1) t = 1;
        view_zoom_set(a, a->view.x + a->view.w / 2, a->view.y + a->view.h / 2,
                      zoom_for_slider(a, t * ZOOM_SLIDER_MAX));
        return true;
    }
    /* the camera button: red while pressed, the next mode on release
       over it (a release elsewhere changes nothing) */
    if (g_play.camHeld) {
        if (!ui->down[1]) {
            g_play.camHeld = false;
            if (in_box(x, y, CAM_BTN_X, CAM_BTN_Y, CAM_BTN_W, CAM_BTN_H)) cam_mode_next(a);
        }
        return true;
    }
    if (!ui->pressed[1]) return false;
    if (in_box(x, y, CAM_BTN_X, CAM_BTN_Y, CAM_BTN_W, CAM_BTN_H)) {
        g_play.camHeld = true;
        return true;
    }
    if (in_box(x, y, 0, 40, COL_W, 168)) {          /* inventory tabs */
        int k = (int)floorf((y - INV_Y0) / (24 * COL_S));
        if (!g_play.running && k >= 0 && k < a->stage.ncond && inv_left(a, k) > 0) {
            if (g_play.sel != k || g_play.tickerPart != inv_type(a, k)) sfx_play(SE_INV_PICK);
            g_play.sel = k;
            ticker_show_part(inv_type(a, k));
        }
        return true;
    }
    if (in_box(x, y, col_right_x(), 40, COL_W, 168)) {
        if (y < ZOOM_BOX_Y0) { if (!g_play.running) { g_play.menu = true; sfx_play(SE_DECIDE); } }
        else if (y >= ZOOM_BOX_Y1) { if (g_play.running) play_retry(a); else play_start(a); }
        else { g_play.zoomDrag = true; return frame_click(a); }
        return true;
    }
    if (y < 40) return true;                     /* strip and status panel */
    return false;
}

static const char *hima_state_name(int st)
{
    switch (st & 0xff00) {
    case HS_WALK:     return "walking";
    case HS_AIRBORNE: return "falling";
    case HS_STAND:    return "standing";
    case HS_BANANA:   return "slipped";
    case HS_KICK:     return "kicking";
    case HS_REACH:    return "throwing";
    case HS_NOTICE:   return "noticed";
    case HS_HIT:      return "hit";
    case HS_SWITCH:   return "switch";
    case HS_EAT:      return "eating";
    case HS_HOLD:     return "holding";
    case HS_COLLAPSE: return "collapsed";
    case HS_RIDE:     return "riding";
    case HS_SLIP:     return "slipping";
    default: return "";
    }
}


/* one piece of a UI texture at frame coordinates (DS px) */
static void draw_ui_piece(App *a, int tex, float sx, float sy, float w, float h, float x, float y)
{
    SDL_Texture *t = view_tex(a, tex);
    if (!t) return;
    float z = frame_zoom();
    SDL_RenderTexture(a->ren, t, &(SDL_FRect){ sx, sy, w, h },
                      &(SDL_FRect){ frame_x0() + x * z, frame_y0() + y * z, w * z, h * z });
}

#define TEX_SYSUI 36
#define TEX_UI 48       /* Bgmain_UI000: side columns, tabs, MENU, digits */
#define TICKER_GAP 28           /* game px between the end of the line and its next copy */
#define TEX_SUB 49      /* BgSub0_000: ticker band, status panel, notes, bars, part icons */
/* part icons (exe 0x4644ca): 18 px cells from (1, 129), 14 to a row; the
   first cell is empty, so part type t is cell t + 1 */
static float part_icon_u(int t) { return (float)(1 + 18 * ((t + 1) % 14)); }
static float part_icon_v(int t) { return (float)(129 + 18 * ((t + 1) / 14)); }

/* the ticker for a part (partsdata_u.csv row: four ideographic spaces,
   the name, a line break, the description): "■「name」：description" */
static void part_ticker_text(char *out, size_t n, const char *row)
{
    while (!strncmp(row, "\xe3\x80\x80", 3)) row += 3;   /* U+3000 */
    const char *nl = strchr(row, '\n');
    int nameLen = nl ? (int)(nl - row) : (int)strlen(row);
    int k = snprintf(out, n, "\xe2\x96\xa0\xe3\x80\x8c%.*s\xe3\x80\x8d\xef\xbc\x9a", nameLen, row);
    if (k < 0 || (size_t)k >= n) { out[n - 1] = 0; return; }
    text_join_lines(nl ? nl + 1 : "", out + k, n - (size_t)k);
}

void ticker_show_part(int type)
{
    if (type == g_play.tickerPart) return;   /* already shown: carry on scrolling */
    g_play.tickerPart = type;
    g_play.tickerT0 = SDL_GetTicks();
}

/* the ticker line as the PC build writes it, "■ERRANDS001「title」：goal",
   with the goal's line breaks turned into spaces and a space put after
   punctuation that runs straight into the next word */
static void ticker_text(char *out, size_t n, const char *word, int id, const char *title, const char *goal)
{
    /* the word comes from the game's text table (full-width there) */
    int k = snprintf(out, n, "\xe2\x96\xa0%s%03d\xe3\x80\x8c%s\xe3\x80\x8d\xef\xbc\x9a",
                     word ? word : "", id, title ? title : "");
    if (k < 0 || (size_t)k >= n) { out[n - 1] = 0; return; }
    char one[1024];
    text_join_lines(goal ? goal : "", one, sizeof one);
    char *w = out + k, *end = out + n - 2;
    for (const char *c = one; *c && w < end; c++) {
        char ch = *c;
        if (ch == ' ' && w > out + k && w[-1] == ' ') continue;   /* no double spaces */
        *w++ = ch;
        if (strchr(".,!?:;", ch) && c[1] && c[1] != ' ' && c[1] != '\n' && c[1] != '"'
            && c[1] != '.' && c[1] != '!' && c[1] != '?' && !(ch == '.' && c[1] >= '0' && c[1] <= '9'))
            *w++ = ' ';
    }
    *w = 0;
}

/* a UI piece in a side column: x, y in texels from the column's (DS x,
   DS y) corner */
static void col_piece(App *a, int tex, float sx, float sy, float sw, float sh,
                      float colx, float coly, float x, float y)
{
    SDL_Texture *t = view_tex(a, tex);
    if (!t) return;
    float z = frame_zoom();
    SDL_RenderTexture(a->ren, t, &(SDL_FRect){ sx, sy, sw, sh },
                      &(SDL_FRect){ frame_x0() + (colx + x * COL_S) * z, frame_y0() + (coly + y * COL_S) * z,
                                    sw * COL_S * z, sh * COL_S * z });
}

/* knob top for the current zoom, in texels from the zoom box's top: the
   track runs texels 8..96 of the box; top = furthest out, bottom = closest */
float zoom_knob_y(App *a)
{
    double t = zoom_slider(a) / ZOOM_SLIDER_MAX;
    if (t < 0) t = 0;
    if (t > 1) t = 1;
    return ZOOM_KNOB_TOP + (float)t * (ZOOM_KNOB_BOTTOM - ZOOM_KNOB_TOP);
}

void draw_frame(App *a)
{
    float z = frame_zoom(), ox = frame_x0(), oy = frame_y0();
    /* the area round the stage, then the strip */
    ui_fill(a->ren, (SDL_FRect){ 0, 0, APP_W, oy + 40 * z }, 0x000000ff);
    for (float x = 0; x < frame_w(); x += 256) draw_ui_piece(a, TEX_SUB, 0, 8, x + 256 > frame_w() ? frame_w() - x : 256, 16, x, 0);
    /* ticker: the stage's goal text scrolling right to left */
    /* time based, so the speed doesn't depend on the display's refresh rate */
    double secs = SDL_GetTicks() / 1000.0;
    const char *tt = a->headless ? getenv("COROPATA_TICKER_T") : NULL;   /* screenshot hook */
    if (tt) secs = atof(tt);
    double speed = ticker_px_per_s(a);
    double scroll = secs * speed;
    const StageInfo *si = NULL;
    for (int i = 0; a->info && i < a->ninfo; i++) if (a->info[i].id == a->stageId) si = &a->info[i];
    int tp = g_play.running ? -1 : g_play.tickerPart;
    bool partText = tp >= 0 && tp < a->npartText && a->partText[tp][0];
    if (partText || (si && si->goal && *si->goal)) {
        char tk[1200];
        if (partText) part_ticker_text(tk, sizeof tk, a->partText[tp]);
        else ticker_text(tk, sizeof tk, a->errandsWord, a->stageId, si->title, si->goal);
        /* every click starts it again from the right */
        if (!tt) scroll = (secs - g_play.tickerT0 / 1000.0) * speed;
        /* the line repeats with a short gap, the next copy coming in from
           the right as the last one goes (not after it has left) */
        float tw = font_width_game(a, tk, TEXT_TICKER);
        double period = tw + TICKER_GAP;
        float rsx, rsy;
        SDL_GetRenderScale(a->ren, &rsx, &rsy);
        SDL_SetRenderClipRect(a->ren, &(SDL_Rect){ (int)(ox / rsx), (int)(oy / rsy), (int)(frame_w() * z / rsx), (int)(16 * z / rsy) });
        SDL_SetRenderScale(a->ren, rsx * z, rsy * z);
        for (long k = (long)floor(scroll / period); k >= 0; k--) {
            float x = frame_w() - (float)(scroll - k * period);
            if (x + tw < 0) break;
            font_draw_game(a, ox / z + x, oy / z + 2, 0x4a3a10ff, tk, TEXT_TICKER);
        }
        SDL_SetRenderScale(a->ren, rsx, rsy);
        SDL_SetRenderClipRect(a->ren, NULL);
        /* the part's icon in a navy box at the strip's left end */
        if (partText) {
            ui_fill(a->ren, (SDL_FRect){ ox, oy, 16 * z, 15 * z }, 0x08187bff);
            if (tp < 78) draw_ui_piece(a, TEX_SUB, part_icon_u(tp), part_icon_v(tp), 16, 15, 0, 0);
        }
    }
    /* status panel: mood notes and the energy bar; beside it the strip's
       yellow band carries on (16 + 8 rows of it) */
    for (float bx = 0; bx < frame_w(); bx += 256) {
        float bw = bx + 256 > frame_w() ? frame_w() - bx : 256;
        draw_ui_piece(a, TEX_SUB, 0, 8, bw, 16, bx, 16);
        draw_ui_piece(a, TEX_SUB, 0, 8, bw, 8, bx, 32);
    }
    draw_ui_piece(a, TEX_SUB, 0, 24, 256, 24, panel_x(), 16);
    /* while placing, the stage's starting values (header words 0 and 1) */
    int mood = a->haveStage && a->stage.ninfo > 0 ? a->stage.info[0] : 1000;
    int energy = a->haveStage && a->stage.ninfo > 1 ? a->stage.info[1] : 1000;
    if (a->haveSim && g_play.running) sim_hima_stats(&a->sim, &mood, &energy);
    /* 0x4426e0 / 0x442730 / 0x461f..: notes lit = mood / 250, bar width
       energy * 96 / 1500. The pieces never change colour: lit notes
       come from (48 + 24 * (i & 1), 56), unlit ones from (24 * (i & 1), 72),
       the bar from (156, 74). */
    int lit = mood / 250;
    if (lit > 6) lit = 6;
    if (lit < 0) lit = 0;
    for (int i = 0; i < 6; i++) {
        float nu = (float)(24 * (i & 1) + (i < lit ? 48 : 0)), nv = i < lit ? 56.f : 72.f;
        draw_ui_piece(a, TEX_SUB, nu, nv, 16, 16, panel_x() + 32 + i * 15.4f, 16 + 8);
    }
    int ew = (energy < 0 ? 0 : energy > 1500 ? 1500 : energy) * 96 / 1500;
    if (ew > 0) draw_ui_piece(a, TEX_SUB, 156, 74, (float)ew, 11, panel_x() + 156, 16 + 10);
    /* inventory column (Bgmain_UI000): six tabs, navy where they hold
       a part, a red frame round the selected one; while the stage runs, six plain
       boxes */
    ui_fill(a->ren, (SDL_FRect){ ox, oy + 40 * z, COL_W * z, 168 * z }, 0x5ab5ffff);
    /* the 2-texel edges above and below the tabs carry the column's light
       left and dark right lines on to the screen's edges, square (two
       plain rows of the tab piece) */
    col_piece(a, TEX_UI, 164, 4, 24, 2, 0, 40, 0, 0);
    col_piece(a, TEX_UI, 164, 4, 24, 2, 0, INV_Y0, 0, 144);
    if (g_play.running) col_piece(a, TEX_UI, 196, 4, 24, 144, 0, INV_Y0, 0, 0);
    for (int k = 0; k < 6 && !g_play.running; k++) {
        float ty = k * 24;                      /* texels */
        bool have = k < a->stage.ncond;
        int n = have ? inv_left(a, k) : 0;
        bool sel = have && k == g_play.sel && n > 0;
        /* a tab holding a part is navy; an empty one mid blue */
        if (have) {
            /* piece 132 is only the navy rim; its inside (texels 3..21 x
               4..24) is navy too */
            ui_fill(a->ren, (SDL_FRect){ ox + 3 * COL_S * z, oy + (INV_Y0 + (ty + 4) * COL_S) * z,
                                         18 * COL_S * z, 20 * COL_S * z }, 0x08187bff);
        }
        col_piece(a, TEX_UI, have ? 132 : 164, 4, 24, 24, 0, INV_Y0, 0, ty);
        if (!have) continue;
        int t = inv_type(a, k);
        if (t >= 0 && t < 78)
            col_piece(a, TEX_SUB, part_icon_u(t), part_icon_v(t), 16, 16, 0, INV_Y0, 4, ty + 8);
        if (n > 9) n = 9;
        /* the count: "0n" glyphs sit on rows 3..7 of their 8 px cells; they go
           inside the tab's dark notch (texels 12..22 x 1..7) */
        col_piece(a, TEX_UI, (float)(8 * n), 3, 8, 5, 0, INV_Y0, 12.5f, ty + 2.15f);
        if (sel) {
            /* the red frame (not in the UI textures): texels 3..21 x 7..24,
               a texel and a half wide */
            float x0 = 3.4f * COL_S, y0 = INV_Y0 + (ty + 7.4f) * COL_S;
            float w = 17.5f * COL_S, h = 16.3f * COL_S, b = 1.4f;
            uint32_t red = 0xe33e39ff;
            ui_fill(a->ren, (SDL_FRect){ ox + x0 * z, oy + y0 * z, w * z, b * z }, red);
            ui_fill(a->ren, (SDL_FRect){ ox + x0 * z, oy + (y0 + h - b) * z, w * z, b * z }, red);
            ui_fill(a->ren, (SDL_FRect){ ox + x0 * z, oy + y0 * z, b * z, h * z }, red);
            ui_fill(a->ren, (SDL_FRect){ ox + (x0 + w - b) * z, oy + y0 * z, b * z, h * z }, red);
        }
    }
    /* the camera button: one tree, the trees or the girl for the mode;
       red while pressed with the pointer still on it */
    {
        float mx = (a->ui.mx - ox) / z, my = (a->ui.my - oy) / z;
        bool red = g_play.camHeld && in_box(mx, my, CAM_BTN_X, CAM_BTN_Y, CAM_BTN_W, CAM_BTN_H);
        col_piece(a, TEX_UI, red ? 208 : 176, (float)(152 + 32 * cam_mode()), 24, 26,
                  CAM_BTN_X, CAM_BTN_Y, 0, 0);
    }
    /* right column: MENU (a plain box while running), the zoom box with
       its knob, and the start / stop box */
    ui_fill(a->ren, (SDL_FRect){ ox + col_right_x() * z, oy + 40 * z, COL_W * z, 168 * z }, 0x5ab5ffff);
    if (g_play.running) col_piece(a, TEX_UI, 176, 288, 24, 22, col_right_x(), 40, 0, 0);   /* plain box (0x462e0b) */
    else {
        /* MENU is red (the piece beside it) while the button is held on it */
        float mx = (a->ui.mx - ox) / z, my = (a->ui.my - oy) / z;
        bool held = a->ui.down[1] && mx >= col_right_x() && mx < frame_w() && my >= 40 && my < ZOOM_BOX_Y0;
        col_piece(a, TEX_UI, held ? 208 : 176, 256, 24, 22, col_right_x(), 40, 0, 0);
    }
    col_piece(a, TEX_UI, 224, 4, 24, 104, col_right_x(), ZOOM_BOX_Y0, 0, 0);
    col_piece(a, TEX_UI, 104, 352, 16, 16, col_right_x(), ZOOM_BOX_Y0, 4, zoom_knob_y(a));
    /* the start / stop button (0x43c94a: Sys_UIObj set 82, 30x30 cells
       with pivot (2, 2), each cell the whole square box) at the column's
       bottom-left corner (width - 24 s, height - 22 s), scaled evenly like
       the other column pieces: idle blue; while the stage runs its
       eight-frame loop (anim 2, 4 ticks a frame); red once cleared */
    {
        int cell = clear_active() ? 1 : g_play.running ? 2 + (int)(SDL_GetTicks() * 60 / 1000 / 4) % 8 : 0;
        SDL_Texture *su = view_tex(a, TEX_SYSUI);
        if (su && cell < g_cellSets[82].count) {
            const SpriteCell *c = &g_cellSets[82].cells[cell];
            SDL_RenderTexture(a->ren, su, &(SDL_FRect){ c->u, c->v, c->w, c->h },
                              &(SDL_FRect){ ox + (col_right_x() - c->ox * COL_S) * z, oy + (ZOOM_BOX_Y1 - c->oy * COL_S) * z,
                                            c->w * COL_S * z, c->h * COL_S * z });
        }
    }
    if (g_play.menu) {
        /* MENU: dim the stage, three buttons (blue, red under the mouse) */
        ui_fill(a->ren, (SDL_FRect){ ox + COL_W * z, oy + 40 * z, (frame_w() - 2 * COL_W) * z, 168 * z }, 0x00000080);
        float mx = (a->ui.mx - ox) / z, my = (a->ui.my - oy) / z;
        for (int i = 0; i < 4; i++) {
            float by = 70 + i * 36;
            bool hot = in_box(mx, my, menu_button_x(), by, 153, 28);
            if (i < 3) {
                draw_ui_piece(a, TEX_UI, 0, (float)((hot ? 232 : 136) + i * 32), 153, 28, menu_button_x(), by);
                continue;
            }
            /* Options: the blank button (the art with its lettering
               covered by the face) and the word in the lettering font */
            game_button(a, (SDL_FRect){ ox + menu_button_x() * z, oy + by * z, 153 * z, 28 * z }, z, hot,
                        a->lang == GD_LANG_JP ? "\xe3\x82\xaa\xe3\x83\x97\xe3\x82\xb7\xe3\x83\xa7\xe3\x83\xb3" : "Options");
        }
    }
}

void draw_hud(App *a)
{
    ui_fill(a->ren, (SDL_FRect){ 0, 0, APP_W, PLAY_TOP }, 0x0c1018ff);
    const char *title = files_stage_title(a, a->stageId);
    char head[200];
    if (a->stageFile[0]) snprintf(head, sizeof head, "PLAY file");
    else snprintf(head, sizeof head, "PLAY %03d%s", a->stageId, a->stageFromOverride ? "*" : "");
    float x = 4;
    x += font_draw(a, x, 3, 0xffd060ff, head) + 8;
    if (title && *title && !a->stageFile[0]) x += font_draw(a, x, 3, 0xffffffff, title) + 8;
    ui_textf(a, APP_W - 250, 3, 0xc0d0e0ff, "step %5u  %s %4.0ffps",
             a->haveSim ? a->sim.steps : 0,
             !g_play.running ? "PLACING" : a->paused ? "PAUSED " : "       ", a->fps);

    float y = PLAY_TOP + 4;
    if (!g_play.running) {
        ui_fill(a->ren, (SDL_FRect){ 4, y - 2, 150, 14.0f + 11.0f * (float)a->stage.ncond }, 0x000000a0);
        ui_text(a, 8, y, 0xffd060ff, "Parts to place:");
        y += 11;
        for (int k = 0; k < a->stage.ncond; k++) {
            int t = inv_type(a, k);
            const char *nm = t >= 0 && t < PART_COUNT ? g_partInfo[t].id : "?";
            ui_textf(a, 8, y, k == g_play.sel ? 0xffffffff : 0x90a0b0ff, "%c%d %-14s x%d",
                     k == g_play.sel ? '>' : ' ', k + 1, nm, inv_left(a, k));
            y += 11;
        }
    } else if (a->haveSim) {
        int mood, energy, st;
        if (sim_game_himawari(&a->sim, &mood, &energy, &st)) {
            ui_fill(a->ren, (SDL_FRect){ 4, y - 2, 230, 13 }, 0x000000a0);
            ui_textf(a, 8, y, 0xe0e8f0ff, "mood %4d  stamina %4d  %s", mood, energy, hima_state_name(st));
        }
        uint32_t cl = sim_game_cleared(&a->sim);
        const char *msg = NULL;
        uint32_t col = 0;
        if (cl) { msg = "STAGE CLEAR!"; col = 0xffe040ff; }
        else if (sim_game_running(&a->sim)) {
            bool alive = false;
            for (int i = 0; i < a->sim.nparts; i++)
                if (a->sim.parts[i].obj.type == PT_HIMAWARI && !a->sim.parts[i].gone) alive = true;
            bool any = false;
            for (int i = 0; i < a->sim.nparts; i++) if (a->sim.parts[i].obj.type == PT_HIMAWARI) any = true;
            if (any && (!alive || sim_game_counter(&a->sim, 5) > 0)) {
                msg = "Himawari can't go on - R to retry";
                col = 0xff8080ff;
            }
        }
        if (msg) {
            float w = ui_text_width(a, msg) * 2;
            SDL_FRect r = { (APP_W - w) / 2 - 8, APP_H / 2.0f - 14, w + 16, 26 };
            ui_fill(a->ren, r, 0x000000c0);
            SDL_SetRenderScale(a->ren, 2, 2);
            ui_text(a, (r.x + 8) / 2, (r.y + 6) / 2, col, msg);
            SDL_SetRenderScale(a->ren, 1, 1);
        }
        if (!sim_game_clear_known(&a->sim) && !a->stageFile[0])
            ui_text(a, 4, APP_H - 22, 0xc08080c0, "(this stage's clear condition is not ported yet)");
    }
    ui_text(a, 4, APP_H - 11, 0x8090a0c0,
            !g_play.running ? "1-6 pick  click place/drag  right-click remove  M flip  L grid  C camera  K coords  G solve  H solution  Enter start"
                       : "R retry  Space pause  N step  wheel zoom  drag pan  C camera  K coords  Esc back");
}

/* K: a readout of stage coordinates, in the same pixels --place takes:
   the mouse, every placed part (its centre and angle in degrees) and,
   while running, Himawari. A debugging aid; the game has nothing like it. */
void draw_coords(App *a)
{
    double wx, wy;
    view_screen_to_world(a, a->ui.mx, a->ui.my, &wx, &wy);
    int lines = 2 + g_play.nplaced;
    float x = a->view.x + 6, y = a->view.y + 6;
    ui_fill(a->ren, (SDL_FRect){ x - 3, y - 2, 290, 11.0f * (float)lines + 4 }, 0x000000b0);
    ui_textf(a, x, y, 0xffffffff, "mouse   %7.2f, %7.2f", wx, wy);
    y += 11;
    for (int i = 0; i < g_play.nplaced; i++, y += 11) {
        const StageObj *o = &g_play.placed[i];
        const char *nm = o->type < PART_COUNT ? g_partInfo[o->type].id : "?";
        ui_textf(a, x, y, i == g_play.cur ? 0xffd060ff : 0xc0d0e0ff, "%-7.7s %7.2f, %7.2f  %5.1f deg",
                 nm, o->x / 4096.0, o->y / 4096.0, o->angle * 360.0 / 65536.0);
    }
    double hx, hy;
    if (a->haveSim && sim_hima_pos(&a->sim, &hx, &hy))
        ui_textf(a, x, y, 0x90ff90ff, "girl    %7.2f, %7.2f  step %u", hx, hy, a->sim.steps);
}
