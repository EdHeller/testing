# Stage check: the port against the real game

Each stage with a known layout was played in the original coropata.exe
(run under Wine, driven by script): the parts were dropped from their tabs
and set to the exact layout, Start was pressed, and corowatch.exe logged
Himawari after every physics step. corocheck then replayed the same layout
in the port and compared her position (to 1/4096 px), state, mood and
energy on every step. Mood is 0..1500 (250 per note); energy is 0..1500.
Layouts come from corosolve, except those of stages 10 and 11, which came
from the player.
Positions are stage pixels, angles degrees.

42 of the 61 stages have a layout so far; every one of them clears in the
real game and the port. 41 were compared step by step and match on every
step; stage 11 (your layout) clears at step 289 in both (your run of the
real game showed step 289), but was not logged step by step. For the other 19, corosolve
found no layout within 150,000 tries, so they are not checked yet; that is a
limit of the random search, not a known port fault.

## Summary

| Stage | Result | Last step | End mood / energy |
|---|---|---|---|
| 1 | works, matches | 659 | 500 / 794 |
| 2 | works, matches | 608 | 1000 / 496 |
| 3 | works, matches | 435 | 1000 / 332 |
| 4 | works, matches | 331 | 1000 / 742 |
| 5 | works, matches | 659 | 1000 / 310 |
| 6 | works, matches | 768 | 750 / 1130 |
| 7 | works, matches | 377 | 500 / 271 |
| 8 | works, matches | 203 | 1000 / 475 |
| 9 | works, matches | 373 | 1000 / 308 |
| 10 | works, matches | 366 | 1000 / 811 |
| 11 | works (your layout); clear step matches | 289 |  |
| 12 | works, matches | 312 | 1000 / 1011 |
| 13 | no solution yet |  |  |
| 14 | no solution yet |  |  |
| 15 | works, matches | 307 | 500 / 378 |
| 16 | works, matches | 74 | 1000 / 525 |
| 17 | works, matches | 659 | 1250 / 803 |
| 18 | works, matches | 922 | 750 / 703 |
| 19 | no solution yet |  |  |
| 20 | works, matches | 422 | 250 / 1159 |
| 21 | works, matches | 763 | 750 / 1007 |
| 22 | works, matches | 397 | 1000 / 666 |
| 23 | works, matches | 590 | 1000 / 167 |
| 24 | works, matches | 573 | 750 / 71 |
| 25 | no solution yet |  |  |
| 26 | works, matches | 165 | 1250 / 618 |
| 27 | no solution yet |  |  |
| 28 | no solution yet |  |  |
| 29 | works, matches | 225 | 500 / 374 |
| 30 | works, matches | 134 | 1000 / 465 |
| 31 | works, matches | 318 | 1000 / 389 |
| 32 | works, matches | 278 | 1500 / 464 |
| 33 | works, matches | 528 | 1000 / 179 |
| 34 | no solution yet |  |  |
| 35 | works, matches | 656 | 1500 / 555 |
| 36 | works, matches | 609 | 1000 / 766 |
| 37 | works, matches | 387 | 1000 / 836 |
| 38 | works, matches | 676 | 500 / 92 |
| 39 | works, matches | 1067 | 750 / 432 |
| 40 | no solution yet |  |  |
| 41 | works, matches | 451 | 1000 / 532 |
| 42 | no solution yet |  |  |
| 43 | works, matches | 130 | 1000 / 548 |
| 44 | works, matches | 121 | 1000 / 557 |
| 45 | works, matches | 300 | 750 / 613 |
| 46 | no solution yet |  |  |
| 47 | works, matches | 775 | 1000 / 171 |
| 48 | no solution yet |  |  |
| 49 | works, matches | 183 | 500 / 497 |
| 50 | no solution yet |  |  |
| 51 | no solution yet |  |  |
| 52 | works, matches | 648 | 750 / 107 |
| 53 | no solution yet |  |  |
| 54 | no solution yet |  |  |
| 55 | no solution yet |  |  |
| 56 | no solution yet |  |  |
| 57 | works, matches | 958 | 500 / 314 |
| 58 | no solution yet |  |  |
| 59 | no solution yet |  |  |
| 60 | works, matches | 535 | 1000 / 281 |
| 61 | works, matches | 116 | 1000 / 562 |

