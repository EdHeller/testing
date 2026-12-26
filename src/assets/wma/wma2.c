/*
 * wma2.c - a WMA v2 ("WMA Standard", format tag 0x161) decoder for the
 * game's xWMA sound effects (data/SOUND_S.xwb).
 *
 * Ported from FFmpeg 6.1.1 (libavcodec/wmadec.c, wma.c, wma_common.c,
 * wma_freqs.c), reduced to WMA v2 and made standalone: its own bit reader,
 * Huffman trees and inverse MDCT instead of FFmpeg's helpers.
 *
 * Copyright (c) 2002 The FFmpeg Project
 *
 * This file is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Lesser General Public
 * License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 *
 * It is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
 * Lesser General Public License for more details (LICENSE-LGPL-2.1.txt).
 */
#include "wma2.h"
#include "wma_tables.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

#define BLOCK_MIN_BITS 7
#define BLOCK_MAX_BITS 11
#define BLOCK_MAX_SIZE (1 << BLOCK_MAX_BITS)
#define BLOCK_NB_SIZES (BLOCK_MAX_BITS - BLOCK_MIN_BITS + 1)
#define HIGH_BAND_MAX_SIZE 16
#define MAX_CODED_SUPERFRAME_SIZE 32768
#define MAX_CHANNELS 2
#define NOISE_TAB_SIZE 8192

static const uint16_t kCriticalFreqs[25] = {
    100, 200, 300, 400, 510, 630, 770, 920, 1080, 1270, 1480, 1720, 2000,
    2320, 2700, 3150, 3700, 4400, 5300, 6400, 7700, 9500, 12000, 15500, 24500,
};

/* ------------------------------------------------------------------ */
/* bits, most significant first; reads past the end give zeros         */
/* ------------------------------------------------------------------ */
typedef struct Bits { const uint8_t *buf; int size, pos; } Bits;

static void bits_init(Bits *b, const uint8_t *buf, int nbits) { b->buf = buf; b->size = nbits; b->pos = 0; }
static int bits_left(const Bits *b) { return b->size - b->pos; }
static unsigned get1(Bits *b)
{
    unsigned v = 0;
    if (b->pos < b->size) v = (b->buf[b->pos >> 3] >> (7 - (b->pos & 7))) & 1;
    b->pos++;
    return v;
}
static unsigned getn(Bits *b, int n)
{
    unsigned v = 0;
    while (n-- > 0) v = (v << 1) | get1(b);
    return v;
}
static void skipn(Bits *b, int n) { b->pos += n; }

/* ------------------------------------------------------------------ */
/* Huffman trees                                                        */
/* ------------------------------------------------------------------ */
typedef struct Vlc { int (*node)[2]; int n, cap; } Vlc;   /* node[i][bit]: >0 node, <=0 -(symbol+1) leaf, 0 empty */

static int vlc_new_node(Vlc *v)
{
    if (v->n == v->cap) {
        v->cap = v->cap ? v->cap * 2 : 256;
        v->node = realloc(v->node, sizeof *v->node * (size_t)v->cap);
    }
    v->node[v->n][0] = v->node[v->n][1] = 0;
    return v->n++;
}

static void vlc_add(Vlc *v, uint32_t code, int len, int sym)
{
    int at = 0;
    for (int i = len - 1; i >= 0; i--) {
        int bit = (code >> i) & 1;
        if (i == 0) { v->node[at][bit] = -(sym + 1); break; }
        if (v->node[at][bit] <= 0) { int k = vlc_new_node(v); v->node[at][bit] = k; }
        at = v->node[at][bit];
    }
}

static void vlc_init_codes(Vlc *v, int n, const uint8_t *bits, const uint32_t *codes)
{
    memset(v, 0, sizeof *v);
    vlc_new_node(v);
    for (int i = 0; i < n; i++)
        if (bits[i]) vlc_add(v, codes[i], bits[i], i);
}

/* FFmpeg's "from lengths": codes handed out in table order */
static void vlc_init_lengths(Vlc *v, int n, const uint8_t (*tab)[2], int offset)
{
    memset(v, 0, sizeof *v);
    vlc_new_node(v);
    uint64_t code = 0;
    for (int i = 0; i < n; i++) {
        int len = tab[i][1];
        vlc_add(v, (uint32_t)(code >> (32 - len)), len, tab[i][0] + offset);
        code += (uint64_t)1 << (32 - len);
    }
}

#define VLC_BAD (-100000)   /* a bad code (symbols can be negative) */
static int vlc_get(const Vlc *v, Bits *b)
{
    int at = 0;
    for (int depth = 0; depth < 32; depth++) {
        int nx = v->node[at][get1(b)];
        if (nx <= 0) return nx == 0 ? VLC_BAD : -nx - 1;
        at = nx;
    }
    return VLC_BAD;
}

