/*
 * title.c - the LukPlus logo and the title screen, as the exe's scenes
 * 0x431cc0 (logo) and 0x434ef0 (title); the port's own progress save.
 *
 * Logo (init 0x431cc0, update 0x431d90, draw 0x431ea0): LukPlusLogo, the
 * 256x192 piece with its pivot (128, 96) at the screen's centre, scaled by
 * screen width / 254. Fade in from black (16 frames), hold 60 frames, fade
 * out, then the title.
 *
 * Title (init 0x434ef0, update 0x435070, draw 0x4355f0, BGM 0):
 *  - BgMain_bg000 (0, 40, 464x344), pivot (232, 344) at (W/2, H), scaled by
 *    W / 344; then BgMain_Ti000 (the logo, 256x208), pivot (128, 104) at the
 *    screen's centre, unscaled.
 *  - Buttons (0x459470): BgSub_Ti_000 pieces of 20x4 tiles, Start /
 *    Continue / Stage Select / Options at tile rows 0 / 4 / 8 / 12, red
 *    under the pointer 16 rows lower. Tile x = (W/2 - 128) / 8 + 8. With no
 *    progress (0x440f00 <= 1 and save +2 still 0x80) only Start shows, at
 *    tile row 16; otherwise Start, Continue, Stage Select at rows 12, 16, 20.
 *    The PC title has no Options button (the art is left from the DS); the
 *    port adds it under the others, packing the four 31 px apart so the
 *    copyright line stays clear.
 *  - A click plays SE 1; 20 frames later the music fades over 15 frames and
 *    the screen fades to black (16 frames), then: Start = stage 1 (with its
 *    cutscene), Continue = the saved stage, Stage Select = the stage list.
 *
 * Save (exe 0x4b4a3c): +0 the stage to continue (written when a stage
 * starts, 0x430830), +4 a bit per cleared stage. The port keeps the same two
 * things in coropata.cfg (continue_stage, cleared).
 */
#include "app.h"
#include "play_internal.h"

#include <string.h>

#define TEX_STAGE_BG 52     /* BgMain_bg000 */
#define TEX_BUTTONS 50      /* BgSub_Ti_000 */
#define TEX_LOGO 98         /* BgMain_Ti000 */
#define TEX_LUKPLUS 101     /* LukPlusLogo */

#define FADE_FRAMES 16
#define LOGO_HOLD 60
#define LEAVE_AT 20         /* frames from the click to the fade-out */

enum { B_START, B_CONTINUE, B_SELECT, B_OPTIONS, NBUTTONS };

static struct {
    int state;              /* logo: 0 fade in, 1 hold, 2 fade out; title: 0 fade in, 1 choose, 2 leaving */
    int t;
    float bright;           /* 0 normal .. 1 black */
    float fadeTo, fadeStep;
    double acc;
    int choice;
    int focus;              /* keyboard choice, -1 none */
} T;

/* ------------------------------------------------------------ progress */

static bool progress(const App *a)
{
    if (a->contStage > 1) return true;
    for (int i = 2; i < 256; i++)
        if (a->cleared[i >> 3] & (1 << (i & 7))) return true;
    return false;
}

void app_note_stage_start(App *a)
{
    if (a->stageFile[0] || a->playFromEditor || a->stageId <= 0) return;
    if (a->contStage != a->stageId) { a->contStage = a->stageId; files_save_config(a); }
}

bool app_stage_cleared(const App *a, int id)
{
    return id > 0 && id < 256 && (a->cleared[id >> 3] & (1 << (id & 7)));
}

void app_note_stage_clear(App *a)
{
    int id = a->stageId;
    if (a->stageFile[0] || a->playFromEditor || id <= 0 || id >= 256) return;
    a->cleared[id >> 3] |= (uint8_t)(1 << (id & 7));
    files_save_config(a);
}

/* ------------------------------------------------------------ helpers */

static void fade(float to) { T.fadeTo = to; T.fadeStep = 1.0f / FADE_FRAMES; }
static bool fading(void) { return T.bright != T.fadeTo; }

static void fade_tick(void)
{
    if (T.bright < T.fadeTo) { T.bright += T.fadeStep; if (T.bright > T.fadeTo) T.bright = T.fadeTo; }
    else if (T.bright > T.fadeTo) { T.bright -= T.fadeStep; if (T.bright < T.fadeTo) T.bright = T.fadeTo; }
}

static void draw_fade(App *a)
{
    if (T.bright > 0)
        ui_fill(a->ren, (SDL_FRect){ 0, 0, APP_W, APP_H }, (uint32_t)(T.bright * 255 + 0.5f));
}

/* draw a texture piece with its pivot at frame point (x, y), scaled */
static void piece(App *a, int tex, float u, float v, float w, float h, float px, float py, float x, float y, float s)
{
    SDL_Texture *t = view_tex(a, tex);
    if (!t) return;
    float z = frame_zoom();
    SDL_RenderTexture(a->ren, t, &(SDL_FRect){ u, v, w, h },
                      &(SDL_FRect){ frame_x0() + (x - px * s) * z, frame_y0() + (y - py * s) * z, w * s * z, h * s * z });
}

/* 30 Hz ticks */
static int ticks(double dt)
{
    T.acc += dt;
    int n = 0;
    while (T.acc >= 1.0 / 30 && n < 4) { T.acc -= 1.0 / 30; n++; }
    if (T.acc > 1.0 / 30) T.acc = 1.0 / 30;
    return n;
}

/* ------------------------------------------------------------ logo */

void splash_enter(App *a)
{
    memset(&T, 0, sizeof T);
    T.bright = 1;
    fade(0);
    music_stop();
    app_set_screen(a, SCR_SPLASH);
}

static void title_go(App *a);

