/*
 * play_place.c - putting parts down while the stage stands still.
 *
 * Parts snap to the game's 4 px locking grid (exe 0x43fcaa). The selected
 * placed part gets the game's round buttons (Sys_UIObj): rotate left and
 * right beside it (one step = 0x1000 = 22.5 degrees), delete above it and
 * flip below it. Which of these a part has comes from its descriptor
 * (part_can_rotate / part_can_flip, exe 0x43be00): candy, rice balls and
 * magnets can't be turned or flipped, a fan can only be flipped. A rotate
 * or flip button is greyed out when that change would clip into something.
 * A placement that would overlap another part or leave the stage is refused
 * with the red X over a see-through copy of the part.
 */
#include "play_internal.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* the part buttons, in the order they are tested */
enum { BTN_LEFT, BTN_RIGHT, BTN_DELETE, BTN_FLIP, BTN_COUNT };

static bool change_fits(App *a, int button);

/* the game's round part buttons (Sys_UIObj row 0, 20x20, pivot 10,10:
   rotate left 0, rotate right 60, flip 120, delete 180; +20 pressed,
   +40 red/hover): left and right of the selected part at its middle,
   delete above it and flip below it, as in 0x43c0f0 */
static float ui_scale(const App *a) { return uses_pc_frame(a) ? frame_zoom() : 2.0f; }

bool part_button_pos(App *a, int k, float *cx, float *cy)
{
    if (g_play.cur < 0 || g_play.cur >= g_play.nplaced || !a->haveSim) return false;
    double x0, y0, x1, y1;
    if (!sim_part_bounds(&a->sim, a->stage.nobj + g_play.cur, &x0, &y0, &x1, &y1)) {
        x0 = x1 = sim_raw_to_px(g_play.placed[g_play.cur].x);
        y0 = y1 = sim_raw_to_px(g_play.placed[g_play.cur].y);
    }
    float sx0, sy0, sx1, sy1, s = ui_scale(a);
    view_world_to_screen(a, x0, y0, &sx0, &sy0);
    view_world_to_screen(a, x1, y1, &sx1, &sy1);
    float mx = (sx0 + sx1) / 2, my = (sy0 + sy1) / 2;
    if (k == BTN_LEFT) { *cx = sx0 - 14 * s; *cy = my; }
    else if (k == BTN_RIGHT) { *cx = sx1 + 14 * s; *cy = my; }
    else if (k == BTN_DELETE) { *cx = mx; *cy = sy0 - 16 * s; }
    else { *cx = mx; *cy = sy1 + 16 * s; }
    return true;
}

/* Does the selected part have this button at all? */
static bool button_shown(int k)
{
    if (g_play.cur < 0 || g_play.cur >= g_play.nplaced) return false;
    int type = (int)g_play.placed[g_play.cur].type;
    if (k == BTN_LEFT || k == BTN_RIGHT) return part_can_rotate(type);
    if (k == BTN_FLIP) return part_can_flip(type);
    return true;
}

/* The selected part as it would be after pressing a rotate or flip button. */
static StageObj changed_part(StageObj o, int k)
{
    if (k == BTN_LEFT) o.angle = (uint16_t)(o.angle - ROT_STEP);   /* y grows downwards: */
    if (k == BTN_RIGHT) o.angle = (uint16_t)(o.angle + ROT_STEP);  /* smaller = anticlockwise */
    if (k == BTN_FLIP) o.flags ^= 1u;
    return o;
}

static bool in_circle(float x, float y, float cx, float cy, float r)
{
    return (x - cx) * (x - cx) + (y - cy) * (y - cy) <= r * r;
}

static int part_button_at(App *a, float x, float y)
{
    for (int k = 0; k < BTN_COUNT; k++) {
        float cx, cy;
        if (button_shown(k) && part_button_pos(a, k, &cx, &cy) && in_circle(x, y, cx, cy, 10 * ui_scale(a))) return k;
    }
    return -1;
}

/* Would placed part k be refused if it were o? The game's own test
   (placement.c): o's placement shapes against those of every other object,
   the stage's own objects and Himawari included. The see-through copy of a
   refused part does not count. */
static bool spot_blocked(App *a, int k, const StageObj *o)
{
    StageObj *all = malloc(sizeof(StageObj) * (size_t)(a->stage.nobj + g_play.nplaced + 1));
    if (!all) return false;
    int n = 0;
    for (int i = 0; i < a->stage.nobj; i++) all[n++] = a->stage.objs[i];
    for (int i = 0; i < g_play.nplaced; i++)
        if (i != k && i != g_play.ghost) all[n++] = g_play.placed[i];
    all[n++] = *o;
    bool blocked = place_blocked(all, n, n - 1);
    free(all);
    return blocked;
}

