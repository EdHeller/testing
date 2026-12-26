/*
 * sfxwav.c - the sound effect names and a plain WAV writer.
 *
 * The exe's SE table (0x4af268, 32 bytes a record) names each effect by
 * its XACT cue; effect n is wave n of data/SOUND_S.xwb. The port decodes
 * those xWMA waves once and keeps them as ordinary 16-bit PCM WAV files
 * (see sfx_prepare in app/audio.c and `coroextract sfx`).
 */
#include "assets.h"

#include <stdio.h>
#include <string.h>

const char *sfx_name(int n)
{
    static char buf[16];
    if (n < 0 || n >= SFX_COUNT) return NULL;
    if (n < 18) snprintf(buf, sizeof buf, "se1_%d", n + 1);
    else if (n < 21) snprintf(buf, sizeof buf, "se1_19_%d", n - 17);
    else snprintf(buf, sizeof buf, "se2_%d", n - 20);
    return buf;
}

const char *bgm_name(int n)
{
    static const char *const words[BGM_COUNT] = {
        "title", "option", "himawari", "fuji2gou", "geotail", "nozomi", "kirari",
        "tsubasa", "momo", "haruka", "hinotori", "ending", "post_clear",
    };
    static char buf[32];
    if (n < 0 || n >= BGM_COUNT) return NULL;
    snprintf(buf, sizeof buf, "bgm%02d_%s", n, words[n]);
    return buf;
}

static void put32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24); }
static void put16(uint8_t *p, unsigned v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }

bool wav_write(const char *path, const XwbWave *w)
{
    if (!w->pcm || w->channels < 1) return false;
    uint32_t bytes = w->frames * (uint32_t)w->channels * 2;
    uint8_t h[44];
    memcpy(h, "RIFF", 4);
    put32(h + 4, 36 + bytes);
    memcpy(h + 8, "WAVEfmt ", 8);
    put32(h + 16, 16);
    put16(h + 20, 1);                                   /* PCM */
    put16(h + 22, (unsigned)w->channels);
    put32(h + 24, (uint32_t)w->rate);
    put32(h + 28, (uint32_t)w->rate * (uint32_t)w->channels * 2);
    put16(h + 32, (unsigned)w->channels * 2);
    put16(h + 34, 16);
    memcpy(h + 36, "data", 4);
    put32(h + 40, bytes);
    FILE *f = fopen(path, "wb");
    if (!f) return false;
    bool ok = fwrite(h, 1, sizeof h, f) == sizeof h;
    /* samples are little-endian on disk */
    for (size_t i = 0; ok && i < (size_t)w->frames * w->channels; i++) {
        uint8_t s[2];
        put16(s, (uint16_t)w->pcm[i]);
        ok = fwrite(s, 1, 2, f) == 2;
    }
    return fclose(f) == 0 && ok;
}