static void vlc_free(Vlc *v) { free(v->node); memset(v, 0, sizeof *v); }

/* ------------------------------------------------------------------ */
/* inverse MDCT: n coefficients -> 2n samples, FFmpeg's scaling         */
/* ------------------------------------------------------------------ */
typedef struct Imdct {
    int n;                  /* coefficients (the full transform is 2n) */
    float *tcos, *tsin;     /* n / 2 each */
    float *fre, *fim;       /* n / 2 complex work */
    float *wre, *wim;       /* FFT twiddles, n / 4 */
} Imdct;

static void imdct_init(Imdct *m, int n, double scale)
{
    int N = 2 * n, n4 = N / 4;
    m->n = n;
    m->tcos = malloc(sizeof(float) * n4); m->tsin = malloc(sizeof(float) * n4);
    m->fre = malloc(sizeof(float) * n4); m->fim = malloc(sizeof(float) * n4);
    m->wre = malloc(sizeof(float) * n4); m->wim = malloc(sizeof(float) * n4);
    double s = sqrt(fabs(scale));
    for (int i = 0; i < n4; i++) {
        double a = 2 * M_PI * (i + 1.0 / 8) / N;
        m->tcos[i] = (float)(-cos(a) * s);
        m->tsin[i] = (float)(-sin(a) * s);
    }
    for (int i = 0; i < n4; i++) {        /* inverse FFT twiddles e^{+2 pi i k / n4} */
        m->wre[i] = (float)cos(2 * M_PI * i / n4);
        m->wim[i] = (float)sin(2 * M_PI * i / n4);
    }
}

static void imdct_free(Imdct *m)
{
    free(m->tcos); free(m->tsin); free(m->fre); free(m->fim); free(m->wre); free(m->wim);
    memset(m, 0, sizeof *m);
}

/* in-place iterative radix-2 inverse FFT (unnormalised) of size len */
static void ifft(float *re, float *im, int len, const float *wre, const float *wim)
{
    for (int i = 1, j = 0; i < len; i++) {
        int bit = len >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) {
            float t = re[i]; re[i] = re[j]; re[j] = t;
            t = im[i]; im[i] = im[j]; im[j] = t;
        }
    }
    for (int size = 2; size <= len; size <<= 1) {
        int half = size >> 1, step = len / size;
        for (int i = 0; i < len; i += size)
            for (int k = 0; k < half; k++) {
                float cr = wre[k * step], ci = wim[k * step];
                float xr = re[i + k + half], xi = im[i + k + half];
                float tr = xr * cr - xi * ci, ti = xr * ci + xi * cr;
                re[i + k + half] = re[i + k] - tr; im[i + k + half] = im[i + k] - ti;
                re[i + k] += tr; im[i + k] += ti;
            }
    }
}

/* FFmpeg's imdct_half: the middle n outputs of the 2n */
static void imdct_half(Imdct *m, float *out, const float *in)
{
    int N = 2 * m->n, n2 = N / 2, n4 = N / 4, n8 = N / 8;
    float *zr = m->fre, *zi = m->fim;
    const float *in1 = in, *in2 = in + n2 - 1;
    for (int k = 0; k < n4; k++) {
        /* CMUL(z.re, z.im, *in2, *in1, tcos, tsin) */
        zr[k] = *in2 * m->tcos[k] - *in1 * m->tsin[k];
        zi[k] = *in2 * m->tsin[k] + *in1 * m->tcos[k];
        in1 += 2; in2 -= 2;
    }
    ifft(zr, zi, n4, m->wre, m->wim);
    for (int k = 0; k < n8; k++) {
        int a = n8 - k - 1, b = n8 + k;
        float r0, i0, r1, i1;
        r0 = zi[a] * m->tsin[a] - zr[a] * m->tcos[a];
        i1 = zi[a] * m->tcos[a] + zr[a] * m->tsin[a];
        r1 = zi[b] * m->tsin[b] - zr[b] * m->tcos[b];
        i0 = zi[b] * m->tcos[b] + zr[b] * m->tsin[b];
        zr[a] = r0; zi[a] = i0;
        zr[b] = r1; zi[b] = i1;
    }
    for (int k = 0; k < n4; k++) { out[2 * k] = zr[k]; out[2 * k + 1] = zi[k]; }
}

static void imdct_full(Imdct *m, float *out, const float *in)
{
    int N = 2 * m->n, n2 = N / 2, n4 = N / 4;
    imdct_half(m, out + n4, in);
    for (int k = 0; k < n4; k++) {
        out[k] = -out[n2 - k - 1];
        out[N - k - 1] = out[n2 + k];
    }
}

