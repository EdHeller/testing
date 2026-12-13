#ifndef BALL_H
#define BALL_H

typedef struct {
  float x, y, vx, vy;
  int size;
  unsigned char r, g, b;
} Ball;

void ball_init(Ball *ball, int index, int width, int height);
void ball_step(Ball *ball, int width, int height);

#endif
