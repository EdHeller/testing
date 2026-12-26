/*
 * editor.c - stage editor: palette, placement, selection, drag/rotate,
 * per-object parameters, stage size / clear conditions, undo/redo,
 * save in the original stagedataNNN.dat format, test play.
 */
#include "app.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define TOP_H 14
#define BOT_H 14
#define PAL_W 132
#define INS_W 176
#define PAL_ROW_H 10

/* ------------------------------------------------------------------ */
/* helpers                                                             */
/* ------------------------------------------------------------------ */

static const char *part_name(uint32_t type)
{
    if (type >= PART_COUNT) return "(unknown)";
    const char *n = g_partInfo[type].name_en;
    return n && *n ? n : g_partInfo[type].id ? g_partInfo[type].id : "?";
}

static void rebuild(App *a)
{
    if (a->haveSim) sim_set_stage(&a->sim, &a->stage);
    else a->haveSim = sim_init(&a->sim, &a->stage);
}

static void layout(App *a)
{
    if (a->ed.showPanels) a->view = (SDL_FRect){ PAL_W, TOP_H, APP_W - PAL_W - INS_W, APP_H - TOP_H - BOT_H };
    else a->view = (SDL_FRect){ 0, TOP_H, APP_W, APP_H - TOP_H - BOT_H };
}

static void stage_drop(Stage *s) { free(s->objs); s->objs = NULL; s->nobj = 0; }

void editor_reset_history(App *a)
{
    Editor *e = &a->ed;
    for (int i = 0; i < e->nundo; i++) stage_drop(&e->undo[i]);
    for (int i = 0; i < e->nredo; i++) stage_drop(&e->redo[i]);
    e->nundo = e->nredo = 0;
    e->dirty = false;
    e->sel = -1;
    e->placeType = -1;
    e->dragging = false;
    e->panning = false;
    if (a->stageId > 0) e->saveAsId = a->stageId;
    else if (e->saveAsId <= 0) e->saveAsId = STAGE_LAST_SHIPPED + 1;
}

static void push_undo(App *a)
{
    Editor *e = &a->ed;
    if (e->nundo == UNDO_MAX) {
        stage_drop(&e->undo[0]);
        memmove(&e->undo[0], &e->undo[1], sizeof(Stage) * (UNDO_MAX - 1));
        e->nundo--;
    }
    if (sim_stage_copy(&e->undo[e->nundo], &a->stage)) e->nundo++;
    for (int i = 0; i < e->nredo; i++) stage_drop(&e->redo[i]);
    e->nredo = 0;
    e->dirty = true;
}

static void changed(App *a)
{
    a->ed.dirty = true;
    if (a->ed.sel >= a->stage.nobj) a->ed.sel = -1;
    rebuild(a);
}

static void undo(App *a)
{
    Editor *e = &a->ed;
    if (e->nundo == 0) { app_status(a, "Nothing to undo"); return; }
    if (e->nredo < UNDO_MAX) { e->redo[e->nredo++] = a->stage; }
    else stage_drop(&a->stage);
    a->stage = e->undo[--e->nundo];
    changed(a);
    app_status(a, "Undo (%d left)", e->nundo);
}

static void redo(App *a)
{
    Editor *e = &a->ed;
    if (e->nredo == 0) { app_status(a, "Nothing to redo"); return; }
    if (e->nundo < UNDO_MAX) { e->undo[e->nundo++] = a->stage; }
    else stage_drop(&a->stage);
    a->stage = e->redo[--e->nredo];
    changed(a);
    app_status(a, "Redo");
}

static int32_t snap_raw(App *a, double px)
{
    if (a->ed.snap && a->ed.grid > 0) px = floor(px / a->ed.grid + 0.5) * a->ed.grid;
    else px = floor(px + 0.5);
    return sim_px_to_raw(px);
}

static void place_part(App *a, int type, double wx, double wy)
{
    push_undo(a);
    StageObj o;
    memset(&o, 0, sizeof o);
    o.type = (uint32_t)type;
    o.x = snap_raw(a, wx);
    o.y = snap_raw(a, wy);
    o.angle = 0;
    o.flags = 2;            /* every shipped object has bit 1 set */
    o.param = (uint32_t)g_partInfo[type].defaultParam;
    o.param2 = 0;
    int idx = stage_add_obj(&a->stage, &o);
    a->ed.sel = idx;
    changed(a);
    app_status(a, "Placed %s", part_name((uint32_t)type));
}