/* ------------------------------------------------------------------ */
/* decoder state                                                        */
/* ------------------------------------------------------------------ */
typedef struct Wma {
    int channels, sampleRate, blockAlign;
    Bits gb;
    int useBitReservoir, useVariableBlockLen, useExpVlc, useNoiseCoding;
    int byteOffsetBits;
    Vlc expVlc, hgainVlc, coefVlc[2];
    uint16_t *runTable[2];
    float *levelTable[2];
    int exponentSizes[BLOCK_NB_SIZES];
    uint16_t exponentBands[BLOCK_NB_SIZES][25];
    int highBandStart[BLOCK_NB_SIZES];
    int coefsStart;
    int coefsEnd[BLOCK_NB_SIZES];
    int exponentHighSizes[BLOCK_NB_SIZES];
    int exponentHighBands[BLOCK_NB_SIZES][HIGH_BAND_MAX_SIZE];
    int highBandCoded[MAX_CHANNELS][HIGH_BAND_MAX_SIZE];
    int highBandValues[MAX_CHANNELS][HIGH_BAND_MAX_SIZE];
    int frameLen, frameLenBits, nbBlockSizes;
    int resetBlockLengths, blockLenBits, nextBlockLenBits, prevBlockLenBits;
    int blockLen, blockPos;
    int msStereo;
    int channelCoded[MAX_CHANNELS];
    int exponentsBsize[MAX_CHANNELS];
    float exponents[MAX_CHANNELS][BLOCK_MAX_SIZE];
    float maxExponent[MAX_CHANNELS];
    float coefs1[MAX_CHANNELS][BLOCK_MAX_SIZE];
    float coefs[MAX_CHANNELS][BLOCK_MAX_SIZE];
    float output[BLOCK_MAX_SIZE * 2];
    Imdct mdct[BLOCK_NB_SIZES];
    float *windows[BLOCK_NB_SIZES];
    float frameOut[MAX_CHANNELS][BLOCK_MAX_SIZE * 2];
    uint8_t lastSuperframe[MAX_CODED_SUPERFRAME_SIZE + 64];
    int lastBitoffset, lastSuperframeLen;
    int exponentsInitialized[MAX_CHANNELS];
    float noiseTable[NOISE_TAB_SIZE];
    int noiseIndex;
    float noiseMult;
} Wma;

static int ilog2(unsigned v) { int r = 0; while (v >>= 1) r++; return r; }

static int init_coef_vlc(Vlc *vlc, uint16_t **prun, float **plevel, const CoefVLCTable *t)
{
    int n = t->n;
    vlc_init_codes(vlc, n, t->huffbits, t->huffcodes);
    uint16_t *run = calloc((size_t)n, sizeof *run);
    float *lev = calloc((size_t)n, sizeof *lev);
    if (!run || !lev) { free(run); free(lev); return -1; }
    int i = 2, level = 1, k = 0;
    while (i < n) {
        int l = t->levels[k++];
        for (int j = 0; j < l && i < n; j++) { run[i] = (uint16_t)j; lev[i] = (float)level; i++; }
        level++;
    }
    *prun = run; *plevel = lev;
    return 0;
}

