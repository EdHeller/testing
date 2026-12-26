/*
 * ui.c - minimal immediate-mode widgets drawn with SDL_Renderer.
 */
#include "app.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>

void ui_begin(Ui *ui)
{
    for (int i = 0; i < 4; i++) { ui->pressed[i] = false; ui->released[i] = false; }
    ui->wheel = 0;
    ui->pinch = 1;
    ui->consumed = false;
    ui->editCommit = false;
    ui->editCancel = false;
    ui->hot = 0;
    ui->focusSeen = false;
}

void ui_event(Ui *ui, const SDL_Event *ev)
{
    switch (ev->type) {
    case SDL_EVENT_MOUSE_MOTION:
        ui->mx = ev->motion.x; ui->my = ev->motion.y;
        break;
    case SDL_EVENT_MOUSE_BUTTON_DOWN:
        ui->mx = ev->button.x; ui->my = ev->button.y;
        if (ev->button.button < 4) { ui->down[ev->button.button] = true; ui->pressed[ev->button.button] = true; }
        break;
    case SDL_EVENT_MOUSE_BUTTON_UP:
        ui->mx = ev->button.x; ui->my = ev->button.y;
        if (ev->button.button < 4) { ui->down[ev->button.button] = false; ui->released[ev->button.button] = true; }
        break;
    /* two fingers: track them for a pinch zoom (one finger is the mouse,
       which SDL makes from the touch) */
    case SDL_EVENT_FINGER_DOWN:
        if (ui->nfingers < 2) {
            int k = ui->nfingers++;
            ui->finger[k] = ev->tfinger.fingerID;
            ui->fx[k] = ev->tfinger.x; ui->fy[k] = ev->tfinger.y;
        }
        ui->pinching = ui->nfingers == 2;
        break;
    case SDL_EVENT_FINGER_UP: case SDL_EVENT_FINGER_CANCELED:
        for (int k = 0; k < ui->nfingers; k++)
            if (ui->finger[k] == ev->tfinger.fingerID) {
                if (k == 0 && ui->nfingers == 2) { ui->finger[0] = ui->finger[1]; ui->fx[0] = ui->fx[1]; ui->fy[0] = ui->fy[1]; }
                ui->nfingers--;
                break;
            }
        ui->pinching = false;
        break;
    case SDL_EVENT_FINGER_MOTION:
        for (int k = 0; k < ui->nfingers; k++)
            if (ui->finger[k] == ev->tfinger.fingerID) {
                float d0 = SDL_sqrtf((ui->fx[0] - ui->fx[1]) * (ui->fx[0] - ui->fx[1]) + (ui->fy[0] - ui->fy[1]) * (ui->fy[0] - ui->fy[1]));
                ui->fx[k] = ev->tfinger.x; ui->fy[k] = ev->tfinger.y;
                if (ui->nfingers == 2) {
                    float d1 = SDL_sqrtf((ui->fx[0] - ui->fx[1]) * (ui->fx[0] - ui->fx[1]) + (ui->fy[0] - ui->fy[1]) * (ui->fy[0] - ui->fy[1]));
                    if (d0 > 4 && d1 > 4) ui->pinch *= d1 / d0;
                    ui->pinchX = (ui->fx[0] + ui->fx[1]) / 2;
                    ui->pinchY = (ui->fy[0] + ui->fy[1]) / 2;
                }
                break;
            }
        break;
    case SDL_EVENT_MOUSE_WHEEL:
        ui->wheel += ev->wheel.y;
        break;
    case SDL_EVENT_TEXT_INPUT:
        if (ui->focus) {
            for (const char *c = ev->text.text; *c; c++) {
                size_t n = strlen(ui->edit);
                if (n + 1 < sizeof ui->edit &&
                    ((*c >= '0' && *c <= '9') || *c == '-' ||
                     (*c >= 'a' && *c <= 'f') || (*c >= 'A' && *c <= 'F') || *c == 'x')) {
                    ui->edit[n] = *c; ui->edit[n + 1] = 0;
                }
            }
        }
        break;
    case SDL_EVENT_KEY_DOWN:
        if (ui->focus) {
            SDL_Keycode k = ev->key.key;
            if (k == SDLK_BACKSPACE) { size_t n = strlen(ui->edit); if (n) ui->edit[n - 1] = 0; }
            else if (k == SDLK_RETURN || k == SDLK_KP_ENTER || k == SDLK_TAB) ui->editCommit = true;
            else if (k == SDLK_ESCAPE) ui->editCancel = true;
        }
        break;
    default:
        break;
    }
}

bool ui_in(const Ui *ui, SDL_FRect r)
{
    return ui->mx >= r.x && ui->my >= r.y && ui->mx < r.x + r.w && ui->my < r.y + r.h;
}

void ui_color(SDL_Renderer *r, uint32_t c)
{
    SDL_SetRenderDrawColor(r, (Uint8)(c >> 24), (Uint8)(c >> 16), (Uint8)(c >> 8), (Uint8)c);
}

void ui_fill(SDL_Renderer *r, SDL_FRect rc, uint32_t c)
{
    ui_color(r, c);
    SDL_RenderFillRect(r, &rc);
}

void ui_frame(SDL_Renderer *r, SDL_FRect rc, uint32_t c)
{
    ui_color(r, c);
    SDL_RenderRect(r, &rc);
}

void ui_text(App *a, float x, float y, uint32_t c, const char *s)
{
    font_draw(a, x, y, c, s);
}

void ui_textf(App *a, float x, float y, uint32_t c, const char *fmt, ...)
{
    char buf[512];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    font_draw(a, x, y, c, buf);
}

