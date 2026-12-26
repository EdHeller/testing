/*
 * audio.c - the game's music, streamed from data/SOUND.xwb in the user's
 * install (decoded by xwb_load_wave in the assets library).
 *
 * The exe keeps 13 BGM entries (table 0x4af0e0); stage data names a stage's
 * music by one of the words in table 0x4af88c (TITLE, OPTION, HIMAWARI, ..);
 * the word's position is the BGM number and the wave in the bank. Every
 * track loops over the bank's loop region for as long as it plays.
 *   0x4704c0  play BGM n (the same track already playing carries on)
 *   0x4704e0  fade the BGM out over n frames (0: stop at once)
 *
 * Sound effects come from data/SOUND_S.xwb, whose waves are xWMA. On first
 * use the port decodes them (assets/wma) into plain 16-bit WAV files in
 * its settings folder (<pref>/sfx/se1_1.wav ..), then loads those with
 * SDL_LoadWAV. Each of the exe's 4 SE channel groups is one SDL audio
 * stream bound to the music's device, so the SFX volume is that stream's
 * gain. The exe's rules (0x46fdc0, SE records at 0x4af268):
 *   a group plays one effect at a time; a new one takes over the group
 *   when its priority is at least the playing (or waiting) one's, and is
 *   dropped otherwise;
 *   0x470530 stops every effect; scene set-ups call it.
 * In XACT (SOUND.xsb) the SE and BGM cues share one volume (90), so the
 * two sliders start level with each other. Both banks are mastered to full
 * scale, so both go through the same MIX_LEVEL to leave room for several
 * sounds at once.
 *
 * From an editable assets folder (gd_is_folder) there are no banks: the
 * music is <folder>/sound/bgm/bgmNN_word.wav with its loop points in
 * loops.txt, the effects <folder>/sound/se/NAME.wav, read as they are.
 * Any WAV that SDL reads will do; music is converted to 44100 Hz stereo.
 */
#include "app.h"

#include <stdlib.h>
#include <string.h>

#define MIX_LEVEL 0.5f

static const char *const kBgmWords[MUSIC_TRACKS] = {
    "TITLE", "OPTION", "HIMAWARI", "FUJI2GOU", "GEOTAIL", "NOZOMI", "KIRARI",
    "TSUBASA", "MOMO", "HARUKA", "HINOTORI", "ENDING", "POST_CLEAR",
};

static struct {
    SDL_AudioDeviceID dev;    /* 0: no audio */
    SDL_AudioStream *stream;
    char bank[1024];          /* path of SOUND.xwb, or the assets folder's sound/bgm; "" when none */
    bool folder;              /* bank is a folder of WAV files */
    XwbWave wave;             /* the track playing (pcm NULL: silence) */
    int track;                /* -1 none */
    uint32_t pos;             /* next frame to play */
    float fade, fadeStep;     /* 1 .. 0; fadeStep per output frame, 0 = no fade */
    float volume;             /* the player's setting, 0 .. 1 */
} M = { .track = -1, .fade = 1, .volume = 1.0f };

/* audio thread (the stream is locked): fill `frames` frames */
static void SDLCALL feed(void *user, SDL_AudioStream *stream, int additional, int total)
{
    (void)user; (void)total;
    int16_t buf[2048];
    int ch = 2;
    int want = additional / (int)(sizeof(int16_t) * ch);
    while (want > 0) {
        int n = want < 1024 ? want : 1024;
        for (int i = 0; i < n; i++) {
            float l = 0, r = 0;
            if (M.wave.pcm && M.fade > 0) {
                uint32_t end = M.wave.loopLength ? M.wave.loopStart + M.wave.loopLength : M.wave.frames;
                if (M.pos >= end) M.pos = M.wave.loopLength ? M.wave.loopStart : 0;
                const int16_t *s = M.wave.pcm + (size_t)M.pos * M.wave.channels;
                l = s[0];
                r = M.wave.channels > 1 ? s[1] : s[0];
                M.pos++;
                float g = M.volume * M.fade * MIX_LEVEL;
                l *= g; r *= g;
                if (M.fadeStep > 0) {
                    M.fade -= M.fadeStep;
                    if (M.fade <= 0) { M.fade = 0; M.fadeStep = 0; }
                }
            }
            buf[2 * i] = (int16_t)l;
            buf[2 * i + 1] = (int16_t)r;
        }
        SDL_PutAudioStreamData(stream, buf, n * ch * (int)sizeof(int16_t));
        want -= n;
    }
}