static int wma_init(Wma *s, int channels, int rate, int bitRate, int blockAlign)
{
    const int flags2 = 31;      /* what xWMA streams use (FFmpeg's xwma demuxer) */
    memset(s, 0, sizeof *s);
    if (rate <= 0 || rate > 50000 || channels < 1 || channels > 2 || bitRate <= 0 || blockAlign <= 0) return -1;
    s->channels = channels; s->sampleRate = rate; s->blockAlign = blockAlign;
    s->useExpVlc = flags2 & 1;
    s->useBitReservoir = flags2 & 2;
    s->useVariableBlockLen = flags2 & 4;
    for (int i = 0; i < MAX_CHANNELS; i++) s->maxExponent[i] = 1.0f;

    s->frameLenBits = rate <= 16000 ? 9 : rate <= 22050 ? 10 : 11;
    s->nextBlockLenBits = s->prevBlockLenBits = s->blockLenBits = s->frameLenBits;
    s->frameLen = 1 << s->frameLenBits;
    if (s->useVariableBlockLen) {
        int nb = ((flags2 >> 3) & 3) + 1;
        if (bitRate / channels >= 32000) nb += 2;
        int nbMax = s->frameLenBits - BLOCK_MIN_BITS;
        if (nb > nbMax) nb = nbMax;
        s->nbBlockSizes = nb + 1;
    } else s->nbBlockSizes = 1;

    s->useNoiseCoding = 1;
    float highFreq = rate * 0.5f;
    int rate1 = rate;
    if (rate1 >= 44100) rate1 = 44100;
    else if (rate1 >= 22050) rate1 = 22050;
    else if (rate1 >= 16000) rate1 = 16000;
    else if (rate1 >= 11025) rate1 = 11025;
    else if (rate1 >= 8000) rate1 = 8000;
    float bps = (float)bitRate / (float)(channels * rate);
    s->byteOffsetBits = ilog2((unsigned)(int)(bps * s->frameLen / 8.0 + 0.5)) + 2;
    float bps1 = channels == 2 ? bps * 1.6f : bps;
    if (rate1 == 44100) {
        if (bps1 >= 0.61f) s->useNoiseCoding = 0; else highFreq = highFreq * 0.4f;
    } else if (rate1 == 22050) {
        if (bps1 >= 1.16f) s->useNoiseCoding = 0;
        else if (bps1 >= 0.72f) highFreq = highFreq * 0.7f;
        else highFreq = highFreq * 0.6f;
    } else if (rate1 == 16000) {
        highFreq = bps > 0.5f ? highFreq * 0.5f : highFreq * 0.3f;
    } else if (rate1 == 11025) highFreq = highFreq * 0.7f;
    else if (rate1 == 8000) {
        if (bps <= 0.625f) highFreq = highFreq * 0.5f;
        else if (bps > 0.75f) s->useNoiseCoding = 0;
        else highFreq = highFreq * 0.65f;
    } else {
        if (bps >= 0.8f) highFreq = highFreq * 0.75f;
        else if (bps >= 0.6f) highFreq = highFreq * 0.6f;
        else highFreq = highFreq * 0.5f;
    }

    s->coefsStart = 0;
    for (int k = 0; k < s->nbBlockSizes; k++) {
        int blockLen = s->frameLen >> k;
        const uint8_t *table = NULL;
        int a = s->frameLenBits - BLOCK_MIN_BITS - k;
        if (a < 3) {
            if (rate >= 44100) table = exponent_band_44100[a];
            else if (rate >= 32000) table = exponent_band_32000[a];
            else if (rate >= 22050) table = exponent_band_22050[a];
        }
        if (table) {
            int n = *table++;
            for (int i = 0; i < n; i++) s->exponentBands[k][i] = table[i];
            s->exponentSizes[k] = n;
        } else {
            int j = 0, lpos = 0;
            for (int i = 0; i < 25; i++) {
                int pos = ((blockLen * 2 * kCriticalFreqs[i]) + (rate << 1)) / (4 * rate);
                pos <<= 2;
                if (pos > blockLen) pos = blockLen;
                if (pos > lpos) s->exponentBands[k][j++] = (uint16_t)(pos - lpos);
                if (pos >= blockLen) break;
                lpos = pos;
            }
            s->exponentSizes[k] = j;
        }
        s->coefsEnd[k] = (s->frameLen - ((s->frameLen * 9) / 100)) >> k;
        s->highBandStart[k] = (int)((blockLen * 2 * highFreq) / rate + 0.5);
        int n = s->exponentSizes[k], j = 0, pos = 0;
        for (int i = 0; i < n; i++) {
            int start = pos;
            pos += s->exponentBands[k][i];
            int end = pos;
            if (start < s->highBandStart[k]) start = s->highBandStart[k];
            if (end > s->coefsEnd[k]) end = s->coefsEnd[k];
            if (end > start && j < HIGH_BAND_MAX_SIZE) s->exponentHighBands[k][j++] = end - start;
        }
        s->exponentHighSizes[k] = j;
    }

    for (int i = 0; i < s->nbBlockSizes; i++) {
        int n = 1 << (s->frameLenBits - i);
        s->windows[i] = malloc(sizeof(float) * (size_t)n);
        for (int j = 0; j < n; j++) s->windows[i][j] = (float)sin((j + 0.5) * (M_PI / (2.0 * n)));
        imdct_init(&s->mdct[i], n, 1.0 / 32768.0);
    }
    s->resetBlockLengths = 1;

    if (s->useNoiseCoding) {
        s->noiseMult = s->useExpVlc ? 0.02f : 0.04f;
        unsigned seed = 1;
        float norm = (float)((1.0 / (float)(1LL << 31)) * sqrt(3) * s->noiseMult);
        for (int i = 0; i < NOISE_TAB_SIZE; i++) {
            seed = seed * 314159 + 1;
            s->noiseTable[i] = (float)((int)seed) * norm;
        }
        vlc_init_lengths(&s->hgainVlc, 37, ff_wma_hgain_hufftab, -18);
    }
    if (s->useExpVlc) vlc_init_codes(&s->expVlc, 121, ff_aac_scalefactor_bits, ff_aac_scalefactor_code);
    else return -1;     /* LSP exponents (low bit rates without flag 1) are not needed for xWMA */

    int t = 2;
    if (rate >= 32000) {
        if (bps1 < 0.72f) t = 0;
        else if (bps1 < 1.16f) t = 1;
    }
    if (init_coef_vlc(&s->coefVlc[0], &s->runTable[0], &s->levelTable[0], &coef_vlcs[t * 2]) < 0) return -1;
    if (init_coef_vlc(&s->coefVlc[1], &s->runTable[1], &s->levelTable[1], &coef_vlcs[t * 2 + 1]) < 0) return -1;
    return 0;
}