float ui_text_width(App *a, const char *s) { return font_width(a, s); }

bool ui_button(App *a, int id, SDL_FRect r, const char *label)
{
    Ui *ui = &a->ui;
    bool over = ui_in(ui, r);
    bool clicked = false;
    if (over) { ui->hot = id; }
    if (over && ui->pressed[1] && !ui->consumed) {
        ui->consumed = true;
        clicked = true;
    }
    ui_fill(a->ren, r, over ? 0x3c5a82ff : 0x2a3a52ff);
    ui_frame(a->ren, r, 0x8aa4c8ff);
    float tw = ui_text_width(a, label);
    ui_text(a, r.x + (r.w - tw) * 0.5f, r.y + (r.h - 8) * 0.5f, 0xffffffff, label);
    return clicked;
}

bool ui_toggle(App *a, int id, SDL_FRect r, const char *label, bool *v)
{
    Ui *ui = &a->ui;
    bool over = ui_in(ui, r);
    bool changed = false;
    if (over && ui->pressed[1] && !ui->consumed) {
        ui->consumed = true;
        *v = !*v;
        changed = true;
    }
    SDL_FRect box = { r.x, r.y + (r.h - 8) * 0.5f, 8, 8 };
    ui_fill(a->ren, box, *v ? 0x7fd07fff : 0x203040ff);
    ui_frame(a->ren, box, 0xc0c0c0ff);
    ui_text(a, r.x + 12, r.y + (r.h - 8) * 0.5f, over ? 0xffffa0ff : 0xe0e0e0ff, label);
    return changed;
}

static bool parse_int(const char *s, long long *out)
{
    if (!*s) return false;
    char *end = NULL;
    long long v = strtoll(s, &end, 0);
    if (end == s || *end) return false;
    *out = v;
    return true;
}

bool ui_int_field(App *a, int id, SDL_FRect r, int32_t *v, int32_t lo, int32_t hi, int32_t step)
{
    Ui *ui = &a->ui;
    bool over = ui_in(ui, r);
    bool changed = false;
    bool focused = ui->focus == id;

    if (over && ui->pressed[1] && !ui->consumed) {
        ui->consumed = true;
        if (!focused) {
            ui->focus = id;
            snprintf(ui->edit, sizeof ui->edit, "%d", (int)*v);
            SDL_StartTextInput(a->win);
            focused = true;
        }
    } else if (focused && ui->pressed[1] && !over) {
        ui->editCommit = true;   /* clicking elsewhere commits */
    }
    if (over && ui->wheel != 0 && !focused) {
        long long nv = (long long)*v + (long long)(ui->wheel > 0 ? 1 : -1) * step *
                       ((SDL_GetModState() & SDL_KMOD_SHIFT) ? 10 : 1);
        if (nv < lo) nv = lo;
        if (nv > hi) nv = hi;
        if (nv != *v) { *v = (int32_t)nv; changed = true; }
        ui->wheel = 0;
    }
    if (focused && (ui->editCommit || ui->editCancel)) {
        long long nv;
        if (ui->editCommit && parse_int(ui->edit, &nv)) {
            if (nv < lo) nv = lo;
            if (nv > hi) nv = hi;
            if (nv != *v) { *v = (int32_t)nv; changed = true; }
        }
        ui->focus = 0;
        ui->editCommit = ui->editCancel = false;
        SDL_StopTextInput(a->win);
        focused = false;
    }

    if (focused) ui->focusSeen = true;
    ui_fill(a->ren, r, focused ? 0x10304cff : (over ? 0x24364cff : 0x18222eff));
    ui_frame(a->ren, r, focused ? 0xffd060ff : 0x6080a0ff);
    char buf[40];
    if (focused) snprintf(buf, sizeof buf, "%s_", ui->edit);
    else snprintf(buf, sizeof buf, "%d", (int)*v);
    ui_text(a, r.x + 3, r.y + (r.h - 8) * 0.5f, 0xffffffff, buf);
    return changed;
}

bool ui_hex_field(App *a, int id, SDL_FRect r, uint32_t *v)
{
    Ui *ui = &a->ui;
    bool over = ui_in(ui, r);
    bool changed = false;
    bool focused = ui->focus == id;
    if (over && ui->pressed[1] && !ui->consumed) {
        ui->consumed = true;
        if (!focused) {
            ui->focus = id;
            snprintf(ui->edit, sizeof ui->edit, "0x%x", (unsigned)*v);
            SDL_StartTextInput(a->win);
            focused = true;
        }
    } else if (focused && ui->pressed[1] && !over) {
        ui->editCommit = true;
    }
    if (focused && (ui->editCommit || ui->editCancel)) {
        if (ui->editCommit) {
            char *end = NULL;
            unsigned long long nv = strtoull(ui->edit, &end, 0);
            if (end != ui->edit && !*end && (uint32_t)nv != *v) { *v = (uint32_t)nv; changed = true; }
        }
        ui->focus = 0;
        ui->editCommit = ui->editCancel = false;
        SDL_StopTextInput(a->win);
        focused = false;
    }
    if (focused) ui->focusSeen = true;
    ui_fill(a->ren, r, focused ? 0x10304cff : (over ? 0x24364cff : 0x18222eff));
    ui_frame(a->ren, r, focused ? 0xffd060ff : 0x6080a0ff);
    char buf[40];
    if (focused) snprintf(buf, sizeof buf, "%s_", ui->edit);
    else snprintf(buf, sizeof buf, "0x%x", (unsigned)*v);
    ui_text(a, r.x + 3, r.y + (r.h - 8) * 0.5f, 0xffffffff, buf);
    return changed;
}
