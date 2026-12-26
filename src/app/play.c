/*
 * play.c - playing a stage the way the game does (docs/GAMEPLAY_NOTES.md):
 *
 *   placing  the stage is shown still; the parts of the stage's inventory
 *            (its condition block: up to 6 {part type, count}) are put down
 *            with the mouse (see play_place.c)
 *   running  Enter / the start button builds the world, and every frame
 *            runs the game logic at the game's own 30 Hz (sim_game_*); the
 *            stage clears when its clear condition holds
 *   retry    R goes back to placing with the placed parts kept (exe
 *            0x43ddb0), Backspace removes them all
 *
 * This file: entering and leaving, keys, the inventory counts, rebuilding
 * the world from the stage plus the placed parts, and the per-frame loop.
 */
#include "play_internal.h"
#include "game/game.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void camera_start(App *a);
static void clamp_camera(App *a);
static void cam_mode_apply(App *a);

PlayState g_play;
unsigned g_rebuilds;

static void play_layout(App *a)
{
    if (uses_pc_frame(a)) {
        float z = frame_zoom();
        a->view = (SDL_FRect){ frame_x0() + COL_W * z, frame_y0() + 40 * z, (frame_w() - 2 * COL_W) * z, 168 * z };
    } else {
        a->view = (SDL_FRect){ 0, PLAY_TOP, APP_W, APP_H - PLAY_TOP };
    }
}

int inv_type(const App *a, int k) { return (int)a->stage.cond[k].value; }
static int inv_total(const App *a, int k) { return (int)(a->stage.cond[k].flag & 0xff); }
static int inv_used(int type)
{
    int n = 0;
    for (int i = 0; i < g_play.nplaced; i++) n += i != g_play.ghost && (int)g_play.placed[i].type == type;
    return n;
}
int inv_left(const App *a, int k)
{
    int t = inv_type(a, k);
    if (t < 0 || t >= PART_COUNT) return 0;
    int used = inv_used(t);
    for (int j = 0; j < k; j++) if (inv_type(a, j) == t) used -= inv_total(a, j);
    if (used < 0) used = 0;
    int left = inv_total(a, k) - used;
    return left > 0 ? left : 0;
}

/* stage + placed parts -> sim (still in placing, game logic when running) */
void play_rebuild(App *a)
{
    g_rebuilds++;
    Stage st;
    if (!sim_stage_copy(&st, &a->stage)) return;
    for (int i = 0; i < g_play.nplaced; i++) stage_add_obj(&st, &g_play.placed[i]);
    if (a->haveSim) sim_set_stage(&a->sim, &st);
    else a->haveSim = sim_init(&a->sim, &st);
    stage_free(&st);
    if (a->haveSim && g_play.running) sim_game_start(&a->sim, a->stageFile[0] ? 0 : a->stageId);
    a->acc = 0;
}

void play_start(App *a)
{
    clear_reset();
    ghost_clear(a);
    g_play.running = true;
    g_play.sel = -1;
    ticker_show_part(-1);            /* while it runs: the stage's own text */
    g_play.cur = g_play.drag = g_play.ghost = -1;
    play_rebuild(a);
    a->paused = false;
    app_status(a, "Running - R: retry");
}

/* the stage's music (stage data column 5; 0x431bf0): restart = from the
   top even when it is already playing (Reset Stage, 0x4316f8) */
void play_music(App *a, bool restart)
{
    int track = MUSIC_STAGE_DEFAULT;
    for (int i = 0; a->info && i < a->ninfo; i++)
        if (a->info[i].id == a->stageId) {
            int t = music_track_for_word(a->info[i].bgm);
            if (t >= 0) track = t;
        }
    if (restart) music_restart(track);
    else music_play(track);
}

void play_retry(App *a)
{
    clear_reset();
    g_play.running = false;
    ticker_show_part(-1);            /* the stage's own text again */
    play_music(a, false);            /* back from the clear: the stage's music again */
    play_rebuild(a);
    app_status(a, "Placing parts - Enter: start");
}

