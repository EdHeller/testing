/*
 * demo.c - cutscenes: plays data/demo/scriptNNN.dat from the user's game.
 *
 * Script format (interpreter 0x40a033, opcode jump table 0x40a4f0): one
 * opcode byte, then little-endian s16 arguments; opcode 0 is followed by a
 * NUL-terminated Shift-JIS string. tools/re/demo_dis.py lists a script.
 *
 *   0 text "s"       actor speech bubble, or title lines when textmode >= 0
 *   1 actor slot     select actor slot (textmode back to -1)
 *   2 textmode m     0 title, 1 subtitle, 2 description (top screen)
 *   3 expr n         bubble style (not drawn differently here)
 *   4 create c x y   actor of character c (table 0x49a210) at DS pixel x, y
 *   5 delete         remove the actor
 *   6 flag k v       actor flags (0x408e80): k 0 hidden, 1 no shadow,
 *                    2 no talking mouth, 3 layer, 4 actor and bubble at
 *                    screen position (no camera), 5 drift right, 6 no blips
 *   7 anim n         actor animation
 *   8 style n        (wait) end of the frame's batch
 *   9 move sp x y    walk to x, y at sp/256 px a frame (0 = jump)
 *  10 waitmove       wait until actors stop moving
 *  11 face v         1 = mirrored (faces right)
 *  12 fade b s       bottom screen brightness to b (-16 black .. 16 white)
 *  13 fade2 b s      top screen brightness (ignored: one screen here)
 *  14 waitfade
 *  15 var k v        settings (0x40ad10): k 0 bubble layout, 1 shake the
 *                    scene when a bubble opens, 6 / 7 actor opacity now /
 *                    fading to, 8 bubbles close by themselves after v
 *                    frames (0 = wait for a click), 9 camera drifts left;
 *                    3 / 4 (a gauge the scene doesn't show) are ignored
 *  16 scroll a b c   camera offset - ignored
 *  17 waittouch      wait for a click
 *
 * A speech bubble (0x40b370, run each frame by 0x40e7f0) pops in over 6
 * frames, shakes the scene for 6 if var 1 is on, then types its text out a
 * character a frame with the speaker's voice blip every other character
 * and the speaker's talking pose (its animation number with bit 0 set).
 * A click before the text is complete does nothing. Then it waits for a
 * click, or closes by itself after var 8 frames, and shrinks away over 3
 * frames; the script carries on once it is gone.
 *  18 wait n         wait n frames (30 Hz)
 *  19 bg n           background (table 0x49a480 -> texture)
 *  20 wait20
 *  21 bgm n         music: n >= 0 plays BGM n, n < 0 fades it out over
 *                    1 - n frames (0x40aff0)
 *  22 se n           sound effect (0x40b020): 1, 2, 5 = SE 22, 23, 30;
 *                    3, 4 name SE 49, 50, which the PC data doesn't have
 *  23 list ...       20 characters to preload
 *  24 end
 *
 * The story order (exe table 0x4b07b0) decides which script plays before
 * which stage. Only numbers live here; text, art and scripts are read from
 * the user's install at run time.
 */
#include "app.h"
#include "bubble_shapes.h"
#include "game/anim.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "cp932.h"

/* exe 0x4b07b0: story order; 0x1000 | n = script n, else a stage id */
static const int16_t g_story[] = {
    0x1000, 0x100b, 1, 2, 3, 0x100c, 4, 5, 6, 0x100d, 7, 8, 9, 0x100e, 10, 11, 12,
    0x100f, 13, 14, 15, 0x1010, 16, 17, 18, 0x1011, 19, 20, 21, 0x1012,
    0x1015, 22, 23, 24, 0x1016, 25, 26, 27, 0x1017, 28, 29, 30, 0x1018, 31, 32, 33,
    0x1019, 34, 35, 36, 0x101a, 37, 38, 39, 0x101b, 40, 41, 42, 0x101c,
    0x101f, 43, 44, 45, 0x1020, 46, 47, 48, 0x1021, 49, 50, 51, 0x1022, 52, 53, 54,
    0x1023, 55, 56, 57, 0x1024, 58, 59, 60, 0x1025, 61, 62, 63, 0x1026,
    0x1029, 64, 65, 66, 0x102a, 67, 68, 69, 0x102b, 70, 71, 72, 0x102c, 73, 74, 75,
    0x102d, 76, 77, 78, 0x102e, 79, 80, 81, 0x102f, 82, 83, 84, 0x1030,
    0x1033, 85, 86, 87, 0x1034, 88, 89, 90, 0x1035, 91, 92, 93, 0x1036, 94, 95, 96,
    0x1037, 97, 98, 99, 0x1038, 100, 101, 102, 0x1039, 103, 104, 105, 0x103a,
    0x103d, 106, 107, 108, 0x103e, 109, 110, 111, 0x103f, 112, 113, 114, 0x1040, 115, 116, 117,
    0x1041, 118, 119, 120, 0x1042, 121, 122, 123, 0x1043, 124, 125, 126, 0x1044, 127, 128,
    0x1045, 0x1046,
};

/* exe 0x49a480: background number -> texture index (cells.h names) */
static const int g_demoBg[30] = {
    68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 97,
    83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96 };

/* exe 0x49a210 (+8): character -> sprite set */
static const int g_demoChr[31] = {
    94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109,
    100, 101, 102, 103, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120 };
