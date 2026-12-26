/*
 * main.c - entry point, game-data opening, main loop, headless screenshots.
 *
 *   coropata [GAMEDIR] [--lang jp|us] [--stage N] [--edit] [--file PATH]
 *            [--screenshot OUT.bmp] [--frames N]
 *
 * GAMEDIR is the user's own Coropata install (the folder holding
 * coropata.exe and data/). It is also taken from $CORO_GAME_DIR or the
 * settings file. An editable assets folder exported from the install
 * (coroextract GAMEDIR export DIR) works in its place, and one called
 * assets/ beside the program (or one folder up) is used without asking.
 * Without readable game data only the "point me at your install" screen is
 * shown: nothing of the game ships with this program.
 *
 * --screenshot runs N frames (default 60) with the offscreen video driver
 * and writes the final frame to a BMP, for checking rendering without a
 * display.
 */
#include "app.h"
#include "play_internal.h"
#ifdef SDL_PLATFORM_ANDROID
#include <SDL3/SDL_main.h>    /* SDL's Android activity calls SDL_main */
#endif

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void app_status(App *a, const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(a->status, sizeof a->status, fmt, ap);
    va_end(ap);
    a->statusTime = 4.0;
    if (a->headless) SDL_Log("%s", a->status);
}

static void free_info(App *a)
{
    if (a->info) stageinfo_free(a->info, a->ninfo);
    free(a->errandsWord);
    a->errandsWord = NULL;
    csv_lines_free(a->partText, a->npartText);
    a->partText = NULL;
    a->npartText = 0;
    a->info = NULL;
    a->ninfo = 0;
}

bool app_open_gamedata(App *a, const char *dir)
{
    char path[1024];
    snprintf(path, sizeof path, "%s", dir);
    /* Accept coropata.exe (or any file) dropped/passed instead of its folder. */
    SDL_PathInfo pi;
    if (SDL_GetPathInfo(path, &pi) && pi.type == SDL_PATHTYPE_FILE) {
        char *slash = strrchr(path, '/');
        char *bslash = strrchr(path, '\\');
        if (bslash && (!slash || bslash > slash)) slash = bslash;
        if (slash) *slash = 0; else snprintf(path, sizeof path, ".");
    }
    char err[512] = "";
    GameData *gd = gd_open(path, a->lang, err, sizeof err);
    if (!gd) {
        snprintf(a->gdError, sizeof a->gdError, "%s", err[0] ? err : "unknown error");
        return false;
    }
    view_textures_free(a);
    font_free(a);
    free_info(a);
    if (a->gd) gd_close(a->gd);
    a->gd = gd;
    a->gdError[0] = 0;
    snprintf(a->gameDir, sizeof a->gameDir, "%s", path);
    a->ninfo = stageinfo_load(gd, &a->info);
    free(a->errandsWord);
    a->errandsWord = textres_line(gd, 1);
    csv_lines_free(a->partText, a->npartText);
    a->partText = csv_lines_load(gd, "data/stage/partsdata_u.csv", &a->npartText);
    if (a->ninfo < 0) a->ninfo = 0;
    font_load(a);
    music_set_bank(a);
    files_save_config(a);
    return true;
}

void app_set_screen(App *a, Screen s)
{
    a->ui.focus = 0;
    sfx_stop_all();   /* as every scene set-up of the exe (0x470530) */
    if (s == SCR_SELECT) {
        a->screen = SCR_SELECT;
        select_enter(a);
    } else if (s == SCR_EDIT) {
        a->screen = SCR_EDIT;
        editor_enter(a);
    } else {
        a->screen = s;
    }
}

/* An editable assets folder beside the program (assets/), or one level up
   (a build folder inside the source tree), or in the current folder. It
   comes before the settings file's game folder. */
static bool find_assets_dir(char *out, size_t outsz)
{
    const char *base = files_root();
    const char *tries[3][2] = { { base, "assets" }, { base, "../assets" }, { "", "assets" } };
    for (int i = 0; i < 3; i++) {
        if (!tries[i][0]) continue;
        char marker[1200];
        SDL_snprintf(out, outsz, "%s%s", tries[i][0], tries[i][1]);
        SDL_snprintf(marker, sizeof marker, "%s/%s", out, GD_ASSETS_MARKER);
        SDL_PathInfo pi;
        if (SDL_GetPathInfo(marker, &pi) && pi.type == SDL_PATHTYPE_FILE) return true;
    }
    return false;
}