void play_enter(App *a, bool fromEditor)
{
    clear_reset();
    if (!a->haveStage) return;
    a->playFromEditor = fromEditor;
    /* a stage opens with its own text in the ticker, no part chosen */
    g_play.tickerPart = -1;
    g_play.tickerT0 = SDL_GetTicks();
    a->paused = false;
    a->stepOnce = false;
    a->acc = 0;
    if (g_play.stageObjs != a->stage.nobj || !fromEditor) g_play.nplaced = 0;
    g_play.stageObjs = a->stage.nobj;
    for (int i = 0; i < a->nprePlace && g_play.nplaced < MAX_PLACED; i++) g_play.placed[g_play.nplaced++] = a->prePlace[i];
    a->nprePlace = 0;
    g_play.sel = -1;
    g_play.cur = g_play.drag = g_play.ghost = -1;
    g_play.menu = g_play.zoomDrag = false;
    g_play.camMode = CAM_NORMAL;
    g_play.camHeld = false;
    g_play.running = false;
    for (int k = 0; k < a->stage.ncond; k++) if (inv_left(a, k) > 0) { g_play.sel = k; break; }
    /* headless screenshots and stages without parts to place start at once */
    if (a->headless || a->stage.ncond == 0) g_play.running = true;
    /* screenshots of the placing screen (testing the grid / bubbles) */
    if (a->headless && getenv("COROPATA_SHOT_PLACING")) { g_play.running = false; g_play.cur = g_play.nplaced - 1; }
    play_rebuild(a);
    bool keepCam = fromEditor && a->cam.zoom > 0;
    play_layout(a);
    if (!keepCam) {
        view_fit(a);
        if (uses_pc_frame(a)) {
            /* as the PC build: slider at 30, the stage's top-left corner at
               the frame's top-left (under the columns and status panel) */
            camera_start(a);
        }
    }
    a->screen = SCR_PLAY;
    a->ui.focus = 0;
    play_music(a, false);
}

void play_leave(App *a)
{
    clear_reset();
    solve_stop();
    if (a->playFromEditor) app_set_screen(a, SCR_EDIT);   /* editor rebuilds the world from its stage */
    else app_set_screen(a, SCR_SELECT);
}

void play_key(App *a, SDL_Keycode k, SDL_Keymod mod)
{
    (void)mod;
    switch (k) {
    case SDLK_ESCAPE: case SDLK_F5:
        if (g_play.menu) { g_play.menu = false; return; }
        play_leave(a);
        return;
    case SDLK_RETURN: case SDLK_KP_ENTER: case SDLK_S:
        if (!g_play.running) play_start(a);
        return;
    case SDLK_SPACE: case SDLK_P:
        if (!g_play.running) { play_start(a); return; }
        a->paused = !a->paused;
        app_status(a, a->paused ? "Paused (N: single step)" : "Running");
        return;
    case SDLK_N: case SDLK_PERIOD:
        if (!g_play.running) play_start(a);
        a->paused = true;
        a->stepOnce = true;
        return;
    case SDLK_R:
        if (g_play.running) play_retry(a);
        else { ghost_clear(a); g_play.running = true; play_retry(a); }
        return;
    case SDLK_BACKSPACE:
        if (!g_play.running) { g_play.nplaced = 0; g_play.ghost = -1; play_rebuild(a); sfx_play(SE_INV_PICK); }
        return;
    case SDLK_C: cam_mode_next(a); return;   /* the camera button */
    case SDLK_M: play_flip_selected(a); return;   /* the flip button */
    case SDLK_G: solve_start(a); return;
    case SDLK_H: if (!solver_busy()) load_solution(a); return;
    case SDLK_1: case SDLK_2: case SDLK_3: case SDLK_4: case SDLK_5: case SDLK_6: {
        int s = (int)(k - SDLK_1);
        if (!g_play.running && s < a->stage.ncond) g_play.sel = s;
        return;
    }
    case SDLK_E:
        if (!a->playFromEditor) { a->playFromEditor = true; play_leave(a); }
        else play_leave(a);
        return;
    case SDLK_D: a->debugDraw = !a->debugDraw; return;
    case SDLK_K: a->showCoords = !a->showCoords; return;
    case SDLK_T: a->texturesOn = !a->texturesOn; return;
    case SDLK_L:
        a->gridOn = !a->gridOn;
        app_status(a, a->gridOn ? "Grid on (L)" : "Grid off (L)");
        return;
    case SDLK_F: case SDLK_HOME: view_fit(a); return;
    case SDLK_EQUALS: case SDLK_KP_PLUS: view_zoom_at(a, APP_W / 2.0f, APP_H / 2.0f, 1.25); return;
    case SDLK_MINUS: case SDLK_KP_MINUS: view_zoom_at(a, APP_W / 2.0f, APP_H / 2.0f, 0.8); return;
    case SDLK_LEFT: a->cam.cx -= 32 / a->cam.zoom; return;
    case SDLK_RIGHT: a->cam.cx += 32 / a->cam.zoom; return;
    case SDLK_UP: a->cam.cy -= 32 / a->cam.zoom; return;
    case SDLK_DOWN: a->cam.cy += 32 / a->cam.zoom; return;
    default: return;
    }
}