/* exe 0x49a210 (+0x10): the character's voice while its text types out */
static const uint8_t g_demoVoice[31] = {
    3, 2, 1, 3, 3, 2, 2, 1, 1, 2, 3, 3, 2, 3, 2, 1, 2, 1, 1, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 };

/* the story list (0x4b07b0) as the stage select shows it: g_story, then
   the stages after 128 (the exe's table goes on with 129..192) */
int story_len(void) { return (int)(sizeof g_story / sizeof g_story[0]) + 64; }
int story_entry(int i)
{
    int n = (int)(sizeof g_story / sizeof g_story[0]);
    if (i < 0) return -1;
    if (i < n) return g_story[i];
    return i - n < 64 ? 129 + (i - n) : -1;
}

int demo_script_before(int stage)
{
    int n = (int)(sizeof g_story / sizeof g_story[0]);
    for (int i = 1; i < n; i++)
        if (g_story[i] == stage && (g_story[i - 1] & 0x1000)) return g_story[i - 1] & 0xfff;
    return -1;
}

#define NACT 16
typedef struct Actor {
    bool on, mirror;
    int set;
    Anim anim;
    double x, y, tx, ty, vx, vy;
    int moveLeft;
    int layer;               /* draw layer (+0x3c, op 6 key 3; 4 at creation) */
    int seq;                 /* creation order: the exe draws in task order */
    bool hidden;             /* flag 0 (exe +0x80 bit 4): not drawn */
    bool noShadow;           /* flag 1 (exe +0x80 bit 8) */
    bool noTalk;             /* flag 2 (+0x80 bit 0x10): no talking pose */
    bool screenPos;          /* flag 4 (+0x80 bit 0x20): drawn at screen position, camera ignored (0x409302) */
    bool drift;              /* flag 5 (+0x80 bit 0x40): x += 0.78 px a frame, back to 0 past 32 */
    int alpha, alphaTo;      /* opacity 0..255 (+0x8e / +0x90, var 6 / 7) */
    int style;               /* bubble style (+0x8c, op 3): 0 box, 1 shout, 2 thought */
    int voice;               /* typing blip: 1..3 = SE 18..20, 0 none (0x49a210 +0x10) */
    bool mute;               /* flag 6 (+0x80 bit 0x80): no typing blips */
    char text[512];          /* speech bubble, UTF-8 */
} Actor;

static struct {
    uint8_t *data;
    size_t size, pc;
    bool thenPlay;
    int slot, textmode;
    double camX, camY, camTX, camTY, camVX, camVY;  /* op 16 (0x40ae70): 0x4b16d0 / 0x4b1688 */
    bool camMoving;
    Actor act[NACT];
    int bgTex;
    double bright, brightTo, brightStep;
    int wait;                /* frames */
    bool waitTouch, waitFade, waitMove, done;   /* waitTouch: op 17 (0x4bbd04) */
    bool touch;              /* a click (or Enter) waiting for the next frame */
    bool paused;             /* Space: play / pause */
    int waitAnim;            /* op 8: wait while the actor plays this anim, -1 none (0x4bbd14) */
    int waitAnimSlot;
    double scrollX;          /* top strip ticker offset, DS px */
    int frame;               /* ticks shown, for the Touch! bob */
    int actorSeq;            /* actors created so far */
    int holdT;               /* frames the mouse has been held (0x4b16d8) */
    int skipT;               /* frames the skip button stays up (0x4b1684) */
    int speaker;             /* actor showing a bubble, -1 none */
    double bubScale;         /* bubble size 0..1 (0x4bbf6c / 0x1000) */
    int bubSize;             /* the same in 1/4096 */
    int bst;                 /* bubble state (0x4bbf64): 0 none, 1 pop in, 2 shake,
                                3 start typing, 4 typing, 5 auto close countdown,
                                6 wait for a click, 7 shrink */
    int bcount;              /* frame counter of states 2, 5 and 6 (0x4bbd78) */
    int typed, typeTotal;    /* characters shown / in the text (0x4bc314) */
    int typeT;               /* characters typed so far, for the blips (0x4bc300) */
    int autoClose;           /* var 8: frames before a bubble closes, 0 = click (0x4bbf58) */
    bool shake;              /* var 1 (0x4bbf68) */
    double shakeX, shakeY;   /* camera before the shake (0x4bc31c / 0x4bbf60) */
    bool camDrift;           /* var 9 (0x4bbd64): camera x -= 0x133/4096 a frame */
    int layout;              /* bubble placement (0x4b7ab5, var 0) */
    bool bubBuilt;           /* outlines built for the current bubble */
    BubblePoly bub[3];       /* main outline, thought puffs */
    BubbleRand seed;         /* outline jitter seed each frame starts from (0x4afdbc) */
    BubbleRand seedDrawn;    /* where the last draw left it (0x4afd6c) */
    int seedCount;           /* 0x4babbf */
    char title[3][512];
    double acc;
    int autoT;               /* headless: frames a bubble stays */
} D;

static void sjis_to_utf8(const char *in, char *out, size_t n)
{
    cp932_to_utf8(in, out, n);
}

static int rd16(void)
{
    if (D.pc + 2 > D.size) { D.done = true; return 0; }
    int v = (int16_t)(D.data[D.pc] | (D.data[D.pc + 1] << 8));
    D.pc += 2;
    return v;
}

static Actor *cur(void) { return D.slot >= 0 && D.slot < NACT ? &D.act[D.slot] : NULL; }