/* ------------------------------------------------------------------ */

static void usage(void)
{
    fprintf(stderr,
        "usage: coropata [GAMEDIR] [--lang jp|us] [--stage N] [--edit] [--file PATH]\n"
        "                [--screenshot OUT.bmp] [--frames N] [--place TYPE,X,Y[,ANGLE]]\n"
        "                [--demo SCRIPT] [--no-demo] [--coords]\n"
        "GAMEDIR: your Coropata install (folder with coropata.exe and data/),\n"
        "or an assets folder made by `coroextract GAMEDIR export DIR`.\n"
        "Also read from $CORO_GAME_DIR, an assets/ folder beside the program,\n"
        "or the settings file.\n");
}

typedef struct Args {
    int place[8][4];
    int demo;
    bool noDemo, coords;
    int nplace;
    const char *dir;
    const char *lang;
    int stage;
    bool edit;
    const char *file;
    const char *shot;
    int frames;
} Args;

static bool parse_args(int argc, char **argv, Args *o)
{
    memset(o, 0, sizeof *o);
    o->demo = -1;
    o->frames = 60;
    for (int i = 1; i < argc; i++) {
        const char *s = argv[i];
        bool more = i + 1 < argc;
        if (!strcmp(s, "--lang") && more) o->lang = argv[++i];
        else if (!strcmp(s, "--stage") && more) o->stage = atoi(argv[++i]);
        else if (!strcmp(s, "--edit")) o->edit = true;
        else if (!strcmp(s, "--file") && more) o->file = argv[++i];
        else if (!strcmp(s, "--screenshot") && more) o->shot = argv[++i];
        else if (!strcmp(s, "--frames") && more) o->frames = atoi(argv[++i]);
        else if (!strcmp(s, "--demo") && more) o->demo = atoi(argv[++i]);
        else if (!strcmp(s, "--no-demo")) o->noDemo = true;
        else if (!strcmp(s, "--coords")) o->coords = true;
        else if (!strcmp(s, "--place") && more) {
            int t = 0, ang = -1; double x = 0, y = 0;
            if (sscanf(argv[++i], "%d,%lf,%lf,%d", &t, &x, &y, &ang) >= 3 && o->nplace < 8) {
                o->place[o->nplace][0] = t; o->place[o->nplace][1] = (int)(x * 4096);
                o->place[o->nplace][2] = (int)(y * 4096); o->place[o->nplace][3] = ang; o->nplace++;
            }
        }
        else if (!strcmp(s, "-h") || !strcmp(s, "--help")) { usage(); return false; }
        else if (s[0] == '-') { fprintf(stderr, "unknown option %s\n", s); usage(); return false; }
        else o->dir = s;
    }
    if (o->frames < 1) o->frames = 1;
    return true;
}

static bool save_screenshot(App *a)
{
    SDL_Surface *s = SDL_RenderReadPixels(a->ren, NULL);
    if (!s) { SDL_Log("RenderReadPixels failed: %s", SDL_GetError()); return false; }
    bool ok = SDL_SaveBMP(s, a->shotPath);
    if (!ok) SDL_Log("SaveBMP failed: %s", SDL_GetError());
    else SDL_Log("wrote %s (%dx%d)", a->shotPath, s->w, s->h);
    SDL_DestroySurface(s);
    return ok;
}