static void play_mouse(App *a)
{
    Ui *ui = &a->ui;
    static bool panning;
    static float lx, ly;
    if (clear_click(a)) return;
    if (frame_click(a)) return;
    if (ui_in(ui, a->view) && ui->wheel != 0) {
        if (uses_pc_frame(a)) {
            /* the game's range, smoothly */
            double z = a->cam.zoom * pow(1.15, ui->wheel);
            double lo = zoom_for_slider(a, 0), hi = zoom_for_slider(a, ZOOM_SLIDER_MAX);
            view_zoom_set(a, ui->mx, ui->my, z < lo ? lo : z > hi ? hi : z);
        } else {
            view_zoom_at(a, ui->mx, ui->my, pow(1.15, ui->wheel));
        }
        ui->wheel = 0;
    }
    /* a two-finger pinch zooms about the fingers' midpoint and stops the
       one-finger pan */
    if (ui->pinching) {
        panning = false;
        if (ui->pinch != 1) {
            if (uses_pc_frame(a)) {
                double z = a->cam.zoom * ui->pinch;
                double lo = zoom_for_slider(a, 0), hi = zoom_for_slider(a, ZOOM_SLIDER_MAX);
                view_zoom_set(a, ui->pinchX, ui->pinchY, z < lo ? lo : z > hi ? hi : z);
            } else {
                view_zoom_at(a, ui->pinchX, ui->pinchY, ui->pinch);
            }
        }
        return;
    }
    if (placing_click(a)) return;
    if ((ui->pressed[1] || ui->pressed[2] || ui->pressed[3]) && ui_in(ui, a->view) && !ui->consumed) {
        panning = true;
        lx = ui->mx; ly = ui->my;
    }
    if (panning) {
        if (ui->down[1] || ui->down[2] || ui->down[3]) {
            a->cam.cx -= (ui->mx - lx) / a->cam.zoom;
            a->cam.cy -= (ui->my - ly) / a->cam.zoom;
            lx = ui->mx; ly = ui->my;
        } else {
            panning = false;
        }
    }
}

/* The camera in the PC build's own terms: a scroll offset in game pixels
   (0x4b1968 / 0x4b1964) such that a stage point X sits at game-screen
   x = X * scale - scroll, where game-screen x 0 is the frame's left edge,
   under the left column. */
