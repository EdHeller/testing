# Cutscenes

`src/app/demo.c` plays `data/demo/scriptNNN.dat` from the user's install.

- The opcode list is in the file header; `tools/re/demo_dis.py` lists a script.
- The story order (exe table 0x4b07b0) decides which script plays before
  which stage. For example, script 011 plays before stage 1 and script 012
  before stage 4.
- Starting a stage from the stage list plays its cutscene first.
- `--no-demo` turns the cutscenes off. `--demo N` plays script N on its own.

## Speech bubbles (exe 0x40b370, frame by frame in 0x40e7f0)

1. The bubble pops in over 6 frames.
2. If `var 1 1` is on, the scene shakes for 6 frames (camera nudges of up
   to 4 px).
3. The text types out one character a frame (a line break counts as one).
   Every other character plays the speaker's voice blip (SE 18, 19 or 20 by
   character; `flag 6 1` silences it). The speaker shows its talking pose,
   which is its animation number with bit 0 set, until 8 frames after the
   text is complete. Thought bubbles and `flag 2 1` actors don't talk.
   A click while it types does nothing.
4. Then the bubble waits for a click (the Touch! prompt shows), or, when
   `var 8 N` is set, closes by itself after N frames. The setting stays
   until the script changes it; script 070 uses 120 and 60.
5. It shrinks away over 3 frames, and only then does the script go on.

## Other settings

- `var 0 n`: where the bubble sits (0 normal, 1 / 3 lower, 2 upside down).
- `var 6 v` / `var 7 v`: the actor's opacity now / fading to it, 4 a frame
  (0..255, drawn in the DS's 32 steps; 0 is not drawn).
- `var 9 1`: the camera drifts left by 0x133/4096 px a frame.
- `flag 0 1` hides an actor; `flag 4 1` draws it and its bubble at a
  fixed screen position, ignoring the camera; `flag 5 1` makes it drift right, wrapping
  at 32 px.

## Controls

Click or Enter closes a bubble that is waiting, and answers a `waittouch`.
Space pauses. Holding the mouse button, or any key, shows the skip button.
Esc ends the cutscene.

Not done: `var 3` / `var 4` (a gauge the scene doesn't draw) and the DS top
screen's brightness (`fade2`).
