/* The desktop window (Windows, Linux) of the native port. It holds no part of the game: it plays the ROM the user chooses. */
#include "../core/host.h"
#include "font.h"
#include <SDL.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <windows.h>
#include <commdlg.h>
#include <shellapi.h>
#endif

static SDL_Window *win; static SDL_Renderer *ren; static SDL_Texture *tex; static SDL_AudioDeviceID snd; static SDL_GameController *pads[4];
static char dir[1024], rom[1024], note[96]; static uint32_t note_end; static int side, smooth, playing, muted;
static const char *HELP = "Arrows - move            Z - A (jump)\nX - B (pick up, throw)   S - X\nA - Y                    Q / W - L / R\nEnter - START            Right Shift - SELECT\nMouse on the lower screen - stylus\n\nF5 / F9 - quick save / quick load\nTab (hold) - fast forward\nF2 - screens one above the other / side by side\nF3 - sharp / smooth picture\nF4 - sound on / off\nF11 - full screen\nF10 - choose another ROM\nEsc - quit\n\nA game controller works as well.\nThe game's own save is written by itself.";

static void say(const char *s) { snprintf(note, sizeof note, "%s", s); note_end = SDL_GetTicks() + 2500; }
static char *in_dir(const char *n) { static char b[4][1100]; static int k; k = (k + 1) & 3; snprintf(b[k], sizeof b[k], "%s%s", dir, n); return b[k]; }
static void keep(void) { FILE *f = h_fopen(in_dir("settings.txt"), "wb"); if (f) { fprintf(f, "%d %d %d\n%s\n", side, smooth, muted, rom); fclose(f); } }
static void recall(void) {
    FILE *f = h_fopen(in_dir("settings.txt"), "rb"); if (!f) return;
    char l[1100]; if (fgets(l, sizeof l, f)) sscanf(l, "%d %d %d", &side, &smooth, &muted);
    if (fgets(l, sizeof rom, f)) { l[strcspn(l, "\r\n")] = 0; snprintf(rom, sizeof rom, "%s", l); }
    fclose(f);
}
static int ask_rom(char *out, int n) {
#ifdef _WIN32
    wchar_t f[1024] = L""; OPENFILENAMEW o; memset(&o, 0, sizeof o); o.lStructSize = sizeof o; o.lpstrFilter = L"Nintendo DS ROM (*.nds)\0*.nds\0All files\0*.*\0"; o.lpstrFile = f; o.nMaxFile = 1024; o.lpstrTitle = L"Choose your Rocket Slime ROM (USA)"; o.Flags = OFN_FILEMUSTEXIST | OFN_NOCHANGEDIR;
    return GetOpenFileNameW(&o) && WideCharToMultiByte(CP_UTF8, 0, f, -1, out, n, 0, 0) > 0;
#else
    static const char *T[] = {"zenity --file-selection --title='Choose your Rocket Slime ROM (USA)' --file-filter='*.nds' 2>/dev/null", "kdialog --getopenfilename . '*.nds' 2>/dev/null"};
    static const char *P[] = {"command -v zenity >/dev/null 2>&1", "command -v kdialog >/dev/null 2>&1"};
    for (int i = 0; i < 2; i++) { if (system(P[i])) continue; FILE *p = popen(T[i], "r"); if (!p) continue; out[0] = 0; char *r = fgets(out, n, p); pclose(p); if (!r) return 0; out[strcspn(out, "\n")] = 0; return out[0] != 0; }
    return 0;
#endif
}
static int start(const char *f) {
    const char *bad = h_open(f, in_dir("rocketslime.sav"));
    if (bad) { playing = 0; say(bad); SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Rocket Slime port", bad, win); return 0; }
    if (f != rom) snprintf(rom, sizeof rom, "%s", f);
    keep(); playing = 1; say("F1 - keys"); return 1;
}
static void text(int x, int y, int s, const char *t) {
    for (int x0 = x; *t; t++) {
        if (*t == '\n') { x = x0; y += 17 * s; continue; }
        int c = (unsigned char)*t - 32; if (c < 0 || c > 94) c = 31;
        for (int r = 0; r < 16; r++) for (int b = 0; b < 8; b++) if (FONT[c][r] >> b & 1) { SDL_Rect q = {x + b * s, y + r * s, s, s}; SDL_RenderFillRect(ren, &q); }
        x += 8 * s;
    }
}
static void places(SDL_Rect *u, SDL_Rect *d) {                   /* where the two screens go */
    int W, H; SDL_GetRendererOutputSize(ren, &W, &H); float cw = side ? 512.f : 256.f, ch = side ? 192.f : 384.f, s = W / cw < H / ch ? W / cw : H / ch;
    int w = (int)(256 * s), h = (int)(192 * s), x = (W - (int)(cw * s)) / 2, y = (H - (int)(ch * s)) / 2;
    *u = (SDL_Rect){x, y, w, h}; *d = side ? (SDL_Rect){x + w, y, w, h} : (SDL_Rect){x, y + h, w, h};
}
static void show(int fresh) {
    if (fresh) SDL_UpdateTexture(tex, 0, h_picture(), 256 * 4);
    SDL_SetRenderDrawColor(ren, 0, 0, 0, 255); SDL_RenderClear(ren); int W, H; SDL_GetRendererOutputSize(ren, &W, &H);
    if (playing) { SDL_Rect a = {0, 0, 256, 192}, b = {0, 192, 256, 192}, u, d; places(&u, &d); SDL_RenderCopy(ren, tex, &a, &u); SDL_RenderCopy(ren, tex, &b, &d); }
    else { int s = W >= 480 ? 2 : 1; SDL_SetRenderDrawColor(ren, 120, 200, 255, 255); text(20 * s, 40 * s, s, "Rocket Slime - native port\n\nDrop your ROM on this window\n(USA version, .nds file)\n\nor press F10 to choose it."); }
    if (SDL_GetTicks() < note_end) { int s = W >= 480 ? 2 : 1, n = (int)strlen(note) * 8 * s; SDL_Rect r = {0, H - 22 * s, n + 12 * s, 22 * s}; SDL_SetRenderDrawColor(ren, 0, 0, 0, 255); SDL_RenderFillRect(ren, &r); SDL_SetRenderDrawColor(ren, 255, 255, 255, 255); text(6 * s, H - 19 * s, s, note); }
    SDL_RenderPresent(ren);
}
static uint32_t buttons(void) {
    static const struct { int k; uint32_t b; } KEY[] = {{SDL_SCANCODE_Z, K_A}, {SDL_SCANCODE_X, K_B}, {SDL_SCANCODE_Q, K_L}, {SDL_SCANCODE_W, K_R}, {SDL_SCANCODE_S, K_X}, {SDL_SCANCODE_A, K_Y}, {SDL_SCANCODE_RETURN, K_START}, {SDL_SCANCODE_KP_ENTER, K_START}, {SDL_SCANCODE_RSHIFT, K_SELECT}, {SDL_SCANCODE_BACKSPACE, K_SELECT}, {SDL_SCANCODE_UP, K_UP}, {SDL_SCANCODE_DOWN, K_DOWN}, {SDL_SCANCODE_LEFT, K_LEFT}, {SDL_SCANCODE_RIGHT, K_RIGHT}};
    static const struct { int k; uint32_t b; } PAD[] = {{SDL_CONTROLLER_BUTTON_A, K_B}, {SDL_CONTROLLER_BUTTON_B, K_A}, {SDL_CONTROLLER_BUTTON_X, K_Y}, {SDL_CONTROLLER_BUTTON_Y, K_X}, {SDL_CONTROLLER_BUTTON_LEFTSHOULDER, K_L}, {SDL_CONTROLLER_BUTTON_RIGHTSHOULDER, K_R}, {SDL_CONTROLLER_BUTTON_BACK, K_SELECT}, {SDL_CONTROLLER_BUTTON_START, K_START}, {SDL_CONTROLLER_BUTTON_DPAD_UP, K_UP}, {SDL_CONTROLLER_BUTTON_DPAD_DOWN, K_DOWN}, {SDL_CONTROLLER_BUTTON_DPAD_LEFT, K_LEFT}, {SDL_CONTROLLER_BUTTON_DPAD_RIGHT, K_RIGHT}};
    const Uint8 *k = SDL_GetKeyboardState(0); uint32_t v = 0;
    for (size_t i = 0; i < sizeof KEY / sizeof *KEY; i++) if (k[KEY[i].k]) v |= KEY[i].b;
    if (k[SDL_SCANCODE_LALT] || k[SDL_SCANCODE_RALT]) v &= ~(uint32_t)K_START;
    for (int p = 0; p < 4; p++) if (pads[p]) {
        for (size_t i = 0; i < sizeof PAD / sizeof *PAD; i++) if (SDL_GameControllerGetButton(pads[p], (SDL_GameControllerButton)PAD[i].k)) v |= PAD[i].b;
        int x = SDL_GameControllerGetAxis(pads[p], SDL_CONTROLLER_AXIS_LEFTX), y = SDL_GameControllerGetAxis(pads[p], SDL_CONTROLLER_AXIS_LEFTY);
        v |= (x < -13000 ? K_LEFT : 0) | (x > 13000 ? K_RIGHT : 0) | (y < -13000 ? K_UP : 0) | (y > 13000 ? K_DOWN : 0);
    }
    return v;
}
static int stylus(int *x, int *y) {
    int mx, my, ww, wh, rw, rh; if (!(SDL_GetMouseState(&mx, &my) & SDL_BUTTON_LMASK) || SDL_GetMouseFocus() != win) return 0;
    SDL_GetWindowSize(win, &ww, &wh); SDL_GetRendererOutputSize(ren, &rw, &rh); if (!ww || !wh) return 0;
    SDL_Rect u, d; places(&u, &d); mx = mx * rw / ww - d.x; my = my * rh / wh - d.y; if (mx < 0 || my < 0 || mx >= d.w || my >= d.h) return 0;
    *x = mx * 256 / d.w; *y = my * 192 / d.h; return 1;
}
static void choose(void) { char f[1024]; if (ask_rom(f, sizeof f)) start(f); else if (!playing) say("Drop the .nds file on this window"); }

int main(int argc, char **argv) {
    const char *arg = argc > 1 ? argv[1] : 0; int limit = 0, scale = 2;
#ifdef _WIN32
    static char u8[1024]; int n = 0; wchar_t **w = CommandLineToArgvW(GetCommandLineW(), &n); if (w && n > 1) { WideCharToMultiByte(CP_UTF8, 0, w[1], -1, u8, sizeof u8, 0, 0); arg = u8; }
    SetProcessDPIAware();
#endif
    if (arg && !strcmp(arg, "--help")) { puts("rocketslime [ROM.nds]"); puts(HELP); return 0; }
    if (getenv("RSPC_FRAMES")) limit = atoi(getenv("RSPC_FRAMES"));                       /* for tests: end after so many frames */
    SDL_SetMainReady(); SDL_SetHint(SDL_HINT_RENDER_SCALE_QUALITY, "nearest"); SDL_SetHint(SDL_HINT_MOUSE_FOCUS_CLICKTHROUGH, "1");
    if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_EVENTS)) { fprintf(stderr, "SDL: %s\n", SDL_GetError()); return 1; }
    SDL_InitSubSystem(SDL_INIT_AUDIO); SDL_InitSubSystem(SDL_INIT_GAMECONTROLLER);
    const char *home = getenv("RSPC_DATA"); if (home) snprintf(dir, sizeof dir, "%s/", home); else { char *p = SDL_GetPrefPath("", "RocketSlimePort"); if (p) { snprintf(dir, sizeof dir, "%s", p); SDL_free(p); } }
    recall(); if (arg) snprintf(rom, sizeof rom, "%s", arg);
    SDL_DisplayMode dm; if (!SDL_GetDesktopDisplayMode(0, &dm)) while (384 * (scale + 1) < dm.h - 120 && scale < 6) scale++;
    win = SDL_CreateWindow("Rocket Slime - native port", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED, (side ? 512 : 256) * scale, (side ? 192 : 384) * scale, SDL_WINDOW_RESIZABLE | SDL_WINDOW_ALLOW_HIGHDPI);
    if (win) ren = SDL_CreateRenderer(win, -1, SDL_RENDERER_ACCELERATED); if (win && !ren) ren = SDL_CreateRenderer(win, -1, SDL_RENDERER_SOFTWARE);
    if (ren) tex = SDL_CreateTexture(ren, SDL_PIXELFORMAT_RGB888, SDL_TEXTUREACCESS_STREAMING, 256, 384);
    if (!tex) { SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Rocket Slime port", SDL_GetError(), win); return 1; }
    SDL_SetTextureScaleMode(tex, smooth ? SDL_ScaleModeLinear : SDL_ScaleModeNearest);
    SDL_AudioSpec as; memset(&as, 0, sizeof as); as.freq = H_RATE; as.format = AUDIO_S16SYS; as.channels = 2; as.samples = 512; snd = SDL_OpenAudioDevice(0, 0, &as, 0, 0); if (snd) SDL_PauseAudioDevice(snd, 0);
    if (rom[0]) { FILE *f = h_fopen(rom, "rb"); if (f) { fclose(f); start(rom); } else { rom[0] = 0; if (arg) say("The ROM file was not found"); } }
    if (!playing && !limit) { show(0); choose(); }
    double due = 0, freq = (double)SDL_GetPerformanceFrequency(); int run = 1, n_fr = 0, skipped = 0, drawn = 0; uint32_t t0 = SDL_GetTicks();
    while (run) {
        SDL_Event e;
        while (SDL_PollEvent(&e)) {
            if (e.type == SDL_QUIT) run = 0;
            else if (e.type == SDL_DROPFILE) { start(e.drop.file); SDL_free(e.drop.file); due = 0; }
            else if (e.type == SDL_CONTROLLERDEVICEADDED) { for (int p = 0; p < 4; p++) if (!pads[p]) { pads[p] = SDL_GameControllerOpen(e.cdevice.which); break; } }
            else if (e.type == SDL_CONTROLLERDEVICEREMOVED) { for (int p = 0; p < 4; p++) if (pads[p] && SDL_JoystickInstanceID(SDL_GameControllerGetJoystick(pads[p])) == e.cdevice.which) { SDL_GameControllerClose(pads[p]); pads[p] = 0; } }
            else if (e.type == SDL_KEYDOWN && !e.key.repeat) switch (e.key.keysym.sym) {
                case SDLK_ESCAPE: run = 0; break;
                case SDLK_F1: SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_INFORMATION, "Keys", HELP, win); due = 0; break;
                case SDLK_F2: side = !side; if (!(SDL_GetWindowFlags(win) & (SDL_WINDOW_FULLSCREEN_DESKTOP | SDL_WINDOW_MAXIMIZED))) SDL_SetWindowSize(win, (side ? 512 : 256) * scale, (side ? 192 : 384) * scale), SDL_SetWindowPosition(win, SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED); keep(); break;
                case SDLK_F3: smooth = !smooth; SDL_SetTextureScaleMode(tex, smooth ? SDL_ScaleModeLinear : SDL_ScaleModeNearest); keep(); break;
                case SDLK_F4: muted = !muted; say(muted ? "Sound off" : "Sound on"); keep(); break;
                case SDLK_F5: say(h_store(in_dir("quick.state")) ? "Quick save" : "Quick save failed"); break;
                case SDLK_F9: say(h_load(in_dir("quick.state")) ? "Quick load" : "No quick save"); break;
                case SDLK_F10: choose(); due = 0; break;
                case SDLK_F11: SDL_SetWindowFullscreen(win, SDL_GetWindowFlags(win) & SDL_WINDOW_FULLSCREEN_DESKTOP ? 0 : SDL_WINDOW_FULLSCREEN_DESKTOP); break;
                case SDLK_RETURN: if (e.key.keysym.mod & KMOD_ALT) SDL_SetWindowFullscreen(win, SDL_GetWindowFlags(win) & SDL_WINDOW_FULLSCREEN_DESKTOP ? 0 : SDL_WINDOW_FULLSCREEN_DESKTOP); break;
            }
        }
        if (!playing) { show(0); SDL_Delay(30); if (limit && ++n_fr >= limit) run = 0; continue; }
        int fast = SDL_GetKeyboardState(0)[SDL_SCANCODE_TAB] && !(SDL_GetModState() & KMOD_ALT), x = 0, y = 0, touch = stylus(&x, &y); uint32_t k = buttons();
        if (fast) { for (int i = 0; i < 5; i++) h_frame(k, touch, x, y, i == 4); n_fr += 5; if (snd) SDL_ClearQueuedAudio(snd); show(1); due = 0; if (limit && n_fr >= limit) run = 0; continue; }
        /* one frame every 1/59.83 s; a little sooner or later when the sound queue runs low or full, so sound and picture stay together */
        double now = SDL_GetPerformanceCounter() / freq, step = 1 / H_FPS; if (!due || now - due > .25) due = now;
        uint32_t q = snd ? SDL_GetQueuedAudioSize(snd) / 4 : 0, want = 547 * 4;
        if (snd) step *= q > want + 547 ? 1.01 : q < want - 547 ? .97 : 1;
        while (now < due) { double w = due - now; if (w > .002) SDL_Delay((Uint32)((w - .001) * 1000)); now = SDL_GetPerformanceCounter() / freq; }
        int draw = now - due < step * 1.5 || skipped >= 3; due += step;                    /* too slow: some pictures are left out, the game keeps its speed */
        h_frame(k, touch, x, y, draw); n_fr++; int c; const int16_t *s = h_sound(&c); if (snd && !muted && q < 547 * 12) SDL_QueueAudio(snd, s, (Uint32)c * 4);
        if (draw) { show(1); skipped = 0; drawn++; } else skipped++;
        if (limit && n_fr >= limit) run = 0;
    }
    if (limit) printf("%d frames, %d drawn, %u ms, audio %s, video %s\n", n_fr, drawn, SDL_GetTicks() - t0, snd ? "on" : "off", SDL_GetCurrentVideoDriver());
    h_flush(); SDL_Quit(); return 0;
}