/* the placed part k is where the game would refuse it */
static bool placement_illegal(App *a, int k)
{
    if (k < 0 || k >= g_play.nplaced) return false;
    return spot_blocked(a, k, &g_play.placed[k]);
}

static void remove_placed(App *a, int k)
{
    memmove(&g_play.placed[k], &g_play.placed[k + 1], sizeof(StageObj) * (size_t)(g_play.nplaced - k - 1));
    g_play.nplaced--;
    if (g_play.cur == k) g_play.cur = -1;
    else if (g_play.cur > k) g_play.cur--;
    if (g_play.drag == k) g_play.drag = -1;
    else if (g_play.drag > k) g_play.drag--;
    if (g_play.ghost == k) g_play.ghost = -1;
    else if (g_play.ghost > k) g_play.ghost--;
    play_rebuild(a);
}

/* take away the see-through copy of a refused part */
void ghost_clear(App *a)
{
    g_play.badT = 0;
    if (g_play.ghost >= 0 && g_play.ghost < g_play.nplaced) remove_placed(a, g_play.ghost);
    g_play.ghost = -1;
}

/* a placement was refused: flash the red X over a see-through copy of the
   part where it would have gone (placing mode never steps the world, so
   the copy only shows; it is taken away before anything else happens) */
static void refuse_placement(App *a, const StageObj *o)
{
    ghost_clear(a);
    g_play.badT = 30;
    g_play.badX = sim_raw_to_px(o->x);
    g_play.badY = sim_raw_to_px(o->y);
    if (g_play.nplaced < MAX_PLACED) {
        g_play.placed[g_play.nplaced] = *o;
        g_play.ghost = g_play.nplaced++;
        play_rebuild(a);
    }
}

/* placing: left click on a part button rotates / deletes the selected part,
   on a placed part picks it up (drag; it snaps to the grid and goes back if
   dropped where it overlaps something), elsewhere puts the selected
   inventory part down unless it would overlap; right click takes a placed
   part back */
