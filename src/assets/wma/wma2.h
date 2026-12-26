/*
 * wma2.h - WMA v2 decoder for xWMA data (see wma2.c; LGPL-2.1-or-later,
 * ported from FFmpeg).
 */
#ifndef CORO_WMA2_H
#define CORO_WMA2_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Decodes a whole xWMA stream (packets of blockAlign bytes) to interleaved
   signed 16-bit PCM. bitRate in bits per second. The result starts after
   the decoder's delay (two frames), as FFmpeg's does. *pcm: malloc'd. */
bool wma2_decode(const uint8_t *data, size_t size, int channels, int rate, int bitRate, int blockAlign,
                 int16_t **pcm, uint32_t *frames);

#endif