/* ---------------- sound effects ---------------- */

/* the group and priority fields of the exe's SE records (0x4af268 + 32n) */
static const uint8_t kSeGroup[SFX_COUNT] = {
    0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
    2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2,
    3, 3, 3, 3, 3, 3, 3,
};
static const uint8_t kSePrio[SFX_COUNT] = {
    127, 120, 120, 120, 120, 120, 120, 120, 110, 110, 110, 110, 110, 110, 110, 110, 110, 100, 100, 100, 100,
    120, 120, 120, 120, 120, 120, 120, 120, 120, 110, 110, 110, 110, 110, 110, 110, 110, 100, 100, 100, 100,
    90, 70, 75, 60, 65, 80, 85,
};
enum { SE_GROUPS = 4 };

static struct {
    SDL_AudioSpec spec[SFX_COUNT];
    Uint8 *buf[SFX_COUNT];            /* the decoded WAV data, NULL: missing */
    Uint32 len[SFX_COUNT];
    SDL_AudioStream *group[SE_GROUPS];
    int playing[SE_GROUPS];           /* effect last started in the group, -1 none */
    Uint64 startedMs[SE_GROUPS];
    float volume;
} S = { .playing = { -1, -1, -1, -1 }, .volume = 1.0f };

static void sfx_free_waves(void)
{
    for (int g = 0; g < SE_GROUPS; g++) {      /* the data goes: stop everything */
        if (S.group[g]) SDL_ClearAudioStream(S.group[g]);
        S.playing[g] = -1;
    }
    for (int i = 0; i < SFX_COUNT; i++) {
        SDL_free(S.buf[i]);
        S.buf[i] = NULL;
        S.len[i] = 0;
    }
}

/* <pref>/sfx/NAME.wav, decoding it from the wave bank when it isn't there yet */
static bool sfx_cache_file(const char *bank, const char *dir, int n, char *path, size_t pathsz)
{
    SDL_snprintf(path, pathsz, "%s%s.wav", dir, sfx_name(n));
    SDL_PathInfo info;
    if (SDL_GetPathInfo(path, &info) && info.type == SDL_PATHTYPE_FILE && info.size > 44) return true;
    if (!bank[0]) return false;
    XwbWave w;
    char err[160], tmp[1100];
    if (!xwb_load_wave(bank, n, &w, err, sizeof err)) { SDL_Log("sound effect %d: %s", n, err); return false; }
    SDL_snprintf(tmp, sizeof tmp, "%s.part", path);   /* never leave half a file under the real name */
    bool ok = wav_write(tmp, &w) && SDL_RenamePath(tmp, path);
    xwb_wave_free(&w);
    if (!ok) { SDL_Log("cannot write %s", path); SDL_RemovePath(tmp); }
    return ok;
}

void sfx_prepare(App *a)
{
    sfx_free_waves();
    if (!M.dev) return;
    char bank[1024], dir[1024], path[1100];
    if (gd_is_folder(a->gd)) {
        int loaded = 0;
        for (int i = 0; i < SFX_COUNT; i++) {
            SDL_snprintf(path, sizeof path, "%s/sound/se/%s.wav", gd_root(a->gd), sfx_name(i));
            if (SDL_LoadWAV(path, &S.spec[i], &S.buf[i], &S.len[i])) loaded++;
            else SDL_Log("%s: %s", path, SDL_GetError());
        }
        if (loaded < SFX_COUNT) SDL_Log("sound effects: %d of %d loaded", loaded, SFX_COUNT);
        return;
    }
    if (!gd_loose_path(a->gd, "SOUND_S.xwb", bank, sizeof bank)) bank[0] = 0;
    char *pref = SDL_GetPrefPath(APP_ORG, APP_NAME);
    if (!pref) return;
    SDL_snprintf(dir, sizeof dir, "%ssfx/", pref);
    SDL_free(pref);
    SDL_CreateDirectory(dir);
    int loaded = 0;
    for (int i = 0; i < SFX_COUNT; i++) {
        if (!sfx_cache_file(bank, dir, i, path, sizeof path)) continue;
        if (SDL_LoadWAV(path, &S.spec[i], &S.buf[i], &S.len[i])) loaded++;
        else SDL_Log("%s: %s", path, SDL_GetError());
    }
    if (loaded < SFX_COUNT) SDL_Log("sound effects: %d of %d loaded", loaded, SFX_COUNT);
}

