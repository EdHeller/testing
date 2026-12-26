# Physics: the Box2D build inside coropata.exe

`src/b2` is a C port of the physics engine compiled into the PC release of
Coropata (`coropata.exe`, image base `0x400000`, unoptimised MSVC, 32-bit).
The goal is bit-exact agreement with the executable, so the game's stages
play out exactly as in the original. This file records what the engine is,
how it differs from stock Box2D, what was checked, and how to check it again.

All values are raw 16.16 fixed point unless stated otherwise (`0x10000` = 1.0).
Addresses are virtual addresses in `coropata.exe`.

## 1. Version and build

**Box2D 2.0.1, compiled with `TARGET_FLOAT32_IS_FIXED`** (16.16 `Fixed`
for every `float32`), plus a few game-side changes (section 2).

How this was identified:

* **RTTI names.** The exe has the class descriptors `b2ShapeDef`,
  `b2PolygonDef`, `b2CircleDef`, `b2CircleContact`, `b2PolyAndCircleContact`,
  `b2PolygonContact`, `b2NullContact`, `b2ContactManager`, `b2PairCallback`,
  `b2ContactFilter`, `b2ContactListener`, and the joints `b2RevoluteJoint`,
  `b2PrismaticJoint`, `b2DistanceJoint`, `b2PulleyJoint`, `b2MouseJoint`,
  `b2GearJoint`. That is the 2.0.x API: shape definitions instead of 2.1's
  fixtures, no `b2EdgeShape` and no `b2LineJoint`.
* **Fixed-point code paths.** The 2.0.1 release ships the fixed-point
  branch (`Common/Fixed.h`, `jtypes.h`, `TARGET_FLOAT32_IS_FIXED`), and the
  exe follows it everywhere:
  * `b2Mat22::Invert` / `Solve` use the `B2_FLT_EPSILON << 8` and `n = 3 / 4`
    pre-shift variants;
  * joints scale impulses with `B2FORCE_SCALE(x) = x << 7` and
    `B2FORCE_INV_SCALE(x) = x >> 7` (the mouse joint stores `maxForce >> 7`);
  * the broadphase uses `B2BROADPHASE_MAX = 0x7fff`;
  * sleeping uses the fixed build's per-axis test (`|v.x|`, `|v.y|`, `|w|`
    against the tolerances, `0x44d1e6..0x44d212`).
* **Struct layouts.** The layouts match 2.0.1's member order compiled for 32-bit:
  * `b2Body` is `0x94` bytes; `b2World` has its body list at `+0x19230`,
    ground body at `+0x19254`, contact filter at `+0x19260`, listener at
    `+0x19264`;
  * `b2PolygonDef` is `0x68` bytes (8 vertices at `+0x20`, count at `+0x60`);
  * `b2Joint::Create` (`0x453800`) allocates `0x9c / 0xd0 / 0x78 / 0xb8 /
    0x80 / 0xa4` for revolute / prismatic / distance / pulley / mouse / gear.
* **Limits.** Broadphase offsets fit `b2_maxProxies = 512` and `b2_maxPairs
  = 4096`: the free-proxy field is at `+0x14014` and the query-result count
  at `+0x17418` (pair manager `0x12014` bytes, proxy pool `512 × 16`, bounds
  `2 × 1024 × 6`, query results `512 × 2`). Stock 2.0.1 has 2048 proxies.
  `b2_maxTOIContactsPerIsland = 32`, `b2_maxManifoldPoints = 2` and
  `b2_maxPolygonVertices = 8` are stock.
* **Behaviour.** Golden traces (section 6) replay the exe's own `b2World::Step`
  bit for bit through the C port, which is built from the 2.0.1 sources'
  fixed-point branches.

The reference source used is the Box2D 2.0.1 release (zlib licence,
`LICENSE-Box2D.txt`). Gear joints exist in the exe but the game never creates
one, so they are not ported.

## 2. Game modifications to the engine

