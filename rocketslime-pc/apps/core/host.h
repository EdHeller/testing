/* What the desktop and the Android app share: open the ROM, keep the save file, quick saves, the clock. No game data in here. */
#ifndef HOST_H
#define HOST_H
#include <stdint.h>
#include <stdio.h>
enum { K_A = 1, K_B = 2, K_SELECT = 4, K_START = 8, K_RIGHT = 16, K_LEFT = 32, K_UP = 64, K_DOWN = 128, K_R = 256, K_L = 512, K_X = 1024, K_Y = 2048 };
#define H_RATE 32728                     /* sound: 16 bit stereo */
#define H_FPS 59.8261
FILE *h_fopen(const char *utf8, const char *mode);
const char *h_open(const char *rom, const char *save);   /* 0 = running, else what is wrong, in words */
void h_frame(uint32_t keys, int touch, int x, int y, int draw);
const uint32_t *h_picture(void);         /* 256 x 384, 0x00RRGGBB, upper screen first */
const int16_t *h_sound(int *frames);     /* of the last frame */
void h_flush(void);                      /* write the save file if the game has saved */
int h_store(const char *file);           /* quick save; 1 = done */
int h_load(const char *file);            /* quick load; 1 = done, 0 = no file or not made by this version */
#endif
