# Emulator notes (how the traces in this project were made)

* Tool: DeSmuME's `libdesmume` through `py-desmume` (Python), headless, with an HLE BIOS. Scripts: `tools/emu_*.py`, state readers: `tools/ds_state_*.py`.
* **Save states from DeSmuME 0.9.13 (Windows/Linux GUI) are zlib-compressed.** DeSmuME only reads compressed states when the core is built with `-DHAVE_LIBZ`;
  the `py-desmume` 0.0.9 wheels are built without it, so *every* compressed `.dst` fails with "Unable to load savesate" (no message, no version problem).
  Uncompressed states written by that wheel itself load fine - which is why this looked like a version mismatch.
* Fix used here: build the official 0.9.13 core with the flag and drop it into the py-desmume package:

```bash
git clone --depth 1 --branch release_0_9_13 https://github.com/TASEmulators/desmume
# needs: glib-2.0, SDL2, libpcap (+ headers; zlib is used automatically with the flag below), meson, ninja
cd desmume/desmume/src/frontend/interface
meson setup build -Dcpp_args=-DHAVE_LIBZ -Dc_args=-DHAVE_LIBZ
ninja -C build                      # -> build/libdesmume.so
cp build/libdesmume.so  <venv>/lib/python3.*/site-packages/desmume/libdesmume.so    # keep the old one as a backup
```
  (There is no official "0.9.12" release: GitHub tags go 0.9.11 -> 0.9.13; the version string `0.9.12 git` inside py-desmume is an unreleased development snapshot.
  Players do not need a special emulator build to send states: ordinary 0.9.13 saves work with the rebuilt core. BIOS/firmware do not matter.)
* A state file is: 16-byte magic, u32 state version (12), u32 emulator version (91300 = 0.9.13), u32 raw size, u32 compressed size (0xFFFFFFFF = stored), then the data
  (a zlib stream when compressed). Inside: tagged sections (`9REG` = IO registers, `VMEM` = palettes, `OAMS`, `LCDM` = all VRAM, ...); `tools/ds_state_reader.py` reads them directly,
  which works even without loading the state.

## Screenshots are BGR (found 2026-11)
`DeSmuME.display_buffer_as_rgbx()` returns **BGRX** bytes. Reading them as RGBA swaps red and blue: the puddle looked like lava, the title sky orange, the ring on the water dark. Always
`Image.frombytes("RGB", (256, 384), bytes(buf), "raw", "BGRX")`. Palette data read from the save state's VMEM section (ds_state_reader) was never affected; only screenshot comparisons were.

## Scenes from the ROM (tools/vram_plan.py, rspc/engine/ds2d.py)
`vram_plan STATE.dst` matches a screen's background VRAM and palettes, 32 bytes at a time, against every decompressed pack entry and prints which entries fill them (title: BG tiles optitle_data[9/11/13],
maps [10/12], palette [16], OBJ palette [17]/[139]; file select: dataselect_data[1..4], palette [0]). `rspc/data/scenes/*.json` keep those references plus the registers and the sprite list recorded from the
running game (draw hook on 0x0201ac50: sprite bank entry, anim, step, frame, position, flags). An object's colours are **row `flags bits 2-6` of the screen's OBJ palette RAM** (16 = keep the OAM entry's own bank);
checked on the title crowd (rows 3, 4, 7 reproduce the screenshot pixel for pixel). Rendering the plan with ds2d.Screen reproduces both title screens and the file-select screens except the text the game draws at run time.

## The opening (rspc/data/scenes/boot.json, engine/game.py OpeningScene)
Frames 13-2160 of the boot: one fixed BG VRAM image (optitle_data[2,3,4,5,6,7,8], palette [15]) for the whole sequence; everything that moves is registers: BG scrolls (written by 0x02021c28 each frame: BG0/BG2 pan down to the castle between
frames 440 and 712), BLDALPHA / master brightness fades (black -> logo at 13-131, alpha crossfades at 148-583, 495-583), and from frame 936 the monsters' parade: ~13 Draw calls per frame (two OAM staging areas: 0x01ffd000 and 0x023df000 families).
The port replays those numbers frame by frame; the ARM script that generates them (monster paths, spawn times) is not ported. After frame 2161 the title appears (PRESS START).