void splash_frame(App *a, double dt)
{
    bool skip = a->ui.pressed[1];
    for (int n = ticks(dt); n > 0; n--) {
        fade_tick();
        switch (T.state) {
        case 0: if (!fading()) { T.state = 1; T.t = 0; } break;
        case 1: if (++T.t >= LOGO_HOLD || skip) { T.state = 2; fade(1); } break;
        case 2: if (!fading()) { title_go(a); return; } break;
        }
    }
    if (skip && T.state < 2) { T.state = 2; fade(1); }
    ui_fill(a->ren, (SDL_FRect){ 0, 0, APP_W, APP_H }, 0xffffffff);
    float w = frame_w();
    piece(a, TEX_LUKPLUS, 0, 0, 256, 192, 128, 96, w / 2, FRAME_H / 2.0f, w / 254.0f);
    draw_fade(a);
}

void splash_key(App *a, SDL_Keycode k)
{
    (void)k;
    if (T.state < 2) { T.state = 2; fade(1); }
    (void)a;
}

/* ------------------------------------------------------------ title */

static int nbuttons(const App *a, int *ids)
{
    int n = 0;
    ids[n++] = B_START;
    if (progress(a)) { ids[n++] = B_CONTINUE; ids[n++] = B_SELECT; }
    ids[n++] = B_OPTIONS;
    return n;
}

static SDL_FRect button_box(const App *a, int slot, int n)
{
    int w2 = (int)frame_w() / 2;
    float x = (float)((w2 - 128) / 8 + 8) * 8;
    float y;
    if (n == 2) y = (float)(16 + 4 * slot) * 8;    /* Start at the exe's row 16, Options under it */
    else y = 74.0f + 31.0f * slot;                   /* exe rows 12 / 16 / 20, packed to fit Options */
    (void)a;
    return (SDL_FRect){ x, y, 160, 32 };
}

static int button_at(App *a, int *ids, int n)
{
    float z = frame_zoom();
    float mx = (a->ui.mx - frame_x0()) / z, my = (a->ui.my - frame_y0()) / z;
    for (int i = 0; i < n; i++) {
        SDL_FRect r = button_box(a, i, n);
        /* the pill's rounded ends: inside 2..159 across, the full 32 rows */
        if (mx >= r.x + 2 && mx < r.x + r.w && my >= r.y && my < r.y + r.h) return i;
    }
    return -1;
}

static void title_go(App *a)
{
    memset(&T, 0, sizeof T);
    T.bright = 1;
    T.focus = -1;
    fade(0);
    app_set_screen(a, SCR_TITLE);
    music_play(MUSIC_TITLE);
}

void title_enter(App *a) { title_go(a); }

static void choose(App *a, int id)
{
    sfx_play(SE_DECIDE);
    if (id == B_OPTIONS) { options_show(a); return; }
    T.choice = id;
    T.state = 2;
    T.t = 0;
}

static void leave(App *a)
{
    switch (T.choice) {
    case B_START:
        a->noDemo = false;
        if (app_open_stage(a, 1)) { app_start_stage(a); return; }
        break;
    case B_CONTINUE:
        a->noDemo = false;
        if (app_open_stage(a, a->contStage > 0 ? a->contStage : 1)) { app_start_stage(a); return; }
        break;
    default:
        stagesel_enter(a);
        return;
    }
    app_set_screen(a, SCR_SELECT);
}

void title_frame(App *a, double dt)
{
    int ids[NBUTTONS], n = nbuttons(a, ids);
    int hot = T.state == 1 ? button_at(a, ids, n) : -1;
    if (hot >= 0) T.focus = -1;
    if (T.state == 1 && hot >= 0 && a->ui.pressed[1]) choose(a, ids[hot]);
    for (int k = ticks(dt); k > 0; k--) {
        fade_tick();
        if (T.state == 0 && !fading()) T.state = 1;
        else if (T.state == 2) {
            if (++T.t == LEAVE_AT) { music_fade_out(15); fade(1); }
            if (T.t > LEAVE_AT && !fading()) { leave(a); return; }
        }
    }

    ui_fill(a->ren, (SDL_FRect){ 0, 0, APP_W, APP_H }, 0x000000ff);
    float w = frame_w();
    piece(a, TEX_STAGE_BG, 0, 40, 464, 344, 232, 344, w / 2, FRAME_H, w / 344.0f);
    piece(a, TEX_LOGO, 0, 0, 256, 208, 128, 104, w / 2, FRAME_H / 2.0f, 1);
    int lit = hot >= 0 ? hot : T.focus;
    for (int i = 0; i < n; i++) {
        SDL_FRect r = button_box(a, i, n);
        bool red = i == lit || (T.state == 2 && ids[i] == T.choice);
        piece(a, TEX_BUTTONS, 0, (float)((ids[i] * 4 + (red ? 16 : 0)) * 8), 160, 32, 0, 0, r.x, r.y, 1);
    }
    draw_fade(a);
}

void title_key(App *a, SDL_Keycode k)
{
    int ids[NBUTTONS], n = nbuttons(a, ids);
    if (T.state != 1) return;
    switch (k) {
    case SDLK_UP: T.focus = T.focus <= 0 ? n - 1 : T.focus - 1; break;
    case SDLK_DOWN: case SDLK_TAB: T.focus = T.focus < 0 || T.focus >= n - 1 ? 0 : T.focus + 1; break;
    case SDLK_RETURN: case SDLK_KP_ENTER: case SDLK_SPACE:
        if (T.focus >= 0) choose(a, ids[T.focus]);
        else choose(a, B_START);
        break;
    case SDLK_L:   /* the port's stage list, straight away */
        app_set_screen(a, SCR_SELECT);
        break;
    default: break;
    }
}