static void wma_end(Wma *s)
{
    for (int i = 0; i < BLOCK_NB_SIZES; i++) { free(s->windows[i]); imdct_free(&s->mdct[i]); }
    vlc_free(&s->expVlc); vlc_free(&s->hgainVlc);
    for (int i = 0; i < 2; i++) { vlc_free(&s->coefVlc[i]); free(s->runTable[i]); free(s->levelTable[i]); }
}

static int total_gain_to_bits(int g) { return g < 15 ? 13 : g < 32 ? 12 : g < 40 ? 11 : g < 45 ? 10 : 9; }

static int decode_exp_vlc(Wma *s, int ch)
{
    const uint16_t *ptr = s->exponentBands[s->frameLenBits - s->blockLenBits];
    float *q = s->exponents[ch], *qEnd = q + s->blockLen;
    float maxScale = 0;
    int lastExp = 36;
    while (q < qEnd) {
        int code = vlc_get(&s->expVlc, &s->gb);
        if (code == VLC_BAD) return -1;
        lastExp += code - 60;
        if (lastExp < -60 || lastExp > 95) return -1;
        float v = (float)pow(10.0, lastExp / 16.0);   /* FFmpeg's pow_tab */
        if (v > maxScale) maxScale = v;
        int n = *ptr++;
        while (n-- > 0 && q < qEnd) *q++ = v;
    }
    s->maxExponent[ch] = maxScale;
    return 0;
}

static void wma_window(Wma *s, float *out)
{
    float *in = s->output;
    int blockLen, bsize, n;
    if (s->blockLenBits <= s->prevBlockLenBits) {
        blockLen = s->blockLen;
        bsize = s->frameLenBits - s->blockLenBits;
        for (int i = 0; i < blockLen; i++) out[i] = in[i] * s->windows[bsize][i] + out[i];
    } else {
        blockLen = 1 << s->prevBlockLenBits;
        n = (s->blockLen - blockLen) / 2;
        bsize = s->frameLenBits - s->prevBlockLenBits;
        for (int i = 0; i < blockLen; i++) out[n + i] = in[n + i] * s->windows[bsize][i] + out[n + i];
        memcpy(out + n + blockLen, in + n + blockLen, (size_t)n * sizeof(float));
    }
    out += s->blockLen;
    in += s->blockLen;
    if (s->blockLenBits <= s->nextBlockLenBits) {
        blockLen = s->blockLen;
        bsize = s->frameLenBits - s->blockLenBits;
        for (int i = 0; i < blockLen; i++) out[i] = in[i] * s->windows[bsize][blockLen - 1 - i];
    } else {
        blockLen = 1 << s->nextBlockLenBits;
        n = (s->blockLen - blockLen) / 2;
        bsize = s->frameLenBits - s->nextBlockLenBits;
        memcpy(out, in, (size_t)n * sizeof(float));
        for (int i = 0; i < blockLen; i++) out[n + i] = in[n + i] * s->windows[bsize][blockLen - 1 - i];
        memset(out + n + blockLen, 0, (size_t)n * sizeof(float));
    }
}

static int run_level_decode(Wma *s, int tindex, float *ptr, int numCoefs, int coefNbBits)
{
    const unsigned mask = (unsigned)s->blockLen - 1;
    int offset;
    for (offset = 0; offset < numCoefs; offset++) {
        int code = vlc_get(&s->coefVlc[tindex], &s->gb);
        if (code == VLC_BAD) return -1;
        if (code > 1) {
            offset += s->runTable[tindex][code];
            int sign = (int)get1(&s->gb);
            float lv = s->levelTable[tindex][code];
            ptr[offset & mask] = sign ? lv : -lv;
        } else if (code == 1) {
            break;
        } else {
            int level = (int)getn(&s->gb, coefNbBits);
            offset += (int)getn(&s->gb, s->frameLenBits);
            int sign = (int)get1(&s->gb);
            ptr[offset & mask] = (float)(sign ? level : -level);
        }
    }
    if (offset > numCoefs) return -1;
    return 0;
}