static void open_initial_stage(App *a, const Args *args)
{
    if (args->file) {
        Stage st;
        if (!files_load_stage_file(args->file, &st)) {
            app_status(a, "Could not read stage file %s", args->file);
            return;
        }
        if (a->haveStage) stage_free(&a->stage);
        a->stage = st;
        a->haveStage = true;
        a->stageId = 0;
        a->stageFromOverride = false;
        snprintf(a->stageFile, sizeof a->stageFile, "%s", args->file);
        editor_reset_history(a);
        if (args->edit) app_set_screen(a, SCR_EDIT); else if (args->demo >= 0) demo_enter(a, args->demo, false); else app_start_stage(a);
        return;
    }
    if (args->demo >= 0 && args->stage <= 0) { demo_enter(a, args->demo, false); return; }
    if (args->stage > 0) {
        Stage st;
        bool fromOv = false;
        if (!files_load_stage(a, args->stage, a->useOverrides, &st, &fromOv)) {
            app_status(a, "Could not load stage %03d", args->stage);
            return;
        }
        if (a->haveStage) stage_free(&a->stage);
        a->stage = st;
        a->haveStage = true;
        a->stageId = args->stage;
        a->stageFromOverride = fromOv;
        a->stageFile[0] = 0;
        editor_reset_history(a);
        if (args->edit) app_set_screen(a, SCR_EDIT); else if (args->demo >= 0) demo_enter(a, args->demo, false); else app_start_stage(a);
    }
}

static void dispatch_key(App *a, const SDL_KeyboardEvent *k);

static void test_clicks(App *a)
{
    static int nframe;
    nframe++;
    /* testing: COROPATA_CLICKS="frame:x,y;..." clicks at frame coordinates
       (DS px of the PC frame) on those frames of a headless run;
       "frame:Kc" presses the key c; "frame:Mx,y" drags there with the
       button held, "frame:Ux,y" lets go there, "frame:F2" presses F2,
       "frame:Wx,y" clicks at logical screen px */
    const char *ck = a->headless ? getenv("COROPATA_CLICKS") : NULL;
    for (const char *c = ck; c && *c;) {
        int f; float x, y; char key;
        if (sscanf(c, "%d:M%f,%f", &f, &x, &y) == 3 || sscanf(c, "%d:U%f,%f", &f, &x, &y) == 3) {
            /* "frame:Mx,y" moves with the button held, "frame:Ux,y" releases */
            if (f == nframe) {
                bool held = strchr(c, 'M') && strchr(c, 'M') < strchr(c, ',');
                a->ui.mx = frame_x0() + x * frame_zoom();
                a->ui.my = frame_y0() + y * frame_zoom();
                a->ui.pressed[1] = false;
                a->ui.down[1] = held;
                a->ui.consumed = false;
            }
        }
        else if (sscanf(c, "%d:W%f,%f", &f, &x, &y) == 3 && (f == nframe || f + 1 == nframe)) {
            /* "frame:Wx,y" clicks at logical screen px */
            a->ui.mx = x;
            a->ui.my = y;
            a->ui.pressed[1] = f == nframe;
            a->ui.down[1] = f == nframe;
            a->ui.consumed = false;
        }
        else if (sscanf(c, "%d:F%c", &f, &key) == 2 && key == '2') {
            /* "frame:F2" presses F2, as the event loop handles it */
            if (f == nframe) { if (options_is_open()) options_key(a, SDLK_F2); else options_show(a); }
        }
        else if (sscanf(c, "%d:K%c", &f, &key) == 2) {
            if (f == nframe) dispatch_key(a, &(SDL_KeyboardEvent){ .key = (SDL_Keycode)key });   /* "frame:Kg" presses g */
        }
        else if (sscanf(c, "%d:%f,%f", &f, &x, &y) == 3 && (f == nframe || f + 1 == nframe)) {
            a->ui.mx = frame_x0() + x * frame_zoom();
            a->ui.my = frame_y0() + y * frame_zoom();
            a->ui.pressed[1] = f == nframe;
            a->ui.down[1] = f == nframe;
            a->ui.consumed = false;
        }
        c = strchr(c, ';');
        if (c) c++;
    }
}

static void handle_drop(App *a, const char *path)
{
    if (!path) return;
    if (a->screen == SCR_NODATA) {
        if (app_open_gamedata(a, path)) app_set_screen(a, SCR_SELECT);
        return;
    }
    size_t n = strlen(path);
    if (n > 4 && SDL_strcasecmp(path + n - 4, ".dat") == 0) {
        Stage st;
        if (!files_load_stage_file(path, &st)) { app_status(a, "Not a stage file: %s", path); return; }
        if (a->haveStage) stage_free(&a->stage);
        a->stage = st;
        a->haveStage = true;
        a->stageId = 0;
        a->stageFromOverride = false;
        snprintf(a->stageFile, sizeof a->stageFile, "%s", path);
        editor_reset_history(a);
        app_set_screen(a, SCR_EDIT);
        app_status(a, "Opened %s", path);
    } else if (app_open_gamedata(a, path)) {
        app_set_screen(a, SCR_SELECT);
        app_status(a, "Game data: %s", a->gameDir);
    }
}