/* characters in UTF-8 text, a line break counting as one (the exe types
   one Shift-JIS character, 1 or 2 bytes, a frame) */
static int utf8_chars(const char *s)
{
    int n = 0;
    for (; *s; s++) if (((unsigned char)*s & 0xc0) != 0x80) n++;
    return n;
}

/* The speaker's talking pose (0x4091d0): animation number with bit 0 set
   while it talks. Not for actors with flag 2 or a thought bubble. */
static void talk(Actor *t, bool on)
{
    if (!t || !t->on || t->noTalk || t->style == 2) return;
    int c = t->anim.cur;
    if (on && !(c & 1)) anim_set(&t->anim, c | 1);
    if (!on && (c & 1)) anim_set(&t->anim, c & ~1);
}

static Actor *speaker(void) { return D.speaker >= 0 ? &D.act[D.speaker] : NULL; }

/* close the bubble: it shrinks away (0x40b620) */
static void bubble_close(void) { if (D.bst != 0) D.bst = 7; }

/* one frame of the bubble (0x40e7f0) */
static void bubble_tick(void)
{
    /* camera nudges while the bubble shakes the scene (1/4096 px pairs) */
    static const int kShake[6][2] = { { -0x4000, -0x4000 }, { 0x4000, 0x2000 }, { 0x2000, -0x1000 },
                                      { -0x2000, -0x3000 }, { 0x1000, 0x1000 }, { 0, 0 } };
    Actor *sp = speaker();
    switch (D.bst) {
    case 1:                                   /* pop in: +0x333 a frame */
        D.bubSize += 0x333;
        if (D.bubSize >= 0x1000) {
            D.bubSize = 0x1000;
            if (D.shake) { D.bcount = 0; D.shakeX = D.camX; D.shakeY = D.camY; D.bst = 2; }
            else D.bst = 3;
        }
        break;
    case 2:                                   /* shake, 6 frames */
        D.camX = D.shakeX + kShake[D.bcount][0] / 4096.0;
        D.camY = D.shakeY + kShake[D.bcount][1] / 4096.0;
        if (++D.bcount == 6) { D.bcount = 0; D.camX = D.shakeX; D.camY = D.shakeY; D.bst = 3; }
        break;
    case 3:
    case 4:                                   /* type a character a frame */
        D.bst = 4;
        if (D.typed < D.typeTotal) {
            D.typed++;
            if ((D.typeT & 1) == 0 && sp && sp->voice >= 1 && sp->voice <= 3 && !sp->mute)
                sfx_play(17 + sp->voice);     /* SE 18..20 */
            D.typeT++;
        }
        if (D.typed >= D.typeTotal) { D.bcount = 0; D.bst = D.autoClose > 0 ? 5 : 6; }
        break;
    case 5:                                   /* closes by itself */
        D.bcount++;
        if (D.bcount == 8) talk(sp, false);
        if (D.bcount == D.autoClose) { talk(sp, false); bubble_close(); D.bcount = 0; }
        break;
    case 6:                                   /* waits for a click */
        D.bcount++;
        if (D.bcount == 8) talk(sp, false);
        break;
    case 7:                                   /* shrink: -0x666 a frame */
        talk(sp, false);
        D.bubSize -= 0x666;
        if (D.bubSize <= 0) {
            D.bubSize = 0;
            D.bst = 0;
            if (sp) sp->text[0] = 0;
            D.speaker = -1;
        }
        break;
    }
    D.bubScale = D.bubSize / 4096.0;
}

