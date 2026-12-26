/*
 * app.h - SDL3 front-end shared state: stage player + level editor.
 */
#ifndef CORO_APP_H
#define CORO_APP_H

#include <SDL3/SDL.h>
#include <stdbool.h>
#include <stdint.h>

#include "../assets/assets.h"
#include "../game/parts.h"
#include "../game/sim.h"

/* logical render size: 480 high; 640 wide, except on the play screen,
   whose width follows the window's shape (see main.c) */
#define APP_W_BASE 640
extern int g_appW;
#define APP_W_MIN 400        /* narrowest play screen, logical px */
#define APP_W g_appW
#define APP_H 480
#define APP_ORG "coropata-port"
#define APP_NAME "coropata"

#define STAGE_FIRST 1
#define STAGE_LAST_SHIPPED 192
#define STAGE_ID_MAX 999

/* ------------------------------------------------------------------ */
/* Tiny immediate-mode UI                                              */
/* ------------------------------------------------------------------ */
typedef struct Ui {
    float mx, my;            /* mouse, logical coords */
    bool down[4];            /* 1 left, 2 middle, 3 right */
    bool pressed[4];
    bool released[4];
    float wheel;             /* accumulated this frame */
    /* two-finger pinch (touch screens): zoom factor this frame (1 = none)
       about pinchX/Y; pinching is true while two fingers are down */
    float pinch, pinchX, pinchY;
    bool pinching;
    SDL_FingerID finger[2];
    float fx[2], fy[2];
    int nfingers;
    bool consumed;           /* a widget took the mouse this frame */
    /* keyboard text entry for the focused field */
    int focus;               /* widget id with keyboard focus, 0 = none */
    char edit[32];           /* text being edited */
    bool editCommit;         /* Enter pressed this frame */
    bool editCancel;
    int hot;                 /* widget under the mouse */
    bool focusSeen;          /* the focused field was drawn this frame */
} Ui;

/* ------------------------------------------------------------------ */
/* Game font (font16.dat: 12x12 1bpp glyphs, fontlist16.dat: UTF-16 map) */
/* ------------------------------------------------------------------ */
typedef struct GameFont {
    SDL_Texture *atlas;
    const uint16_t *map;     /* 65536 entries */
    uint16_t *mapStore;
    int nglyphs;
    int perRow;
    SDL_Texture *half;       /* font8.dat: ASCII 0..127, 6x12, one row of 128 */
} GameFont;

typedef struct Camera {
    double cx, cy;           /* world pixel at the viewport centre */
    double zoom;             /* screen px per world px */
} Camera;

typedef enum Screen { SCR_NODATA, SCR_SELECT, SCR_EDIT, SCR_PLAY, SCR_DEMO, SCR_SPLASH, SCR_TITLE, SCR_STAGESEL } Screen;

#define UNDO_MAX 128

typedef struct Editor {
    int sel;                 /* selected object, -1 none */
    int placeType;           /* palette type being placed, -1 none */
    int paletteScroll;
    bool dragging;
    double dragOffX, dragOffY;   /* object anchor - mouse (world px) */
    bool dragMoved;
    bool panning;
    bool snap;
    int grid;                /* px */
    bool showPanels;
    Stage undo[UNDO_MAX];
    int nundo;
    Stage redo[UNDO_MAX];
    int nredo;
    bool dirty;
    int saveAsId;            /* "save as stage N" target */
    int escArmed;            /* frames left to confirm leaving with changes */
    int hoverPart;
} Editor;

typedef struct App {
    SDL_Window *win;
    SDL_Renderer *ren;
    bool quit;

    /* game data */
    GameData *gd;
    GdLang lang;
    char gameDir[1024];
    char gdError[512];
    StageInfo *info;
    int ninfo;
    char *errandsWord;       /* textresource row 1: the ticker's prefix word */
    char **partText;         /* partsdata_u.csv, one row per part type */
    int npartText;
    GameFont font;
    bool haveFont;

    /* paths */
    char cfgPath[1024];      /* config file (next to the executable) */
    char modDir[1024];       /* where edited stages are saved */
    bool useOverrides;
    float textSpeed;         /* ticker scroll speed, 1 = the game's 60 px/s */
    int contStage;           /* progress: the stage Continue opens (exe save +0) */
    uint8_t cleared[32];     /* progress: a bit per cleared stage id (exe save +4) */
    bool demoToStageSel;     /* a cutscene picked on the stage select returns there */

    Screen screen;

    /* stage select */
    int selCursor;
    int selScroll;
    int *selIds;             /* stage ids shown in the list */
    int nselIds;

    /* current stage */
    int stageId;             /* 0 = unnamed custom file */
    bool stageFromOverride;
    char stageFile[1024];    /* custom file opened with --file, else "" */
    Stage stage;             /* editor working copy / play source */
    bool haveStage;
    Sim sim;
    bool haveSim;

    Camera cam;
    SDL_FRect view;          /* world viewport on screen */

    /* play */
    bool paused;
    bool playFromEditor;
    double acc;
    /* --place TYPE,X,Y[,ANGLE]: parts put down before a headless run */
    StageObj prePlace[8];
    int nprePlace;
    bool noDemo;             /* --no-demo: no cutscenes before stages */
    bool debugDraw;          /* draw collision shapes over sprites */
    bool showCoords;         /* K: stage coordinates overlay (--coords) */
    bool texturesOn;
    bool gridOn;             /* the port's placing grid (the game has none); L toggles */
    int liftPart1;           /* sim part drawn last and see-through, + 1 (0 none) */
    float liftAlpha;
    /* while placing: sim parts [dimFrom, dimTo) are the player's, drawn
       darkened, except selPart (+ 1, 0 none), drawn bright and on top */
    int dimFrom, dimTo, selPart1;
    bool stepOnce;

    Editor ed;
    Ui ui;

    /* status line */
    char status[256];
    double statusTime;

    /* timing */
    uint64_t lastCounter;
    double fps;
    double fpsAcc;
    int fpsFrames;
    uint64_t frame;

    /* headless */
    bool headless;
    const char *shotPath;
    int shotFrames;

    /* async folder picker */
    SDL_AtomicInt pickReady;
    char pickPath[1024];
} App;

