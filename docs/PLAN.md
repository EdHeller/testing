# Plan: what still needs checking, and future goals

Status as of this version. Items are grouped by how they can be settled:
by reading the exe, by comparing against the real game, or by a design
decision.

## 1. Still to check

### Needs the real game for comparison

These are hard to settle from the exe alone. The quickest way to settle
them is a short screen recording of the real game (a known frame rate,
for example 30 or 60 fps) or matching screenshots.

| What | Port now | How to check |
| --- | --- | --- |
| Ticker scroll speed | 60 game px/s times the Options text speed (`ticker_px_per_s`, app.h), the same on the play screen and in cutscenes. Not found in the PC or DS code yet; the PC and DS menu backgrounds scroll 1 px a frame, the ticker is drawn elsewhere | Record the ticker for a few seconds; count pixels moved between frames |
| Ticker loop gap | 28 game px between the end of the line and its next copy (`TICKER_GAP`) | Same recording, at the moment the line wraps |
| Ticker text spacing | Colon and brackets use full-width cells | Screenshot of the real ticker next to the port's |
| Music and sound effect volume | Both banks are mastered to full scale and use cue volume 90, so the port mixes both at half scale (`MIX_LEVEL` 0.5, audio.c) times the player's Options setting | Listen side by side |
| Title button positions | The exe's x (W/2 - 64) and rows; with Options added the four are packed 31 px apart from y 74 | Screenshot of the real title |
| Stage select text | The port draws the row labels with the game's 12 px font at the text layer positions read from 0x433cf0 | Screenshot of the real stage select |
| Camera button | Placed right of the left column, bottom of the stage view (the PC has none; the DS has it under the tabs) | A layout decision, not a check |
| Windows build | Compiles; never run (Wine is not available here) | Run coropata.exe on Windows |

### Can be checked in the exe

| What | Where to look |
| --- | --- |
| The clear sequence's message window (state 7, `0x431440`) and what the port shows instead | `0x4313bd` .. `0x43149b` |
| The after-clear music: the port starts it 90 frames after the buttons (`0x4314af`); confirm state 6 is the port's 60 frames | `0x431382` .. `0x4314c4` |
| Music in the editor and on leaving a stage | callers of `0x4704c0` / `0x4704e0` |
| Cutscene music: op 21 is BGM (`0x40aff0`); checked on script 0 only | run every script, check each op 21 value is 0..12 or negative |
| Clear conditions: the rest of table `0x49b310` | GAMEPLAY_NOTES.md |
| `part_mass` second-body indices for fuji2 and cart | GAMEPLAY_NOTES.md |
| Physics paths no trace reaches (gear joints, game events mid-level, contact listener side effects) | PHYSICS.md section 7 |
| Stages: 192 have clear tests; 33 have a recorded solution. A stage that will not clear points at a physics or behaviour difference | play it; compare with the exe trace tools |

## 2. Future goals

### Text spacing

Goal: no words run together, and no double gaps, in any text the port
draws (ticker, part descriptions, speech bubbles, menus).

- The English text table sometimes has line breaks where the DS screen
  wrapped a line, with no space. The ticker joins lines with a space and
  adds a space after punctuation followed by a letter (play_frame.c
  `ticker_text`, `part_ticker_text`). Bubbles keep their line breaks.
- Plan: one shared "join lines" function for every text source, plus a
  test that runs it over every row of demostr_u.csv, partsdata_u.csv,
  stagedata_u.csv and textresource_u.csv, and lists every place where a
  lower-case letter is followed directly by an upper-case letter or a
  digit, or a punctuation mark directly by a letter. Fix the rules from
  that list; any case the rules can't decide goes in a small exception
  table (numbers only, no game text in the source).
- corotextmod (tools/) already rewrites the game's own text with spacing;
  the same rules should feed it.

### OPTIONS screen and sound effects: done

- Options opens from the in-game MENU (fourth button), the stage list
  button, or F2. It has music volume, sound effect volume, text speed and
  language (English / Japanese, which reopens the game data and keeps the
  placed parts). Settings are saved in coropata.cfg.
- SOUND_S.xwb (49 xWMA sounds) is decoded by an LGPL WMA v2 decoder
  (src/assets/wma) into 16-bit WAV files in the settings folder on first
  run, then loaded with SDL_LoadWAV and played on four SDL audio streams,
  one per sound group, with the exe's priority rules (`0x46fdc0`).
- The LukPlus logo, title screen and the game's stage select are ported
  (title.c, stagesel.c), with the port's own progress save.
- The bridge's creak (part 36, `0x41cd90`, SE 44 for every 0.2 rad it
  turns) is ported; every `0x470500` call site now is.

### Editable assets folder: done

- `coroextract GAMEDIR export DIR` writes every entry of both file lists
  (common/, us/, jp/), textures as PNG, text tables as UTF-8, the music and
  sound effects as WAV (loops.txt for the loop points), index.txt, and the
  marker file coropata-assets.txt last.
- gd_open() takes such a folder in place of an install (gamedata.c folder
  mode): PNGs come back as direct-colour LUK_TIMG, UTF-8 csv as UTF-16;
  audio.c loads the WAV files with SDL. An assets/ folder beside the
  program, or one level up, is used before the settings file's folder.
- The folder never goes into the source or Windows packages.

### Updating Box2D: needs a decision

The port's physics is a bit-exact port of the engine inside coropata.exe:
Box2D 2.0.1 built in 16.16 fixed point, with the game's own changes
(PHYSICS.md). That is what makes the stages behave exactly as in the real
game, and what the 9 tests and the stored solutions check.

A newer Box2D (2.4 or 3.x) uses floating point and a different solver.
Every stage would play out differently from the real game: timings, how
parts stack and roll, and which solutions work. The stored solutions and
the trace tests would no longer apply.

Options:

1. Keep 2.0.1 fixed point (recommended for a faithful port). Tidy and
   document it further instead.
2. Add a newer engine as a separate, optional mode (for the editor's own
   levels, for example), keeping 2.0.1 for the game's stages. This is a
   large job: the game logic calls the 2.0.1 API directly (shapes, not
   fixtures) and its numbers are tuned for fixed point.
3. Replace the engine. Not recommended: the game's stages would no longer
   be guaranteed to be solvable as designed.