static void delete_sel(App *a)
{
    if (a->ed.sel < 0 || a->ed.sel >= a->stage.nobj) return;
    push_undo(a);
    stage_remove_obj(&a->stage, a->ed.sel);
    a->ed.sel = -1;
    changed(a);
    app_status(a, "Deleted");
}

static void duplicate_sel(App *a)
{
    if (a->ed.sel < 0 || a->ed.sel >= a->stage.nobj) return;
    push_undo(a);
    StageObj o = a->stage.objs[a->ed.sel];
    int step = a->ed.snap && a->ed.grid > 0 ? a->ed.grid : 8;
    o.x += step * 4096 * 2;
    o.y -= step * 4096;
    a->ed.sel = stage_add_obj(&a->stage, &o);
    changed(a);
    app_status(a, "Duplicated");
}

static void reorder_sel(App *a, bool toFront)
{
    int s = a->ed.sel;
    if (s < 0 || s >= a->stage.nobj) return;
    int d = toFront ? a->stage.nobj - 1 : 0;
    if (s == d) return;
    push_undo(a);
    StageObj o = a->stage.objs[s];
    if (toFront) memmove(&a->stage.objs[s], &a->stage.objs[s + 1], sizeof(StageObj) * (size_t)(d - s));
    else memmove(&a->stage.objs[1], &a->stage.objs[0], sizeof(StageObj) * (size_t)s);
    a->stage.objs[d] = o;
    a->ed.sel = d;
    changed(a);
}

static void rotate_sel(App *a, int delta)
{
    if (a->ed.sel < 0 || a->ed.sel >= a->stage.nobj) return;
    push_undo(a);
    StageObj *o = &a->stage.objs[a->ed.sel];
    o->angle = (uint16_t)(o->angle + delta);
    changed(a);
}

static void nudge_sel(App *a, int dx, int dy)
{
    if (a->ed.sel < 0 || a->ed.sel >= a->stage.nobj) return;
    push_undo(a);
    StageObj *o = &a->stage.objs[a->ed.sel];
    o->x += dx * 4096;
    o->y += dy * 4096;
    changed(a);
}

static void save(App *a, int asId)
{
    char path[1100];
    bool ok;
    if (asId <= 0 && a->stageFile[0]) {
        snprintf(path, sizeof path, "%s", a->stageFile);
        ok = files_save_stage_file(path, &a->stage);
    } else {
        int id = asId > 0 ? asId : a->stageId;
        if (id <= 0) id = a->ed.saveAsId;
        ok = files_save_override(a, id, &a->stage, path, sizeof path);
        if (ok) {
            a->stageId = id;
            a->stageFromOverride = true;
            a->stageFile[0] = 0;
            a->ed.saveAsId = id;
        }
    }
    if (ok) { a->ed.dirty = false; app_status(a, "Saved %s", path); }
    else app_status(a, "SAVE FAILED: %s", path);
}

static void revert(App *a)
{
    Stage st;
    bool fromOv = false;
    bool ok = a->stageFile[0] ? files_load_stage_file(a->stageFile, &st)
                              : files_load_stage(a, a->stageId, a->useOverrides, &st, &fromOv);
    if (!ok) { app_status(a, "Revert failed"); return; }
    push_undo(a);
    stage_free(&a->stage);
    a->stage = st;
    a->stageFromOverride = fromOv;
    a->ed.sel = -1;
    changed(a);
    a->ed.dirty = false;
    app_status(a, "Reverted to the saved stage");
}

static void revert_original(App *a)
{
    if (a->stageId <= 0 || a->stageId > STAGE_LAST_SHIPPED) { app_status(a, "Not a shipped stage"); return; }
    Stage st;
    if (!files_load_stage(a, a->stageId, false, &st, NULL)) { app_status(a, "Load failed"); return; }
    push_undo(a);
    stage_free(&a->stage);
    a->stage = st;
    a->ed.sel = -1;
    changed(a);
    app_status(a, "Loaded the original stage %03d (save to replace your edit)", a->stageId);
}