static void dispatch_key(App *a, const SDL_KeyboardEvent *k)
{
    if (a->ui.focus) return;          /* a text field is being edited */
    switch (a->screen) {
    case SCR_NODATA: nodata_key(a, k->key); break;
    case SCR_SELECT: select_key(a, k->key, k->mod); break;
    case SCR_EDIT:   editor_key(a, k->key, k->mod); break;
    case SCR_PLAY:   play_key(a, k->key, k->mod); break;
    case SCR_DEMO:   demo_key(a, k->key, k->mod); break;
    case SCR_SPLASH: splash_key(a, k->key); break;
    case SCR_TITLE:  title_key(a, k->key); break;
    case SCR_STAGESEL: stagesel_key(a, k->key); break;
    }
}

int g_appW = APP_W_BASE;

/* The PC build's play screen is 208 game px high and as wide as the
   window's shape makes it (0x4bc97c = window w * 208 / window h), so it
   fills the window. The play screen does the same here: 480 logical px
   high, the width from the window. Other screens keep 640x480. */
static void update_logical_size(App *a)
{
    int want = APP_W_BASE, ww = 0, wh = 0;
    if (a->screen == SCR_PLAY && !a->playFromEditor && !a->debugDraw &&
        SDL_GetWindowSize(a->win, &ww, &wh) && ww > 0 && wh > 0) {
        /* Phones: keep clear of a camera hole or rounded corner on either
           short edge. The safe area is the whole window on a desktop, so
           this changes nothing there. The letterbox centres the screen, so
           the wider of the two side insets is kept on both sides. */
        SDL_Rect safe;
        int mx = 0;
        if (SDL_GetWindowSafeArea(a->win, &safe) && safe.w > 0) {
            int l = safe.x, r = ww - (safe.x + safe.w);
            mx = l > r ? l : r;
            if (mx < 0 || mx > ww / 8) mx = mx < 0 ? 0 : ww / 8;
        }
        want = (int)((double)APP_H * (ww - 2 * mx) / wh + 0.5);
        if (want < APP_W_MIN) want = APP_W_MIN;
    }
    if (want != g_appW) {
        g_appW = want;
        SDL_SetRenderLogicalPresentation(a->ren, g_appW, APP_H, SDL_LOGICAL_PRESENTATION_LETTERBOX);
    }
}

static void draw_status(App *a, double dt)
{
    if (a->statusTime <= 0 || !a->status[0]) return;
    a->statusTime -= dt;
    float w = ui_text_width(a, a->status) + 8;
    if (w > APP_W) w = APP_W;
    SDL_FRect r = { 0, APP_H - 13, w, 13 };
    ui_fill(a->ren, r, 0x000000c0);
    ui_text(a, 4, APP_H - 11, 0xffe080ff, a->status);
}

int main(int argc, char **argv)
{
    Args args;
    if (!parse_args(argc, argv, &args)) return 2;

    static App app;     /* large (undo stacks); keep it off the stack */
    App *a = &app;
    a->lang = GD_LANG_US;
    a->useOverrides = true;
    a->textSpeed = 1.0f;
    a->texturesOn = true;
    a->gridOn = true;
    a->ed.sel = -1;
    a->ed.placeType = -1;
    a->ed.showPanels = true;
    a->ed.grid = 4;
    a->ed.snap = true;
    a->headless = args.shot != NULL;
    /* headless stage shots skip the story cutscene unless --demo asks for one */
    a->noDemo = args.noDemo || a->headless;
    a->showCoords = args.coords;
    for (int i = 0; i < args.nplace && i < 8; i++) {
        int t = args.place[i][0];
        if (t < 0 || t >= PART_COUNT) continue;
        StageObj *o = &a->prePlace[a->nprePlace++];
        memset(o, 0, sizeof *o);
        o->type = (uint32_t)t;
        o->x = args.place[i][1];
        o->y = args.place[i][2];
        o->angle = (uint16_t)(args.place[i][3] >= 0 ? args.place[i][3] : (int)g_partInfo[t].desc[7]);
        o->param = g_partInfo[t].desc[8];
        /* exact centres, as corosolve logs them: no snapping here (the
           game's snap is not idempotent and would move a logged spot) */
    }
    a->shotPath = args.shot;
    a->shotFrames = args.frames;

    if (a->headless && !SDL_getenv("SDL_VIDEO_DRIVER"))
        SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "offscreen");
    SDL_SetAppMetadata("Coropata port", "0.1", "coropata-port");
