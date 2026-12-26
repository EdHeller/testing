# Level editor

Open it from stage select (E on a stage, N for a new one), or with
`coropata GAMEDIR --stage N --edit`.

Layout: parts palette on the left, the stage in the middle, and the
inspector on the right (stage size, clear conditions, the selected part's
position, angle, parameter and flags). Tab hides or shows the side panels.

## Mouse

| Action | Effect |
|---|---|
| Click a palette entry, then click the stage | place that part (hold Shift to keep placing) |
| Click a part | select it |
| Drag a part | move it (snapped to the grid while snap is on) |
| Right or middle drag, or drag on empty space | pan |
| Right click (no drag) | cancel placing, else deselect |
| Wheel | zoom at the cursor |

## Keys

| Key | Effect |
|---|---|
| Q / E | rotate by 11.25° (Shift: 1.4°, Ctrl: 45°) |
| Arrows | nudge the selection 1 px (Shift: 8 px), else pan |
| Delete, Backspace, X | delete the selection |
| Ctrl+D | duplicate |
| PageUp / PageDown | move the part earlier or later in the object list |
| Ctrl+Z / Ctrl+Y (Ctrl+Shift+Z) | undo / redo |
| G | snap on/off; `[` `]` halve or double the grid |
| F or Home | fit the stage in view; `+` `-` zoom |
| F5 or Space | test-play; Esc or F5 in play returns here |
| Ctrl+S | save; Ctrl+Shift+S saves under the number in "as" |
| Esc | cancel placing, then deselect, then return to stage select |

## Saving

Stages are saved in the game's own `stagedataNNN.dat` format to your user
stage folder:

- `<program folder>/mods/stages/` if that folder exists (portable install),
- otherwise the SDL preferences folder, e.g.
  `~/.local/share/coropata-port/coropata/stages/` on Linux,
  `%APPDATA%\coropata-port\coropata\stages\` on Windows,
  `~/Library/Application Support/coropata-port/coropata/stages/` on macOS.

The original game folder is never written to. While "Edited stages" is on
(O on stage select), a saved `stagedataNNN.dat` replaces shipped stage NNN
in both play and edit. **Revert** reloads your saved file; **Original**
reloads the shipped stage.