bool placing_click(App *a)
{
    Ui *ui = &a->ui;
    if (g_play.running || ui->consumed) { g_play.drag = -1; return false; }
    if (ui->pressed[1] || ui->pressed[3]) ghost_clear(a);
    double wx, wy;
    view_screen_to_world(a, ui->mx, ui->my, &wx, &wy);
    if (g_play.drag >= 0) {
        StageObj *o = &g_play.placed[g_play.drag];
        int32_t x = sim_px_to_raw(wx - g_play.dragDx), y = sim_px_to_raw(wy - g_play.dragDy);
        part_snap((int)o->type, &x, &y);
        part_clamp((int)o->type, &x, &y);
        if (x != o->x || y != o->y) {
            o->x = x; o->y = y;
            play_rebuild(a);
            /* exe 0x43fd6a: every legal spot the drag passes through is
               remembered (the copy at 0x4b19bc); an illegal one only gets
               the red X (flag 0x10) */
            if (!placement_illegal(a, g_play.drag)) { g_play.dragOX = x; g_play.dragOY = y; }
        }
        if (!ui->down[1]) {
            /* exe 0x43f913: dropped on an illegal spot, the part goes back
               to the last legal spot it passed through - the nearest free
               place along the way it was dragged */
            if (placement_illegal(a, g_play.drag)) {
                o->x = g_play.dragOX; o->y = g_play.dragOY;
                play_rebuild(a);
            }
            g_play.drag = -1;
        }
        return true;
    }
    if (!ui_in(ui, a->view)) return false;
    if (ui->pressed[1]) {
        int k = part_button_at(a, ui->mx, ui->my);
        if (k == BTN_DELETE) { remove_placed(a, g_play.cur); sfx_play(SE_PART_REMOVE); return true; }
        if (k >= 0) { play_change_part(a, k); return true; }
    }
    int hit = -1;
    if ((ui->pressed[1] || ui->pressed[3]) && a->haveSim) {
        int any = sim_part_at(&a->sim, sim_px_to_raw(wx), sim_px_to_raw(wy), 8);
        int h = any - a->stage.nobj;
        if (h >= 0 && h < g_play.nplaced) hit = h;
        /* a click on a part shows its name and description in the ticker;
           the stage's own parts only when no inventory part is in hand */
        if (ui->pressed[1] && any < 0) ticker_show_part(-1);   /* empty ground: the stage's text again */
        else if (ui->pressed[1] && hit >= 0) ticker_show_part((int)g_play.placed[hit].type);
        else if (ui->pressed[1] && any >= 0 && any < a->stage.nobj &&
                 (g_play.sel < 0 || inv_left(a, g_play.sel) <= 0)) {
            ticker_show_part((int)a->stage.objs[any].type);
            return true;
        }
    }
    if (ui->pressed[1] && hit >= 0) {
        g_play.cur = g_play.drag = hit;
        g_play.dragDx = wx - sim_raw_to_px(g_play.placed[hit].x);
        g_play.dragDy = wy - sim_raw_to_px(g_play.placed[hit].y);
        g_play.dragOX = g_play.placed[hit].x;
        g_play.dragOY = g_play.placed[hit].y;
        sfx_play(SE_PART_GRAB);
        return true;
    }
    if (ui->pressed[1] && g_play.sel >= 0 && g_play.sel < a->stage.ncond && inv_left(a, g_play.sel) > 0 &&
        g_play.nplaced < MAX_PLACED) {
        int t = inv_type(a, g_play.sel);
        StageObj o;
        memset(&o, 0, sizeof o);
        o.type = (uint32_t)t;
        o.x = sim_px_to_raw(wx);
        o.y = sim_px_to_raw(wy);
        /* spawn record 0x441780: angle offset and size from the descriptor */
        o.angle = (uint16_t)g_partInfo[t].desc[7];
        o.param = g_partInfo[t].desc[8];
        o.flags = 0;   /* a new part comes unflipped; the flip button turns it */
        /* the snap adds a per-part offset (up to ~8 px) after rounding to
           the grid; take it off first so the part's centre lands under the
           pointer (the exe snaps the pointer plus a grab offset, 0x4b19b0) */
        part_snap_centred(t, &o.x, &o.y);
        part_clamp(t, &o.x, &o.y);
        int prevCur = g_play.cur;
        g_play.cur = g_play.nplaced;
        g_play.placed[g_play.nplaced++] = o;
        play_rebuild(a);
        if (placement_illegal(a, g_play.cur)) {
            g_play.nplaced--;
            g_play.cur = prevCur;
            play_rebuild(a);
            refuse_placement(a, &o);
            ticker_show_part(-1);   /* nothing new was put down: the stage's own text */
            return true;
        }
        sfx_play(SE_PART_GRAB);
        if (inv_left(a, g_play.sel) == 0) {
            /* this slot is used up: on to the next one with parts, or none */
            g_play.sel = -1;
            for (int k = 0; k < a->stage.ncond; k++) if (inv_left(a, k) > 0) { g_play.sel = k; break; }
        }
        return true;
    }
    if (ui->pressed[3] && hit >= 0) { remove_placed(a, hit); sfx_play(SE_PART_REMOVE); return true; }
    if (ui->pressed[1]) g_play.cur = -1;      /* click on empty space: deselect */
    return false;
}

/* the locking grid: faint lines every 4 px (when they are at least 6 screen
   px apart), stronger every 16 px */
static void draw_grid(App *a)
{
    SDL_Renderer *r = a->ren;
    double x0, y0, x1, y1;
    view_screen_to_world(a, a->view.x, a->view.y, &x0, &y0);
    view_screen_to_world(a, a->view.x + a->view.w, a->view.y + a->view.h, &x1, &y1);
    bool fine = GRID_PX * a->cam.zoom >= 6;
    SDL_SetRenderDrawBlendMode(r, SDL_BLENDMODE_BLEND);
    for (int pass = 0; pass < 2; pass++) {
        int step = pass == 0 ? GRID_PX : GRID_PX * 4;
        if (pass == 0 && !fine) continue;
        if (pass == 0) SDL_SetRenderDrawColor(r, 255, 255, 255, 28);
        else SDL_SetRenderDrawColor(r, 255, 255, 255, 64);
        for (long gx = (long)floor(x0 / step) * step; gx <= x1; gx += step) {
            if (pass == 0 && gx % (GRID_PX * 4) == 0) continue;
            float sx, sy;
            view_world_to_screen(a, (double)gx, 0, &sx, &sy);
            SDL_RenderLine(r, sx, a->view.y, sx, a->view.y + a->view.h);
        }
        for (long gy = (long)floor(y0 / step) * step; gy <= y1; gy += step) {
            if (pass == 0 && gy % (GRID_PX * 4) == 0) continue;
            float sx, sy;
            view_world_to_screen(a, 0, (double)gy, &sx, &sy);
            SDL_RenderLine(r, a->view.x, sy, a->view.x + a->view.w, sy);
        }
    }
    /* the cell the cursor's part would lock to */
    Ui *ui = &a->ui;
    if (g_play.drag < 0 && ui_in(ui, a->view) && g_play.sel >= 0 && g_play.sel < a->stage.ncond && inv_left(a, g_play.sel) > 0) {
        double wx, wy;
        view_screen_to_world(a, ui->mx, ui->my, &wx, &wy);
        int32_t x = sim_px_to_raw(wx), y = sim_px_to_raw(wy);
        part_snap_centred(inv_type(a, g_play.sel), &x, &y);
        float sx, sy;
        view_world_to_screen(a, sim_raw_to_px(x), sim_raw_to_px(y), &sx, &sy);
        SDL_SetRenderDrawColor(r, 255, 220, 80, 200);
        SDL_RenderLine(r, sx - 6, sy, sx + 6, sy);
        SDL_RenderLine(r, sx, sy - 6, sx, sy + 6);
    }
}