/* runs opcodes until one waits; one call per 30 Hz frame */
static void run(void)
{
    bool touch = D.touch;
    D.touch = false;
    /* 0x40a0e6: nothing runs while a bubble is up; a click closes one
       that is waiting for it */
    if (D.bst != 0) {
        if (D.bst == 6 && touch) bubble_close();
        return;
    }
    if (D.waitTouch) {                         /* op 17 (0x40a10f) */
        if (touch) D.waitTouch = false;
        return;
    }
    if (D.waitAnim >= 0) {
        Actor *w = &D.act[D.waitAnimSlot];
        if (!w->on || !anim_playing(&w->anim, D.waitAnim)) D.waitAnim = -1;
    }
    while (!D.done && !D.waitTouch && D.bst == 0 && !D.waitFade && !D.waitMove && D.wait <= 0 && D.waitAnim < 0) {
        if (D.pc >= D.size) { D.done = true; break; }
        int op = D.data[D.pc++];
        Actor *a = cur();
        switch (op) {
        case 0: {
            const char *s = (const char *)D.data + D.pc;
            size_t len = strnlen(s, D.size - D.pc);
            char sj[512];
            snprintf(sj, sizeof sj, "%.*s", (int)(len < 511 ? len : 511), s);
            D.pc += len + 1;
            if (D.textmode >= 0 && D.textmode < 3) {
                sjis_to_utf8(sj, D.title[D.textmode], sizeof D.title[0]);
                text_fix_buf(D.title[D.textmode], sizeof D.title[0]);
            } else if (a) {
                /* 0x40b370: a new bubble */
                sjis_to_utf8(sj, a->text, sizeof a->text);
                text_fix_buf(a->text, sizeof a->text);
                D.speaker = D.slot;
                D.bubSize = 0;
                D.bubScale = 0;
                D.typed = 0;
                D.typeTotal = utf8_chars(a->text);
                D.typeT = 0;
                D.bcount = 0;
                D.bubBuilt = false;
                D.bst = 1;
                talk(a, true);
            }
            return;
        }
        case 1: D.slot = rd16(); D.textmode = -1; break;
        case 2: D.textmode = rd16(); break;
        case 3: { int v = rd16(); if (a) a->style = v; break; }   /* 0x40aac0 */
        case 4: {
            int c = rd16(), x = rd16(), y = rd16();
            if (a) {
                memset(a, 0, sizeof *a);
                a->on = true;
                a->layer = 4;                /* 0x408ade */
                a->seq = ++D.actorSeq;
                a->alpha = a->alphaTo = 255;     /* 0x408bab */
                a->set = c >= 0 && c < 31 ? g_demoChr[c] : -1;
                a->voice = c >= 0 && c < 31 ? g_demoVoice[c] : 0;
                anim_create(&a->anim, a->set, 0);
                a->x = a->tx = x;
                a->y = a->ty = y;
            }
            break;
        }
        case 5: if (a) a->on = false; break;
        case 6: {   /* actor flags (0x408e80) */
            int k = rd16(), v = rd16();
            if (!a) break;
            if (k == 0) a->hidden = v != 0;
            if (k == 1) a->noShadow = v != 0;
            if (k == 2) a->noTalk = v != 0;
            if (k == 3) a->layer = v & 0xff;   /* stored as a byte (0x408f4a) */
            if (k == 4) a->screenPos = v != 0;
            if (k == 5) a->drift = v != 0;
            if (k == 6) a->mute = v != 0;      /* 0x408fc5 */
            break;
        }
        case 7: { int n = rd16(); if (a && a->on) anim_set(&a->anim, n); break; }
        case 8: {
            /* 0x40ac00 / 0x40a132: hold the script until the current actor's
               animation n has finished (0x408db0 -> 0x466750) */
            int n = rd16();
            if (a && a->on && anim_playing(&a->anim, n)) { D.waitAnim = n; D.waitAnimSlot = D.slot; }
            return;
        }
        case 9: {
            /* 0x40ac10 -> 0x409020: move speed x y. Target (x<<16)>>4 (1/4096
               px); speed 0 jumps there, otherwise the step is the unit
               direction scaled by speed<<4 (0x4089c0 / 0x408930) and the
               actor snaps onto the target once both axes are within a step
               (0x409513) */
            int sp = rd16(), x = rd16(), y = rd16();
            if (a) {
                a->tx = x; a->ty = y;
                double dx = x - a->x, dy = y - a->y, d = sqrt(dx * dx + dy * dy);
                if (sp == 0 || d == 0) {
                    a->x = x; a->y = y; a->moveLeft = 0;
                } else {
                    double st = (sp << 4) / 4096.0;   /* px per frame */
                    a->vx = dx / d * st; a->vy = dy / d * st;
                    a->moveLeft = 1;
                }
            }
            break;
        }
        case 10: D.waitMove = true; return;
        case 11: { int v = rd16(); if (a) a->mirror = v == 1; break; }
        case 12: {
            int b = rd16(), sp = rd16();
            D.brightTo = b;
            D.brightStep = sp > 0 ? sp / 256.0 : 0;
            if (sp <= 0) D.bright = b;
            break;
        }
        case 13: (void)rd16(); (void)rd16(); break;
        case 14: D.waitFade = true; return;
        case 15: {  /* settings (0x40ad10) */
            int k = rd16(), v = rd16();
            if (k == 0) D.layout = v & 0xff;            /* 0x40b5f0 */
            if (k == 1) D.shake = v != 0;               /* 0x40b600 */
            if (k == 6 && a) a->alpha = a->alphaTo = v & 0xff;   /* 0x408e30 */
            if (k == 7 && a) a->alphaTo = v & 0xff;     /* 0x408e60 */
            if (k == 8) D.autoClose = (int16_t)v;       /* 0x40b610 */
            if (k == 9) D.camDrift = v != 0;
            break;
        }
        case 16: {
            /* 0x40ae70: scroll sp x y, like move: 0 jumps, else unit step * sp<<4 */
            int sp = rd16(), x = rd16(), y = rd16();
            D.camTX = x; D.camTY = y;
            double dx = x - D.camX, dy = y - D.camY, d = sqrt(dx * dx + dy * dy);
            if (sp == 0 || d == 0) { D.camX = x; D.camY = y; D.camMoving = false; }
            else { double st = (sp << 4) / 4096.0; D.camVX = dx / d * st; D.camVY = dy / d * st; D.camMoving = true; }
            break;
        }
        case 17: D.waitTouch = true; return;
        case 18: D.wait = rd16(); return;
        case 19: { int n = rd16(); D.bgTex = n >= 0 && n < 30 ? g_demoBg[n] : -1; break; }
        case 20: return;
        case 21: {
            int n = (int16_t)rd16();
            if (n >= 0) music_play(n);
            else music_fade_out(1 - n);
            break;
        }
        case 22: {   /* 0x40b020 */
            static const int kSe[6] = { -1, 22, 23, 49, 50, 30 };
            int n = rd16();
            if (n >= 0 && n < 6) sfx_play(kSe[n]);
            break;
        }
        case 23: for (int i = 0; i < 20; i++) (void)rd16(); break;
        case 24: D.done = true; return;
        default: D.done = true; return;
        }
    }
}

static void finish(App *a)
{
    free(D.data);
    D.data = NULL;
    if (D.thenPlay) play_enter(a, false);
    else if (a->demoToStageSel) { a->demoToStageSel = false; stagesel_enter(a); }
    else app_set_screen(a, SCR_SELECT);
}