## Stage 1

- Parts available: woodboard x1
- Start: mood 1000 (4 notes), energy 600
- Solution: woodboard at (268, 329), 0°
- Real game: CLEAR at step 659; mood at the end 500 (2 notes) (lowest 500 (2 notes)), energy at the end 794.
- Port: all 660 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 2

- Parts available: woodboard x1, cake x1
- Start: mood 500 (2 notes), energy 400
- Solution: cake at (300, 114), 90°; woodboard at (112, 241), 337.5°
- Real game: CLEAR at step 608; mood at the end 1000 (4 notes) (lowest 500 (2 notes)), energy at the end 496.
- Port: all 609 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 3

- Parts available: basketball x1, baseball x1
- Start: mood 1000 (4 notes), energy 600
- Solution: basketball at (296, 270), 0°; baseball at (316, 286), 90°
- Real game: CLEAR at step 435; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 332.
- Port: all 436 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 4

- Parts available: cake x1
- Start: mood 500 (2 notes), energy 400
- Solution: cake at (184, 258), 0°
- Real game: CLEAR at step 331; mood at the end 1000 (4 notes) (lowest 500 (2 notes)), energy at the end 742.
- Port: all 332 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 5

- Parts available: banana x1, candy x1
- Start: mood 1000 (4 notes), energy 600
- Solution: candy at (312, 151), 22.5°; banana at (188, 333), 0°
- Real game: CLEAR at step 659; mood at the end 1000 (4 notes) (lowest 500 (2 notes)), energy at the end 310.
- Port: all 660 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 6

- Parts available: woodboard x1, riceball x2
- Start: mood 1000 (4 notes), energy 600
- Solution: riceball at (300, 226), 0°; woodboard at (204, 353), 45°; riceball at (296, 246), 90°
- Real game: CLEAR at step 768; mood at the end 750 (3 notes) (lowest 750 (3 notes)), energy at the end 1130.
- Port: all 769 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 7

- Parts available: magnet x1
- Start: mood 500 (2 notes), energy 600
- Solution: magnet at (224, 227), 0°
- Real game: CLEAR at step 377; mood at the end 500 (2 notes) (lowest 500 (2 notes)), energy at the end 271.
- Port: all 378 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 8

- Parts available: magnet x3
- Start: mood 1000 (4 notes), energy 600
- Solution: magnet at (224, 179), 22.5°
- Real game: CLEAR at step 203; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 475.
- Port: all 204 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 9

- Parts available: log x2, fan x1
- Start: mood 1000 (4 notes), energy 600
- Solution: fan at (296, 200), 90°; log at (96, 52), 90°; log at (64, 260), 90°
- Real game: CLEAR at step 373; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 308.
- Port: all 374 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 10