static void view_in_game_px(App *a, double *x0, double *y0, double *w, double *h)
{
    float fz = frame_zoom();
    *x0 = (a->view.x - frame_x0()) / fz;
    *y0 = (a->view.y - frame_y0()) / fz;
    *w = a->view.w / fz;
    *h = a->view.h / fz;
}

/* scale at which the whole stage just fits the view (slider value 0) */
static double zoom_fit(App *a)
{
    double x0, y0, w, h;
    view_in_game_px(a, &x0, &y0, &w, &h);
    double fx = w / STAGE_W, fy = h / STAGE_H;
    return fx < fy ? fx : fy;
}

double zoom_for_slider(App *a, double value)
{
    if (value < 0) value = 0;
    if (value > ZOOM_SLIDER_MAX) value = ZOOM_SLIDER_MAX;
    return frame_zoom() * (zoom_fit(a) + value / ZOOM_SLIDER_PER_UNIT);
}

double zoom_slider(App *a)
{
    return (a->cam.zoom / frame_zoom() - zoom_fit(a)) * ZOOM_SLIDER_PER_UNIT;
}

static void camera_get_scroll(App *a, double *sx, double *sy)
{
    double x0, y0, w, h, k = a->cam.zoom / frame_zoom();
    view_in_game_px(a, &x0, &y0, &w, &h);
    *sx = a->cam.cx * k - (x0 + w / 2);
    *sy = a->cam.cy * k - (y0 + h / 2);
}

static void camera_set_scroll(App *a, double sx, double sy)
{
    double x0, y0, w, h, k = a->cam.zoom / frame_zoom();
    view_in_game_px(a, &x0, &y0, &w, &h);
    a->cam.cx = (sx + x0 + w / 2) / k;
    a->cam.cy = (sy + y0 + h / 2) / k;
}

/* level start: the slider goes to 30 with the scroll at 0 (0x43b020 ..
   0x43b2dd), then loading the stage aims the camera at Himawari
   (0x43b865): the stage point (her x - (screen width / 2 + 0.5),
   her y - 120.5) goes to the view's top-left corner (0x43b4e0), so she
   shows right of centre, 120 stage px below the view's top, whatever the
   zoom. The scroll is whole game pixels (0x43b641) and clamped. */
#define AIM_HIMAWARI_DY 120.5
static void camera_start(App *a)
{
    a->cam.zoom = zoom_for_slider(a, ZOOM_SLIDER_START);
    camera_set_scroll(a, 0, 0);
    for (int i = 0; i < a->stage.nobj; i++) {
        const StageObj *o = &a->stage.objs[i];
        if (o->type != PT_HIMAWARI) continue;
        double x0, y0, w, h, k = a->cam.zoom / frame_zoom();
        view_in_game_px(a, &x0, &y0, &w, &h);
        double left = o->x / 4096.0 - (frame_w() / 2 + 0.5), top = o->y / 4096.0 - AIM_HIMAWARI_DY;
        camera_set_scroll(a, floor(left * k - x0), floor(top * k - y0));
        break;
    }
    clamp_camera(a);
}

/* 0x440800: the scroll stays within CAMERA_EDGE_SLACK game px of the
   stage's edges; the far limit is applied last, so it wins when the stage
   is smaller than the view */
static void clamp_camera(App *a)
{
    if (!uses_pc_frame(a) || !a->haveStage || a->cam.zoom <= 0) return;
    double x0, y0, w, h, k = a->cam.zoom / frame_zoom(), sx, sy;
    view_in_game_px(a, &x0, &y0, &w, &h);
    camera_get_scroll(a, &sx, &sy);
    double minX = -x0 - CAMERA_EDGE_SLACK, maxX = k * STAGE_W - (x0 + w) + CAMERA_EDGE_SLACK;
    double minY = -y0 - CAMERA_EDGE_SLACK, maxY = k * STAGE_H - (y0 + h) + CAMERA_EDGE_SLACK;
    if (sx < minX) sx = minX;
    if (sy < minY) sy = minY;
    if (sx > maxX) sx = maxX;
    if (sy > maxY) sy = maxY;
    camera_set_scroll(a, sx, sy);
}