void editor_new_stage(App *a)
{
    Stage st;
    memset(&st, 0, sizeof st);
    /* Use stage 1's header words as the template so unknown info words
       keep the shipped values. */
    Stage tmpl;
    if (files_load_stage(a, 1, false, &tmpl, NULL)) {
        st.ninfo = tmpl.ninfo;
        memcpy(st.info, tmpl.info, sizeof st.info);
        stage_free(&tmpl);
    } else {
        st.ninfo = 2;
    }
    st.info[0] = 1000;
    st.info[1] = 600;
    st.ncond = 0;
    st.nobj = 0;
    st.objs = NULL;
    StageObj ground = { PT_ASPHALT, 240 * 4096, 336 * 4096, 0, 2, 160, 0 };
    StageObj hima = { PT_HIMAWARI, 200 * 4096, 320 * 4096, 0, 2, 0, 0 };
    stage_add_obj(&st, &ground);
    stage_add_obj(&st, &hima);

    if (a->haveStage) stage_free(&a->stage);
    a->stage = st;
    a->haveStage = true;
    a->stageFile[0] = 0;
    a->stageFromOverride = false;
    /* first free custom id */
    int id = STAGE_LAST_SHIPPED + 1;
    while (id < STAGE_ID_MAX && files_have_override(a, id)) id++;
    a->stageId = id;
    editor_reset_history(a);
    a->ed.saveAsId = id;
    a->ed.dirty = true;
    app_set_screen(a, SCR_EDIT);
    app_status(a, "New stage %03d (Ctrl+S saves it)", id);
}

void editor_enter(App *a)
{
    a->ed.showPanels = a->ed.showPanels || a->frame == 0 ? true : a->ed.showPanels;
    if (a->ed.grid <= 0) { a->ed.grid = 4; a->ed.snap = true; }
    layout(a);
    rebuild(a);
    if (a->ed.sel >= a->stage.nobj) a->ed.sel = -1;
    a->ed.dragging = false;
    a->ed.panning = false;
    if (a->cam.zoom <= 0) view_fit(a);
}

/* ------------------------------------------------------------------ */
/* input                                                               */
/* ------------------------------------------------------------------ */

static void leave_to_menu(App *a)
{
    if (a->ed.dirty && a->ed.escArmed <= 0) {
        a->ed.escArmed = 180;
        app_status(a, "Unsaved changes! Press Esc again to discard, Ctrl+S to save.");
        return;
    }
    a->ed.escArmed = 0;
    app_set_screen(a, SCR_SELECT);
}

void editor_key(App *a, SDL_Keycode k, SDL_Keymod mod)
{
    Editor *e = &a->ed;
    bool ctrl = (mod & (SDL_KMOD_CTRL | SDL_KMOD_GUI)) != 0;
    bool shift = (mod & SDL_KMOD_SHIFT) != 0;
    int rot = shift ? 0x100 : (ctrl ? 0x2000 : 0x800);
    int nud = shift ? 8 : 1;
    switch (k) {
    case SDLK_ESCAPE:
        if (e->placeType >= 0) { e->placeType = -1; return; }
        if (e->sel >= 0) { e->sel = -1; return; }
        leave_to_menu(a);
        return;
    case SDLK_F5: case SDLK_SPACE:
        play_enter(a, true);
        return;
    case SDLK_S:
        if (ctrl) save(a, shift ? e->saveAsId : 0);
        return;
    case SDLK_Z:
        if (ctrl) { if (shift) redo(a); else undo(a); }
        return;
    case SDLK_Y:
        if (ctrl) redo(a);
        return;
    case SDLK_D:
        if (ctrl) duplicate_sel(a);
        return;
    case SDLK_DELETE: case SDLK_BACKSPACE: case SDLK_X:
        delete_sel(a);
        return;
    case SDLK_Q: rotate_sel(a, -rot); return;
    case SDLK_E: rotate_sel(a, rot); return;
    case SDLK_G: e->snap = !e->snap; app_status(a, "Snap %s (%d px)", e->snap ? "on" : "off", e->grid); return;
    case SDLK_LEFTBRACKET: if (e->grid > 1) e->grid /= 2; app_status(a, "Grid %d px", e->grid); return;
    case SDLK_RIGHTBRACKET: if (e->grid < 64) e->grid *= 2; app_status(a, "Grid %d px", e->grid); return;
    case SDLK_HOME: case SDLK_F: view_fit(a); return;
    case SDLK_TAB: e->showPanels = !e->showPanels; layout(a); return;
    case SDLK_PAGEUP: reorder_sel(a, true); return;
    case SDLK_PAGEDOWN: reorder_sel(a, false); return;
    case SDLK_EQUALS: case SDLK_KP_PLUS: view_zoom_at(a, a->view.x + a->view.w / 2, a->view.y + a->view.h / 2, 1.25); return;
    case SDLK_MINUS: case SDLK_KP_MINUS: view_zoom_at(a, a->view.x + a->view.w / 2, a->view.y + a->view.h / 2, 0.8); return;
    case SDLK_LEFT: case SDLK_RIGHT: case SDLK_UP: case SDLK_DOWN: {
        int dx = k == SDLK_LEFT ? -1 : k == SDLK_RIGHT ? 1 : 0;
        int dy = k == SDLK_UP ? -1 : k == SDLK_DOWN ? 1 : 0;
        if (e->sel >= 0) nudge_sel(a, dx * nud, dy * nud);
        else { a->cam.cx += dx * 32 / a->cam.zoom; a->cam.cy += dy * 32 / a->cam.zoom; }
        return;
    }
    default:
        return;
    }
}

