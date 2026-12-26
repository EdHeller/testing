# Parts: physics creation

Each of the 80 part types is a task object in coropata.exe. Its descriptor
(`0x49a4f8 + type*0x2c`, 11 words, copied into `g_partInfo[].desc`) starts
with the task fn, which installs `obj+0x5c = create(obj, x, y, angle, flags)`.
When play starts, `0x441470` calls that callback for every placed part. The
port reproduces each callback's Box2D calls — CreateBody, CreateShape,
SetMassFromShapes, SetXForm, CreateJoint, SetUserData — in the same order
with the same raw 16.16 values.

## Files

| file | what |
|---|---|
| `src/game/parts.h` | API: `part_create_physics`, `part_destroy_physics`, `g_partInfo` |
| `src/game/parts.c` | entry points (hand-written) |
| `src/game/parts_internal.h` | `PartCtx`, `part_tables_init` (rebuilds the exe's sin/cos table from its formula; verified 0/4096 mismatches), value helpers (`P_RAD`, `P_S16`, `P_G`, `P_UP`, …) |
| `src/game/parts_gen.c` | **generated**: one function per type, plus `g_partInfo` (ids, param kinds/defaults, descriptor words; no game text) |
| `src/game/filter.{h,c}` | contact filter (= Box2D default, see below) |
| `tests/test_parts.c`, `tests/data/parts_expected.txt` | final body/shape/joint state from the exe vs ours |
| `tools/re/parts/` | `rec2.py` (Unicorn recorder), `sweep.py`, `fit.py`, `gen_parts.py`, `stub_b2.c` + `check_gen.py` |

To regenerate the files (the exe path comes from `$COROPATA_EXE`, the CSV
from `$COROPATA_PARTS_CSV`):

    python3 tools/re/parts/sweep.py /tmp/sweep.json      # ~1 min, 2162 recordings
    python3 tools/re/parts/gen_parts.py /tmp/sweep.json  # writes parts_gen.c + expected
    cc -I src tools/re/parts/stub_b2.c src/game/parts.c src/game/parts_gen.c -lm -o /tmp/stub_parts
    python3 tools/re/parts/check_gen.py /tmp/sweep.json /tmp/stub_parts   # expect "bad 0"

## How the code was derived

`sweep.py` runs every create callback inside the exe (Unicorn, `rec2.py`),
hooking the Box2D entry points and decoding each def struct. For each type
and mirror flag it records: a base placement, x and y shifts, 7 angles, 5–6
param values, and 2 validation points that change everything at once.
`fit.py` fits every def field to

    value = c + kx*x + ky*y + A(angle) + P(param)      kx, ky ∈ {-1, 0, 1}

with `A ∈ {0, ±rad(a), ±rad(a & 0x7fff), mul(S16,d1)+mul(C16,d2)}` and
`P ∈ {0, ±g(L), ±g(-L), ±g(H), ±g(-H), ±u(P)}`. It then checks the fit on the
validation points. Every field of every type fits except for the ones listed
under "Special cases", and these use the Box2D `Initialize` helpers the exe
calls itself. `check_gen.py` runs the generated C against a stub Box2D
that prints every def, and diffs all 2162 recordings field by field: 0
differences.

Facts the fit relies on:

* Only the mirror bit (`flags & 1`) changes creation. Bits 1–8 were tested
  and have no effect. Mirroring changes constants (vertex tables, local
  positions, joint limits). It never changes the call sequence.
* Multi-body parts place their sub-bodies with *unrotated* offsets, e.g.
  Himawari's head body at `(x, y-0x4000)`. Every body then gets
  `SetXForm(pos, rad(angle))`.
* Most bodies are created at the def position (0,0) or (x,y), get their
  joints, and are only then moved with `SetXForm`. The joint anchors
  therefore come from the def-time positions. We keep that order.
* `rad(a) = (a * 0x3243f) >> 15` (`fx_from_ds_angle`).
  The Wooden Board (14) uses `rad(a & 0x7fff)`, so it is symmetric under 180°.

### Param encodings (`param` = slot word +0x14)

`g(v) = (v>>1) << 12` (the exe goes through float, but the result is exact for
|v| < 65536). `u(P)` is `P << 12` through a uint→float→int path. Values whose
`<<16` overflows saturate to INT_MIN>>4, as `P_UP` does.

| types | kind | fields |
|---|---|---|
| 11 Asphalt, 45 Linoleum, 46 Tatami, 73 Sand | `PARAM_LENGTH` L = p & 0xffff, slope H = (s16)(p>>16) | quad x = ±(g(±L) ∓ 0x800); y = −0x7800 / 0x5800, left vertices + g(H), right − g(H) |
| 44 Concrete Wall, 74 Wall | `PARAM_WH` B = p & 0xffff width, A = (s16)(p>>16) height | box ±(g(±B)∓0x800, g(±A)∓0x800) |
| 67 Telephone Pole, 68 Column | `PARAM_LENGTH` | y extent ±(g(L) − 0x800) |
| 47 Iron Ball, 59 Board & String | `PARAM_STRING` string length P (px) | see below |

Strips, walls, and 67/68 read the param from `obj+0xa0`, and 47/59 from
`obj+0x78`. The editor-time init fn copies both from slot+0x14.

## Special cases

* **47 Iron Ball / 59 Board & String.** The ball or board is created at
  (x,y). A second tiny body (circle r=1/16, density 1, filter 0/0) sits at
  the string top `(x + mul(S16(a), d), y − mul(C16(a), d))` with
  `d = u(P) + 0xa800` (47) or `+ 0x4000` (59). `S16`/`C16` are the exe's
  table sin/cos (`0x4769e0`, `round(sin·4096)`, index `a>>4`, value `<<4`).
  A pulley joint links them:
  `Initialize(top, ball, wc, wc, wc, anchor2, ratio 8)`, where `wc` is the top
  body's world centre and `anchor2` is the same formula with `d = 0xa800`
  (47) or `0x4000` (59). After that come `collideConnected = 0`,
  `length1 = maxLength1 = 0`, `maxLength2 = u(P)` and `length2 = u(P) + d0`.
* **56 Jack-in-the-box.** `b2PrismaticJointDef_Initialize(b1, b2, (x,y), (0,1))`
  after both bodies' SetXForm. `localAxis1` therefore depends on our
  `fx_sin`/`fx_cos` via the body rotation.
* **57 Puncher.** `Initialize(b1, b2, b2.position, mirror ? (-1,0) : (1,0))`.
* **54 Anchoring Pin.** Creates **no** Box2D objects. Its create callback
  stores (x,y) at `obj+0x78/0x7c`. Its frame fn `0x422c70` only draws the
  sprite, plus a rope (`obj+0x74`, set by `0x422c20`) anchored at the pin.
  Pins are also spawned at run time by `0x4413f0(0x36, x, y, …)`. When the
  string of an Iron Ball or Board & String is cut (`obj+0x8c != -1`), its
  frame fn (`0x421e60` / `0x426190`) destroys the string-top body. The
  pulley joint goes with it, which frees the ball. It then spawns a pin at
  the string top (`obj+0x84/0x88`) and hands it the remaining rope. So a pin
  is purely visual. No `part_apply_pins` helper is needed for physics. The
  port only has to draw it, and spawn one when a string is cut.
* Ropes (`0x45a880`, a 0x2c-byte verlet string, segments = |len|/0x5000+1)
  belong to 22 Balloon, 47, 59 and 60 Big Balloon. They are game-side
  visuals and are not Box2D.

## Contact filter

`0x405d50` (world creation) never calls SetContactFilter, so the world keeps
`b2_defaultFilter` (`0x4afc74`, vtable `0x4956fc`):
`group equal & nonzero → collide iff group > 0`, otherwise
`(maskA & catB) && (catA & maskB)`. `g_gameContactFilter` (filter.c) is that
rule. `0x4af888` is the game's contact *listener* (vtable `0x495508`:
Add `0x406810`, Persist `0x406860`, Remove `0x405b30` (empty), Result `0x406a00`).
It is not a filter. The listener is game logic and is not covered here.

