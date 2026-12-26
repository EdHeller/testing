/*
 * xwb.c - reading music from the game's XACT wave bank (data/SOUND.xwb).
 *
 * Wave bank layout (version 46, little-endian):
 *   "WBND", u32 tool version, u32 header version,
 *   5 segments {u32 offset, u32 length}:
 *     0 bank data: u32 flags, u32 entry count, char name[64],
 *       u32 entry meta size, u32 entry name size, u32 alignment, ...
 *     1 entry meta, one record per wave:
 *       u32 flags (low 4 bits) and duration (frames, high 28 bits),
 *       u32 format, u32 play offset, u32 play length,
 *       u32 loop start, u32 loop length (frames)
 *     4 wave data (play offsets count from here)
 *   format: bits 0-1 codec (0 PCM, 1 XMA, 2 MS-ADPCM, 3 xWMA),
 *   bits 2-4 channels, 5-22 sample rate, 23-30 block alignment,
 *   31 bits per sample (PCM: 1 = 16 bit).
 *
 * xWMA waves (codec 3) are WMA version 2 packets; the 8-bit alignment
 * field indexes two tables: low 5 bits the packet size, high 3 bits the
 * average bytes per second. They decode with assets/wma/wma2.c; the entry's
 * duration (meta flags >> 4) gives the exact length.
 *
 * MS-ADPCM blocks are (alignment + 22) * channels bytes; each starts with,
 * per channel, a predictor index (u8), then per channel the step (s16),
 * the newer sample and the older sample (s16 each), and then 4-bit codes,
 * high nibble first, alternating between the channels.
 */
#include "assets.h"
#include "assets/wma/wma2.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { XWB_PCM, XWB_XMA, XWB_ADPCM, XWB_WMA };

static uint32_t rd32(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }
static int16_t rd16s(const uint8_t *p) { return (int16_t)(p[0] | (p[1] << 8)); }

static bool fail(char *err, size_t errsz, const char *msg)
{
    if (err && errsz) snprintf(err, errsz, "%s", msg);
    return false;
}

/* the standard MS-ADPCM predictor pairs and step adaptation */
static const int kCoef[7][2] = { {256, 0}, {512, -256}, {0, 0}, {192, 64}, {240, 0}, {460, -208}, {392, -232} };
static const int kAdapt[16] = { 230, 230, 230, 230, 307, 409, 512, 614, 768, 614, 512, 409, 307, 230, 230, 230 };

typedef struct AdpcmChannel { int c1, c2, step, s1, s2; } AdpcmChannel;

static int16_t adpcm_nibble(AdpcmChannel *c, int code)
{
    int signedCode = code >= 8 ? code - 16 : code;
    int v = (c->s1 * c->c1 + c->s2 * c->c2) / 256 + signedCode * c->step;
    if (v > 32767) v = 32767;
    if (v < -32768) v = -32768;
    c->s2 = c->s1;
    c->s1 = v;
    c->step = kAdapt[code] * c->step / 256;
    if (c->step < 16) c->step = 16;
    return (int16_t)v;
}

/* one block into `out` (framesPerBlock * channels samples) */
static void adpcm_block(const uint8_t *b, int ch, int framesPerBlock, int16_t *out)
{
    AdpcmChannel c[2];
    const uint8_t *p = b;
    for (int i = 0; i < ch; i++) {
        int k = *p++;
        if (k > 6) k = 0;
        c[i].c1 = kCoef[k][0];
        c[i].c2 = kCoef[k][1];
    }
    for (int i = 0; i < ch; i++, p += 2) c[i].step = rd16s(p);
    for (int i = 0; i < ch; i++, p += 2) c[i].s1 = rd16s(p);
    for (int i = 0; i < ch; i++, p += 2) c[i].s2 = rd16s(p);
    /* the two header samples come out oldest first */
    for (int i = 0; i < ch; i++) out[i] = (int16_t)c[i].s2;
    for (int i = 0; i < ch; i++) out[ch + i] = (int16_t)c[i].s1;
    int n = (framesPerBlock - 2) * ch;
    int16_t *o = out + 2 * ch;
    for (int k = 0; k < n; k++) {
        int code = (k & 1) ? (p[k / 2] & 15) : (p[k / 2] >> 4);
        o[k] = adpcm_nibble(&c[k % ch], code);
    }
}