These are the places where the exe differs from the 2.0.1 fixed-point
build. The port does the same, and every item is pinned down by a golden trace.

| What | exe | Stock 2.0.1 (fixed) | Game version (port) |
|---|---|---|---|
| `b2Dot(a, b)` | `0x41e0f0` → `0x41e010` | `a.x*b.x + a.y*b.y`, two rounded 16.16 multiplies | 64-bit: `((a.x*b.x >> 1) + (a.y*b.y >> 1)) >> 15`, no rounding, wraps to 32 bits (`fx_dot64`) |
| `b2Cross(a, b)` (vec × vec) | `0x40fa60` → `0x40f970` | `a.x*b.y - a.y*b.x` | same 64-bit form with `-` (`fx_cross64`) |
| `b2Vec2::Length` | `0x408970` | `est = |x|+|y|`, then `<<8` below 0.1 or `>>8` above 180 before `sqrt` | plain `sqrt(mul(x,x) + mul(y,y))`; no range scaling (`b2Vec2_Length`) |
| `b2Vec2::Normalize` | `0x4089c0` | `x /= len` (or invert-multiply with `NORMALIZE_BY_INVERT_MULTIPLY`) | recursive range scaling (`<<4` below 1/16, `>>4` above 16, result rescaled with `mul(1/16 \| 16, ·)`) **and** `x = div(x, len)` (`b2Vec2_Normalize`) |
| Linear velocity clamp in `b2Island::Solve` | `0x44ce41..0x44ce94` | `if (Length(v) > 100) v *= 100 / Length(v)` | `if (Dot(v, v) > 0xe10000) { v.Normalize(); v *= 15; }` (float-build shape, game limit 15 m/s; see below) |
| Angular velocity clamp | `0x44ce78` | ±250 | ±10 rad/s (`push 0xa0000`) |
| Tuning constants | static initialisers, immediates | see section 3 | slop, TOI slop, velocity threshold, sleep tolerances, limits |

About the velocity clamp:

* `0xe10000` is `b2_maxLinearVelocitySquared = mul(15, 15)`. Stock 2.0.1 does
  not define it in fixed builds; the game does, as a per-TU static.
  Initialisers at `0x4014e0`, `0x401560`, … call `mul(0xf0000, 0xf0000)` and
  store it in each translation unit's copy; the island's copy is at `0x4bb0f0`.
* Because `Dot` wraps to 32 bits, very large velocities can escape the clamp.
  At v = (−32000, 5), `Dot(v, v)` wraps to about 25 (< 225), so the body keeps
  its speed for the step and then leaves the world. `velclamp.trace` records
  exactly this.
* Normal speeds (|v| up to about 180 m/s) clamp as expected.

Other details that matter for bit-exactness (all stock 2.0.1 fixed-build
behaviour, listed because they are easy to get wrong):

* Each C++ `Fixed` operator is a separate rounded multiply (`0x44d690`:
  `(a*b + 0x8000) >> 16`), so the grouping and the place of unary minus
  follow the C++ (`b2_math.h`).
* `div` (`0x406bc0`) truncates; `sqrt` (`0x406bf0`) is a 64-bit bitwise
  integer root of `a << 16`; sin/cos (`0x46f560`, `0x46f640`) are NitroSDK
  polynomials on `angle >> 4` (`src/fx.c`).
* The GJK termination test `vSqr <= 5 * B2_FLT_EPSILON * maxSqr` is
  `mul(mul(5.0, 5), maxSqr)` at `0x44775f`, where `B2_FLT_EPSILON` is the raw value 5.
* `b2MouseJoint::InitVelocityConstraints` damps `w` with
  `mul(w, 0xfae1)` (`0x454237`), an ordinary rounded multiply.
* `b2World::SolveTOI` leaves the sub-step's other `b2TimeStep` fields
  uninitialised. The TOI island solver never reads them.
* The game installs no boundary or destruction listener (`b2World+0x1925c`
  and `+0x19258` are 0). A body that leaves the world AABB simply freezes.