/* the ticker's scroll speed in game px a second, the same on the play
   screen and in cutscenes: 60 (2 px a 30 Hz frame; an estimate, not yet
   checked against the game) times the Options text speed */
#define TICKER_PX_PER_S 60.0
static inline double ticker_px_per_s(const App *a)
{
    return TICKER_PX_PER_S * (a->textSpeed > 0 ? a->textSpeed : 1);
}

/* main.c */
void app_status(App *a, const char *fmt, ...);
bool app_open_gamedata(App *a, const char *dir);
void app_set_screen(App *a, Screen s);

/* files.c */
void files_init_paths(App *a);
const char *files_root(void);    /* the program's folder; on Android its shared-storage folder */
#ifdef SDL_PLATFORM_ANDROID
void files_android_unpack(SDL_Renderer *ren);
#endif
bool files_load_config(App *a, char *dir, size_t dirsz);
void files_save_config(App *a);
bool files_override_path(App *a, int id, char *out, size_t outsz);
bool files_have_override(App *a, int id);
bool files_load_stage(App *a, int id, bool allowOverride, Stage *out, bool *fromOverride);
bool files_load_stage_file(const char *path, Stage *out);
bool files_save_stage_file(const char *path, const Stage *st);
bool files_save_override(App *a, int id, const Stage *st, char *outPath, size_t outsz);
int files_list_custom_ids(App *a, int **ids);
const char *files_stage_title(App *a, int id);

/* ui.c */
void ui_begin(Ui *ui);
void ui_event(Ui *ui, const SDL_Event *ev);
bool ui_in(const Ui *ui, SDL_FRect r);
void ui_color(SDL_Renderer *r, uint32_t rgba);
void ui_fill(SDL_Renderer *r, SDL_FRect rc, uint32_t rgba);
void ui_frame(SDL_Renderer *r, SDL_FRect rc, uint32_t rgba);
void ui_text(App *a, float x, float y, uint32_t rgba, const char *s);
void ui_textf(App *a, float x, float y, uint32_t rgba, const char *fmt, ...);
float ui_text_width(App *a, const char *s);
bool ui_button(App *a, int id, SDL_FRect r, const char *label);
bool ui_toggle(App *a, int id, SDL_FRect r, const char *label, bool *v);
/* Numeric field: click to type, wheel to change (shift x10), Enter commits.
   Returns true when *v changed. */
bool ui_int_field(App *a, int id, SDL_FRect r, int32_t *v, int32_t lo, int32_t hi, int32_t step);
bool ui_hex_field(App *a, int id, SDL_FRect r, uint32_t *v);

/* font.c */
bool font_load(App *a);
void font_free(App *a);
/* Draws UTF-8 text; ASCII uses SDL's debug font, everything else the
   game's own 12x12 font. Returns the advance in pixels. */
float font_draw(App *a, float x, float y, uint32_t rgba, const char *s);
float font_width(App *a, const char *s);
/* the game's own text look: ASCII from font8, the rest from font16.
   halfAdv / fullAdv: the step after a half-width (ASCII) / full-width
   character: 6 and 12 in speech bubbles (exe text measure 0x459f20), 7 and
   14 in the scrolling ticker (measured from the PC build). */
#define TEXT_BUBBLE 6, 12
#define TEXT_TICKER 7, 14
float font_draw_game(App *a, float x, float y, uint32_t rgba, const char *s, int halfAdv, int fullAdv);
float font_width_game(App *a, const char *s, int halfAdv, int fullAdv);
/* label.c: button lettering in the style of the game's button art; unit =
   window size of one game pixel, px = letter size in game px */