void demo_enter(App *a, int script, bool thenPlay)
{
    char path[64];
    snprintf(path, sizeof path, "data/demo/script%03d.dat", script);
    free(D.data);
    memset(&D, 0, sizeof D);
    D.waitAnim = -1;
    D.thenPlay = thenPlay;
    D.seed.s = D.seedDrawn.s = 0x23456789u;   /* 0x4afd6c / 0x4afdbc start values */
    D.data = gd_read(a->gd, path, &D.size);
    D.slot = 0;
    D.textmode = -1;
    D.speaker = -1;
    D.bgTex = -1;
    if (!D.data) { finish(a); return; }
    a->screen = SCR_DEMO;
}

void app_start_stage(App *a)
{
    app_note_stage_start(a);   /* exe 0x430830: the save's stage to continue */
    int s = a->stageFile[0] ? -1 : demo_script_before(a->stageId);
    if (s >= 0 && !a->noDemo) demo_enter(a, s, true);
    else play_enter(a, false);
}

/* The skip button (exe 0x409e9b..0x409f4c, drawn at 0x40a68d): holding the
   mouse for 15 frames shows it for 60 frames; a click inside it ends the
   cutscene. It sits at the bottom left of the scene: the Sys_UIObj piece
   at (0, 20), 70x30, pivot (1, 1), drawn at scene (1, 167). */
#define SKIP_HOLD_FRAMES 15
#define SKIP_SHOW_FRAMES 60
#define SKIP_X 1
#define SKIP_Y 167
#define SKIP_HIT_W 68
#define SKIP_HIT_H 24

/* window position of the scene's top-left corner and its scale */
static void scene_origin(float *ox, float *oy, float *z)
{
    *z = APP_H / 208.0f;
    if (APP_W / 256.0f < *z) *z = APP_W / 256.0f;
    *ox = (APP_W - 256 * *z) / 2;
    *oy = 16 * *z;
}

static bool skip_hit(App *a)
{
    float ox, oy, z;
    scene_origin(&ox, &oy, &z);
    float x = (a->ui.mx - ox) / z, y = (a->ui.my - oy) / z;
    return x >= SKIP_X && x < SKIP_X + SKIP_HIT_W && y >= SKIP_Y && y < SKIP_Y + SKIP_HIT_H;
}

/* a click or Enter: seen by the next frame (0x4b4a96) */
static void advance(void) { D.touch = true; }

void demo_key(App *a, SDL_Keycode k, SDL_Keymod mod)
{
    (void)mod;
    (void)a;
    if (k == SDLK_ESCAPE) { D.done = true; return; }
    /* any key brings up the skip button, as a long press does */
    D.skipT = SKIP_SHOW_FRAMES;
    if (k == SDLK_SPACE) { D.paused = !D.paused; return; }
    if (k == SDLK_RETURN || k == SDLK_KP_ENTER) advance();
}

static void tick(void)
{
    if (D.wait > 0) D.wait--;
    for (int i = 0; i < NACT; i++) {
        Actor *t = &D.act[i];
        if (!t->on) continue;
        anim_advance(&t->anim, ANIM_DT);
        if (t->drift) { t->x += 0xc80 / 4096.0; if (t->x > 32) t->x = 0; }   /* 0x409581 */
        if (t->alpha > t->alphaTo) t->alpha -= 4;                          /* 0x4095b3 */
        if (t->alpha < t->alphaTo) t->alpha += 4;
        if (abs(t->alpha - t->alphaTo) < 4) t->alpha = t->alphaTo;
        if (t->moveLeft > 0) {
            /* 0x4094f8: step, then snap once both axes are within a step */
            t->x += t->vx; t->y += t->vy;
            if (fabs(t->tx - t->x) <= fabs(t->vx) && fabs(t->ty - t->y) <= fabs(t->vy)) {
                t->x = t->tx; t->y = t->ty;
                t->moveLeft = 0;
            }
        }
    }
    bubble_tick();
    if (D.camMoving) {
        D.camX += D.camVX; D.camY += D.camVY;
        if (fabs(D.camTX - D.camX) <= fabs(D.camVX) && fabs(D.camTY - D.camY) <= fabs(D.camVY)) {
            D.camX = D.camTX; D.camY = D.camTY; D.camMoving = false;
        }
    }
    if (D.camDrift) D.camX -= 0x133 / 4096.0;   /* 0x40a0bd */
    /* outline jitter (0x469740): drawing uses up random numbers, and the
       seed is put back after each frame except every third, when it keeps
       where the drawing left it: a new outline every 3 frames, 10 a second
       at the game's 30 frames a second. Drawing never changes D.seed here,
       so a display faster than 30 Hz redraws the same outline. */
    if (++D.seedCount == 3) { D.seedCount = 0; D.seed = D.seedDrawn; }
    if (D.bright != D.brightTo && D.brightStep > 0) {
        if (D.bright < D.brightTo) { D.bright += D.brightStep; if (D.bright > D.brightTo) D.bright = D.brightTo; }
        else { D.bright -= D.brightStep; if (D.bright < D.brightTo) D.bright = D.brightTo; }
    }
    if (D.waitFade && D.bright == D.brightTo) D.waitFade = false;
    if (D.waitMove) {
        bool moving = false;
        for (int i = 0; i < NACT; i++) if (D.act[i].on && D.act[i].moveLeft > 0) moving = true;
        if (!moving) D.waitMove = false;
    }
    run();
}

