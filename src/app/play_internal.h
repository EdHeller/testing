/*
 * play_internal.h - state shared by the play screen's source files:
 *
 *   play.c         entering / leaving a stage, keys, the per-frame loop,
 *                  the inventory counts and rebuilding the world
 *   play_place.c   placing parts: the locking grid, the round part
 *                  buttons (rotate / delete), drag and drop, refusing
 *                  overlapping placements
 *   play_frame.c   the PC build's frame around the stage (ticker, mood /
 *                  energy panel, inventory tabs, MENU, zoom, start button)
 *   play_clear.c   the stage-clear sequence: CLEAR! letters, Try Again / Next
 *   play_solver.c  the in-game solver (key G) and stored solutions (key H)
 */
#ifndef COROPATA_PLAY_INTERNAL_H
#define COROPATA_PLAY_INTERNAL_H

#include "app.h"
#include "game/solver.h"
#include "game/game.h"
#include "game/placement.h"

#define PLAY_TOP 14               /* top of the view in the plain (editor test) layout */
#define MAX_STEPS_PER_FRAME 4     /* catch-up limit for the 30 Hz game logic */
#define MAX_PLACED 64
#define GRID_PX 4                 /* the game's placement grid: pos & ~0x3fff */
#define ROT_STEP 0x1000           /* one rotate button press: 22.5 degrees */

typedef struct PlayState {
    bool running;                 /* false: placing parts */
    int sel;                      /* inventory slot being placed, -1 none */
    int tickerPart;               /* part type the ticker describes, -1: the stage's goal */
    uint64_t tickerT0;            /* ms when the ticker text last changed */
    int nplaced;
    StageObj placed[MAX_PLACED];
    int stageObjs;                /* a->stage.nobj when the placement started */
    int cur;                      /* selected placed part (has the part buttons), -1 none */
    int drag;                     /* placed part being dragged, -1 none */
    double dragDx, dragDy;        /* grab offset, px */
    int32_t dragOX, dragOY;       /* last legal spot the dragged part passed through */
    int badT; double badX, badY;  /* red X flash where a placement was refused */
    int ghost;                    /* placed[] index of the refused part shown see-through, -1 none */
    bool menu;                    /* MENU open: Back to Game / Reset Stage / Back to Title */
    bool zoomDrag;                /* dragging the zoom knob */
    int camMode;                  /* the camera button's CAM_* mode */
    bool camHeld;                 /* the button is being pressed */
    double camSavedZoom;          /* the normal view, kept while the whole */
    double camSavedX, camSavedY;  /*   stage is shown */
    double camSetZoom;            /* what the whole-stage view last set, to */
    double camSetX, camSetY;      /*   notice the player zooming or scrolling */
    double followX, followY;      /* where following last put the camera */
} PlayState;

/* Camera modes of the DS version's camera button (0x2030ba8 cycles them
   on a tap; 0x202fd30 / 0x202fdfc apply them):
     CAM_NORMAL      one tree: the camera stays where the player puts it
     CAM_WHOLE_STAGE group of trees: the whole stage in view (the DS draws
                     it at half size, 0x2031fec)
     CAM_FOLLOW      the girl: the camera follows Himawari (0x202fd78).
   The DS offers the girl only while the stage runs and keeps a mode for
   each; here all three are always offered and one mode carries over
   between placing and running. While placing, the girl snaps the view to
   her (scrolling by hand then goes back to the normal view). */
enum { CAM_NORMAL, CAM_WHOLE_STAGE, CAM_FOLLOW };

extern PlayState g_play;
extern unsigned g_rebuilds;       /* bumped on every rebuild: invalidates caches */

/* The PC build's play screen, in game px (drawn from the game's own UI
   textures): ticker strip y 0..16, status panel (mood / energy) 16..40,
   the inventory column on the left and the MENU / zoom / start column on
   the right, the stage in between. */
#define FRAME_H 208
/* the game screen fills the window: 208 game px high, as wide as the
   window's shape makes it */