#ifdef SDL_PLATFORM_ANDROID
    SDL_SetHint(SDL_HINT_ORIENTATIONS, "LandscapeLeft LandscapeRight");
#endif
    if (!SDL_Init(SDL_INIT_VIDEO)) {
        fprintf(stderr, "SDL_Init failed: %s\n", SDL_GetError());
        return 1;
    }
    /* the PC build's window: a 960x720 client area */
    int ww = a->headless ? APP_W_BASE : 960, wh = a->headless ? APP_H : 720;
    /* testing: COROPATA_WINDOW=WxH sets a headless run's window size */
    const char *wsz = a->headless ? getenv("COROPATA_WINDOW") : NULL;
    if (wsz && sscanf(wsz, "%dx%d", &ww, &wh) != 2) { ww = APP_W_BASE; wh = APP_H; }
    SDL_WindowFlags wflags = SDL_WINDOW_RESIZABLE;
#ifdef SDL_PLATFORM_ANDROID
    /* Fullscreen hides the status and navigation bars (immersive mode).
       Without it, Android 15 draws them over the game, covering the
       ticker at the top and the column at the edge. */
    wflags |= SDL_WINDOW_FULLSCREEN;
#endif
    if (!SDL_CreateWindowAndRenderer("Coropata port", ww, wh, wflags, &a->win, &a->ren)) {
        fprintf(stderr, "window/renderer failed: %s\n", SDL_GetError());
        SDL_Quit();
        return 1;
    }
    SDL_SetRenderLogicalPresentation(a->ren, APP_W, APP_H, SDL_LOGICAL_PRESENTATION_LETTERBOX);
    SDL_SetRenderDrawBlendMode(a->ren, SDL_BLENDMODE_BLEND);
    SDL_SetRenderVSync(a->ren, a->headless ? 0 : 1);
    music_init(a);

#ifdef SDL_PLATFORM_ANDROID
    files_android_unpack(a->ren);
#endif
    files_init_paths(a);
    char cfgDir[1024] = "";
    bool haveCfgDir = files_load_config(a, cfgDir, sizeof cfgDir);
    if (args.lang) a->lang = (!SDL_strcasecmp(args.lang, "jp") || !SDL_strcasecmp(args.lang, "ja")) ? GD_LANG_JP : GD_LANG_US;

    const char *env = SDL_getenv("CORO_GAME_DIR");
    char assetsDir[1024];
    bool haveAssets = find_assets_dir(assetsDir, sizeof assetsDir);
#ifdef SDL_PLATFORM_ANDROID
    /* an install folder copied beside the program as COROPATA/ */
    if (!haveAssets) {
        SDL_PathInfo pi;
        SDL_snprintf(assetsDir, sizeof assetsDir, "%sCOROPATA", files_root());
        haveAssets = SDL_GetPathInfo(assetsDir, &pi) && pi.type == SDL_PATHTYPE_DIRECTORY;
    }