/* 0 OK, 1 last block of the frame, -1 error */
static int decode_block(Wma *s)
{
    int channels = s->channels, n, v, a, bsize, coefNbBits, totalGain;
    int nbCoefs[MAX_CHANNELS];

    if (s->useVariableBlockLen) {
        n = ilog2((unsigned)(s->nbBlockSizes - 1)) + 1;
        if (s->resetBlockLengths) {
            s->resetBlockLengths = 0;
            v = (int)getn(&s->gb, n);
            if (v >= s->nbBlockSizes) return -1;
            s->prevBlockLenBits = s->frameLenBits - v;
            v = (int)getn(&s->gb, n);
            if (v >= s->nbBlockSizes) return -1;
            s->blockLenBits = s->frameLenBits - v;
        } else {
            s->prevBlockLenBits = s->blockLenBits;
            s->blockLenBits = s->nextBlockLenBits;
        }
        v = (int)getn(&s->gb, n);
        if (v >= s->nbBlockSizes) return -1;
        s->nextBlockLenBits = s->frameLenBits - v;
    } else {
        s->nextBlockLenBits = s->prevBlockLenBits = s->blockLenBits = s->frameLenBits;
    }
    if (s->frameLenBits - s->blockLenBits >= s->nbBlockSizes) return -1;
    s->blockLen = 1 << s->blockLenBits;
    if (s->blockPos + s->blockLen > s->frameLen) return -1;

    s->msStereo = channels == 2 ? (int)get1(&s->gb) : 0;
    v = 0;
    for (int ch = 0; ch < channels; ch++) { a = (int)get1(&s->gb); s->channelCoded[ch] = a; v |= a; }
    bsize = s->frameLenBits - s->blockLenBits;

    if (v) {
        totalGain = 1;
        for (;;) {
            if (bits_left(&s->gb) < 7) return -1;
            a = (int)getn(&s->gb, 7);
            totalGain += a;
            if (a != 127) break;
        }
        coefNbBits = total_gain_to_bits(totalGain);
        n = s->coefsEnd[bsize] - s->coefsStart;
        for (int ch = 0; ch < channels; ch++) nbCoefs[ch] = n;

        if (s->useNoiseCoding) {
            for (int ch = 0; ch < channels; ch++) {
                if (!s->channelCoded[ch]) continue;
                int hn = s->exponentHighSizes[bsize];
                for (int i = 0; i < hn; i++) {
                    a = (int)get1(&s->gb);
                    s->highBandCoded[ch][i] = a;
                    if (a) nbCoefs[ch] -= s->exponentHighBands[bsize][i];
                }
            }
            for (int ch = 0; ch < channels; ch++) {
                if (!s->channelCoded[ch]) continue;
                int hn = s->exponentHighSizes[bsize];
                int val = (int)0x80000000;
                for (int i = 0; i < hn; i++) {
                    if (!s->highBandCoded[ch][i]) continue;
                    if (val == (int)0x80000000) val = (int)getn(&s->gb, 7) - 19;
                    else {
                        int d = vlc_get(&s->hgainVlc, &s->gb);
                        if (d == VLC_BAD) return -1;
                        val += d;
                    }
                    s->highBandValues[ch][i] = val;
                }
            }
        }

        if (s->blockLenBits == s->frameLenBits || get1(&s->gb)) {
            for (int ch = 0; ch < channels; ch++) {
                if (!s->channelCoded[ch]) continue;
                if (decode_exp_vlc(s, ch) < 0) return -1;
                s->exponentsBsize[ch] = bsize;
                s->exponentsInitialized[ch] = 1;
            }
        }
        for (int ch = 0; ch < channels; ch++)
            if (s->channelCoded[ch] && !s->exponentsInitialized[ch]) return -1;

        for (int ch = 0; ch < channels; ch++) {
            if (!s->channelCoded[ch]) continue;
            int tindex = ch == 1 && s->msStereo;
            memset(s->coefs1[ch], 0, sizeof(float) * (size_t)s->blockLen);
            if (run_level_decode(s, tindex, s->coefs1[ch], nbCoefs[ch], coefNbBits) < 0) return -1;
        }

        float mdctNorm = 1.0f / (float)(s->blockLen / 2);
        for (int ch = 0; ch < channels; ch++) {
            if (!s->channelCoded[ch]) continue;
            float *coefs1 = s->coefs1[ch], *exponents = s->exponents[ch], *coefs = s->coefs[ch];
            float expPower[HIGH_BAND_MAX_SIZE];
            int esize = s->exponentsBsize[ch], lastHighBand = 0;
            float mult = (float)pow(10.0, totalGain * 0.05) / s->maxExponent[ch];
            mult *= mdctNorm;
            if (s->useNoiseCoding) {
                float mult1 = mult;
                for (int i = 0; i < s->coefsStart; i++) {
                    *coefs++ = s->noiseTable[s->noiseIndex] * exponents[i << bsize >> esize] * mult1;
                    s->noiseIndex = (s->noiseIndex + 1) & (NOISE_TAB_SIZE - 1);
                }
                int n1 = s->exponentHighSizes[bsize];
                exponents = s->exponents[ch] + (s->highBandStart[bsize] << bsize >> esize);
                for (int j = 0; j < n1; j++) {
                    int hn = s->exponentHighBands[bsize][j];
                    if (s->highBandCoded[ch][j]) {
                        float e2 = 0;
                        for (int i = 0; i < hn; i++) { float ev = exponents[i << bsize >> esize]; e2 += ev * ev; }
                        expPower[j] = e2 / hn;
                        lastHighBand = j;
                    }
                    exponents += hn << bsize >> esize;
                }
                exponents = s->exponents[ch] + (s->coefsStart << bsize >> esize);
                for (int j = -1; j < n1; j++) {
                    int hn = j < 0 ? s->highBandStart[bsize] - s->coefsStart : s->exponentHighBands[bsize][j];
                    if (j >= 0 && s->highBandCoded[ch][j]) {
                        mult1 = sqrtf(expPower[j] / expPower[lastHighBand]);
                        mult1 = mult1 * (float)pow(10.0, s->highBandValues[ch][j] * 0.05);
                        mult1 = mult1 / (s->maxExponent[ch] * s->noiseMult);
                        mult1 *= mdctNorm;
                        for (int i = 0; i < hn; i++) {
                            float noise = s->noiseTable[s->noiseIndex];
                            s->noiseIndex = (s->noiseIndex + 1) & (NOISE_TAB_SIZE - 1);
                            *coefs++ = noise * exponents[i << bsize >> esize] * mult1;
                        }
                    } else {
                        for (int i = 0; i < hn; i++) {
                            float noise = s->noiseTable[s->noiseIndex];
                            s->noiseIndex = (s->noiseIndex + 1) & (NOISE_TAB_SIZE - 1);
                            *coefs++ = ((*coefs1++) + noise) * exponents[i << bsize >> esize] * mult;
                        }
                    }
                    exponents += hn << bsize >> esize;
                }
                int hn = s->blockLen - s->coefsEnd[bsize];
                mult1 = mult * exponents[(-(1 << bsize)) >> esize];
                for (int i = 0; i < hn; i++) {
                    *coefs++ = s->noiseTable[s->noiseIndex] * mult1;
                    s->noiseIndex = (s->noiseIndex + 1) & (NOISE_TAB_SIZE - 1);
                }
            } else {
                for (int i = 0; i < s->coefsStart; i++) *coefs++ = 0.0f;
                for (int i = 0; i < nbCoefs[ch]; i++) *coefs++ = coefs1[i] * exponents[i << bsize >> esize] * mult;
                int hn = s->blockLen - s->coefsEnd[bsize];
                for (int i = 0; i < hn; i++) *coefs++ = 0.0f;
            }
        }

        if (s->msStereo && s->channelCoded[1]) {
            if (!s->channelCoded[0]) {
                memset(s->coefs[0], 0, sizeof(float) * (size_t)s->blockLen);
                s->channelCoded[0] = 1;
            }
            for (int i = 0; i < s->blockLen; i++) {
                float t = s->coefs[0][i] - s->coefs[1][i];
                s->coefs[0][i] += s->coefs[1][i];
                s->coefs[1][i] = t;
            }
        }
    }

    for (int ch = 0; ch < channels; ch++) {
        int n4 = s->blockLen / 2;
        if (s->channelCoded[ch]) imdct_full(&s->mdct[bsize], s->output, s->coefs[ch]);
        else if (!(s->msStereo && ch == 1)) memset(s->output, 0, sizeof s->output);
        int index = (s->frameLen / 2) + s->blockPos - n4;
        wma_window(s, &s->frameOut[ch][index]);
    }
    s->blockPos += s->blockLen;
    return s->blockPos >= s->frameLen ? 1 : 0;
}