/* ---- the camera button's modes (see CAM_* in play_internal.h) ---- */

int cam_mode(void) { return g_play.camMode; }

static void cam_mode_set(App *a, int m)
{
    int *cur = &g_play.camMode;
    if (*cur == m) return;
    if (m == CAM_WHOLE_STAGE) {
        /* keep the normal view to come back to */
        g_play.camSavedZoom = a->cam.zoom;
        g_play.camSavedX = a->cam.cx;
        g_play.camSavedY = a->cam.cy;
        g_play.camSetZoom = -1;
    } else if (*cur == CAM_WHOLE_STAGE && g_play.camSavedZoom > 0) {
        /* back from the whole stage: the old zoom, and for the normal
           view the old place too (following finds its own) */
        a->cam.zoom = g_play.camSavedZoom;
        a->cam.cx = g_play.camSavedX;
        a->cam.cy = g_play.camSavedY;
    }
    *cur = m;
    g_play.followX = g_play.followY = NAN;
}

/* one tap of the camera button (DS 0x2030ba8): normal -> whole stage ->
   follow -> normal */
void cam_mode_next(App *a)
{
    cam_mode_set(a, (cam_mode() + 1) % 3);
}

/* Himawari's position: where the running game has her, else where the
   stage puts her */
static bool hima_pos(App *a, double *x, double *y)
{
    if (g_play.running && a->haveSim && sim_hima_pos(&a->sim, x, y)) return true;
    for (int i = 0; i < a->stage.nobj; i++)
        if (a->stage.objs[i].type == PT_HIMAWARI) {
            *x = a->stage.objs[i].x / 4096.0;
            *y = a->stage.objs[i].y / 4096.0;
            return true;
        }
    return false;
}

/* where Himawari sits in the view while followed (DS 0x202fd78: the
   camera's top-left is her position less 116.5 px across and 120.5 px
   down, on a 232 x 192 view) */
#define FOLLOW_FX (116.5 / 232)
#define FOLLOW_FY (120.5 / 192)

/* each frame, after the player's input: the mode moves the camera */
static void cam_mode_apply(App *a)
{
    if (!uses_pc_frame(a) || !a->haveStage) return;
    int m = cam_mode();
    if (m == CAM_WHOLE_STAGE) {
        /* the player zoomed or scrolled: back to the normal view, from there */
        if (g_play.camSetZoom > 0 && (fabs(a->cam.zoom - g_play.camSetZoom) > 1e-9 ||
                                      fabs(a->cam.cx - g_play.camSetX) > 1e-6 ||
                                      fabs(a->cam.cy - g_play.camSetY) > 1e-6)) {
            g_play.camSavedZoom = 0;
            g_play.camMode = CAM_NORMAL;
            clamp_camera(a);
            return;
        }
        /* the stage fitted and centred */
        a->cam.zoom = zoom_for_slider(a, 0);
        a->cam.cx = STAGE_W / 2.0;
        a->cam.cy = STAGE_H / 2.0;
        g_play.camSetZoom = a->cam.zoom;
        g_play.camSetX = a->cam.cx;
        g_play.camSetY = a->cam.cy;
        return;
    }
    double hx, hy;
    if (m == CAM_FOLLOW && hima_pos(a, &hx, &hy)) {
        /* placing: scrolled by hand (not by zooming) - the normal view
           from there; while she runs she keeps the camera (as the DS) */
        if (!g_play.running && !isnan(g_play.followX) && fabs(a->cam.zoom - g_play.camSetZoom) < 1e-9 &&
            (fabs(a->cam.cx - g_play.followX) > 1e-6 || fabs(a->cam.cy - g_play.followY) > 1e-6)) {
            g_play.camMode = CAM_NORMAL;
            clamp_camera(a);
            return;
        }
        double x0, y0, w, h, k = a->cam.zoom / frame_zoom();
        view_in_game_px(a, &x0, &y0, &w, &h);
        /* her point of the view, in stage px from its centre */
        a->cam.cx = hx + (0.5 - FOLLOW_FX) * w / k;
        a->cam.cy = hy + (0.5 - FOLLOW_FY) * h / k;
        clamp_camera(a);
        g_play.followX = a->cam.cx;
        g_play.followY = a->cam.cy;
        g_play.camSetZoom = a->cam.zoom;
        return;
    }
    clamp_camera(a);
}

