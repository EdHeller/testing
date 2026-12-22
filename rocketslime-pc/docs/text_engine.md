# Text engine (ARM9 0x020e0364 / 0x020e007c) - ported in rspc/engine/text.py

* **Font sheets**: `font_data.bin` entries 0-2 are 32-tile-wide 4bpp sheets (entry 1 is the story/dialogue font). A glyph is 16 px tall and up to 16 px wide: code `c` has its top-left tile at `(c // 16) * 64 + (c % 16) * 2`,
  the bottom row is +32 tiles, the right half +1. Nibble 1 = background, 2-4 = ink levels, 6/7 = padding.
* **Codes**: 0 space, 1-10 digits, 11-36 A-Z, 37-62 a-z, 63 `?`, 64 `!`, 65 `'`, 66 `"`, 67 `,`, 68 `.` ... Strings are one byte per glyph.
* **Advance widths**: ARM9 table at 0x021312f8 (0x1e0 bytes; 3 px for a space, 6 for most letters).
* **Compositor** (`Composer.put`): glyph columns are placed at `x` (0-7, `ctx+0x26`) in an 8-px tile column made of a top and a bottom tile; a glyph crossing the column edge fills the next column. Each pixel written replaces what was there
  (clear + add in 0x020e007c). Ink nibbles get the style's palette offset (styles 0..3 add 0, 3, 6, -2 - table 0x0212b800); style 3 turns the background nibble into 15. Mode 1 (dialogue) re-uploads the column being built after
  every glyph; the finished tiles go to VRAM through DMA and the map entries point at them. Replayed against the game: 187 glyphs, tile buffers, carry tile, x and flags identical (tests/test_text.py).
* **Messages** (`msgdata.bin`, e.g. entry 38 = the story crawl and Hooly/Swotsy's lines): glyph codes with control bytes 0xf9 begin, 0xf7 new line, 0xf5 wait for A, 0xf8 end, 0xf4 N text style N (1 orange = names, 2 blue = places),
  0xf0 a b player name, 0xf1 / 0xfa speaker marks, 0xf6 ?. `text.parse_message` turns them into pages.
* Not done: widths > 8 px replayed (no sample yet), modes 0 and 2 (dialogue-box tiles, tile pre-clear), the 0x1e0+ code range / second width table, speaker name boxes, the typing speed and sound, line wrap rules.

## Dialogue boxes and the story scenes
* **Box**: the lower screen's BG2 (win_data[94] frame tiles, palette win_data[95] row 0), drawn at y = 136; the text lives in 28-tile lines (map cells 0x100.. / 0x11c.. for line 1, 0x138.. / 0x154.. for line 2), the name tag in cells 0x1c6.. at columns 2-5.
  `rspc/data/scenes/dialogue_box.json` is that tile map (a layout, no graphics); `engine/dialogue.py` fills the text cells with the compositor's tiles (nibbles + style offsets index the box's own palette: ink, red = style 1 orange / blue style 2, exactly the game's colours).
* **Script**: `msgdata.bin[38]` is the palace-garden chapter: 64 messages, `0xfa NAME 0xfa` speaker, `0xf1 n` expression, `0xf9` begin, `0xf7` line, `0xf5` page, `0xf8` end. Messages 2-7 (Hooly's flute, Swotsy, Hooly's sweepstakes, Bo on Elasto Blast), 12-14 (after the win) are wired in.
* **Garden scene**: the lower screen draws the stage from ROM stage data (the game builds its own garden map in VRAM at run time) with the characters replayed from the real game (tools/emu_record_scene.py).
* **Tutorial scene** (rspc/data/scenes/tutorial.json, engine/game.py Tutorial): the Elasto Blast panel (sub engine BG0/BG1 from stage_bg[138/65]) on the upper screen, the orange practice room (stage_bg[201/102/103]) below with the sprites the game draws there
  (toy_setumei_1 = the "Try controlling your slime!" board, toy_setumei_2 = "See upper screen for explanation"); message 10 ("Give Elasto Blast a go!") first, then the player steers the ported Rocket (screen edge = wall) until START.
  Lesson learnt: the staging area an OAM entry is written to does not say which screen it ends up on in every scene - in the tutorial every sprite shares one area; the recorded positions are in lower-screen coordinates for all three.
* **Challenge intro** (engine/game.py ChallengeIntro, data challenge_intro.json): from START in the tutorial: the "Dragon Quest ... Stretch'n'Shoot Sweepstakes!" banner (OBJ), the "Beat Hooly's record of 60 seconds!" card (BG2 rebuilt from a load plan at recorded frames 270-560) and the arena; the upper screen keeps the Elasto Blast panel.
  The banner pieces are drawn by the game straight into OAM, not through the Draw routine, so `tools/emu_record_oam.py` records the OAM entries per frame together with the ROM location of each object's tile bytes (found by matching its VRAM bytes) and its palette row;
  `engine/oamreplay.py` redraws them. The countdown digits were not in the recording (it ended first): 3 / 2 / 1 / START are drawn with the game's own font, 60 frames each.
* **Result of the challenge**: leaf mode returns "cleared" 2.5 s after the last leaf (-> messages 12-14) or "failed" at 60 s (-> messages 8-9, then the intro again).
* **Challenge HUD** (rspc/data/scenes/challenge_hud.json, 3,700 recorded frames of the top 28 rows of OAM): "Hooly: 60"00" and the running timer (seconds and hundredths) are OBJ sprites that change every frame; in story mode the leaf challenge shows frame `67 + elapsed` of
  that recording (the timer starts at the first frame; START! is frame 67) instead of the text line. The recording was made without leaf clearing, which does not change the timer.


## Typing speed (ARM9 0x020e23ec message step)

Found by following the glyph routine (0x020e29c8) up through 0x020e2534 (the per-frame message step). Per message there is a delay (+0x26, 1 by default) and a countdown (+0x28):
every frame the countdown is decremented; when it is already below zero the next token (character, or the line break) is played and the countdown is reloaded from the delay.
That is `delay + 2` frames per token: 3 frames per character, the line break takes a token (gap 6 between "!" and the next line's first letter).
A *fresh press* of A while the message is typing (the pad's "newly pressed" word at 0x0213af5c, bit 0, tested at 0x020e2478) writes 0 into the delay and the countdown: 2 frames per token for the rest of the page.
A never skips text; once the page is typed, A turns the page. `rspc/engine/text.py: Typewriter` is the port; the story crawl, the Boingburg walk, the garden and the tutorial use it.

## Scrolling text (0xf6 0xf5)

A message is a stream of lines (0xf7) shown in a 2-line box. 0xf5 = wait for A, then clear the box. **0xf6 0xf5 = wait for A, then keep the lines and go on**: the next lines are typed under the old last line, and every new line
beyond the second pushes the box up by one line by itself (no A). `text.Page.prefix` holds the lines of the same run that are still in the box and `text.window(page, glyphs)` gives the two lines shown at a given
typing position (StoryScene draws with it). Entry 38 has 15 such pairs (the garden talks), entry 53 (Forewood Forest) 74. The scroll's animation makes ~9 frames between glyph bursts, so a recording's glyph bursts
(frames with calls to 0x020e0364 closer than 12 apart) are the pages, not the 8 used for the first scenes.