/* output sink: interleaved float, grown as needed */
typedef struct Out { float *buf; size_t frames, cap; int ch; } Out;

static int out_frame(Wma *s, Out *o)
{
    if (o->frames + (size_t)s->frameLen > o->cap) {
        size_t nc = o->cap ? o->cap * 2 : 65536;
        while (nc < o->frames + (size_t)s->frameLen) nc *= 2;
        float *nb = realloc(o->buf, nc * (size_t)o->ch * sizeof(float));
        if (!nb) return -1;
        o->buf = nb; o->cap = nc;
    }
    for (int ch = 0; ch < s->channels; ch++) {
        for (int i = 0; i < s->frameLen; i++) o->buf[(o->frames + (size_t)i) * (size_t)o->ch + (size_t)ch] = s->frameOut[ch][i];
        memmove(&s->frameOut[ch][0], &s->frameOut[ch][s->frameLen], (size_t)s->frameLen * sizeof(float));
    }
    o->frames += (size_t)s->frameLen;
    return 0;
}

static int decode_frame(Wma *s, Out *o)
{
    s->blockPos = 0;
    for (;;) {
        int r = decode_block(s);
        if (r < 0) return -1;
        if (r) break;
    }
    return out_frame(s, o);
}

static void superframe(Wma *s, const uint8_t *buf, Out *o)
{
    int bufSize = s->blockAlign, nbFrames, bitOffset, pos, len;
    bits_init(&s->gb, buf, bufSize * 8);
    skipn(&s->gb, 4);
    nbFrames = (int)getn(&s->gb, 4) - (s->lastSuperframeLen <= 0);
    if (nbFrames <= 0) {
        if (nbFrames < 0 || bits_left(&s->gb) <= 8) return;
        if (s->lastSuperframeLen + bufSize - 1 > MAX_CODED_SUPERFRAME_SIZE) goto fail;
        uint8_t *q = s->lastSuperframe + s->lastSuperframeLen;
        for (len = bufSize - 1; len > 0; len--) *q++ = (uint8_t)getn(&s->gb, 8);
        memset(q, 0, 8);
        s->lastSuperframeLen += 8 * bufSize - 8;
        return;
    }
    bitOffset = (int)getn(&s->gb, s->byteOffsetBits + 3);
    if (bitOffset > bits_left(&s->gb)) goto fail;
    if (s->lastSuperframeLen > 0) {
        if (s->lastSuperframeLen + ((bitOffset + 7) >> 3) > MAX_CODED_SUPERFRAME_SIZE) goto fail;
        uint8_t *q = s->lastSuperframe + s->lastSuperframeLen;
        for (len = bitOffset; len > 7; len -= 8) *q++ = (uint8_t)getn(&s->gb, 8);
        if (len > 0) *q++ = (uint8_t)(getn(&s->gb, len) << (8 - len));
        memset(q, 0, 8);
        bits_init(&s->gb, s->lastSuperframe, s->lastSuperframeLen * 8 + bitOffset);
        if (s->lastBitoffset > 0) skipn(&s->gb, s->lastBitoffset);
        if (decode_frame(s, o) < 0) goto fail;
        nbFrames--;
    }
    pos = bitOffset + 4 + 4 + s->byteOffsetBits + 3;
    if (pos >= MAX_CODED_SUPERFRAME_SIZE * 8 || pos > bufSize * 8) goto fail;
    bits_init(&s->gb, buf + (pos >> 3), (bufSize - (pos >> 3)) * 8);
    if (pos & 7) skipn(&s->gb, pos & 7);
    s->resetBlockLengths = 1;
    for (int i = 0; i < nbFrames; i++)
        if (decode_frame(s, o) < 0) goto fail;
    pos = s->gb.pos + ((bitOffset + 4 + 4 + s->byteOffsetBits + 3) & ~7);
    s->lastBitoffset = pos & 7;
    pos >>= 3;
    len = bufSize - pos;
    if (len > MAX_CODED_SUPERFRAME_SIZE || len < 0) goto fail;
    s->lastSuperframeLen = len;
    memcpy(s->lastSuperframe, buf + pos, (size_t)len);
    return;
fail:
    s->lastSuperframeLen = 0;
}