static void draw_uiobj(App *a, float sx, float sy, float w, float h, float cx, float cy, float s)
{
    SDL_Texture *t = view_tex(a, 36);   /* Sys_UIObj */
    if (!t) return;
    SDL_RenderTexture(a->ren, t, &(SDL_FRect){ sx, sy, w, h },
                      &(SDL_FRect){ cx - w / 2 * s, cy - h / 2 * s, w * s, h * s });
}

/* Would the selected part fit after pressing rotate left, rotate right or
   flip? (0x43be00 tries each and greys out the ones that would not.) */
static bool change_fits(App *a, int button)
{
    if (button == BTN_DELETE) return true;
    if (!button_shown(button) || g_play.cur < 0 || g_play.cur >= g_play.nplaced) return false;
    StageObj o = changed_part(g_play.placed[g_play.cur], button);
    return !spot_blocked(a, g_play.cur, &o);
}

/* Press rotate left, rotate right or flip on the selected part (also the
   M key for flip). Greyed out or missing buttons do nothing; a change that
   still ends up overlapping is undone with the red X. */
void play_change_part(App *a, int button)
{
    if (g_play.running || g_play.cur < 0 || g_play.cur >= g_play.nplaced) return;
    if (button == BTN_DELETE || !button_shown(button) || !change_fits(a, button)) return;
    StageObj old = g_play.placed[g_play.cur];
    g_play.placed[g_play.cur] = changed_part(old, button);
    play_rebuild(a);
    if (placement_illegal(a, g_play.cur)) {
        StageObj bad = g_play.placed[g_play.cur];
        g_play.placed[g_play.cur] = old;
        play_rebuild(a);
        refuse_placement(a, &bad);
    } else sfx_play(SE_PART_TURN);   /* the same sound for turn and flip */
}

void play_flip_selected(App *a) { play_change_part(a, BTN_FLIP); }

void draw_placing(App *a)
{
    if (a->gridOn) draw_grid(a);
    float s = ui_scale(a);
    Ui *ui = &a->ui;
    if (g_play.cur >= 0 && g_play.cur < g_play.nplaced && a->haveSim) {
        if (g_play.drag < 0) {
            static const float base[BTN_COUNT] = { 0, 60, 180, 120 };
            int hot = part_button_at(a, ui->mx, ui->my);
            for (int k = 0; k < BTN_COUNT; k++) {
                float cx, cy;
                if (!button_shown(k) || !part_button_pos(a, k, &cx, &cy)) continue;
                /* a turn or flip that would clip into something: greyed out */
                bool blocked = !change_fits(a, k);
                float sx = base[k] + (!blocked && hot == k ? (ui->down[1] ? 20 : 40) : 0);
                SDL_Texture *t = view_tex(a, 36);
                if (blocked && t) { SDL_SetTextureColorModFloat(t, 0.55f, 0.55f, 0.6f); SDL_SetTextureAlphaModFloat(t, 0.7f); }
                draw_uiobj(a, sx, 0, 20, 20, cx, cy, s);
                if (blocked && t) { SDL_SetTextureColorModFloat(t, 1, 1, 1); SDL_SetTextureAlphaModFloat(t, 1); }
            }
        }
        /* dragged where it can't go: the red cross over it */
        if (g_play.drag >= 0 && placement_illegal(a, g_play.drag)) {
            double x0, y0, x1, y1;
            if (sim_part_bounds(&a->sim, a->stage.nobj + g_play.drag, &x0, &y0, &x1, &y1)) {
                float sx, sy;
                view_world_to_screen(a, (x0 + x1) / 2, (y0 + y1) / 2, &sx, &sy);
                draw_uiobj(a, 180, 20, 30, 30, sx, sy, s);
            }
        }
    }
    if (g_play.badT > 0) {
        if (--g_play.badT == 0) ghost_clear(a);
        float sx, sy;
        view_world_to_screen(a, g_play.badX, g_play.badY, &sx, &sy);
        draw_uiobj(a, 180, 20, 30, 30, sx, sy, s);
    }
}
