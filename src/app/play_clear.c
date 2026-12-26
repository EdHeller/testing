/*
 * play_clear.c - the stage-clear sequence of the PC build: the game stops,
 * "CLEAR!" pops in letter by letter and keeps bouncing, sparks fly off each
 * letter's first landing, and after two seconds Try Again / Next appear.
 *
 * From coropata.exe's running scene (state at 0x4bc340, switch 0x431027):
 *   state 4  0x4312c9  step the world, then the stage's clear test 0x436af0;
 *                      on a clear -> state 5 (0x431334)
 *   state 5  0x431369  pause the world (0x406590), start the letters
 *                      (0x4319c0) -> state 6
 *   state 6  0x4313ae  count 60 frames, then make the two buttons
 *                      (0x459470) -> state 7
 *   state 7  0x4314a0  Try Again (button 0) -> state 8, Next (1) -> state 9
 *
 * Coordinates are the exe's: 20.12 fixed point screen px, laid out on the
 * DS screen size (256 x 192) the PC build keeps for centring, drawn into
 * the 272 x 208 frame without an offset.
 */
#include "play_internal.h"
#include "game/anim.h"
#include "game/cells.h"

#define CLEAR_SET 90            /* sprite set of the letters C L E A R ! */
#define SPARK_SET 91
#define SCREEN_H 208            /* exe 0x460e30; the width is frame_w() (0x460e20) */            /* 0x4bc988, set at 0x460d72 */
#define BUTTONS_AT 60           /* state 6: frames before the buttons */
/* state 7, 90 frames after the buttons: the after-clear music (0x4314af) */
#define POST_CLEAR_MUSIC_AT (BUTTONS_AT + 90)
#define MAX_SPARKS 64
#define SETTLE_AFTER 3          /* landings before a letter rests (the exe bounces forever) */
#define LFX 4096                 /* 1.0 in 20.12 */

/* exe 0x495574: each letter's x from the screen centre */
static const int32_t kLetterX[6] = { -0x3c000, -0x23000, -0xa000, 0x13000, 0x30000, 0x46000 };

typedef struct {
    int st;                     /* +0x5c: 0 start, 1 waiting, 2 bouncing, 3 at rest */
    int wait;                   /* +0x60: frames left before the jump; later landings so far */
    int32_t x, y, vy;           /* +0x50, +0x54, +0x58 */
    Anim anim;                  /* +0x48 */
} Letter;

typedef struct {
    int32_t x, y, vx, vy;       /* +0x4c, +0x50, +0x54, +0x58 */
    Anim anim;
} Spark;

static struct {
    bool on;
    int t;                      /* frames since the clear */
    Letter l[6];
    Spark s[MAX_SPARKS];
    int ns;
    uint32_t seed;              /* the C library's rand, seeded with 0 at 0x4319d0 */
    double acc;
} C;

static int crand(void)
{
    C.seed = C.seed * 214013u + 2531011u;
    return (int)((C.seed >> 16) & 0x7fff);
}

/* The exe rounds its int -> float -> int conversions with a sign test that
   calls rand() once for the test and again for the value; the value is the
   second call. */
static int crand2(void) { crand(); return crand(); }

/* 0x436180: a spark at (x, y) relative to the letters' origin */
static void spark_new(int32_t x, int32_t y)
{
    if (C.ns >= MAX_SPARKS) return;
    Spark *s = &C.s[C.ns++];
    anim_create(&s->anim, SPARK_SET, crand() % 3 == 0 ? 1 : 0);
    s->x = x + (crand2() % 16 - 8) * LFX;
    s->y = y + (crand2() % 8 - 8) * LFX;
    anim_advance(&s->anim, (crand() % 5) << 13);
    s->vx = (crand2() % 7 - 3) * LFX;
    s->vy = ((2 - crand2() % 14) * LFX) >> 1;
}

/* 0x435940: one letter's frame */
static void letter_tick(int i)
{
    Letter *l = &C.l[i];
    switch (l->st) {
    case 0:
        anim_set(&l->anim, i);
        l->wait = 2 * i;
        l->y = 0;
        l->x = kLetterX[i];
        l->st = 1;
        /* fall through */
    case 1:
        if (l->wait == 0) { l->vy = -0xc000; l->st = 2; }
        else l->wait--;
        break;
    case 2:
        l->y += l->vy;
        l->vy += 0x1333;
        if (l->y > 0) {
            if (l->wait == 0)            /* the first landing throws sparks */
                for (int k = 0; k < 10; k++) spark_new(l->x, l->y);
            if (++l->wait >= SETTLE_AFTER) { l->y = 0; l->vy = 0; l->st = 3; }
            else l->vy = -0x7000;
        }
        break;
    case 3:
        break;
    }
}

/* 0x4364f0 */
static void sparks_tick(void)
{
    int n = 0;
    for (int i = 0; i < C.ns; i++) {
        Spark *s = &C.s[i];
        if (s->y > SCREEN_H * LFX) { anim_free(&s->anim); continue; }
        s->x += s->vx;
        s->y += s->vy;
        s->vy += 0x400;
        anim_advance(&s->anim, 0x2000);
        C.s[n++] = *s;
    }
    C.ns = n;
}