static void viewport_mouse(App *a)
{
    Ui *ui = &a->ui;
    Editor *e = &a->ed;
    double wx, wy;
    view_screen_to_world(a, ui->mx, ui->my, &wx, &wy);
    bool inView = ui_in(ui, a->view);

    e->hoverPart = -1;
    if (inView && a->haveSim && !e->dragging)
        e->hoverPart = sim_part_at(&a->sim, sim_px_to_raw(wx), sim_px_to_raw(wy), 6 / a->cam.zoom + 2);

    if (inView && ui->wheel != 0 && !ui->consumed) {
        view_zoom_at(a, ui->mx, ui->my, pow(1.15, ui->wheel));
        ui->wheel = 0;
    }

    /* pan with right / middle drag */
    static float lastX, lastY;
    static bool rightMoved;
    if ((ui->pressed[2] || ui->pressed[3]) && inView && !ui->consumed) {
        e->panning = true; rightMoved = false;
        lastX = ui->mx; lastY = ui->my;
    }
    if (e->panning) {
        if (ui->down[2] || ui->down[3] || ui->down[1]) {
            float dx = ui->mx - lastX, dy = ui->my - lastY;
            if (dx != 0 || dy != 0) rightMoved = true;
            a->cam.cx -= dx / a->cam.zoom;
            a->cam.cy -= dy / a->cam.zoom;
            lastX = ui->mx; lastY = ui->my;
        } else {
            e->panning = false;
        }
    }
    if (ui->released[3] && !rightMoved && inView) {
        if (e->placeType >= 0) e->placeType = -1;
        else e->sel = -1;
    }

    if (ui->pressed[1] && inView && !ui->consumed) {
        ui->consumed = true;
        if (e->placeType >= 0) {
            int t = e->placeType;
            place_part(a, t, wx, wy);
            if (!(SDL_GetModState() & SDL_KMOD_SHIFT)) e->placeType = -1;
            return;
        }
        int hit = a->haveSim ? sim_part_at(&a->sim, sim_px_to_raw(wx), sim_px_to_raw(wy), 6 / a->cam.zoom + 2) : -1;
        if (hit >= 0) {
            e->sel = hit;
            e->dragging = true;
            e->dragMoved = false;
            e->dragOffX = a->stage.objs[hit].x / 4096.0 - wx;
            e->dragOffY = a->stage.objs[hit].y / 4096.0 - wy;
        } else {
            e->sel = -1;
            e->panning = true; rightMoved = true;
            lastX = ui->mx; lastY = ui->my;
        }
    }
    if (e->dragging) {
        if (!ui->down[1]) {
            e->dragging = false;
        } else if (e->sel >= 0 && e->sel < a->stage.nobj) {
            int32_t nx = snap_raw(a, wx + e->dragOffX);
            int32_t ny = snap_raw(a, wy + e->dragOffY);
            StageObj *o = &a->stage.objs[e->sel];
            if (nx != o->x || ny != o->y) {
                if (!e->dragMoved) { push_undo(a); e->dragMoved = true; o = &a->stage.objs[e->sel]; }
                o->x = nx; o->y = ny;
                changed(a);
            }
        }
    }
}

/* ------------------------------------------------------------------ */
/* panels                                                              */
/* ------------------------------------------------------------------ */