/* word-wrapped text lines ('\n' in the script) */
static void draw_lines(App *a, float x, float y, uint32_t col, const char *s, float lh)
{
    char line[512];
    while (*s) {
        const char *e = strchr(s, '\n');
        size_t n = e ? (size_t)(e - s) : strlen(s);
        snprintf(line, sizeof line, "%.*s", (int)(n < 511 ? n : 511), s);
        font_draw_game(a, x, y, col, line, TEXT_BUBBLE);
        y += lh;
        s += n;
        if (*s == '\n') s++;
    }
}

static int count_lines(const char *s, float *maxw, App *a)
{
    int n = 1;
    char line[512];
    *maxw = 0;
    while (*s) {
        const char *e = strchr(s, '\n');
        size_t k = e ? (size_t)(e - s) : strlen(s);
        snprintf(line, sizeof line, "%.*s", (int)(k < 511 ? k : 511), s);
        float w = font_width_game(a, line, TEXT_BUBBLE);
        if (w > *maxw) *maxw = w;
        s += k;
        if (*s == '\n') { s++; n++; }
    }
    return n;
}

/* one draw pass of a bubble outline (see bubble_mesh): the shadow is a
   translucent dark copy, the fill white with a brown 1 px outline. Mesh
   points are px about the pivot; the pop-in scale is applied about it. */
static void draw_bubble_mesh(App *a, const BubbleMesh *m, const BubblePoly *p, bool shadow,
                             bool flip, float ox, float oy, float sc, float z)
{
    float ax = ox + p->ox / 4096.f * z, ay = oy + p->oy / 4096.f * z;
    float kx = sc * z, ky = (flip ? -sc : sc) * z;
    SDL_FColor col = shadow ? (SDL_FColor){ 1 / 31.f, 1 / 31.f, 1 / 31.f, 15 / 31.f }
                            : (SDL_FColor){ 1, 1, 1, 1 };
    for (int i = 0; i < m->ntri; i++) {
        SDL_Vertex v[3];
        for (int c = 0; c < 3; c++)
            v[c] = (SDL_Vertex){ { ax + m->tri[i][2 * c] * kx, ay + m->tri[i][2 * c + 1] * ky }, col, { 0, 0 } };
        SDL_RenderGeometry(a->ren, NULL, v, 3, NULL, 0);
    }
    if (shadow) return;
    SDL_FColor lc = { 10 / 31.f, 8 / 31.f, 4 / 31.f, 1 };
    float lw = z * 0.5f;                  /* 1 DS px wide */
    for (int i = 0; i < m->nseg; i++) {
        float x0 = ax + m->seg[i][0] * kx, y0 = ay + m->seg[i][1] * ky;
        float x1 = ax + m->seg[i][2] * kx, y1 = ay + m->seg[i][3] * ky;
        float dx = x1 - x0, dy = y1 - y0, L = sqrtf(dx * dx + dy * dy);
        if (L <= 0) continue;
        float nx = -dy / L * lw, ny = dx / L * lw;
        SDL_Vertex q[4] = {
            { { x0 + nx, y0 + ny }, lc, { 0, 0 } }, { { x1 + nx, y1 + ny }, lc, { 0, 0 } },
            { { x1 - nx, y1 - ny }, lc, { 0, 0 } }, { { x0 - nx, y0 - ny }, lc, { 0, 0 } } };
        int qi[6] = { 0, 1, 2, 0, 2, 3 };
        SDL_RenderGeometry(a->ren, NULL, q, 4, qi, 6);
    }
}

/* The exe queues each actor's sprite and shadow on draw lists every frame
   (0x409600 -> 0x45b950), in task (creation) order, and draws the lists in
   turn (0x45b8c0):
     list 0      actors on layer 0, each followed by its own shadow;
     list 1, 0   the shadows of every other actor;
     list 1, n   actors on layer n (1..15).
   So a later actor covers an earlier one on the same layer, and a higher
   layer covers a lower one whatever the order. */
static void draw_actor(App *a, const Actor *t, bool shadow, float ox, float oy, float z)
{
    double cx = t->screenPos ? 0 : D.camX, cy = t->screenPos ? 0 : D.camY;
    float x = ox + (float)(int)(t->x - cx) * z, y = oy + (float)(int)(t->y - cy) * z;
    if (shadow) { view_draw_cell_screen(a, 93, 0, x, y, z, false); return; }
    /* opacity in the DS's 32 steps; 0 is not drawn (0x409286) */
    int lvl = t->alpha >> 3;
    if (lvl <= 0) return;
    float keep = view_sprite_alpha(t->alpha < 255 ? lvl / 31.0f : 1.0f);
    view_draw_cell_screen(a, t->set, anim_cell(&t->anim), x, y, z, t->mirror);
    view_sprite_alpha(keep);
}