static void clear_tick(void)
{
    C.t++;
    if (C.t == POST_CLEAR_MUSIC_AT) music_play(MUSIC_POST_CLEAR);
    for (int i = 0; i < 6; i++) letter_tick(i);
    sparks_tick();
}

void clear_reset(void)
{
    for (int i = 0; i < 6; i++) anim_free(&C.l[i].anim);
    for (int i = 0; i < C.ns; i++) anim_free(&C.s[i].anim);
    C.on = false;
    C.ns = 0;
}

bool clear_active(void) { return C.on; }

/* state 5: the world stops and the letters start (0x4319c0) */
static void clear_begin(void)
{
    clear_reset();
    music_fade_out(0);   /* state 5 (0x431352): the stage's music stops */
    sfx_play(SE_CLEAR);  /* 0x43135c */
    C.on = true;
    C.t = 0;
    C.seed = 0;
    C.acc = 0;
    for (int i = 0; i < 6; i++) {
        C.l[i].st = 0;
        anim_create(&C.l[i].anim, CLEAR_SET, 0);
    }
}

/* called every frame by play_frame: true while the clear sequence runs (the
   world is not stepped then) */
bool clear_update(App *a, double dt)
{
    if (!C.on) {
        if (!a->haveSim || !g_play.running || !uses_pc_frame(a) || !sim_game_cleared(&a->sim)) return false;
        clear_begin();
        app_note_stage_clear(a);
        remember_solution(a);
    }
    C.acc += dt;
    int n = 0;
    while (C.acc >= 1.0 / 30 && n++ < MAX_STEPS_PER_FRAME) { clear_tick(); C.acc -= 1.0 / 30; }
    if (C.acc > 1.0 / 30) C.acc = 1.0 / 30;
    return true;
}

/* the two buttons (0x459470): Bgmain_UI000 pieces of 11 x 4 tiles, the
   normal look at tile row 7, the one under the pointer at row 12; placed at
   tile ((256/2 - 128) / 8 + 4, 18) and (+ 0x13, 18) */
#define BTN_W 88
#define BTN_H 32
#define BTN_Y 144
/* x from the screen's centre (32 and 152 on a 272 px wide screen) */
static const float kBtnDX[2] = { -104, 16 }, kBtnU[2] = { 0, 96 };

static bool over_button(App *a, int k)
{
    float z = frame_zoom();
    float x = (a->ui.mx - frame_x0()) / z, y = (a->ui.my - frame_y0()) / z;
    return x >= (frame_w() / 2 + kBtnDX[k]) && x < (frame_w() / 2 + kBtnDX[k]) + BTN_W && y >= BTN_Y && y < BTN_Y + BTN_H;
}

/* state 7: Try Again goes back to placing parts, Next opens the next stage
   (with its cutscene first) */
bool clear_click(App *a)
{
    if (!C.on) return false;
    if (!a->ui.pressed[1] || C.t < BUTTONS_AT) return true;
    if (over_button(a, 0) || over_button(a, 1)) sfx_play(SE_DECIDE);   /* 0x4314f4, 0x431534 */
    if (over_button(a, 0)) {
        clear_reset();
        play_retry(a);
    } else if (over_button(a, 1)) {
        clear_reset();
        int next = a->stageId + 1;
        if (a->stageFile[0] || !app_open_stage(a, next)) play_retry(a);
        else app_start_stage(a);
    }
    return true;
}

void clear_draw(App *a)
{
    if (!C.on) return;
    float z = frame_zoom(), ox = frame_x0(), oy = frame_y0();
    /* 0x435ab0 / 0x4363e0: around (W/2, H/2 + 8) */
    float cx = frame_w() / 2, cy = SCREEN_H / 2 + 8;
    for (int i = 0; i < C.ns; i++) {
        const Spark *s = &C.s[i];
        int cell = anim_cell(&s->anim);
        view_draw_cell_screen(a, SPARK_SET, cell, ox + (cx + s->x / (float)LFX) * z,
                              oy + (cy + s->y / (float)LFX) * z, z, false);
    }
    for (int i = 0; i < 6; i++) {
        const Letter *l = &C.l[i];
        if (l->st < 2) continue;
        view_draw_cell_screen(a, CLEAR_SET, anim_cell(&l->anim), ox + (cx + l->x / (float)LFX) * z,
                              oy + (cy + l->y / (float)LFX) * z, z, false);
    }
    if (C.t < BUTTONS_AT) return;
    SDL_Texture *t = view_tex(a, 48);
    if (!t) return;
    for (int k = 0; k < 2; k++) {
        float v = over_button(a, k) ? 96 : 56;
        SDL_RenderTexture(a->ren, t, &(SDL_FRect){ kBtnU[k], v, BTN_W, BTN_H },
                          &(SDL_FRect){ ox + (frame_w() / 2 + kBtnDX[k]) * z, oy + BTN_Y * z, BTN_W * z, BTN_H * z });
    }
}