bool wma2_decode(const uint8_t *data, size_t size, int channels, int rate, int bitRate, int blockAlign,
                 int16_t **pcmOut, uint32_t *framesOut)
{
    *pcmOut = NULL;
    *framesOut = 0;
    Wma *s = calloc(1, sizeof *s);
    if (!s) return false;
    if (wma_init(s, channels, rate, bitRate, blockAlign) < 0) { wma_end(s); free(s); return false; }
    Out o = { NULL, 0, 0, channels };
    for (size_t p = 0; p + (size_t)blockAlign <= size; p += (size_t)blockAlign) superframe(s, data + p, &o);
    /* the last half frame still in the overlap buffer (FFmpeg's flush) */
    if (o.frames && out_frame(s, &o) == 0) { /* appended */ }
    /* the decoder's delay: FFmpeg skips the first two frames */
    size_t skip = (size_t)s->frameLen * 2;
    size_t n = o.frames > skip ? o.frames - skip : 0;
    int16_t *pcm = malloc(n * (size_t)channels * sizeof *pcm + 2);
    if (!pcm) { free(o.buf); wma_end(s); free(s); return false; }
    for (size_t i = 0; i < n * (size_t)channels; i++) {
        float v = o.buf[skip * (size_t)channels + i] * 32768.0f;
        long r = lrintf(v);
        pcm[i] = (int16_t)(r > 32767 ? 32767 : r < -32768 ? -32768 : r);
    }
    free(o.buf);
    wma_end(s);
    free(s);
    *pcmOut = pcm;
    *framesOut = (uint32_t)n;
    return true;
}
