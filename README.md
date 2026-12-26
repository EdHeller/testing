# Coropata port (C11 + SDL3)

An unofficial, from-scratch port of the physics puzzle game *Coropata*
(PC / Nintendo DS) with a built-in level editor.

## Legal note

This project **ships no game data**: no graphics, sounds, text, or stages.
It reads them at runtime from **your own installed copy** of the PC game,
and that copy is what proves you own the game. Without it the program
only shows a "game data not found" screen. Never commit or redistribute
files from the game folder, or the `assets/` folder exported from it
(below); `.gitignore` keeps `assets/` out of the repository.

## Building

Requirements: a C11 compiler, CMake ≥ 3.16, and SDL3.

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
```

```bash
cmake --build build
```

If SDL3 is not installed system-wide, build it into `third_party/sdl3-install`
(CMake picks that up automatically) or pass `-DCMAKE_PREFIX_PATH=/path/to/sdl3`.

- **Linux:** install SDL3 from your distribution or build it from source.
- **macOS:** `brew install sdl3`, then build as above.
- **Windows:** use Visual Studio 2022 or MSYS2/MinGW; set `CMAKE_PREFIX_PATH`
  to the SDL3 development package and copy `SDL3.dll` next to `coropata.exe`.

## Running

```bash
./build/coropata /path/to/COROPATA
```

The game folder (the one holding the game's `.dat` / `.pac` files) is found,
in order, from: the first command-line argument, the `CORO_GAME_DIR`
environment variable, an `assets/` folder beside the program (or one folder
up, so `build/` finds the source tree's), or the folder saved in
`coropata.cfg` from the last run. If none works, the app asks you to pick the folder (or drop it onto the
window). Dropping a single `stagedataNNN.dat` file opens it in the editor.

### Editable assets folder

To change sprites, text or sounds, export your install once into a folder
of ordinary files:

```bash
./build/coroextract /path/to/COROPATA export assets
```

This writes `assets/` (about 150 MB, a few seconds):

| Path | What |
|---|---|
| `common/` | files the same in both languages |
| `us/`, `jp/` | the English and Japanese versions of the rest |
| `*/tex/*.png` | every texture, as a top-down RGBA PNG |
| `*/data/*.csv` | the text tables, as UTF-8 |
| `*.dat` | stages, cutscene scripts and fonts, unchanged |
| `*/data/demo/*.txt` | the cutscene scripts as text, one command a line (read by the local readable source; this port plays the `.dat`) |
| `sound/bgm/` | the 13 music tracks as WAV, loop points in `loops.txt` |
| `sound/se/` | the 49 sound effects as WAV |
| `index.txt` | every file name the game asks for |
| `coropata-assets.txt` | marks the folder; says how to edit each kind of file |

The port then runs from that folder alone; the install is no longer needed.
Pass it like an install (`coropata assets`), or leave it as `assets/` in the
source tree or beside `coropata.exe`, where it is picked up first. A file is
read from the language's folder, then from `common/`.

Editing: keep a texture's size and the layout of its sheet (sprites are cut
out by pixel position); any PNG works and is read as RGBA. Keep the rows of a
`.csv` in order and change only the words. Any WAV that SDL reads is fine;
music is converted to 44100 Hz stereo when it loads, and `loops.txt` counts
44100 Hz frames whatever the file's own rate. `ctest` and `corosolve` accept
the folder as `GAMEDIR` too.

### Android

`android/build.sh` builds an APK (arm64 and 32-bit ARM phones, Android 5
and later) with the Android SDK's own tools, no Gradle:

```bash
ANDROID_HOME=/path/to/android-sdk android/build.sh
```

`ANDROID_HOME` needs `platforms;android-35`, `build-tools;35.0.0` and
`ndk;28.2.13676358` (install them with the SDK's `sdkmanager`), plus a JDK and
CMake. The APK lands in `android/build/coropata-port.apk`, signed with
`~/.android/debug.keystore`.

The APK holds no game data. Copy your own to the phone over USB, into
`Android/data/org.coropataport.app/files/`: either as `assets/` (the folder
`coroextract` exports) or as `COROPATA/` (your install folder). If the app
finds neither, it says where to put them. `android/build.sh --assets DIR`
packs an exported assets folder into the APK instead, and the app unpacks it
there on first start. That APK is for your own phone only: don't share it.

On a phone, tap and drag as with the mouse, and pinch with two fingers to
zoom. The Back button acts as Esc. The game runs fullscreen with the status
and navigation bars hidden (swipe from an edge to show them for a moment),
and the play screen keeps clear of a camera hole on either short edge.
coropata.cfg and solutions.tsv live in the same folder as the assets. When
an updated APK starts, it adds the solutions it carries that your
solutions.tsv lacks; nothing already there changes.

During a stage, the Options screen (the in-game MENU's fourth button, or F2)
has a Solution row: **Solve** places the stored solution and starts it (the
same as H then Enter; your own solution, saved when you clear a stage by
hand, is used first), and **Search** runs the solver (G), or stops it.

### Sound

Music and sound effects come from your game's `data/SOUND.xwb` and
`data/SOUND_S.xwb`. The sound effects are stored as xWMA; on first use the
port decodes them once into ordinary 16-bit WAV files in its settings folder
(`<SDL pref path>/sfx/se1_1.wav` ..., e.g.
`%APPDATA%\coropata-port\coropata\sfx` on Windows) and plays those through
SDL. Delete that folder to have them made again. `coroextract GAMEDIR sfx
OUTDIR` writes the same WAV files anywhere you like. From an assets folder
the WAV files under `sound/` are used as they are, with no cache.

`coropata.cfg` keeps the settings: `music_volume` and `sfx_volume` (0-100,
default 100) and `text_speed` (the top ticker's speed in percent, 25-300, on the play screen and in cutscenes).

Options:

| Option | Meaning |
|---|---|
| `--lang jp\|us` | stage text language |
| `--stage N` | jump straight to stage N (play) |
| `--edit` | with `--stage`, open it in the editor |
| `--file PATH` | open a stage file in the editor |
| `--screenshot OUT.bmp --frames N` | headless: run N frames, save a screenshot, exit |

### Text spacing mod for the original game

The original PC game shows each errand's text on one scrolling line, so a
line break between two English words runs them together ("arrow.When").
`corotextmod` fixes that in your own install by adding a space before each
such line break in `data/stage/stagedata_u.csv`. There are 203 of them.

```bash
./build/corotextmod /path/to/COROPATA --check     # count only
./build/corotextmod /path/to/COROPATA             # apply
./build/corotextmod /path/to/COROPATA --restore   # undo
```

The tool re-packs the text in the game's own Huffman format and appends it
to `packfile00001.pac`. It then points that file's directory record at the
new copy. Nothing else in the pack changes. The first run saves
`packfile00001.pac.bak`, and `--restore` puts it back. Running the tool
twice changes nothing.

### Part positions in the original game

`corowatch` (Windows only) reads the running original `coropata.exe` and
shows the exact position and angle of each part the player placed, in the
same stage pixels as the port's K overlay. With `--all` it lists the
stage's own parts too. While a stage plays, it also shows Himawari's
position, state, mood and step. It only reads the game's memory. The
addresses are for the Steam build; another build gets a warning.

```bash
corowatch.exe            # live view, Ctrl+C to quit
corowatch.exe --all --once
```

### Checking the port against the original

`corowatch --log FILE` records every run of the original game: the stage
number, the player's parts as the game stores them, and Himawari's raw
position, state and mood after every physics step. `corocheck` replays
each recorded run in the port and reports the first step that differs.
It compares positions to 1/4096 px. Without a GAMEDIR it uses the
`game_dir` the port saved in `coropata.cfg` next to it.

```bash
corowatch.exe --log runs.txt                 # play the original, then close it
corocheck /path/to/COROPATA runs.txt [--run N] [-v]
```

The Windows package has `check-against-real-game.bat`, which runs both.

## Controls

The game opens as the real one does: the LukPlus logo (a click skips it),
then the title screen.

**Title:** click Start (stage 1 with its cutscene), Continue (the stage
you last started), Stage Select, or Options. Up/Down and Enter work too;
L opens the port's own stage list. Continue and Stage Select appear once
you have cleared a stage or started one past stage 1, as in the game.
Progress (`continue_stage`, `cleared`) is kept in `coropata.cfg`.

**Stage select (the game's):** four entries a page, cutscenes included;
click a row to choose it, click it again to play. The arrows (or
Left/Right) turn pages, back (or Esc) returns to the title. Entries after
the stage following your furthest cleared one are locked. L opens the
port's stage list.

**Stage list (the port's, for testing and editing):** Up/Down choose,
Enter play, E edit, N new stage, L switch language, O toggle edited-stage
overrides, Esc quit. Every stage is open here.

**Play:** Space/P pause, N or `.` step one tick, R reset, E edit,
D debug draw, T textures, F fit view, +/- or wheel zoom, arrows or
mouse drag to pan, Esc/F5 back to the stage list (MENU > Back to Title
goes to the title). Physics runs at a fixed 30 Hz.

**Placing parts:** click a tab, then the stage to put a part down. Click a
placed part for its buttons: X removes it, the arrows turn it 22.5
degrees, and the button below it (or M) flips it. As in the original game,
each kind of part has only the buttons it allows, on every stage: candy,
rice balls and magnets can't be turned or flipped, and a fan can only be
flipped. Drag a part to move it. A spot the game refuses, because the part's placement shapes
overlap another object (Himawari and the other girls included) or it leaves the stage, gets a
red X. G runs the solver on the
stage until it finds a solution or you press G again; H loads the stored solution from `solutions.tsv`.
When you clear a stage yourself, your placement is added to `solutions.tsv`, and H then loads it
(see [docs/SOLVER.md](docs/SOLVER.md)).

**Editor:** see [docs/EDITOR.md](docs/EDITOR.md).

## Status

- Sound effects follow the exe's rules (0x46fdc0): 4 channel groups, one
  sound each, a new sound taking over its group when its priority is at
  least the playing one's; all 95 places the exe plays one are wired up,
  including the bridge's creak (0x41cd90).
- The WMA decoder in `src/assets/wma` is ported from FFmpeg and is under the
  LGPL 2.1 or later (`LICENSE-LGPL-2.1.txt`); the rest of the port is as
  before, and Box2D's code is under its own licence (`LICENSE-Box2D.txt`).
- Buttons and panels the port draws itself (the MENU's Options button, the
  Options screen) use the game's blank button piece and lettering in the
  style of the game's button words: Mochiy Pop One for Latin letters and
  Rounded M+ 1c Black for Japanese, subsets embedded in
  `src/app/label_fonts.c` (made by `tools/mkfonts.py`), both under the SIL
  Open Font License 1.1 (`LICENSE-OFL-*.txt`), drawn with stb_truetype
  (`src/third_party`, public domain / MIT).
- The editable assets folder (`coroextract GAMEDIR export DIR`) reads back
  identical to the install: all 714 entries of both languages (textures
  pixel for pixel), the tests, and the 42 stored stage solutions. PNG
  reading and writing use stb_image and stb_image_write (`src/third_party`,
  public domain / MIT).
- Physics is a fixed-point port of Box2D 2.0.1 (`src/b2`), bit-exact with
  the original executable on every golden trace, including all 192 stages
  (see [docs/PHYSICS.md](docs/PHYSICS.md) for the engine notes and tests).
- Until the sprite/background loaders are finished the world is drawn in
  debug-draw style (shapes and joints).