- Parts available: magnet x2, riceball x1
- Start: mood 1000 (4 notes), energy 500
- Solution: magnet at (192, 179), 0°; magnet at (312, 283), 0°; riceball at (124, 346), 0° (the player's layout; corosolve found none)
- Real game: CLEAR at step 366; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 811.
- Port: all 367 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 11

- Parts available: jackbox x1, scissors x1, woodboard x1, spinboard x1
- Start: mood 1000 (4 notes), energy 400
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 12

- Parts available: greenboard x2, riceball x1
- Start: mood 1000 (4 notes), energy 600
- Solution: riceball at (172, 70), 90°; greenboard at (304, 308), 0°; greenboard at (336, 264), 337.5°
- Real game: CLEAR at step 312; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 1011.
- Port: all 313 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 13

- Parts available: woodboard x3, scissors x1
- Start: mood 1000 (4 notes), energy 1000
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 14

- Parts available: log x1, scissors x1
- Start: mood 750 (3 notes), energy 800
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 15

- Parts available: woodboard x1
- Start: mood 750 (3 notes), energy 600
- Solution: woodboard at (316, 165), 0°
- Real game: CLEAR at step 307; mood at the end 500 (2 notes) (lowest 500 (2 notes)), energy at the end 378.
- Port: all 308 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 16

- Parts available: cannonball x1, scissors x1
- Start: mood 1000 (4 notes), energy 600
- Solution: scissors at (200, 160), 112.5°; cannonball at (180, 199), 292.5°
- Real game: CLEAR at step 74; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 525.
- Port: all 75 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 17

- Parts available: riceball x1, candy x1, woodboard x1, guardrail x1
- Start: mood 500 (2 notes), energy 600
- Solution: riceball at (232, 210), 67.5°; guardrail at (352, 300), 90°; candy at (276, 299), 0°; woodboard at (192, 345), 22.5°
- Real game: CLEAR at step 659; mood at the end 1250 (5 notes) (lowest 500 (2 notes)), energy at the end 803.
- Port: all 660 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 18

- Parts available: cannonball x1, riceball x1
- Start: mood 1000 (4 notes), energy 1000
- Solution: riceball at (208, 186), 90°; cannonball at (244, 195), 90°
- Real game: CLEAR at step 922; mood at the end 750 (3 notes) (lowest 750 (3 notes)), energy at the end 703.
- Port: all 923 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 19

- Parts available: baseball x3, woodboard x1
- Start: mood 1000 (4 notes), energy 600
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 20

- Parts available: box x1
- Start: mood 1000 (4 notes), energy 1500
- Solution: box at (228, 153), 0°
- Real game: CLEAR at step 422; mood at the end 250 (1 notes) (lowest 250 (1 notes)), energy at the end 1159.
- Port: all 423 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 21

- Parts available: cannonball x3, cart x1, woodboard x1
- Start: mood 1000 (4 notes), energy 1000
- Solution: cart at (396, 68), 0°; cannonball at (76, 107), 90°; cannonball at (180, 167), 270°; cannonball at (440, 187), 0°; woodboard at (60, 297), 90°
- Real game: CLEAR at step 763; mood at the end 750 (3 notes) (lowest 750 (3 notes)), energy at the end 1007.
- Port: all 764 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 22

- Parts available: woodboard x3, log x1
- Start: mood 1000 (4 notes), energy 500
- Solution: log at (228, 304), 67.5°; woodboard at (324, 137), 112.5°; woodboard at (96, 157), 22.5°; woodboard at (80, 225), 45°
- Real game: CLEAR at step 397; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 666.
- Port: all 397 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 23

- Parts available: woodboard x3
- Start: mood 1000 (4 notes), energy 600
- Solution: woodboard at (272, 321), 90°; woodboard at (364, 265), 270°; woodboard at (204, 329), 0°
- Real game: CLEAR at step 590; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 167.
- Port: all 591 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 24

- Parts available: seesaw x1, spinboard x2, log x1, magnet x1
- Start: mood 500 (2 notes), energy 600
- Solution: spinboard at (216, 80), 90°; magnet at (76, 251), 22.5°; seesaw at (240, 148), 22.5°; log at (344, 92), 67.5°; spinboard at (240, 200), 22.5°
- Real game: CLEAR at step 573; mood at the end 750 (3 notes) (lowest 500 (2 notes)), energy at the end 71.
- Port: all 574 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 25

- Parts available: woodboard x4
- Start: mood 1000 (4 notes), energy 900
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 26

- Parts available: cake x1
- Start: mood 750 (3 notes), energy 700
- Solution: cake at (280, 254), 0°
- Real game: CLEAR at step 165; mood at the end 1250 (5 notes) (lowest 750 (3 notes)), energy at the end 618.
- Port: all 166 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 27

- Parts available: magnet x2, woodboard x1
- Start: mood 1000 (4 notes), energy 600
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 28

- Parts available: mirror x2, log x1
- Start: mood 1000 (4 notes), energy 1000
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 29

- Parts available: woodboard x1, log x1
- Start: mood 500 (2 notes), energy 600
- Solution: woodboard at (80, 269), 22.5°; log at (264, 288), 0°
- Real game: CLEAR at step 225; mood at the end 500 (2 notes) (lowest 500 (2 notes)), energy at the end 374.
- Port: all 226 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 30

- Parts available: butterfly x2, banana x1
- Start: mood 1000 (4 notes), energy 600
- Solution: banana at (156, 137), 0°
- Real game: CLEAR at step 134; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 465.
- Port: all 135 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 31

- Parts available: lens x2
- Start: mood 1000 (4 notes), energy 600
- Solution: lens at (156, 252), 22.5°; lens at (368, 272), 45°
- Real game: CLEAR at step 318; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 389.
- Port: all 319 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 32

- Parts available: log x2
- Start: mood 1000 (4 notes), energy 600
- Solution: log at (68, 252), 0°
- Real game: CLEAR at step 278; mood at the end 1500 (6 notes) (lowest 1000 (4 notes)), energy at the end 464.
- Port: all 279 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 33

- Parts available: woodboard x3, discoball x2
- Start: mood 1000 (4 notes), energy 600
- Solution: woodboard at (244, 361), 337.5°; discoball at (100, 149), 315°
- Real game: CLEAR at step 528; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 179.
- Port: all 529 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 34

- Parts available: woodboard x4, butterfly x2, lens x1, flashlight x1
- Start: mood 1000 (4 notes), energy 600
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 35

- Parts available: log x1
- Start: mood 1000 (4 notes), energy 600
- Solution: log at (300, 288), 0°
- Real game: CLEAR at step 656; mood at the end 1500 (6 notes) (lowest 1000 (4 notes)), energy at the end 555.
- Port: all 657 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 36

- Parts available: magnet x1, woodboard x1
- Start: mood 1250 (5 notes), energy 600
- Solution: woodboard at (256, 329), 337.5°; magnet at (344, 243), 90°
- Real game: CLEAR at step 609; mood at the end 1000 (4 notes) (lowest 500 (2 notes)), energy at the end 766.
- Port: all 610 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 37

- Parts available: scissors x1, lens x2, flashlight x1, woodboard x1, cart x1, discoball x1
- Start: mood 750 (3 notes), energy 1100
- Solution: discoball at (176, 25), 0°; cart at (332, 28), 0°; lens at (180, 344), 0°; flashlight at (152, 312), 45°; scissors at (240, 168), 337.5°; lens at (292, 204), 337.5°; woodboard at (60, 137), 45°
- Real game: CLEAR at step 387; mood at the end 1000 (4 notes) (lowest 750 (3 notes)), energy at the end 836.
- Port: all 388 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 38

- Parts available: butterfly x1, woodboard x1, magnet x1
- Start: mood 750 (3 notes), energy 600
- Solution: butterfly at (364, 260), 292.5°; woodboard at (148, 269), 22.5°
- Real game: CLEAR at step 676; mood at the end 500 (2 notes) (lowest 500 (2 notes)), energy at the end 92.
- Port: all 677 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 39

- Parts available: woodboard x3, fan x1, cart x1
- Start: mood 1000 (4 notes), energy 900
- Solution: woodboard at (112, 269), 337.5°; cart at (160, 120), 0°; woodboard at (200, 289), 22.5°; fan at (296, 288), 112.5°; woodboard at (232, 289), 0°
- Real game: CLEAR at step 1067; mood at the end 750 (3 notes) (lowest 750 (3 notes)), energy at the end 432.
- Port: all 1068 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 40

- Parts available: woodboard x2, magnet x1, lens x1
- Start: mood 750 (3 notes), energy 600
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 41

- Parts available: woodboard x2, scissors x1, lens x2
- Start: mood 1000 (4 notes), energy 900
- Solution: lens at (204, 288), 337.5°
- Real game: CLEAR at step 451; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 532.
- Port: all 452 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 42

- Parts available: scissors x1, discoball x1, magnet x2, lens x2, log x1
- Start: mood 1000 (4 notes), energy 600
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 43

- Parts available: log x1
- Start: mood 1000 (4 notes), energy 600
- Solution: log at (128, 284), 0°
- Real game: CLEAR at step 130; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 548.
- Port: all 131 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 44

- Parts available: mirror x2, lens x1
- Start: mood 1000 (4 notes), energy 600
- Solution: lens at (220, 180), 337.5°
- Real game: CLEAR at step 121; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 557.
- Port: all 122 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 45

- Parts available: woodboard x3
- Start: mood 1500 (6 notes), energy 800
- Solution: woodboard at (336, 169), 337.5°; woodboard at (392, 169), 90°
- Real game: CLEAR at step 300; mood at the end 750 (3 notes) (lowest 750 (3 notes)), energy at the end 613.
- Port: all 301 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 46

- Parts available: lens x1, cake x1, woodboard x1
- Start: mood 750 (3 notes), energy 600
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 47

- Parts available: woodboard x4
- Start: mood 1000 (4 notes), energy 700
- Solution: woodboard at (108, 141), 90°; woodboard at (276, 357), 0°; woodboard at (168, 237), 0°; woodboard at (320, 301), 337.5°
- Real game: CLEAR at step 775; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 171.
- Port: all 776 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 48

- Parts available: ironboard x4, cart x1, woodboard x3
- Start: mood 1000 (4 notes), energy 500
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 49

- Parts available: spring x5
- Start: mood 1000 (4 notes), energy 600
- Solution: spring at (148, 255), 337.5°; spring at (148, 335), 22.5°; spring at (188, 147), 45°; spring at (368, 219), 337.5°; spring at (252, 207), 0°
- Real game: CLEAR at step 183; mood at the end 500 (2 notes) (lowest 500 (2 notes)), energy at the end 497.
- Port: all 184 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 50

- Parts available: balloon x4, woodboard x1
- Start: mood 1000 (4 notes), energy 600
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 51

- Parts available: flashlight x1, mirror x1, lens x1, woodboard x1
- Start: mood 1000 (4 notes), energy 800
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 52

- Parts available: seesaw x1, balloon x1, woodboard x1
- Start: mood 250 (1 notes), energy 500
- Solution: balloon at (412, 256), 292.5°; woodboard at (220, 213), 337.5°; seesaw at (224, 284), 45°
- Real game: CLEAR at step 648; mood at the end 750 (3 notes) (lowest 250 (1 notes)), energy at the end 107.
- Port: all 649 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 53

- Parts available: woodboard x1, dart x1, spring x2, bubble x2
- Start: mood 1250 (5 notes), energy 600
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 54

- Parts available: spring x1, mirror x5, woodboard x1
- Start: mood 1000 (4 notes), energy 800
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 55

- Parts available: spring x1, lens x1, mirror x2, guardrail x1
- Start: mood 1000 (4 notes), energy 600
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 56

- Parts available: butterfly x1, log x1
- Start: mood 1000 (4 notes), energy 1000
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 57

- Parts available: banana x1, riceball x1, woodboard x2, fan x1
- Start: mood 1000 (4 notes), energy 600
- Solution: riceball at (216, 322), 22.5°; woodboard at (192, 365), 67.5°; fan at (188, 76), 337.5°; banana at (204, 193), 337.5°
- Real game: CLEAR at step 958; mood at the end 500 (2 notes) (lowest 500 (2 notes)), energy at the end 314.
- Port: all 959 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 58

- Parts available: woodboard x2, magnet x1, butterfly x1
- Start: mood 1000 (4 notes), energy 700
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 59

- Parts available: cart x2, mirror x3, fan x1, rocket x1
- Start: mood 1000 (4 notes), energy 800
- Solution: none found yet (corosolve, 150,000 tries). Not checked.

## Stage 60

- Parts available: banana x1, scissors x1, woodboard x1
- Start: mood 1000 (4 notes), energy 500
- Solution: banana at (112, 73), 0°
- Real game: CLEAR at step 535; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 281.
- Port: all 536 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

## Stage 61

- Parts available: log x2
- Start: mood 1000 (4 notes), energy 600
- Solution: log at (188, 320), 90°
- Real game: CLEAR at step 116; mood at the end 1000 (4 notes) (lowest 1000 (4 notes)), energy at the end 562.
- Port: all 117 logged steps match the real game exactly (position, state, mood, energy); the port clears at the same step.