static void draw_actors(App *a, float ox, float oy, float z)
{
    const Actor *order[NACT];
    int n = 0;
    for (int i = 0; i < NACT; i++)
        if (D.act[i].on && D.act[i].set >= 0 && !D.act[i].hidden) order[n++] = &D.act[i];   /* 0x409689 */
    for (int i = 1; i < n; i++)               /* by creation order */
        for (int j = i; j > 0 && order[j - 1]->seq > order[j]->seq; j--) {
            const Actor *t = order[j]; order[j] = order[j - 1]; order[j - 1] = t;
        }
    for (int i = 0; i < n; i++)
        if (order[i]->layer == 0) {
            draw_actor(a, order[i], false, ox, oy, z);
            if (!order[i]->noShadow) draw_actor(a, order[i], true, ox, oy, z);
        }
    for (int i = 0; i < n; i++)
        if (order[i]->layer != 0 && !order[i]->noShadow) draw_actor(a, order[i], true, ox, oy, z);
    for (int layer = 1; layer <= 15; layer++)
        for (int i = 0; i < n; i++) {
            int l = order[i]->layer < 1 ? 1 : order[i]->layer > 15 ? 15 : order[i]->layer;
            if (order[i]->layer != 0 && l == layer) draw_actor(a, order[i], false, ox, oy, z);
        }
}