float label_width(App *a, const char *text, int px);
void label_draw(App *a, float x, float y, float unit, int px, const char *text, uint32_t outline, int align);
void game_button(App *a, SDL_FRect r, float unit, bool hot, const char *text);
void label_free(void);
/* title.c: the LukPlus logo, the title screen and the progress save */
void splash_enter(App *a);
void splash_frame(App *a, double dt);
void splash_key(App *a, SDL_Keycode k);
void title_enter(App *a);
void title_frame(App *a, double dt);
void title_key(App *a, SDL_Keycode k);
void app_note_stage_start(App *a);
bool app_stage_cleared(const App *a, int id);
/* stagesel.c: the game's stage select (exe scene 0x4330c0) */
void stagesel_enter(App *a);
void stagesel_frame(App *a, double dt);
void stagesel_key(App *a, SDL_Keycode k);
int story_len(void);
int story_entry(int i);
void app_note_stage_clear(App *a);
#define FONT_LINE_H 13

/* view.c */
void view_fit(App *a);
void view_world_to_screen(const App *a, double wx, double wy, float *sx, float *sy);
void view_screen_to_world(const App *a, float sx, float sy, double *wx, double *wy);
void view_zoom_set(App *a, float sx, float sy, double zoom);
void view_zoom_at(App *a, float sx, float sy, double factor);
void view_draw_world(App *a, bool editing);
void view_draw_part_outline(App *a, int part, uint32_t rgba);
uint32_t view_part_color(int type);
void view_textures_free(App *a);

/* menu.c */
void nodata_frame(App *a);
void nodata_key(App *a, SDL_Keycode k);
void select_enter(App *a);
void select_frame(App *a);
void select_key(App *a, SDL_Keycode k, SDL_Keymod mod);

/* editor.c */
void editor_enter(App *a);
void editor_frame(App *a);
void editor_key(App *a, SDL_Keycode k, SDL_Keymod mod);
void editor_reset_history(App *a);
void editor_new_stage(App *a);

/* play.c */
void play_enter(App *a, bool fromEditor);
/* demo.c: cutscenes (data/demo/scriptNNN.dat) */
SDL_Texture *view_tex(App *a, int idx);
void view_draw_cell_screen(App *a, int set, int cell, float sx, float sy, float z, bool mirror);
/* opacity of the sprites drawn next (1 = solid); returns the previous one */
float view_sprite_alpha(float alpha);
/* the script the story plays before `stage` (-1: none) */
int demo_script_before(int stage);
/* plays script `script`, then enters play mode for a->stageId when
   thenPlay is set (else returns to the stage list) */
void demo_enter(App *a, int script, bool thenPlay);

/* audio.c: the game's music (BGM numbers as the exe's, see audio.c) */
#define MUSIC_TRACKS 13
#define MUSIC_TITLE 0
#define MUSIC_MENU 1              /* "OPTION": the menus */
#define MUSIC_STAGE_DEFAULT 2     /* "HIMAWARI" */
#define MUSIC_POST_CLEAR 12
void music_init(App *a);
void music_shutdown(void);
void music_set_bank(App *a);      /* after the game data is opened */
int music_track_for_word(const char *word);   /* stage data's BGM word, -1 unknown */
void music_play(int track);       /* no change when that track is already on */
void music_restart(int track);
void music_fade_out(int frames);  /* game frames (1/30 s); 0 stops at once */
void music_stop(void);
void music_set_volume(float v);   /* 0 .. 1 */
float music_volume(void);
/* sound effects (SE numbers as the exe's 0x470500) */
enum {                            /* what the exe plays them for */
    SE_CLEAR = 0,                 /* stage clear (0x4312ec) */
    SE_DECIDE = 1,                /* a menu button pressed */
    SE_CANCEL = 2,                /* inventory slot let go (0x43e090..) */
    SE_PAGE = 3,                  /* stage select page turn (0x433790) */
    SE_INV_PICK = 4,              /* inventory slot taken, parts cleared (0x43eb90) */
    SE_PART_GRAB = 5,             /* a part taken in hand (0x43f6de) */
    SE_PART_TURN = 6,             /* rotate (0x43ec40, 0x43effb) */
    SE_PART_REMOVE = 7,           /* a part put away, stage reset (0x43f453, 0x43dadc) */
};
void sfx_prepare(App *a);         /* done by music_set_bank */
/* options.c: the Options screen, over any screen (F2) */
bool options_is_open(void);
void options_show(App *a);
void options_key(App *a, SDL_Keycode k);
void options_frame(App *a);       /* after the screen below is drawn */
void sfx_play(int n);
void sfx_stop_all(void);          /* 0x470530, at every scene change */
void sfx_set_volume(float v);     /* 0 .. 1 */
float sfx_volume(void);
/* stage select / command line: cutscene first when the story has one */
void app_start_stage(App *a);
/* menu.c: load stage `id` (overrides first when enabled) as a->stage */
bool app_open_stage(App *a, int id);
void demo_frame(App *a, double dt);
void demo_key(App *a, SDL_Keycode k, SDL_Keymod mod);
void play_frame(App *a, double dt);
void play_key(App *a, SDL_Keycode k, SDL_Keymod mod);

#endif