static void palette(App *a)
{
    Ui *ui = &a->ui;
    Editor *e = &a->ed;
    SDL_FRect panel = { 0, TOP_H, PAL_W, APP_H - TOP_H - BOT_H };
    ui_fill(a->ren, panel, 0x18202cff);
    ui_text(a, 4, TOP_H + 3, 0xffd060ff, "PARTS");
    ui_text(a, 52, TOP_H + 3, 0x8090a0ff, "click+place");
    float y0 = TOP_H + 14;
    int rows = (int)((panel.y + panel.h - y0) / PAL_ROW_H);
    if (ui_in(ui, panel) && ui->wheel != 0) {
        e->paletteScroll -= (int)(ui->wheel * 3);
        ui->wheel = 0;
    }
    if (e->paletteScroll > PART_COUNT - rows) e->paletteScroll = PART_COUNT - rows;
    if (e->paletteScroll < 0) e->paletteScroll = 0;
    for (int r = 0; r < rows; r++) {
        int t = e->paletteScroll + r;
        if (t >= PART_COUNT) break;
        SDL_FRect rr = { 0, y0 + r * PAL_ROW_H, PAL_W - 6, PAL_ROW_H };
        bool over = ui_in(ui, rr);
        if (t == e->placeType) ui_fill(a->ren, rr, 0x4a6a30ff);
        else if (over) ui_fill(a->ren, rr, 0x283850ff);
        if (over && ui->pressed[1] && !ui->consumed) {
            ui->consumed = true;
            e->placeType = e->placeType == t ? -1 : t;
            if (e->placeType >= 0) app_status(a, "Click in the stage to place %s (Shift: keep placing, right-click: stop)", part_name((uint32_t)t));
        }
        SDL_FRect sw = { 2, rr.y + 2, 6, 6 };
        ui_fill(a->ren, sw, view_part_color(t));
        char buf[64];
        snprintf(buf, sizeof buf, "%2d %s", t, part_name((uint32_t)t));
        buf[15] = 0;   /* fits the panel */
        ui_text(a, 11, rr.y + 1, 0xe0e0e0ff, buf);
    }
    /* scrollbar */
    float th = panel.h - 14;
    SDL_FRect bar = { PAL_W - 5, y0 + th * e->paletteScroll / PART_COUNT, 4, th * rows / PART_COUNT };
    ui_fill(a->ren, bar, 0x5070a0ff);
}

enum {
    ID_W = 100, ID_H, ID_COND = 110,  /* 110..129 */
    ID_X = 140, ID_Y, ID_ANG, ID_FLAGS, ID_P2, ID_PLO, ID_PHI, ID_PRAW, ID_TYPE,
    ID_SAVEAS = 160, ID_GRID,
    ID_BTN = 200
};