void play_frame(App *a, double dt)
{
    play_layout(a);
    if (clear_update(a, dt)) {
        /* cleared: the world stays still under the CLEAR! sequence */
    } else if (a->haveSim && g_play.running) {
        const double tick = 1.0 / SIM_HZ;
        if (!a->paused) {
            a->acc += dt;
            int n = 0;
            while (a->acc >= tick && n < MAX_STEPS_PER_FRAME) {
                sim_step(&a->sim);
                a->acc -= tick;
                n++;
            }
            if (a->acc > tick) a->acc = tick;   /* drop time rather than spiral */
        } else if (a->stepOnce) {
            sim_step(&a->sim);
        }
        a->stepOnce = false;
    }
    /* the sound effects the game logic asked for this frame */
    if (a->haveSim && a->sim.game) {
        Game *g = a->sim.game;
        for (int i = 0; i < g->nsounds; i++) sfx_play(g->sounds[i]);
        g->nsounds = 0;
    }

    static int nframe;
    nframe++;
    const char *ck = a->headless ? getenv("COROPATA_CLICKS") : NULL;
    if (ck && nframe == 2)
        for (int k = 0; k < 4; k++) {
            float cx, cy;
            if (part_button_pos(a, k, &cx, &cy))
                SDL_Log("ctl %d at frame %.1f,%.1f", k, (cx - frame_x0()) / frame_zoom(), (cy - frame_y0()) / frame_zoom());
        }
    /* testing: COROPATA_SHOT_ZOOM=V sets the zoom slider to V on the
       second frame of a headless run (0 = whole stage, as the top of the
       slider) */
    const char *zs = a->headless ? getenv("COROPATA_SHOT_ZOOM") : NULL;
    if (zs && nframe == 2)
        view_zoom_set(a, a->view.x + a->view.w / 2, a->view.y + a->view.h / 2, zoom_for_slider(a, atof(zs)));
    play_mouse(a);
    cam_mode_apply(a);
    /* the part in hand (dragged, or a refused spot's copy) on top, see-through */
    a->liftPart1 = 0;
    a->dimFrom = a->dimTo = a->selPart1 = 0;
    if (!g_play.running) {
        a->dimFrom = a->stage.nobj;
        a->dimTo = a->stage.nobj + g_play.nplaced;
        if (g_play.cur >= 0) a->selPart1 = a->stage.nobj + g_play.cur + 1;
    }
    /* dragged: see-through (0x469510 flag 4: alpha 0x495a38) */
    if (!g_play.running && g_play.drag >= 0) { a->liftPart1 = a->stage.nobj + g_play.drag + 1; a->liftAlpha = 0.67741936f; }
    else if (!g_play.running && g_play.ghost >= 0) { a->liftPart1 = a->stage.nobj + g_play.ghost + 1; a->liftAlpha = 0.5f; }
    view_draw_world(a, false);
    a->liftPart1 = 0;
    a->dimFrom = a->dimTo = a->selPart1 = 0;
    if (!g_play.running) draw_placing(a);
    if (uses_pc_frame(a)) draw_frame(a);
    else draw_hud(a);
    if (a->showCoords) draw_coords(a);
    clear_draw(a);
    solve_poll(a);
    draw_solver(a);
}