void demo_frame(App *a, double dt)
{
    if (!D.data) { finish(a); return; }
    if (a->ui.pressed[1] && D.skipT > 0 && skip_hit(a)) { sfx_play(1); finish(a); return; }   /* SE 1: 0x409f44 */
    if (a->ui.pressed[1] && !D.paused) advance();
    if (a->headless && (D.bst == 6 || D.waitTouch)) { if (++D.autoT >= 30) { D.autoT = 0; advance(); } }
    else D.autoT = 0;
    if (D.paused) dt = 0;
    D.acc += dt;
    /* the PC build runs every scene at 30 frames a second (frame limiter
       0x46daa0: 0x8234 us a frame); the cutscene interpreter and the bubble
       wobble (0x40e7f0) run once a frame */
    while (D.acc >= 1.0 / 30) {
        D.acc -= 1.0 / 30;
        tick();
        D.frame++;
        D.holdT = a->ui.down[1] ? D.holdT + 1 : 0;
        if (D.holdT == SKIP_HOLD_FRAMES) D.skipT = SKIP_SHOW_FRAMES;
        else if (D.skipT > 0) D.skipT--;
        D.scrollX += ticker_px_per_s(a) / 30;   /* the play screen's speed (app.h) */
        if (D.done) break;
    }
    if (D.done) { finish(a); return; }

    /* as the PC build: the 16 px top strip and the 256x192 scene, 208 DS px
       high together, scaled to fit the window; the scene sits right under
       the strip, centred, with the tiled background showing at the sides */
    ui_fill(a->ren, (SDL_FRect){ 0, 0, APP_W, APP_H }, 0x000000ff);
    float ox, oy, z;
    scene_origin(&ox, &oy, &z);
    /* static background: the 128x128 logo tile (tex BgSub_Ti_001) */
    SDL_Texture *tile = view_tex(a, 51);
    if (tile) {
        float ts = 128 * z;
        for (float yy = 0; yy < APP_H; yy += ts)
            for (float xx = 0; xx < APP_W; xx += ts)
                SDL_RenderTexture(a->ren, tile, &(SDL_FRect){ 0, 0, 128, 128 }, &(SDL_FRect){ xx, yy, ts, ts });
    }
    float W = 256 * z, H = 192 * z;
    SDL_Rect clip = { (int)ox, (int)oy, (int)W, (int)H };
    SDL_SetRenderClipRect(a->ren, &clip);
    ui_fill(a->ren, (SDL_FRect){ ox, oy, W, H }, 0xf0f0f0ff);
    SDL_Texture *bg = view_tex(a, D.bgTex);
    if (bg) {
        float tw, th;
        SDL_GetTextureSize(bg, &tw, &th);
        SDL_FRect src = { (float)(int)D.camX, (float)(int)D.camY, 256, 192 };
        if (tw < 256) src.w = tw;
        if (th < 192) src.h = th;
        SDL_RenderTexture(a->ren, bg, &src, &(SDL_FRect){ ox, oy, src.w * z, src.h * z });
    }
    draw_actors(a, ox, oy, z);
    /* speech bubble: the outline is built once when the bubble opens
       (0x40b670 box, 0x40c6b0 shout, 0x40d1f0 thought, see bubble_shapes.c)
       and drawn each frame with every point nudged 0..3 px at random */
    if (D.speaker >= 0 && D.act[D.speaker].text[0] && D.bubScale > 0) {
        Actor *t = &D.act[D.speaker];
        float mw;
        int nl = count_lines(t->text, &mw, a);
        /* the text block as the exe measures it (0x459f20): 6 px a
           half-width character, 12 a full-width one, 15 px lines */
        const int LH = 15;
        int w = (int)mw, h = nl * LH;
        int spx = (int)(t->screenPos ? t->x : t->x - D.camX), spy = (int)(t->screenPos ? t->y : t->y - D.camY);
        int style = t->style >= 0 && t->style <= 2 ? t->style : 0;
        if (!D.bubBuilt) {
            if (style == 1) bubble_build_shout(spx, spy, w, h, D.layout, &D.bub[0]);
            else if (style == 2) bubble_build_thought(spx, spy, w, h, D.layout, D.bub);
            else bubble_build_box(spx, spy, w, h, D.layout, &D.bub[0]);
            D.bubBuilt = true;
        }
        float sc = (float)D.bubScale;
        bool flip = D.layout == 2;       /* drawn upside down (scale y < 0) */
        int npoly = style == 2 ? 3 : 1;
        /* the box and shout draw shadow and fill from one seed; the thought
           bubble's six calls (shadows, then fills) each carry it on */
        BubbleRand rnd = D.seed;
        for (int pass = 0; pass < 2; pass++)
            for (int k = 0; k < npoly; k++) {
                if (style != 2) rnd = D.seed;
                BubbleMesh m;
                bubble_mesh(&D.bub[k], style, pass == 0, flip, k > 0, &rnd, &m);
                draw_bubble_mesh(a, &m, &D.bub[k], pass == 0, flip, ox, oy, sc, z);
            }
        D.seedDrawn = rnd;
        if (D.bst >= 4 && D.bst <= 6) {   /* the typed part (0x40eafd / 0x40ebc6) */
            /* the text block (0x4bbf5c / 0x4bbd7c are its origin; the box is
               centred on it) */
            float txx = D.bub[0].text_x + 24 + 2.5f, tyy = (float)(D.bub[0].text_y + 11);
            if (D.layout == 1) tyy += 96;
            else if (D.layout == 3) tyy += 24;
            else if (D.layout == 2) tyy = 192 - tyy - h;
            float rsx, rsy;
            SDL_GetRenderScale(a->ren, &rsx, &rsy);
            SDL_SetRenderClipRect(a->ren, NULL);   /* the clip rect would be scaled too */
            SDL_SetRenderScale(a->ren, rsx * z, rsy * z);
            char shown[sizeof t->text];
            size_t nb = 0;
            for (int c = 0; t->text[nb] && nb < sizeof shown - 1; nb++)
                if (((unsigned char)t->text[nb] & 0xc0) != 0x80 && c++ == D.typed) break;
            memcpy(shown, t->text, nb);
            shown[nb] = 0;
            draw_lines(a, ox / z + txx, oy / z + tyy, 0x202020ff, shown, (float)LH);
            SDL_SetRenderScale(a->ren, rsx, rsy);
            SDL_SetRenderClipRect(a->ren, &clip);
        }
    }
    /* fade: brightness -16 (black) .. 16 (white) */
    if (D.bright != 0) {
        double f = D.bright < 0 ? -D.bright / 16 : D.bright / 16;
        uint8_t al = (uint8_t)(f > 1 ? 255 : f * 255);
        ui_fill(a->ren, (SDL_FRect){ ox, oy, W, H }, (D.bright < 0 ? 0x00000000u : 0xffffff00u) | al);
    }
    SDL_SetRenderClipRect(a->ren, NULL);
    /* Touch! prompt while waiting for a click (Sys_UIObj 70,20 30x30, pivot
       15,10..12: a three-frame bob), lower right of the scene */
    if ((D.bst == 6 || D.waitTouch) && !D.paused) {   /* 0x40a63e */
        SDL_Texture *ui = view_tex(a, 36);
        if (ui) {
            int bob = (D.frame / 8) % 4;
            if (bob == 3) bob = 1;
            float px = ox + (256 - 18) * z, py = oy + (192 - 12) * z;
            SDL_RenderTexture(a->ren, ui, &(SDL_FRect){ 70, 20, 30, 30 },
                              &(SDL_FRect){ px - 15 * z, py - (10 + bob) * z, 30 * z, 30 * z });
        }
    }
    if (D.skipT > 0) {
        SDL_Texture *ui = view_tex(a, 36);
        if (ui)
            SDL_RenderTexture(a->ren, ui, &(SDL_FRect){ 0, 20, 70, 30 },
                              &(SDL_FRect){ ox + (SKIP_X - 1) * z, oy + (SKIP_Y - 1) * z, 70 * z, 30 * z });
    }
    /* top strip: the yellow striped band (BgSub0_000 rows 8..23) across the
       window with the stage title and description scrolling through it */
    SDL_Texture *band = view_tex(a, 49);
    float bh = 16 * z;
    if (band)
        for (float xx = 0; xx < APP_W; xx += 256 * z)
            SDL_RenderTexture(a->ren, band, &(SDL_FRect){ 0, 8, 256, 16 }, &(SDL_FRect){ xx, 0, 256 * z, bh });
    else
        ui_fill(a->ren, (SDL_FRect){ 0, 0, APP_W, bh }, 0xf7d663ff);
    /* "「title  part」：description" (as the PC build's strip) */
    char tick_[1600];
    snprintf(tick_, sizeof tick_, "%s%s%s%s%s%s", D.title[0][0] || D.title[1][0] ? "\xe3\x80\x8c" : "",
             D.title[0], D.title[0][0] && D.title[1][0] ? "  " : "", D.title[1],
             D.title[0][0] || D.title[1][0] ? "\xe3\x80\x8d\xef\xbc\x9a" : "", D.title[2]);
    /* the PC build drops the line breaks, running words together
       ("Help" + "guide"); here a break becomes a space */
    {
        char one[sizeof tick_];
        text_join_lines(tick_, one, sizeof one);
        memcpy(tick_, one, sizeof tick_);
    }
    if (tick_[0]) {
        float tw = font_width_game(a, tick_, TEXT_TICKER);
        float span = APP_W / z + tw + 32;
        float x = APP_W / z - (float)fmod(D.scrollX, span);
        float rsx, rsy;
        SDL_GetRenderScale(a->ren, &rsx, &rsy);
        SDL_SetRenderScale(a->ren, rsx * z, rsy * z);
        font_draw_game(a, x, 2, 0x4a3a10ff, tick_, TEXT_TICKER);
        SDL_SetRenderScale(a->ren, rsx, rsy);
    }
    if (D.paused) ui_text(a, APP_W / 2 - 24, bh + 6, 0xffffffff, "PAUSED");
}