void sfx_play(int n)
{
    if (n < 0 || n >= SFX_COUNT || !S.buf[n]) return;
    int g = kSeGroup[n];
    SDL_AudioStream *st = S.group[g];
    if (!st) return;
    int cur = S.playing[g];
    if (cur >= 0 && SDL_GetAudioStreamQueued(st) > 0 && kSePrio[cur] > kSePrio[n]) return;
    SDL_ClearAudioStream(st);
    SDL_SetAudioStreamFormat(st, &S.spec[n], NULL);
    SDL_PutAudioStreamData(st, S.buf[n], (int)S.len[n]);
    SDL_FlushAudioStream(st);
    S.playing[g] = n;
    S.startedMs[g] = SDL_GetTicks();
}

/* The exe stops the effects in a scene's set-up, after the fade that
   follows a button press, so the press's own sound has played out. The
   port changes scenes at once: an effect started just now is left alone. */
#define SFX_KEEP_MS 400

void sfx_stop_all(void)
{
    Uint64 now = SDL_GetTicks();
    for (int g = 0; g < SE_GROUPS; g++) {
        if (S.playing[g] >= 0 && now - S.startedMs[g] < SFX_KEEP_MS) continue;
        if (S.group[g]) SDL_ClearAudioStream(S.group[g]);
        S.playing[g] = -1;
    }
}

void sfx_set_volume(float v)
{
    if (v < 0) v = 0;
    if (v > 1) v = 1;
    S.volume = v;
    for (int g = 0; g < SE_GROUPS; g++)
        if (S.group[g]) SDL_SetAudioStreamGain(S.group[g], v * MIX_LEVEL);
}

float sfx_volume(void) { return S.volume; }

/* ---------------- music ---------------- */

void music_init(App *a)
{
    if (a->headless || SDL_getenv("COROPATA_NOAUDIO")) return;
    if (!SDL_InitSubSystem(SDL_INIT_AUDIO)) { SDL_Log("no audio: %s", SDL_GetError()); return; }
    /* one device; the music and the 4 effect groups are streams bound to
       it, and SDL mixes them */
    SDL_AudioSpec spec = { SDL_AUDIO_S16, 2, 44100 };
    M.dev = SDL_OpenAudioDevice(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec);
    if (!M.dev) { SDL_Log("no audio device: %s", SDL_GetError()); return; }
    M.stream = SDL_CreateAudioStream(&spec, NULL);
    if (!M.stream || !SDL_SetAudioStreamGetCallback(M.stream, feed, NULL) || !SDL_BindAudioStream(M.dev, M.stream)) {
        SDL_Log("no music stream: %s", SDL_GetError());
        if (M.stream) SDL_DestroyAudioStream(M.stream);
        M.stream = NULL;
    }
    for (int g = 0; g < SE_GROUPS; g++) {
        S.group[g] = SDL_CreateAudioStream(&spec, NULL);
        if (S.group[g] && !SDL_BindAudioStream(M.dev, S.group[g])) {
            SDL_Log("sound effects: %s", SDL_GetError());
            SDL_DestroyAudioStream(S.group[g]);
            S.group[g] = NULL;
        }
        if (S.group[g]) SDL_SetAudioStreamGain(S.group[g], S.volume * MIX_LEVEL);
    }
}

void music_shutdown(void)
{
    sfx_free_waves();
    for (int g = 0; g < SE_GROUPS; g++) {
        if (S.group[g]) SDL_DestroyAudioStream(S.group[g]);
        S.group[g] = NULL;
    }
    if (M.stream) SDL_DestroyAudioStream(M.stream);
    M.stream = NULL;
    if (M.dev) SDL_CloseAudioDevice(M.dev);
    M.dev = 0;
    xwb_wave_free(&M.wave);
    M.track = -1;
}

void music_set_bank(App *a)
{
    music_stop();
    M.folder = gd_is_folder(a->gd);
    if (M.folder) SDL_snprintf(M.bank, sizeof M.bank, "%s/sound/bgm", gd_root(a->gd));
    else if (!gd_loose_path(a->gd, "SOUND.xwb", M.bank, sizeof M.bank)) M.bank[0] = 0;
    sfx_prepare(a);
}

int music_track_for_word(const char *word)
{
    for (int i = 0; word && i < MUSIC_TRACKS; i++)
        if (!SDL_strcasecmp(word, kBgmWords[i])) return i;
    return -1;
}