* `b2MouseJoint::SetTarget` is not linked into the exe (the code after the
  mouse joint's destructor at `0x454050` is `InitVelocityConstraints`), so
  the game never moves a mouse joint target.

## 3. Tuning constants (`src/b2/b2_settings.c`)

Every value below was read from the binary. Some come from immediates in the
code that uses them; others are computed by the per-TU static initialisers
that `b2Settings.h` produces. Those initialisers (listed from `0x401000` on)
repeat the same four products in every translation unit:
`mul(0x2d8, π)`, `mul(4.0, 0x28f)`, `mul(0xb61, π)` and `mul(15, 15)`.

| Constant | Value | Stock 2.0.1 | Evidence |
|---|---|---|---|
| `b2_pi` | `0x3243f` | same | `push 0x3243f` in the static initialisers (e.g. `0x401480`) |
| `b2_linearSlop` | `0x28f` (0.01) | 0.005 | `push 0x28f` at `0x451094` (`mul(-1.5, linearSlop)` in `SolvePositionConstraints`); operand of the toiSlop initialiser |
| `b2_angularSlop` | `0x8ef` | 2/180·π | initialiser `mul(0x2d8, 0x3243f)` (`0x401480` → `0x4bab38`, one copy per TU) |
| `b2_toiSlop` | `0xa3c` | 8·linearSlop | initialiser `mul(0x40000, 0x28f)`, i.e. **4**·linearSlop (`0x4014a0`); read by `b2TimeOfImpact` from `0x4bb014` (`0x448855`) |
| `b2_velocityThreshold` | `0x28000` (2.5) | 1.0 | `cmp` against `0xfffd8000` at `0x4504a0` (contact solver ctor) |
| `b2_maxLinearCorrection` | `0x3333` (0.2) | same | `push 0xffffcccd` (−0.2) clamp at `0x450f48` in `b2ContactSolver::SolvePositionConstraints`; ±0.2 pairs in the joints' position solvers (`0x4528b2`, `0x4557d5`, `0x455adb`, …) |
| `b2_maxAngularCorrection` | `0x23bf` | 8/180·π | initialiser `mul(0xb61, 0x3243f)` (`0x4014c0`) |
| `b2_maxLinearVelocity` | `0xf0000` (15) | 100 (fixed) / 200 | `push 0xf0000` at `0x44ce67` (scale after Normalize) |
| `b2_maxLinearVelocitySquared` | `0xe10000` | not defined in fixed builds | initialiser `mul(0xf0000, 0xf0000)` (`0x4014e0`, …); island copy at `0x4bb0f0` |
| `b2_maxAngularVelocity` | `0xa0000` (10) | 250 | `push 0xa0000` at `0x44ce78` |
| `b2_contactBaumgarte` | `0x3333` (0.2) | same | `push 0x3333` at `0x44d0c0`, the argument of `SolvePositionConstraints` in `b2Island::Solve` |
| `b2_timeToSleep` | `0x8000` (0.5) | same | `cmp …, 0x8000` at `0x44d264` |
| `b2_linearSleepTolerance` | `0x6666` (0.4) | 0.01 | per-axis compares at `0x44d1fc` / `0x44d212` |
| `b2_angularSleepTolerance` | `0x1555` (1/12 rad/s) | 2/180 | compare at `0x44d1e6` |
| TOI Baumgarte (`k_toiBaumgarte`) | `0xc000` (0.75) | same | `0x44d438` / `push 0xc000` at `0x44d45c` (`b2Island::SolveTOI`) |
| Contact separation bias | `−60` | same | `push 0xffc40000` at `0x450404` |
| Position-solve success | `mul(−1.5, linearSlop)` | same | `push 0xfffe8000` / `push 0x28f` at `0x451094` |
| `b2_maxProxies` / `b2_maxPairs` | 512 / 4096 | 2048 / 16384 | broadphase field offsets (section 1) |

## 4. Fixes made to `src/b2`, and why

Each fix was found when a golden trace diverged. It was narrowed to one
function by calling that exe function under Unicorn with the same inputs as
the C function and comparing the outputs. The code comments carry the
addresses. The deviations from the 2.0.1 sources that the port needed:

1. **Game math primitives** (`fx.h`, `b2_math.c`, `b2_math.h`): the dot,
   cross, Length and Normalize versions in section 2. Without them almost
   every contact diverges within a few steps.
2. **Velocity clamp** (`b2_island.c`, `island_solve`): the game's
   `Dot > mul(15,15) → Normalize · 15` instead of the fixed-build
   `Length > 100` branch, and ±10 rad/s. Every free fall diverged at step 23,
   the first step with v.y > 15.
3. **Tuning constants** (`b2_settings.c`, `b2.h`): linear slop 0.01, TOI slop
   4·slop, velocity threshold 2.5, sleep tolerances 0.4 and 1/12, the velocity
   limits, and 512 proxies.
4. **Mouse joint damping** (`b2_joints.c`, `mouse_init_velocity`): an
   ordinary rounded `mul(w, 0xfae1)`. `mouse.trace` diverged at step 2 with a
   Fixed×float product.
5. **Part creation** (`src/game/parts_gen.c`, generated): the slope of
   ground strips (Asphalt 11, Linoleum 45, Tatami 46, Sand 73). Their `param`
   holds the length in the low half and a signed slope in the high half `H`.
   The left vertices move by `+g(H)` and the right ones by `−g(H)`, with
   `g(v) = (v >> 1) << 12`.
   * The parts sweep (`tools/re/parts/sweep.py`) never varied `H`, so the
     fitted code built every strip flat.
   * 263 Asphalt, 76 Linoleum, 41 Sand and 13 Tatami objects in the stage
     files are sloped. `--sim` failed on stages 20 and 102 because of this.
   * The sweep now includes sloped params and `parts_gen.c` was regenerated.
     Only those four functions changed.
6. **Freezing during the TOI solve** (`b2_world.c`, `world_solve_toi`).
   * 2.0.1 clears the island contacts' TOI and island flags *after*
     synchronising the island's bodies. A body that leaves the world there
     freezes, and destroying its proxies frees its contacts, which the island
     still lists.
   * In the exe the late write lands in a freed `b2BlockAllocator` block. The
     free list only uses the block's first word and `m_flags` is at +4, so the
     write is harmless. In C it was a heap use-after-free: a random scene
     crashed with heap corruption.
   * The port now clears those flags *before* the body loop. Nothing in that
     loop reads them, so every surviving contact ends in the same state as in
     the exe. `bounds.trace` body 12 exercises this case: ASan flags the old
     order on it, and the new order matches the exe.

Two stock fixed-build details were also confirmed against the exe, because
their evaluation order matters:

* the GJK exit test in `b2Distance`: `5.0 * B2_FLT_EPSILON * maxSqr` is
  `mul(mul(5.0, 5), maxSqr)` at `0x44775f`;
* `world_solve_toi` sets only `dt`, `inv_dt` and `maxIterations` of the
  sub-step, as 2.0.1 does.

Apart from item 6, the new scenes (`toi`, `bounds`, `toipile`, `velclamp`,
`mousemax`) and 120 random scenes matched the exe without any change to
`src/b2`. Each one was checked to exercise its path:

* TOI hits every few steps, and a 32-contact TOI island (`toipile`, verified
  in the C solver);
* bodies freezing out of the world, including one created outside the AABB
  and one freezing while resting on a ledge;
* clamped velocities read back as |v| = 15 and |w| = 10;
* mouse impulses saturated at `maxForce >> 7`.

## 5. Golden tests

### What is compared

`tests/test_golden.c` replays traces recorded from the exe's own
`b2World::Step` (run under Unicorn) and compares after every step:

* the world's contact count;
* every body's `sweep.c`, `sweep.a`, `linearVelocity` and `angularVelocity`
  (raw 16.16);
* the frozen and sleeping flags;
* the value of every revolute joint's `GetJointAngle` and every prismatic
  joint's `GetJointTranslation`.

A trace holds two things:

1. the exact Box2D API calls the exe made while building the scene (`body`,
   `poly`/`circle`, `massfromshapes`, `setxform`, `joint`, `setlimits`,
   `motorspeed`, …, all raw values);
2. the per-step state, either in full (`b IDX cx cy a vx vy w flags`,
   `j IDX value`) or as a **digest**: an `h` line with a 64-bit FNV-1a hash
   over the same words. The hash covers the flags masked to frozen|sleep
   and a marker before each joint; see `digest()` in `make_trace.py` and
   `state_digest()` in `test_golden.c`.

Digest traces are about 15 KB per stage instead of about 400 KB. When one
diverges, regenerate that stage as a full trace to see which body and field
went wrong.

### Trace sets

| Set | Index | Content |
|---|---|---|
| default | `tests/data/golden_index.txt` | 18 synthetic scenes (box1, circle1, stack2, pendulum1, mouse, misc, limits, boxstack, slope, pendulum, prismatic, pulley, sleep, toi, bounds, toipile, velclamp, mousemax), 3 random scenes (rand1..3) and 8 full stage traces (1, 2, 3, 7, 20, 50, 102, 138), 300 steps each |
| stages | `tests/data/golden_stages.txt` | every stage (`stagedata001..192`) as a digest trace, 300 steps (10 s) each |

### Commands

```bash
cmake -S . -B build -G Ninja && ninja -C build
ctest --test-dir build                     # includes test_golden, test_golden_stages
build/test_golden                          # default set, one line per trace
build/test_golden --stages                 # all stages (prints failures only; -v for all)
build/test_golden tests/data/golden/toi.trace   # one trace
```

### Building stages with the game code (`--sim`)

`--sim` builds each stage world the way the game does, then compares it with
the exe's recorded trace (`# source: stagedataNNN.dat` line):

* it reads `data/stage/stagedataNNN.dat` from your installed game;
* it runs `sim_init`, which spawns the parts in the game's order and calls
  `part_create_physics`;
* it does not use the recorded calls at all.

This checks the part creation code (`src/game/parts_gen.c`, `parts.c`) and
the spawn order (`sim_spawn_order`) as well as the engine.

The spawn order matters because body creation order decides island and solver
order. At Play the game links one task per object into a list sorted by
`((type & 0xff) << 16 | (y >> 5) & 0xff00 | (x >> 13) & 0xff) + 10`
(`0x441200`, inserted by `0x4410a0`). The insertion has a quirk: a walk that
ends on the last node always appends. The create callbacks then run in list
order (`0x441470`).

```bash
CORO_GAME_DIR=/path/to/COROPATA build/test_golden --sim            # the 8 full stage traces
CORO_GAME_DIR=/path/to/COROPATA build/test_golden --sim --stages   # all stages
```

Without `CORO_GAME_DIR`, `--sim` prints a skip line and exits 0. The ctest
entries `test_golden_sim` and `test_golden_sim_stages` therefore pass on
machines without the game. Non-stage traces are skipped under `--sim`.

Debugging aids:

* `--dump` prints the built world (bodies, shapes, joints, contacts) before
  step 1. Diff the output of the replay against `--sim` to find part
  creation differences.
* `--phase N` prints the island solver's phases and every TOI call during
  step N. `tools/golden/phase_exe.py scene|stage NAME N` prints the same
  lines for the exe.

### Regenerating traces

Requirements:

* Python 3 with `unicorn`, `capstone` and `pefile`;
* your `coropata.exe` (`COROPATA_EXE=/path/to/coropata.exe`);
* the stage files unpacked from your install (`CORO_STAGE_DIR`):

Without the variables, the tools look for `gamedata/coropata.exe` and
`gamedata/extracted/data/stage` in the repository (`gamedata/` is gitignored).

```bash
build/coroextract -u /path/to/COROPATA extract /tmp/coro
export CORO_STAGE_DIR=/tmp/coro/data/stage COROPATA_EXE=/path/to/COROPATA/coropata.exe
python3 tools/golden/make_trace.py all                     # default set (+ golden_index.txt)
python3 tools/golden/make_trace.py allstages --jobs 4      # all stage digests (+ golden_stages.txt)
python3 tools/golden/make_trace.py scene toi               # one synthetic scene
python3 tools/golden/make_trace.py scene rand7 --out /tmp/r7.trace   # seeded random scene
python3 tools/golden/make_trace.py stage 20 --verify 60    # one full stage trace
python3 tools/golden/make_trace.py check 1 192             # spawn/replay self-check only
```

How a stage trace is made:

* `b2exe.spawn_stage` runs the game's own stage loader and its play-start
  object initialisation in the emulated exe;
* `b2exe.Recorder` logs every Box2D API call the game code makes;
* the calls are replayed into a fresh emulated exe, and its world memory is
  compared with the game-spawned one (`compare_worlds`). `--verify N` also
  steps both worlds N steps and compares them;
* the steps are then recorded from the replayed world.

All 192 stages spawn with no failed creation callbacks and replay
identically. Traces contain only numbers (raw 16.16 state and def fields),
no game data.

## 6. Results

| Check | Result |
|---|---|
| `test_golden` (default set) | 29/29 traces, 8700/8700 steps bit-exact |
| `test_golden --stages` | 192/192 stages, 57600/57600 steps |
| `test_golden --sim` | 8/8 stage traces (2400 steps) built by the game code match |
| `test_golden --sim --stages` | 192/192 stages (57600 steps) built by the game code match |
| random scenes `rand1..rand120`, 200 steps each (not kept, except rand1..3) | 120/120 match |
| ASan/UBSan build, default and stage sets | clean |

About the random scenes (`scene_random` in `make_trace.py`):

* They never put a revolute joint between two bodies without rotational
  inertia (the ground or fixed-rotation bodies).
* 2.0.1's `b2RevoluteJoint::InitVelocityConstraints` computes
  `1 / (invI1 + invI2)` unconditionally (`0x457df4`), so the exe stops with
  an integer divide error in `__alldiv` on that configuration. The C `fx_div`
  saturates instead of trapping.
* The game never builds such a joint.

## 7. What remains unverified

* **Gear joints** (type 6) are not ported; the game never creates one.
* **Joint and contact paths no trace reaches.** Examples are pulley
  `minLength` edge cases, prismatic joints with both motor and limit at the
  same time under heavy load, and `b2Mat22::Solve`'s small-determinant branch.
  The traces cover what the 192 stages, the synthetic scenes and the random
  scenes reach, nothing more.
* **API calls the stage start does not make.** Game-play events during a
  level (switches, fans, magnets, balloons, the player's walking motor
  changing state, bodies created or destroyed mid-play) call Box2D from game
  code that the traces do not cover. The engine calls they make (CreateBody,
  DestroyBody, SetXForm, ApplyForce, motor changes) are the same functions,
  but the game logic around them is not yet ported or checked.
* **Contact listener effects.** Traces are recorded with the game's contact
  listener removed (`listener='none'`), so they do not cover the listener's
  side effects (sounds, scores, part reactions). Its per-frame reset
  (`0x406560`) is hooked but unused.
* **Long runs.** Each trace runs 300 steps (10 s). Behaviour after that is
  only covered as far as the same code paths repeat.
* **Overflow corners.** Positions near ±32768 m and velocities whose squared
  length wraps are covered only by the cases in `velclamp`. The world AABB
  (±28..56 m) normally freezes bodies long before that.
* **Platform C semantics.** The port relies on two's-complement wraparound
  (`-fwrapv`) and arithmetic right shifts of negative values. MSVC and
  GCC/Clang behave the same way here, but other compilers are untested.
