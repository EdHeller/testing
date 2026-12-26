/* Cutscene speech-bubble outlines, reimplemented from the PC exe.
 *
 * The three builders (0x40b670 box, 0x40c6b0 shout, 0x40d1f0 thought) fill
 * fixed polygon records that the draw routines (0x469780, 0x46a2d0,
 * 0x46ad50) render.  All coordinates are 20.12 fixed point DS pixels
 * (value / 4096 = px) on the 256x192 screen.
 *
 * Record layout in the exe (int32 words):
 *   [0]      n          point count the draw routine uses (see npts below)
 *   [1],[2]  ox, oy     screen position of the anchor (the tail root, at
 *                       the bottom edge of the bubble); the draw routine
 *                       translates here before scaling
 *   [3],[4]  hdr[0..1]  pivot: the anchor expressed in the shape's own
 *                       coordinates. Vertices are drawn at p - pivot, so
 *                       the pop-in scale happens about the tail root
 *   [5],[6]  hdr[2..3]  fan centre for the fill (shape coordinates)
 *   [7..]    x[i],y[i]  points in shape coordinates (bubble centre = 0,0
 *                       for the box/shout/thought ovals)
 * Screen position of a point = (ox, oy) + (p - pivot) * scale.
 */
#ifndef BUBBLE_SHAPES_H
#define BUBBLE_SHAPES_H

#include <stdint.h>

#define BUBBLE_MAX_PTS 48

typedef struct BubblePoly {
    int n;                    /* [0]: count stored in the record */
    int ox, oy;               /* [1],[2]: anchor on screen */
    int hdr[4];               /* [3..6]: pivot x,y; fill centre x,y */
    int npts;                 /* pairs actually written by the exe (may be n+1 or more) */
    int x[BUBBLE_MAX_PTS], y[BUBBLE_MAX_PTS];
    /* text block origin the builder also stores (globals 0x4bbf5c /
       0x4bbd7c, int16, whole DS px): x = bubble centre - w/2 - 24,
       y = 32 - h/2 */
    int text_x, text_y;
} BubblePoly;

/* layout: the byte at 0x4b7ab5 (cutscene opcode 6 with key 0 sets it via
   0x40b5f0, cutscene init 0x40b304 clears it). It only changes oy:
   0: y, 1: y + 96, 2: 192 - y, 3: y + 24, where y = 41 + half height.
   Any other value leaves oy unwritten (the exe keeps the stale value).
   spx, spy: speaker position (DS screen px); w, h: text block size in px. */
void bubble_build_box(int spx, int spy, int w, int h, int layout, BubblePoly *out);     /* 0x40b670 */
void bubble_build_shout(int spx, int spy, int w, int h, int layout, BubblePoly *out);   /* 0x40c6b0 */
int  bubble_build_thought(int spx, int spy, int w, int h, int layout, BubblePoly out[3]); /* 0x40d1f0; returns 3 */

/* Draw-side helpers (see bubble_shapes.c for the full description of the
   draw routines 0x469780 / 0x46a2d0 / 0x46ad50). */
typedef struct BubbleRand { uint32_t s; } BubbleRand;   /* LFSR, global 0x4afd6c */
uint32_t bubble_rand(BubbleRand *r);                     /* 0x4696d0 */

#define BUBBLE_MESH_MAX 96
/* One draw pass as geometry, in px relative to the pivot (multiply by the
   pop-in scale and add (ox, oy) / 4096 plus the screen offset):
   tri[i] = x0,y0,x1,y1,x2,y2; seg[i] = x0,y0,x1,y1 (outline, fill pass only).
   style 0 box (0x469780), 1 shout (0x46a2d0), 2 thought (0x46ad50);
   shadow: 1 for the shadow pass (+4 px offset), 0 for fill + outline;
   flip_y: scale y < 0 (layout 2); puff: thought puffs (jitter 0..1 px).
   rng is advanced exactly as the exe advances 0x4afd6c for that pass; for
   styles 0 and 1 the exe runs both passes from the same seed. */
typedef struct BubbleMesh {
    int ntri, nseg;
    float tri[BUBBLE_MESH_MAX][6];
    float seg[BUBBLE_MESH_MAX][4];
} BubbleMesh;
void bubble_mesh(const BubblePoly *p, int style, int shadow, int flip_y, int puff,
                 BubbleRand *rng, BubbleMesh *m);

#endif
