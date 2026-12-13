#include "ball.h"

// A small repeatable colour and speed for each ball, so every run looks the same.
void ball_init(Ball *ball, int index, int width, int height) {
  ball->size = 16 + (index * 7) % 28;
  ball->x = (float)((index * 97) % (width - ball->size));
  ball->y = (float)((index * 53) % (height - ball->size));
  ball->vx = 1.5f + (float)(index % 5);
  ball->vy = 1.0f + (float)(index % 3);
  ball->r = (unsigned char)(80 + (index * 61) % 176);
  ball->g = (unsigned char)(80 + (index * 37) % 176);
  ball->b = (unsigned char)(80 + (index * 113) % 176);
}

void ball_step(Ball *ball, int width, int height) {
  ball->x += ball->vx;
  ball->y += ball->vy;
  if (ball->x < 0) { ball->x = 0; ball->vx = -ball->vx; }
  if (ball->y < 0) { ball->y = 0; ball->vy = -ball->vy; }
  if (ball->x + ball->size > width) { ball->x = (float)(width - ball->size); ball->vx = -ball->vx; }
  if (ball->y + ball->size > height) { ball->y = (float)(height - ball->size); ball->vy = -ball->vy; }
}
