# corosolve: automatic stage player

`corosolve` plays stages headlessly with the ported game logic and logs which
placements of the stage's inventory parts clear them. It is a search agent,
not a trained model:

- Placements use the game's 4 px placement grid (exe 0x43fcaa; `part_snap`).
- A placement is legal only where the game itself would let you drop the
  part (`place_blocked`, the exe's test at 0x441ea0). The game does not use
  the physics shapes for this: every part type has a few simple placement
  shapes (polygons and circles), and a spot is refused when any of them
  overlaps those of any other object, the stage's own objects and Himawari
  included. Himawari's are her body and a circle for her head, so nothing
  can be put down on top of her. Ground strips, walls and poles build theirs
  from their size. The port matches the exe's answer on 420,971 test pairs (random spots, and
  spots on the 4 px grid where edges often line up exactly).
- A run ends when the stage clears, Himawari is lost, or `--steps` (default
  1800 = 60 s) runs out.
- Runs that do not clear get a progress score, which the search climbs:
  - 1000 for each clear-condition event counter that was raised;
  - up to 800 for how close the parts that the clear test wants touching
    came to each other. The test records the part-type pairs it checks
    (`sim_game_goals`), and the score uses the closest gap between their
    bounding boxes during the run;
  - how far Himawari got from her start, plus how long she survived;
  - for clear tests that count an event, how near the thing that causes
    it came: something moving to each star not yet taken, Himawari to a
    Fuji-2 she must ride, a dart to a balloon that must pop (up to 500);
  - light, on stages where a candle or rocket must be lit (up to 400 a
    term) or where a fuse could be lit with a flashlight about (150).
    Only fire lights things: a lens-focused beam, a lit candle's flame or
    a flying rocket's exhaust; a bare beam does nothing (the same in the
    original). Terms: how near fire came to an unlit fuse or wick, the
    flashlights being switched on (else how near Himawari came to one, to
    press it), and a probe of the same placement with every flashlight
    forced on: whether it lights something, else how near fire comes and
    how near a beam heading the right way comes to a lens spot that would
    light one; plus 300 for each rocket whose fuse got lit.
- Search order:
  1. nothing placed;
  2. "anchor" spots: on top of and beside every stage part, along
     Himawari's walking line, and along where things actually go: the
     stage is played once with nothing placed (and again with each of the
     4 best single parts placed), and every 8 steps the spots above, below
     and beside each part that moved, and Himawari, are added, at the default angle, turned 90 degrees, and
     tilted 22.5 degrees either way;
     parts the game doesn't let you turn stay at their default angle and
     are tried unflipped and flipped instead, if they may be flipped;
  3. with one part, the whole 4 px grid next;
  4. with several parts, random anchor/grid combinations for a third of the
     budget;
  5. on light stages (a lens, mirror or flashlight to place, and a bomb,
     rocket or candle about), an eighth of the budget of aimed setups,
     worked out from the optics rather than guessed. The game turns parts
     in 16 steps, so each angle can be solved exactly:
     - a lens put on a beam that is already there, at the spot and angle
       where its focus (32 px past the hit point, square to the lens) lands
       on an unlit fuse or wick;
     - or a lens by the target, or a lens of the stage whose glass is in
       the right place, and then a beam brought to its hit point: a
       flashlight pointed at it from 40–160 px, or a mirror on a beam at
       the point whose reflection passes through it;
     - when no mirror spot reaches, a mirror that turns a beam somewhere
       new, for a second mirror to pick up;
  6. hill climbing from the best: move one part by 4–32 px, turn
     or flip it (as the game allows), move it to another anchor, or (on
     light stages) make another aimed setup. A
     worse candidate is sometimes kept (annealing, less often as the
     round's runs are used up), so the climb can leave a local best. The
     search restarts when it stalls.
- Turning and flipping follow the game's per-part rules, which are the same
  on every stage. Each part descriptor has a flag that hides the rotate
  buttons (value 2) and one that hides the flip button (value 1). Examples:
  candy, rice balls and magnets can't be turned or flipped, a fan can only
  be flipped, and a wooden board can only be turned.
- `--seed` makes a search repeatable (each stage uses seed + id * 7919).

```
corosolve GAMEDIR [--stages A-B] [--trials N] [--steps N] [--seed N]
                  [--rounds N | --forever] [--minutes M] [--jobs N] [--out FILE] [-v]
corosolve GAMEDIR --replay FILE      # re-run a log; exit 1 if any result changed
```

To let it run longer:

| Option | Meaning |
|---|---|
| `--trials N` | runs in one search round (default 3000) |
| `--steps N` | game steps one run may take before it counts as a fail (default 1800 = 60 s) |
| `--rounds N` | search rounds per stage; each starts from a new seed, so it tries new spots (default 1) |
| `--forever` | keep starting rounds until the stage clears; Ctrl+C stops it |
| `--minutes M` | move on to the next stage after M minutes (with `--rounds` or `--forever`) |
| `--jobs N` | run N rounds at a time on N threads (default: one per processor); the first to clear the stage stops the others. Round k uses the same seed whichever thread runs it |

For example, an overnight run of the stages that still fail:
`corosolve ASSETS --stages 5-9 --trials 50000 --forever --minutes 120 --out more.tsv -v`.
After each round it prints the runs so far, the minutes spent and the best
score. Round 1 uses the same seed as before, so old logs still repeat.

The log is tab-separated text, one line per stage:

    stage  CLEAR|FAIL|UNKNOWN  step  trials  type@x,y,angle;...

- x and y are in pixels, exact to the game's 1/4096 px.
- `,1` after the angle marks a flipped part (`2@296,200,0,1`).
- `-` means the stage clears with nothing placed.
- UNKNOWN means the stage's clear condition is not ported.

`--replay` turns a log into a regression test: every CLEAR line must clear
again at the same step. It also names any line that turns or flips a part
the game would not let you turn or flip.

To see a logged solution in the app, pass the placements with `--place`:
`coropata GAMEDIR --stage 1 --place 14,268,327.999756`. `--place` takes the exact centre as logged (no grid snapping).

## In the game

- **G** on the placing screen searches the current stage in the background,
  on one thread per processor (but one, left for the game).
  It uses the same solver in rounds of 20000 runs, each round from a new
  seed, and keeps going until it finds a solution or you press G again.
  A solution found is put down as placed parts, and Enter plays it. It is also
  appended to `solutions.tsv` next to the program.
- **Clearing a stage yourself** appends your placement to `solutions.tsv` too
  (with 0 in the trials column, which marks it as yours), unless the same
  placement is already there. Only a clear counts: a failed run stores nothing.
- **H** loads the current stage's newest line from `solutions.tsv` (corosolve's
  log format) that keeps the turn and flip rules and puts no part where the
  game refuses it; others are skipped. So after you clear a stage, H brings
  back your own solution. The Windows package ships a `solutions.tsv` from a corosolve run
  of all stages.

## Checking a solution against the original game

`test_game --stage-file PATH TRACE` runs a stage file (for example one
written with `stage_save` with a solution's parts added) against a game trace
recorded from coropata.exe with `tools/golden/game_trace.py` on that same
file (`CORO_STAGE_DIR`). The stage 1 solution (`14@280,284`) was checked this
way. The port and the exe agree on every frame of 700, and both clear at
step 656. The run is chaotic, so a part only a little off that spot (one
raw 1/4096 px unit) can play out differently.
