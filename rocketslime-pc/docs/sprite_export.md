# Sprite export (`python main.py export all [OUT_DIR]`)

Every sprite/animation table in every pack (`OUT_DIR/<pack>/set_NNN/frame_NNN.png`, `anim_NNN.gif`, plus `OUT_DIR/<pack>/manifest.json` with the kind, frame count and a palette note per set).
Frames are cropped to their content; the GIFs share one canvas per set. `python tools/sprite_survey.py` / `tools/sprite_defects.py` re-check the census.

## Census (ROM ADQE)
* 253 packs; 1,114 sets (1,033 OAM sprite sets + tile-grid sets), ~25,900 frames. **Every anim table in a sprite pack is paired with a tile blob** except 4 that ship no tiles at all
  (`toy_baroon`[1,3], `toy_ninnin`[1]: their graphics are loaded from another pack at run time) - checked with `find_sprite_pairs` + `find_forward_pairs`.
* Anim table *before* its tiles (boss HP bars, title screen): `find_forward_pairs` pairs the table with every following tile blob and its palette (`set_NNN_aAAA`).

## Palette rules (in order)
1. The pack's own palette (the one between tile blob and anim table, else all of them), banks shifted by `sprite.bank_base`; harvested overrides (`rspc/data/palettes.json`) are laid over them.
2. A pack with **one** palette bank gives it to every object (`map_bank(..., nbanks == 1)`) - hangar_data objects ask for absolute banks 13/14.
3. A bank that is all black / magenta-key in the ROM is a **placeholder the game fills at run time** (hangar items, tank-builder parts): drawn as a grey ramp (`fill_blank_banks`).
4. If every bank a sprite uses is such a placeholder but the pack holds a full 16-bank OBJ palette (512 B) earlier, that one is used with absolute banks (`prefer_absolute_palette`) - this fixed
   the title-screen slimes (optitle_data: blue/red/yellow instead of grey).
5. If a set still renders blank, it is redrawn with a grey ramp and the manifest says so.
6. Tile-grid sets (menus, minimaps): tile numbers are VRAM-absolute, palette banks are BG slots: `grid_setup` rebases the blob onto the VRAM tile base that covers the most used tiles
   (seam error breaks ties) and shifts the palette bank base to the lowest bank used (`minimaps_data` banks 7-10 -> palette banks 0-3).

## Known gaps (UI tile-grid sets, not gameplay sprites)
* Tile-grid sets whose numbers point at tiles loaded from *several* blobs or from the font (`result_data` text: "RRRR", `pause_data` text, `stgname_data`, `friends_data[71]`, `win_data[68]`) are partly
  garbled or blank; `minimaps_data` sets 12/33/38/42/50/71 use a blob that is not plain 4bpp tiles (vertical stripes). They need the game's own VRAM loader to be traced.
* `stage_bg` / `gdemo` / `wm_stage` / `tryal_data` / `staffroll_data` are background packs (use `python main.py bg ...` / `stages export`), `font_data` / `ds_data` are tile sheets, `mon_data` / `msgdata` / `ppt_data` are data.
* Effect sets in `efc_data` are one-colour masks whose colours the game picks per use (white ring on the puddle, orange leaf...): exported with the ROM's default bank.