bool xwb_load_wave(const char *path, int index, XwbWave *out, char *err, size_t errsz)
{
    memset(out, 0, sizeof *out);
    FILE *f = fopen(path, "rb");
    if (!f) return fail(err, errsz, "cannot open the wave bank");
    uint8_t h[52], bank[96], meta[24];
    bool ok = fread(h, 1, sizeof h, f) == sizeof h && !memcmp(h, "WBND", 4);
    uint32_t bankOff = ok ? rd32(h + 12) : 0, metaOff = ok ? rd32(h + 20) : 0, dataOff = ok ? rd32(h + 44) : 0;
    ok = ok && fseek(f, (long)bankOff, SEEK_SET) == 0 && fread(bank, 1, sizeof bank, f) == sizeof bank;
    uint32_t count = ok ? rd32(bank + 4) : 0, metaSize = ok ? rd32(bank + 72) : 0;
    if (!ok || index < 0 || (uint32_t)index >= count || metaSize < 24) { fclose(f); return fail(err, errsz, "not a wave bank, or no such wave"); }
    if (fseek(f, (long)(metaOff + (uint32_t)index * metaSize), SEEK_SET) != 0 || fread(meta, 1, sizeof meta, f) != sizeof meta) {
        fclose(f);
        return fail(err, errsz, "wave bank entry unreadable");
    }
    uint32_t fmt = rd32(meta + 4), playOff = rd32(meta + 8), playLen = rd32(meta + 12);
    int codec = (int)(fmt & 3), ch = (int)((fmt >> 2) & 7);
    int rate = (int)((fmt >> 5) & 0x3ffff), align = (int)((fmt >> 23) & 0xff);
    if ((codec != XWB_ADPCM && codec != XWB_WMA) || ch < 1 || ch > 2) { fclose(f); return fail(err, errsz, "wave codec not supported (only MS-ADPCM and xWMA)"); }
    if (codec == XWB_WMA) {
        static const int kWmaAlign[17] = { 929, 1487, 1280, 2230, 8917, 8192, 4459, 5945, 2304, 1536, 1485, 1008, 2731, 4096, 6827, 5462, 1280 };
        static const int kWmaBytesPerSec[8] = { 12000, 24000, 4000, 6000, 8000, 20000, 2500, 0 };
        int ai = align & 0x1f, bi = align >> 5;
        uint8_t *src = malloc(playLen ? playLen : 1);
        if (ai > 16 || !kWmaBytesPerSec[bi] || !src || fseek(f, (long)(dataOff + playOff), SEEK_SET) != 0 || fread(src, 1, playLen, f) != playLen) {
            free(src); fclose(f);
            return fail(err, errsz, "xWMA wave unreadable");
        }
        fclose(f);
        int16_t *pcm = NULL;
        uint32_t frames = 0;
        bool dec = wma2_decode(src, playLen, ch, rate, kWmaBytesPerSec[bi] * 8, kWmaAlign[ai], &pcm, &frames);
        free(src);
        if (!dec) return fail(err, errsz, "xWMA wave could not be decoded");
        uint32_t dur = rd32(meta) >> 4;
        if (dur && dur != frames) { /* trim or pad with silence to the stated length */
            int16_t *p2 = realloc(pcm, (size_t)dur * (size_t)ch * sizeof *pcm);
            if (p2) {
                if (dur > frames) memset(p2 + (size_t)frames * ch, 0, (size_t)(dur - frames) * ch * sizeof *pcm);
                pcm = p2;
                frames = dur;
            }
        }
        out->channels = ch;
        out->rate = rate;
        out->frames = frames;
        out->pcm = pcm;
        return true;
    }
    int blockBytes = (align + 22) * ch;
    int framesPerBlock = (blockBytes - 7 * ch) * 8 / (4 * ch) + 2;
    uint32_t blocks = playLen / (uint32_t)blockBytes;
    uint8_t *src = malloc(playLen ? playLen : 1);
    int16_t *pcm = malloc((size_t)blocks * (size_t)framesPerBlock * (size_t)ch * sizeof *pcm + 1);
    if (!src || !pcm || fseek(f, (long)(dataOff + playOff), SEEK_SET) != 0 || fread(src, 1, playLen, f) != playLen) {
        free(src); free(pcm); fclose(f);
        return fail(err, errsz, "wave data unreadable");
    }
    fclose(f);
    for (uint32_t b = 0; b < blocks; b++)
        adpcm_block(src + (size_t)b * blockBytes, ch, framesPerBlock, pcm + (size_t)b * framesPerBlock * ch);
    free(src);
    out->channels = ch;
    out->rate = rate;
    out->frames = blocks * (uint32_t)framesPerBlock;
    out->loopStart = rd32(meta + 16);
    out->loopLength = rd32(meta + 20);
    if (out->loopStart >= out->frames) out->loopStart = 0, out->loopLength = 0;
    if (out->loopStart + out->loopLength > out->frames) out->loopLength = out->frames - out->loopStart;
    out->pcm = pcm;
    return true;
}

void xwb_wave_free(XwbWave *w)
{
    free(w->pcm);
    memset(w, 0, sizeof *w);
}