static void inspector(App *a)
{
    Editor *e = &a->ed;
    Stage *st = &a->stage;
    float x = APP_W - INS_W, y = TOP_H;
    SDL_FRect panel = { x, y, INS_W, APP_H - TOP_H - BOT_H };
    ui_fill(a->ren, panel, 0x18202cff);
    x += 5; y += 3;

    /* --- stage --- */
    const char *title = files_stage_title(a, a->stageId);
    ui_textf(a, x, y, 0xffd060ff, "STAGE %03d%s%s", a->stageId, e->dirty ? " *" : "",
             a->stageFile[0] ? " (file)" : a->stageFromOverride ? " (edited)" : "");
    y += 12;
    if (title && *title) {
        char t[64];
        snprintf(t, sizeof t, "%s", title);
        ui_text(a, x, y, 0xc0c8d8ff, t);
        y += 13;
    }
    if (st->ninfo < 2) st->ninfo = 2;
    /* the header's two words: Himawari's starting mood and energy (0..1500) */
    ui_text(a, x, y + 3, 0xa0b0c0ff, "Md");
    int32_t w = st->info[0], h = st->info[1];
    if (ui_int_field(a, ID_W, (SDL_FRect){ x + 16, y, 44, 13 }, &w, 0, 1500, 50)) { push_undo(a); st->info[0] = w; changed(a); }
    ui_text(a, x + 64, y + 3, 0xa0b0c0ff, "En");
    if (ui_int_field(a, ID_H, (SDL_FRect){ x + 80, y, 44, 13 }, &h, 0, 1500, 50)) { push_undo(a); st->info[1] = h; changed(a); }
    y += 17;
    ui_text(a, x, y, 0xa0b0c0ff, "Clear conds (val,flag)");
    y += 11;
    for (int i = 0; i < st->ncond; i++) {
        int32_t v = (int32_t)st->cond[i].value, f = (int32_t)st->cond[i].flag;
        ui_textf(a, x, y + 3, 0x8090a0ff, "%d", i + 1);
        if (ui_int_field(a, ID_COND + i * 2, (SDL_FRect){ x + 10, y, 64, 13 }, &v, -0x7fffffff, 0x7fffffff, 1)) { push_undo(a); st->cond[i].value = (uint32_t)v; changed(a); }
        if (ui_int_field(a, ID_COND + i * 2 + 1, (SDL_FRect){ x + 78, y, 36, 13 }, &f, 0, 255, 1)) { push_undo(a); st->cond[i].flag = (uint32_t)f; changed(a); }
        if (ui_button(a, ID_BTN + 40 + i, (SDL_FRect){ x + 118, y, 14, 13 }, "x")) {
            push_undo(a);
            memmove(&st->cond[i], &st->cond[i + 1], sizeof(StageCond) * (size_t)(st->ncond - i - 1));
            st->ncond--;
            changed(a);
            break;
        }
        y += 15;
    }
    if (st->ncond < STAGE_MAX_COND && ui_button(a, ID_BTN + 50, (SDL_FRect){ x, y, 70, 13 }, "+ cond")) {
        push_undo(a);
        st->cond[st->ncond].value = 0;
        st->cond[st->ncond].flag = 0;
        st->ncond++;
        changed(a);
    }
    y += 18;

    /* --- selection --- */
    ui_fill(a->ren, (SDL_FRect){ x - 5, y, INS_W, 1 }, 0x40506aff);
    y += 4;
    if (e->sel >= 0 && e->sel < st->nobj) {
        StageObj *o = &st->objs[e->sel];
        ui_textf(a, x, y, 0xffffffff, "#%d %s", e->sel, part_name(o->type));
        y += 13;
        int32_t type = (int32_t)o->type;
        ui_text(a, x, y + 3, 0xa0b0c0ff, "type");
        if (ui_int_field(a, ID_TYPE, (SDL_FRect){ x + 40, y, 40, 13 }, &type, 0, PART_COUNT - 1, 1)) {
            push_undo(a); o = &st->objs[e->sel]; o->type = (uint32_t)type; changed(a);
        }
        y += 16;
        int32_t px = (int32_t)lround(o->x / 4096.0), py = (int32_t)lround(o->y / 4096.0);
        ui_text(a, x, y + 3, 0xa0b0c0ff, "x");
        if (ui_int_field(a, ID_X, (SDL_FRect){ x + 10, y, 56, 13 }, &px, -4096, 8192, 1)) {
            push_undo(a); o = &st->objs[e->sel]; o->x = px * 4096; changed(a);
        }
        ui_text(a, x + 72, y + 3, 0xa0b0c0ff, "y");
        if (ui_int_field(a, ID_Y, (SDL_FRect){ x + 82, y, 56, 13 }, &py, -4096, 8192, 1)) {
            push_undo(a); o = &st->objs[e->sel]; o->y = py * 4096; changed(a);
        }
        y += 16;
        int32_t ang = o->angle;
        ui_text(a, x, y + 3, 0xa0b0c0ff, "ang");
        if (ui_int_field(a, ID_ANG, (SDL_FRect){ x + 30, y, 56, 13 }, &ang, 0, 65535, 0x400)) {
            push_undo(a); o = &st->objs[e->sel]; o->angle = (uint16_t)ang; changed(a);
        }
        ui_textf(a, x + 92, y + 3, 0xc0c8d8ff, "%.2f deg", st->objs[e->sel].angle * 360.0 / 65536.0);
        y += 16;
        o = &st->objs[e->sel];

        PartParamKind kind = o->type < PART_COUNT ? g_partInfo[o->type].paramKind : PARAM_NONE;
        const char *lo = "lo", *hi = "hi";
        if (kind == PARAM_LENGTH) { lo = "len"; hi = "dy"; }
        else if (kind == PARAM_WH) { lo = "w"; hi = "h"; }
        else if (kind == PARAM_STRING) { lo = "str"; hi = "hi"; }
        int32_t plo = (int16_t)(o->param & 0xffff), phi = (int16_t)(o->param >> 16);
        ui_text(a, x, y + 3, kind ? 0xffd060ff : 0xa0b0c0ff, lo);
        if (ui_int_field(a, ID_PLO, (SDL_FRect){ x + 26, y, 50, 13 }, &plo, -32768, 32767, 8)) {
            push_undo(a); o = &st->objs[e->sel];
            o->param = (o->param & 0xffff0000u) | ((uint32_t)plo & 0xffffu); changed(a);
        }
        ui_text(a, x + 82, y + 3, kind ? 0xffd060ff : 0xa0b0c0ff, hi);
        if (ui_int_field(a, ID_PHI, (SDL_FRect){ x + 106, y, 50, 13 }, &phi, -32768, 32767, kind == PARAM_WH ? 8 : 1)) {
            push_undo(a); o = &st->objs[e->sel];
            o->param = (o->param & 0xffffu) | ((uint32_t)phi << 16); changed(a);
        }
        y += 16;
        o = &st->objs[e->sel];
        uint32_t praw = o->param, flags = o->flags;
        ui_text(a, x, y + 3, 0xa0b0c0ff, "param");
        if (ui_hex_field(a, ID_PRAW, (SDL_FRect){ x + 44, y, 88, 13 }, &praw)) {
            push_undo(a); o = &st->objs[e->sel]; o->param = praw; changed(a);
        }
        y += 16;
        o = &st->objs[e->sel];
        ui_text(a, x, y + 3, 0xa0b0c0ff, "flags");
        if (ui_hex_field(a, ID_FLAGS, (SDL_FRect){ x + 44, y, 52, 13 }, &flags)) {
            push_undo(a); o = &st->objs[e->sel]; o->flags = flags; changed(a);
        }
        int32_t p2 = (int32_t)(st->objs[e->sel].param2 & 0xff);
        ui_text(a, x + 100, y + 3, 0xa0b0c0ff, "p2");
        if (ui_int_field(a, ID_P2, (SDL_FRect){ x + 120, y, 36, 13 }, &p2, 0, 255, 1)) {
            push_undo(a); o = &st->objs[e->sel]; o->param2 = (uint32_t)p2; changed(a);
        }
        y += 18;
        if (ui_button(a, ID_BTN + 1, (SDL_FRect){ x, y, 52, 14 }, "Delete")) { delete_sel(a); return; }
        if (ui_button(a, ID_BTN + 2, (SDL_FRect){ x + 56, y, 52, 14 }, "Dup")) duplicate_sel(a);
        if (ui_button(a, ID_BTN + 3, (SDL_FRect){ x + 112, y, 22, 14 }, "Q")) rotate_sel(a, -0x800);
        if (ui_button(a, ID_BTN + 4, (SDL_FRect){ x + 138, y, 22, 14 }, "E")) rotate_sel(a, 0x800);
        y += 17;
        if (ui_button(a, ID_BTN + 5, (SDL_FRect){ x, y, 78, 14 }, "To front")) reorder_sel(a, true);
        if (ui_button(a, ID_BTN + 6, (SDL_FRect){ x + 82, y, 78, 14 }, "To back")) reorder_sel(a, false);
        y += 17;
    } else {
        ui_text(a, x, y, 0x8090a0ff, "No selection.");
        y += 12;
        ui_text(a, x, y, 0x8090a0ff, "Click: select part");
        y += 10;
        ui_text(a, x, y, 0x8090a0ff, "Drag: move, Q/E: rot");
        y += 12;
        ui_textf(a, x, y, 0x8090a0ff, "%d objects", st->nobj);
        y += 12;
    }

    /* --- actions (bottom) --- */
    float by = APP_H - BOT_H - 4 - 17 * 5;
    ui_fill(a->ren, (SDL_FRect){ x - 5, by - 4, INS_W, 1 }, 0x40506aff);
    if (ui_button(a, ID_BTN + 10, (SDL_FRect){ x, by, 78, 14 }, "Play [F5]")) { play_enter(a, true); return; }
    if (ui_button(a, ID_BTN + 11, (SDL_FRect){ x + 82, by, 78, 14 }, "Fit [F]")) view_fit(a);
    by += 17;
    if (ui_button(a, ID_BTN + 12, (SDL_FRect){ x, by, 78, 14 }, "Undo")) undo(a);
    if (ui_button(a, ID_BTN + 13, (SDL_FRect){ x + 82, by, 78, 14 }, "Redo")) redo(a);
    by += 17;
    if (ui_button(a, ID_BTN + 14, (SDL_FRect){ x, by, 78, 14 }, "Save ^S")) save(a, 0);
    ui_text(a, x + 84, by + 3, 0xa0b0c0ff, "as");
    int32_t sid = e->saveAsId;
    if (ui_int_field(a, ID_SAVEAS, (SDL_FRect){ x + 102, by, 32, 14 }, &sid, 1, STAGE_ID_MAX, 1)) e->saveAsId = sid;
    if (ui_button(a, ID_BTN + 15, (SDL_FRect){ x + 138, by, 22, 14 }, "ok")) save(a, e->saveAsId);
    by += 17;
    if (ui_button(a, ID_BTN + 16, (SDL_FRect){ x, by, 78, 14 }, "Revert")) revert(a);
    if (ui_button(a, ID_BTN + 17, (SDL_FRect){ x + 82, by, 78, 14 }, "Original")) revert_original(a);
    by += 17;
    ui_toggle(a, ID_BTN + 18, (SDL_FRect){ x, by, 60, 14 }, "snap", &e->snap);
    int32_t g = e->grid;
    if (ui_int_field(a, ID_GRID, (SDL_FRect){ x + 62, by, 30, 14 }, &g, 1, 64, 1)) e->grid = g;
    if (ui_button(a, ID_BTN + 19, (SDL_FRect){ x + 100, by, 60, 14 }, "Menu")) leave_to_menu(a);
}