/* swap in a new track (or none) under the stream's lock */
static void set_wave(XwbWave *w, int track)
{
    XwbWave old;
    if (M.stream) SDL_LockAudioStream(M.stream);
    old = M.wave;
    M.wave = *w;
    M.track = track;
    M.pos = 0;
    M.fade = 1;
    M.fadeStep = 0;
    if (M.stream) SDL_UnlockAudioStream(M.stream);
    xwb_wave_free(&old);
}

/* <bank>/loops.txt: "file start length" per line, in 44100 Hz frames */
static void wav_loop(const char *name, uint32_t *start, uint32_t *len)
{
    char path[1100];
    *start = *len = 0;
    SDL_snprintf(path, sizeof path, "%s/loops.txt", M.bank);
    size_t sz;
    char *txt = SDL_LoadFile(path, &sz);
    if (!txt) return;
    for (char *line = txt, *next; line && *line; line = next) {
        next = SDL_strchr(line, '\n');
        if (next) *next++ = 0;
        char file[256];
        unsigned a = 0, b = 0;
        if (line[0] != '#' && SDL_sscanf(line, "%255s %u %u", file, &a, &b) == 3 && !SDL_strcasecmp(file, name)) {
            *start = a;
            *len = b;
            break;
        }
    }
    SDL_free(txt);
}

/* a track of the assets folder, as 44100 Hz 16-bit stereo */
static bool wav_track(int track, XwbWave *w)
{
    char name[64], path[1100];
    SDL_snprintf(name, sizeof name, "%s.wav", bgm_name(track));
    SDL_snprintf(path, sizeof path, "%s/%s", M.bank, name);
    SDL_AudioSpec src, dst = { SDL_AUDIO_S16, 2, 44100 };
    Uint8 *buf = NULL, *out = NULL;
    Uint32 len = 0;
    int outlen = 0;
    if (!SDL_LoadWAV(path, &src, &buf, &len)) { SDL_Log("%s: %s", path, SDL_GetError()); return false; }
    bool ok = SDL_ConvertAudioSamples(&src, buf, (int)len, &dst, &out, &outlen);
    SDL_free(buf);
    if (!ok) { SDL_Log("%s: %s", path, SDL_GetError()); return false; }
    w->channels = 2;
    w->rate = 44100;
    w->frames = (uint32_t)outlen / 4;
    w->pcm = malloc((size_t)outlen + 4);   /* xwb_wave_free releases it with free() */
    if (!w->pcm || w->frames == 0) { SDL_free(out); free(w->pcm); w->pcm = NULL; return false; }
    SDL_memcpy(w->pcm, out, (size_t)outlen);
    SDL_free(out);
    /* loops.txt counts 44100 Hz frames whatever the file's own rate, so a
       resampled file keeps its loop */
    wav_loop(name, &w->loopStart, &w->loopLength);
    if (w->loopStart >= w->frames) w->loopStart = w->loopLength = 0;
    if (w->loopStart + w->loopLength > w->frames) w->loopLength = w->frames - w->loopStart;
    return true;
}

void music_restart(int track)
{
    XwbWave w = { 0 };
    if (!M.stream || !M.bank[0] || track < 0 || track >= MUSIC_TRACKS) { music_stop(); return; }
    char err[160];
    if (M.folder) wav_track(track, &w);
    else if (!xwb_load_wave(M.bank, track, &w, err, sizeof err)) SDL_Log("music %d: %s", track, err);
    set_wave(&w, w.pcm ? track : -1);
}

void music_play(int track)
{
    /* the track already playing (and not fading away) carries on */
    if (track == M.track && M.fadeStep == 0 && M.fade > 0) return;
    music_restart(track);
}

void music_fade_out(int frames)
{
    if (!M.stream) return;
    SDL_LockAudioStream(M.stream);
    if (frames <= 0) M.fade = 0;
    else M.fadeStep = 1.0f / (frames * (44100.0f / 30.0f));   /* game frames are 1/30 s */
    SDL_UnlockAudioStream(M.stream);
    M.track = -1;     /* a fading track is not "the one playing" any more */
}

void music_stop(void)
{
    XwbWave none = { 0 };
    set_wave(&none, -1);
}

void music_set_volume(float v)
{
    if (v < 0) v = 0;
    if (v > 1) v = 1;
    if (M.stream) SDL_LockAudioStream(M.stream);
    M.volume = v;
    if (M.stream) SDL_UnlockAudioStream(M.stream);
}

float music_volume(void) { return M.volume; }