#endif
    const char *dir = args.dir ? args.dir : (env && *env) ? env : haveAssets ? assetsDir : haveCfgDir ? cfgDir : NULL;
    a->screen = SCR_NODATA;
    if (dir && app_open_gamedata(a, dir)) {
        app_set_screen(a, SCR_SELECT);
        if (!args.file && args.stage <= 0 && args.demo < 0 && !args.edit && !a->headless) splash_enter(a);
        else open_initial_stage(a, &args);
        /* testing: COROPATA_SHOT_TITLE=1 (title) or =logo shoots those screens */
        const char *ts = a->headless ? getenv("COROPATA_SHOT_TITLE") : NULL;
        if (ts) { if (!strcmp(ts, "logo")) splash_enter(a); else if (!strcmp(ts, "select")) stagesel_enter(a); else title_enter(a); }
    } else if (!dir) {
        snprintf(a->gdError, sizeof a->gdError, "no game folder given");
    }

    a->lastCounter = SDL_GetPerformanceCounter();
    int framesLeft = a->shotFrames;
    while (!a->quit) {
        uint64_t now = SDL_GetPerformanceCounter();
        double dt = (double)(now - a->lastCounter) / (double)SDL_GetPerformanceFrequency();
        a->lastCounter = now;
        if (a->headless) dt = 1.0 / 60.0;     /* deterministic frame pacing */
        if (dt > 0.25) dt = 0.25;
        a->fpsAcc += dt;
        a->fpsFrames++;
        if (a->fpsAcc >= 0.5) { a->fps = a->fpsFrames / a->fpsAcc; a->fpsAcc = 0; a->fpsFrames = 0; }

        ui_begin(&a->ui);
        SDL_Event ev;
        while (SDL_PollEvent(&ev)) {
            SDL_ConvertEventToRenderCoordinates(a->ren, &ev);
            /* Android's Back button acts as Escape */
            if ((ev.type == SDL_EVENT_KEY_DOWN || ev.type == SDL_EVENT_KEY_UP) && ev.key.key == SDLK_AC_BACK)
                ev.key.key = SDLK_ESCAPE;
            ui_event(&a->ui, &ev);
            switch (ev.type) {
            case SDL_EVENT_QUIT: a->quit = true; break;
            case SDL_EVENT_KEY_DOWN:
                if (options_is_open()) options_key(a, ev.key.key);
                else if (ev.key.key == SDLK_F2 && a->screen != SCR_NODATA && !a->ui.focus) options_show(a);
                else dispatch_key(a, &ev.key);
                break;
            case SDL_EVENT_DROP_FILE: handle_drop(a, ev.drop.data); break;
            default: break;
            }
        }

        update_logical_size(a);
        SDL_SetRenderDrawColor(a->ren, 0, 0, 0, 255);
        SDL_RenderClear(a->ren);
        /* with Options open the screen below is drawn but stands still and
           gets no mouse */
        if (a->headless) test_clicks(a);   /* before the save, so test clicks reach Options too */
        bool opts = options_is_open();
        Ui uiSaved = a->ui;
        if (opts) {
            dt = 0;
            for (int b = 0; b < 4; b++) a->ui.down[b] = a->ui.pressed[b] = a->ui.released[b] = false;
            a->ui.wheel = 0;
            a->ui.mx = a->ui.my = -1e6f;
        }
        switch (a->screen) {
        case SCR_NODATA: nodata_frame(a); break;
        case SCR_SELECT: select_frame(a); break;
        case SCR_EDIT:   editor_frame(a); break;
        case SCR_PLAY:   play_frame(a, dt); break;
        case SCR_DEMO:   demo_frame(a, dt); break;
        case SCR_SPLASH: splash_frame(a, dt); break;
        case SCR_TITLE:  title_frame(a, dt); break;
        case SCR_STAGESEL: stagesel_frame(a, dt); break;
        }
        if (opts) {
            a->ui = uiSaved;
            options_frame(a);
        }
        /* a text field that was not drawn this frame loses focus */
        if (a->ui.focus && !a->ui.focusSeen) { a->ui.focus = 0; SDL_StopTextInput(a->win); }
        draw_status(a, dt);
        a->frame++;

        if (a->headless && --framesLeft <= 0) {
            save_screenshot(a);
            a->quit = true;
        }
        SDL_RenderPresent(a->ren);
    }

    if (a->haveSim) sim_free(&a->sim);
    if (a->haveStage) stage_free(&a->stage);
    editor_reset_history(a);
    free(a->selIds);
    view_textures_free(a);
    font_free(a);
    free_info(a);
    music_shutdown();
    if (a->gd) gd_close(a->gd);
    label_free();
    SDL_DestroyRenderer(a->ren);
    SDL_DestroyWindow(a->win);
    SDL_Quit();
    return 0;
}