/* ------------------------------------------------------------------ */

void editor_frame(App *a)
{
    Editor *e = &a->ed;
    layout(a);
    if (e->escArmed > 0) e->escArmed--;

    /* panels take mouse input before the viewport */
    if (e->showPanels) {
        SDL_FRect pal = { 0, TOP_H, PAL_W, APP_H - TOP_H - BOT_H };
        SDL_FRect ins = { APP_W - INS_W, TOP_H, INS_W, APP_H - TOP_H - BOT_H };
        /* draw world first so panels overlay it */
        view_draw_world(a, true);
        if (e->hoverPart >= 0 && e->hoverPart != e->sel) view_draw_part_outline(a, e->hoverPart, 0x80c0ffff);
        if (e->sel >= 0) view_draw_part_outline(a, e->sel, 0xffff60ff);
        palette(a);
        inspector(a);
        (void)pal; (void)ins;
        if (a->screen != SCR_EDIT) return;
    } else {
        view_draw_world(a, true);
        if (e->hoverPart >= 0 && e->hoverPart != e->sel) view_draw_part_outline(a, e->hoverPart, 0x80c0ffff);
        if (e->sel >= 0) view_draw_part_outline(a, e->sel, 0xffff60ff);
    }
    viewport_mouse(a);
    if (a->screen != SCR_EDIT) return;

    /* placement ghost */
    if (e->placeType >= 0 && ui_in(&a->ui, a->view)) {
        double wx, wy;
        view_screen_to_world(a, a->ui.mx, a->ui.my, &wx, &wy);
        float sx, sy;
        view_world_to_screen(a, sim_raw_to_px(snap_raw(a, wx)), sim_raw_to_px(snap_raw(a, wy)), &sx, &sy);
        ui_color(a->ren, 0xffffffff);
        SDL_RenderLine(a->ren, sx - 6, sy, sx + 6, sy);
        SDL_RenderLine(a->ren, sx, sy - 6, sx, sy + 6);
        ui_text(a, sx + 6, sy + 4, 0xffffa0ff, part_name((uint32_t)e->placeType));
    }

    /* HUD */
    ui_fill(a->ren, (SDL_FRect){ 0, 0, APP_W, TOP_H }, 0x0c1018ff);
    double mx, my;
    view_screen_to_world(a, a->ui.mx, a->ui.my, &mx, &my);
    ui_textf(a, 4, 3, 0xffffffff, "EDIT %03d  objs %d  zoom %.2f  %s%dpx  (%.0f,%.0f)", a->stageId, a->stage.nobj,
             a->cam.zoom, e->snap ? "snap " : "free ", e->grid, mx, my);
    ui_textf(a, APP_W - 64, 3, 0x8090a0ff, "%5.1f fps", a->fps);
    if (e->hoverPart >= 0 && e->hoverPart < a->stage.nobj && !e->dragging) {
        const StageObj *o = &a->stage.objs[e->hoverPart];
        ui_textf(a, a->view.x + 4, a->view.y + 4, 0x80c0ffff, "#%d %s", e->hoverPart, part_name(o->type));
    }
}