## Runtime behaviour (not in creation; for the gameplay port)

* Balloon (22) frame fn `0x4175d0`, state `obj+0x88`, state 0 (floating):
  every frame `ApplyForce((0, −0xd1ec), worldCenter)` (0x40fdd0, which wakes
  the body), then `SetAngularVelocity(−angle >> 5)` (self-righting). It
  pops into states 1 and 2 (shape swap, timer `obj+0x8c` up to 20).
* Fans, magnets, rockets and similar parts apply their forces in their own
  frame fns (`obj+0x34`, installed by each create callback). Those are not
  ported here.

## Names

`g_partInfo[].name_en` holds the port's own ascii label (same as `id`), so no game text is in `src/`. The editor should load the real English names from the user's `data/stage/partsdata_u.csv` (UTF-16 CSV, 80 quoted records, name = first line with the U+3000 padding stripped).

## userData

Every `SetUserData` the exe makes on a body (with the part object) maps to
`b2Body_SetUserData(body, userData)`. All def `userData` fields are 0.

## Per-type summary (default placement, mirror 0)

| type | name | bodies | shapes | joints |
|---|---|---|---|---|
| 0 | Himawari | 2 | 7 (4 sensor) | rev |
| 1 | Banana | 1 | 3 (0 sensor) | - |
| 2 | Fan | 1 | 4 (0 sensor) | - |
| 3 | Magnet | 1 | 4 (1 sensor) | - |
| 4 | Cannonball | 1 | 1 (0 sensor) | - |
| 5 | Butterfly | 1 | 2 (1 sensor) | - |
| 6 | Box | 1 | 1 (0 sensor) | - |
| 7 | Cake | 1 | 1 (0 sensor) | - |
| 8 | Radish | 1 | 3 (0 sensor) | - |
| 9 | Candy | 1 | 1 (0 sensor) | - |
| 10 | Rice Ball | 1 | 1 (0 sensor) | - |
| 11 | Asphalt | 1 | 1 (0 sensor) | - |
| 12 | Arrow | 1 | 1 (1 sensor) | - |
| 13 | Fuji-2 | 3 | 5 (1 sensor) | rev,rev |
| 14 | Wooden Board | 1 | 1 (0 sensor) | - |
| 15 | Green Board | 1 | 1 (0 sensor) | - |
| 16 | Log | 1 | 1 (0 sensor) | - |
| 17 | Baseball | 1 | 1 (0 sensor) | - |
| 18 | Basketball | 1 | 1 (0 sensor) | - |
| 19 | Beach Ball | 1 | 1 (0 sensor) | - |
| 20 | Seesaw | 2 | 2 (0 sensor) | rev |
| 21 | Geotail | 1 | 3 (1 sensor) | - |
| 22 | Balloon | 1 | 2 (0 sensor) | - |
| 23 | Dart | 1 | 2 (1 sensor) | - |
| 24 | Cart | 3 | 3 (0 sensor) | rev,rev |
| 25 | Flashlight | 1 | 1 (0 sensor) | - |
| 26 | Mirror | 1 | 1 (0 sensor) | - |
| 27 | Disco Ball | 1 | 1 (0 sensor) | - |
| 28 | Magnifying Lens | 1 | 2 (0 sensor) | - |
| 29 | Candle | 2 | 3 (1 sensor) | rev |
| 30 | Bomb | 1 | 2 (1 sensor) | - |
| 31 | Iron Board | 1 | 1 (0 sensor) | - |
| 32 | Hot Air Balloon | 1 | 2 (0 sensor) | - |
| 33 | Rocket | 1 | 3 (1 sensor) | - |
| 34 | Paper Airplane | 1 | 1 (0 sensor) | - |
| 35 | Hammer | 1 | 4 (0 sensor) | rev |
| 36 | Bridge | 1 | 1 (0 sensor) | rev |
| 37 | Pole | 1 | 1 (0 sensor) | - |
| 38 | Cross | 1 | 3 (1 sensor) | - |
| 39 | Catapult | 2 | 4 (0 sensor) | - |
| 40 | Spring | 1 | 2 (0 sensor) | - |
| 41 | Egg | 1 | 2 (0 sensor) | - |
| 42 | Bucket | 2 | 5 (2 sensor) | - |
| 43 | Basket | 2 | 5 (2 sensor) | - |
| 44 | Concrete Wall | 1 | 1 (0 sensor) | - |
| 45 | Linoleum | 1 | 1 (0 sensor) | - |
| 46 | Tatami Floor | 1 | 1 (0 sensor) | - |
| 47 | Iron Ball | 2 | 2 (0 sensor) | pul |
| 48 | Momo Asuka | 1 | 1 (1 sensor) | - |
| 49 | Tsubasa Kodama | 1 | 1 (1 sensor) | - |
| 50 | Kirari Kodama | 1 | 1 (1 sensor) | - |
| 51 | Nozomi Kodama | 1 | 1 (1 sensor) | - |
| 52 | Haruka Shinsei | 1 | 1 (1 sensor) | - |
| 53 | Hinotori Osumi | 1 | 1 (1 sensor) | - |
| 54 | Anchoring Pin | 0 | 0 (0 sensor) | - |
| 55 | Scissors | 1 | 3 (0 sensor) | - |
| 56 | Jack-in-the-box | 2 | 2 (0 sensor) | pri |
| 57 | Puncher | 2 | 3 (0 sensor) | pri |
| 58 | Unstable Floor | 1 | 1 (0 sensor) | - |
| 59 | Board & String | 2 | 2 (0 sensor) | pul |
| 60 | Big Balloon | 1 | 2 (0 sensor) | - |
| 61 | Bubble | 1 | 1 (0 sensor) | - |
| 62 | Bubble Machine | 1 | 2 (0 sensor) | - |
| 63 | Star Marker | 1 | 1 (1 sensor) | - |
| 64 | Low Table | 1 | 3 (0 sensor) | - |
| 65 | Spinning Board | 1 | 3 (0 sensor) | rev |
| 66 | Guardrail | 1 | 1 (0 sensor) | - |
| 67 | Telephone Pole | 1 | 1 (0 sensor) | - |
| 68 | Column | 1 | 1 (0 sensor) | - |
| 69 | Watermelon | 1 | 1 (0 sensor) | - |
| 70 | Pen | 1 | 1 (0 sensor) | - |
| 71 | Invitation | 1 | 1 (0 sensor) | - |
| 72 | Stuffed Bunny | 1 | 1 (0 sensor) | - |
| 73 | Sandy Ground | 1 | 1 (0 sensor) | - |
| 74 | Wall | 1 | 1 (0 sensor) | - |
| 75 | Tsubasa Kodama | 1 | 1 (1 sensor) | - |
| 76 | Swimsuit Top | 1 | 2 (0 sensor) | - |
| 77 | Swimsuit Bottom | 1 | 1 (0 sensor) | - |
| 78 | Swimsuit Top | 1 | 2 (0 sensor) | - |
| 79 | Swimsuit Bottom | 1 | 1 (0 sensor) | - |