static inline float frame_zoom(void) { return APP_H / (float)FRAME_H; }
static inline float frame_w(void) { return APP_W / frame_zoom(); }
static inline float frame_x0(void) { return 0; }
static inline float frame_y0(void) { return 0; }
/* The play screen's zoom, as the PC build (0x440390): a slider value
   0..120 gives a scale, in game pixels per stage pixel, of
   fit + value / 60, where fit is the scale at which the 464x384 stage just
   fits the view. Every stage starts with the slider at 30 (0x43b2db). */
#define ZOOM_SLIDER_MAX 120
#define ZOOM_SLIDER_PER_UNIT 60.0
#define ZOOM_SLIDER_START 30
/* how far the camera may scroll past each edge of the stage, game px
   (0x4406a8 / 0x440708: the limits 0x4b1a48 .. 0x4b1a50) */
#define CAMERA_EDGE_SLACK 32
/* The side columns (0x462230): 24-texel pieces scaled evenly by
   COL_S = (screen height - 40) / 148, so that below the 40 px strip and
   status panel the right column's MENU (22 texels), zoom box (104) and
   start box (22) fill the height exactly; on the left a 2-texel edge,
   six 24-texel tabs and another 2-texel edge. */
#define COL_S ((FRAME_H - 40) / 148.f)
#define COL_W (24 * COL_S)
static inline float col_right_x(void) { return frame_w() - COL_W; }
#define INV_Y0 (40 + 2 * COL_S)
#define ZOOM_BOX_Y0 (40 + 22 * COL_S)
#define ZOOM_BOX_Y1 (40 + 126 * COL_S)
/* the camera button: a 24x26-texel piece of Bgmain_UI000 (blue at
   u 176, red while pressed at u 208; v 152 one tree, 184 trees, 216 the
   girl), scaled like the columns. The DS puts it at the bottom of the
   left column; on the PC that column is full of tabs, so it sits just
   right of it, at the bottom of the stage view. */
#define CAM_BTN_W (24 * COL_S)
#define CAM_BTN_H (26 * COL_S)
#define CAM_BTN_X COL_W
#define CAM_BTN_Y (FRAME_H - CAM_BTN_H)
/* the status panel, centred (0x461fb0: x = width / 2 - 128, y 16) */
static inline float panel_x(void) { return frame_w() / 2 - 128; }
/* the MENU screen's three 153 px buttons, centred */
static inline float menu_button_x(void) { return frame_w() / 2 - 153 / 2.f; }
/* knob top range, texels from the zoom box top (0x463ad1: 2 + value / 120 * 84) */
#define ZOOM_KNOB_TOP 2
#define ZOOM_KNOB_BOTTOM 86
/* the frame is left out when testing from the editor or in debug draw */
static inline bool uses_pc_frame(const App *a) { return !a->playFromEditor && !a->debugDraw; }

/* play.c */
int inv_type(const App *a, int k);
int inv_left(const App *a, int k);
void play_rebuild(App *a);
void play_start(App *a);
void play_retry(App *a);
void play_leave(App *a);
void play_music(App *a, bool restart);
void draw_coords(App *a);   /* K: mouse, placed parts and Himawari in stage pixels */
int cam_mode(void);
void cam_mode_next(App *a);
/* play_place.c */
bool part_button_pos(App *a, int k, float *cx, float *cy);
void ghost_clear(App *a);
void play_change_part(App *a, int button);   /* 0 rotate left, 1 rotate right, 3 flip */
void play_flip_selected(App *a);
bool placing_click(App *a);
void draw_placing(App *a);
/* play_frame.c */
bool frame_click(App *a);
void draw_frame(App *a);
void draw_hud(App *a);
float zoom_knob_y(App *a);
double zoom_for_slider(App *a, double value);
double zoom_slider(App *a);
/* the ticker describes part type `type` (-1: the stage's own text); it
   starts again from the right only when that changes */
void ticker_show_part(int type);
/* play_clear.c: the stage-clear sequence */
bool clear_update(App *a, double dt);
bool clear_click(App *a);
void clear_draw(App *a);
void clear_reset(void);
bool clear_active(void);
/* play_solver.c */
void solve_stop(void);
void solve_start(App *a);
void solve_poll(App *a);
bool load_solution(App *a);
void solve_from_menu(App *a);
void search_from_menu(App *a);
void remember_solution(App *a);   /* a stage cleared by hand: store how */
void draw_solver(App *a);
bool solver_busy(void);

#endif
