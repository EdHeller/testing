"""The game shell: two stacked 256x192 screens like the DS, scenes in the order the real game plays them.

    Title (PRESS START)  ->  File select ("Venture forth!")  ->  [story intro, Boingburg, tutorial: not ported yet]  ->  Hooly's leaf challenge (Elasto-Blast tutorial)

Scene screens are rebuilt from the player's own ROM: rspc/data/scenes/*.json hold load plans (tools/vram_plan.py: runs of [vram offset, pack, entry,
entry offset, length]), the screen registers and the sprite list recorded from the real game; no game data is stored in the project.
"""
import json
import math
import os
from pathlib import Path

import pygame

from rspc.engine import actor_move
from rspc.engine import ds2d
from rspc.rom import sprite as sprite_mod

DATA = Path(__file__).resolve().parent.parent / "data" / "scenes"
SW, SH, SCALE = 256, 192, 2


class Scene:
    def __init__(self, game):
        self.game, self.frame = game, 0
        self.done = None           # name of the next scene

    def update(self, pressed):
        self.frame += 1

    def draw(self, top, bottom):
        pass


def render_obj_frame(sset, fi, row, obj_pal):
    """One frame of a SpriteSet drawn with the screen's OBJ palette RAM: `row` = the palette slot the game's Draw routine put in the objects (None = keep each OAM entry's own bank)."""
    from PIL import Image
    from rspc import cli
    from rspc.engine.assets import pil_to_surface
    if fi >= len(sset.bank.frames):
        return None
    canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    for a0, a1, a2 in reversed(sset.bank.frames[fi]):
        bank = a2 >> 12 if row is None else row
        cli.draw_obj(canvas, sset.tiles, obj_pal, a0, a1, (a2 & 0x0FFF) | (bank << 12), 256, 256, sset.unit, 0)
    box = canvas.getbbox()
    if not box:
        return None
    return pil_to_surface(canvas.crop(box)), box[0] - 256, box[1] - 256


class _Sprite:
    """One recorded sprite instance. Colours come from the screen's OBJ palette RAM (the plan's `obj_pal`): the game's Draw routine puts the sprite's
    palette slot (flags bits 2-6, 16 = keep the OAM entry's own bank) in every object it emits, so row `pal` of that palette is what is drawn."""

    def __init__(self, assets, rec, obj_pal):
        self.rec, self.assets, self.obj_pal = rec, assets, obj_pal
        self.set = assets.set_for_anim(rec["pack"], rec["entry"]) if rec.get("pack") else None
        self.an = None
        self._cache = {}
        if self.set is not None:
            self.an = sprite_mod.Animator(self.set.bank)
            aid = rec["anim"] if rec["anim"] is not None and rec["anim"] < len(self.set.bank.anims) else 0
            self.an.set_anim(aid)
            self.an.idx = min(rec["step"], max(0, self.an.count - 1))
            if self.an.anim and self.an.anim.steps:
                self.an.frame = self.an.anim.steps[self.an.idx][0] & 0xFF
            self.an.left = max(1, rec["left"])

    def tick(self):
        if self.an:
            self.an.tick()

    def _render(self, fi):
        from PIL import Image
        from rspc import cli
        from rspc.engine.assets import pil_to_surface
        s = self.set
        if fi >= len(s.bank.frames):
            return None
        canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        for a0, a1, a2 in reversed(s.bank.frames[fi]):
            bank = a2 >> 12 if self.rec["pal"] == 16 else self.rec["pal"]
            cli.draw_obj(canvas, s.tiles, self.obj_pal, a0, a1, (a2 & 0x0FFF) | (bank << 12), 256, 256, s.unit, 0)
        box = canvas.getbbox()
        if not box:
            return None
        return pil_to_surface(canvas.crop(box)), box[0] - 256, box[1] - 256

    def image(self):
        if not self.set:
            return None
        fi = self.an.frame
        if fi not in self._cache:
            self._cache[fi] = self._render(fi)
        r = self._cache[fi]
        return None if r is None else (r[0], r[1] + self.rec["x"], r[2] + self.rec["y"])


def _screens(game, name):
    plan = json.loads((DATA / f"{name}.json").read_text())
    out = {}
    for sub, nm in ((0, "main"), (1, "sub")):
        vram = ds2d.vram_from_plan(plan["bg"][nm], game.assets, 0x20000 if sub else 0x80000)
        out[nm] = ds2d.Screen(vram, ds2d.palette(plan["pal"][nm], game.assets), plan["regs"][nm])
    return plan, out


class Replay(Scene):
    """Boot sequence: Square Enix logo, copyright, the night sky panning down to the castle, then the monsters' parade. Replayed from what the real game does each frame
    (BG scrolls, blend and brightness registers, the sprites drawn): rspc/data/scenes/opening.json holds only those numbers; tiles, maps, palettes and sprite sheets come
    from the player's ROM (tools/vram_plan.py + tools/record_opening.py)."""
    FAMILY_SCREEN = {1: "main", 2: "sub"}      # the game's two OAM staging areas (family 1 = the lower screen)
    DATA_FILE = None
    HIDE = {}
    PACK_SCREEN = {}
    SKIP_PACKS = ()
    LOOP = False
    START = 13

    def __init__(self, game):
        super().__init__(game)
        d = json.loads((DATA / self.DATA_FILE).read_text())
        self.d = d
        plan = d["plan"]
        self.scr = {}
        self.obj_pal = {}
        for sub, nm in ((0, "main"), (1, "sub")):
            vram = ds2d.vram_from_plan(plan["bg"][nm], game.assets, 0x20000 if sub else 0x80000)
            self.scr[nm] = ds2d.Screen(vram, ds2d.palette(plan["pal"][nm], game.assets), plan["regs"][nm])
            self.obj_pal[nm] = ds2d.palette(plan["obj_pal"][nm], game.assets)
        self.t = d["timeline"]
        self.sets = {}
        self.cache = {}
        self.f = self.START                           # opening: frames 0-12 are the DS's own boot (grey, then black)

    @staticmethod
    def _at(changes, f):
        v = changes[0][1]
        for ff, vv in changes:
            if ff > f:
                break
            v = vv
        return v

    def _sprite(self, nm, pack, entry, fi, row):
        key = (nm, pack, entry, fi, row)
        if key not in self.cache:
            sset = self.sets.get((pack, entry))
            if sset is None:
                sset = self.sets[(pack, entry)] = self.game.assets.set_for_anim(self.d["packs"][pack], entry)
            self.cache[key] = render_obj_frame(sset, fi, row, self.obj_pal[nm]) if sset else None
        return self.cache[key]

    def update(self, pressed):
        super().update(pressed)
        self.f += 1
        if self.f >= self.d["end"]:
            if self.LOOP:
                self.f = 0
            else:
                self.done = self.NEXT
        self.key(pressed)

    NEXT = "title"

    def records(self, f):
        """The sprite draws of frame f: [family, pack, entry, frame, x, y, flags, affine]."""
        return self.d["sprites"].get(str(f), [])

    def backdrop(self, nm):
        return None

    def key(self, pressed):
        if pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z}:
            self.done = self.NEXT

    def draw(self, top, bottom):
        f = min(self.f, self.d["end"] - 1)
        recs = self.records(f)
        for nm, surf in (("sub", top), ("main", bottom)):
            scr, tl = self.scr[nm], self.t[nm]
            scr.regs["dispcnt"] = self._at(tl["disp"], f)
            for b in range(4):
                sc = self.t["scroll"].get(f"{nm}{b}")
                if sc:
                    v = self._at([[ff, (h, vv)] for ff, h, vv in sc], f)
                    scr.regs[f"hofs{b}"], scr.regs[f"vofs{b}"] = v
            objs = []
            if (scr.regs["dispcnt"] >> 12) & 1:
                for rec in reversed(recs):
                    fam, pack, entry, fi, x, y, fl, aff = rec[:8]
                    pname = self.d["packs"][pack]
                    if pname in self.SKIP_PACKS:
                        continue
                    if self.PACK_SCREEN.get(pname, self.FAMILY_SCREEN[fam]) != nm:
                        continue
                    row = (fl >> 2) & 31
                    im = self._sprite(nm, pack, entry, fi, None if row == 16 else row)
                    if im:
                        objs.append((fl & 3, x + im[1], y + im[2], im[0]))
            bd = self.backdrop(nm)
            if bd is not None:
                surf.blit(bd, (0, 0))
            scr.draw(surf, objs, brightness=self._at(tl["bright"], f), bldcnt=self._at(tl["bld"], f), bldalpha=self._at(tl["alpha"], f), hide=self.HIDE.get(nm, ()), clear=bd is None)


class OpeningScene(Scene):
    """Power-on to title: the Square Enix logo, the night castle with the monsters' parade and the fireworks, the title logo and the title screen itself.
    rspc/data/scenes/boot.json (tools/emu_record_boot.py, tools/emu_record_bgvram.py; recorded from a cold boot) holds, per frame, the display registers and BG scrolls, every BG palette write,
    the OAM contents of both engines as references (which ROM bytes each object's tiles came from + the palette row it used in *that frame*, so the fireworks and tinted monsters keep their
    colours) and, from frame 2150 on, the changes of both engines' BG VRAM as references into the ROM. The title's crowd of monsters is BG map data written by the game's own animation
    routine, which is ported (rspc/engine/titlecrowd.py) and runs here instead of being replayed. The title part loops where the recording repeats."""
    DATA_FILE = "boot.json"
    PRELOADED = None
    NEXT = "nameentry"
    START = 13                                           # frames 0-12: the DS's own boot (grey, then black)
    TITLE = 2400                                         # the title is fully up from here (logo, crowd, PRESS START); any key during the opening cuts to it

    def __init__(self, game, start=None):
        super().__init__(game)
        from rspc.engine.oamreplay import OamReplay
        d = self.PRELOADED or json.loads((DATA / self.DATA_FILE).read_text())
        self.d = d
        self.oam = OamReplay(d, game.assets)
        self.t = d["timeline"]
        self.opening = None
        if d.get("plans"):
            pl = d["plans"][0]["plan"]
            self.opening = {}
            for sub, nm in ((0, "main"), (1, "sub")):
                vram = ds2d.vram_from_plan(pl["bg"][nm], game.assets, 0x20000 if sub else 0x80000)
                self.opening[nm] = ds2d.Screen(vram, [(0, 0, 0)] * 256, pl["regs"][nm])
        v = d["vram"]
        self.dyn_buf = {"main": bytearray(0x80000), "sub": bytearray(0x20000)}
        self.dyn = {nm: ds2d.Screen(self.dyn_buf[nm], [(0, 0, 0)] * 256, dict(v["regs"][nm])) for nm in ("main", "sub")}
        self._dyn_f = None
        self.crowd = None
        self.f = self.START if start is None else start
        self.fade = 16 if start is not None else 0       # coming back to the title from elsewhere: white fade-in
        self._pf = -1
        self.pal = {"main": [(0, 0, 0)] * 256, "sub": [(0, 0, 0)] * 256}
        self._pn = 0                                     # next BG palette write to apply

    @staticmethod
    def _at(changes, f):
        v = changes[0][1]
        for ff, vv in changes:
            if ff > f:
                break
            v = vv
        return v

    def _apply_palette(self, f):
        if f < self._pf:                                 # rewound: start again
            self.pal = {"main": [(0, 0, 0)] * 256, "sub": [(0, 0, 0)] * 256}
            self._pn = 0
        changed = False
        pal = self.d["pal"]
        while self._pn < len(pal) and pal[self._pn][0] <= f:
            _f, off, hx = pal[self._pn]
            v = int(hx[2:4] + hx[0:2], 16)
            rgb = (((v & 31) << 3) | ((v & 31) >> 2), (((v >> 5) & 31) << 3) | (((v >> 5) & 31) >> 2), (((v >> 10) & 31) << 3) | (((v >> 10) & 31) >> 2))
            nm = "sub" if off >= 0x400 else "main"
            self.pal[nm][(off & 0x1FF) // 2] = rgb
            self._pn += 1
            changed = True
        self._pf = f
        return changed

    def _advance_vram(self, f):
        """Bring the title's BG VRAM to frame f: the recorded changes (ROM runs, cleared tiles, map layout numbers), then from `crowd_from` on the ported crowd animator."""
        from rspc.engine.titlecrowd import Crowd
        v = self.d["vram"]
        if self._dyn_f is None or f < self._dyn_f:
            for nm in self.dyn_buf:
                self.dyn_buf[nm][:] = bytes(len(self.dyn_buf[nm]))
                self.dyn[nm].invalidate()
            self._dyn_f = v["start"] - 1
            self.crowd = None
        ev = v["events"]
        packs = self.game.assets
        while self._dyn_f < f:
            self._dyn_f += 1
            ff = self._dyn_f
            for r in ev.get(str(ff), ()):
                nm = "sub" if r[0] else "main"
                buf = self.dyn_buf[nm]
                if len(r) == 3:
                    n = len(r[2]) // 2
                    buf[r[1]:r[1] + n] = bytes.fromhex(r[2])
                elif r[2] == "z":
                    buf[r[1]:r[1] + r[3]] = bytes(r[3])
                    n = r[3]
                else:
                    blob = self.game.assets.pack(v["packs"][r[2]])[r[3]]
                    n = r[5]
                    buf[r[1]:r[1] + n] = blob[r[4]:r[4] + n]
                self.dyn[nm].invalidate_range(r[1], n)
            if "crowd_from" in v and ff >= v["crowd_from"]:
                if self.crowd is None:
                    pk = self.game.assets.pack("optitle_data.bin")
                    self.crowd = Crowd([pk[0], pk[1]], v["crowd_counters"])
                if self.crowd.step(self.dyn_buf["main"]):
                    self.dyn["main"]._layers.clear()
        self._post_vram(f)

    def _post_vram(self, f):
        pass

    def update(self, pressed):
        super().update(pressed)
        if self.fade:
            self.fade -= 1
        self.f += 1
        if "loop" in self.d:
            lo, hi = self.d["loop"]
            if self.f >= hi:                              # the title keeps running: the recorded stretch from lo to hi (identical OAM at both ends) repeats
                self.f = lo
        elif self.f >= self.d["end"]:
            self.done = self.NEXT
        self.key(pressed)

    def key(self, pressed):
        if pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z}:
            if self.f < self.TITLE:
                self.f = self.TITLE                       # any key during the opening cuts to the title
            elif not self.fade:
                self.done = self.NEXT

    def draw(self, top, bottom):
        f = max(0, min(self.f, self.d["end"] - 1) - 1)        # what the recorder read after frame f-1 is on screen during frame f (the game writes it in the V-blank in between)
        changed = self._apply_palette(f)
        use_dyn = f >= self.d["vram"]["start"]
        if not use_dyn and self.opening is None:
            top.fill((0, 0, 0)); bottom.fill((0, 0, 0))
            return
        if use_dyn:
            self._advance_vram(f)
        for nm, surf, sub in (("sub", top, 1), ("main", bottom, 0)):
            scr = (self.dyn if use_dyn else self.opening)[nm]
            if changed or scr.pal is not self.pal[nm]:
                scr.pal = self.pal[nm]
                scr.invalidate()
            tl = self.t[nm]
            scr.regs["dispcnt"] = self._at(tl["disp"], f)
            for b in range(4):
                sc = self.t["scroll"].get(f"{nm}{b}")
                if sc:
                    scr.regs[f"hofs{b}"], scr.regs[f"vofs{b}"] = self._at([[ff, (h, vv)] for ff, h, vv in sc], f)
            objs = []
            if (scr.regs["dispcnt"] >> 12) & 1:
                layers = self.oam.by_priority(f, sub)
                objs = [(p, 0, 0, im) for p, im in sorted(layers.items(), reverse=True)]
            scr.draw(surf, objs, brightness=self._at(tl["bright"], f), bldcnt=self._at(tl["bld"], f), bldalpha=self._at(tl["alpha"], f), bldy=self._at(tl["bldy"], f))
        if self.fade:
            for surf in (top, bottom):
                ov = pygame.Surface((SW, SH)); ov.set_alpha(int(255 * self.fade / 16)); surf.blit(ov, (0, 0))


class CinematicScene(OpeningScene):
    """A stretch of the game replayed whole from a recording (tools/emu_record_drive.py + emu_record_bgvram_state.py + tools/build_cinematic.py): both screens' BG VRAM as the game's own tile writes
    changed it, the BG palette writes, the display / blend / scroll registers and the OBJ output of every frame. For cut scenes whose picture the game builds itself (no room behind them) and that
    have no dialogue to wait for. Runs to the end of the recording, then goes on to NEXT."""
    DATA_FILE = "tank.json"
    NEXT = "end"
    START = 0
    LAST = None                                      # frame where the scene hands over (default: the end of the recording)

    def key(self, pressed):
        pass

    def update(self, pressed):
        super().update(pressed)
        if self.LAST is not None and self.f >= self.LAST:
            self.done = self.NEXT

    def _post_vram(self, f):
        """The game re-points the BGs (control registers) while it builds a picture: apply the recorded changes."""
        for nm in ("main", "sub"):
            ch = self.t.get("bgcnt", {}).get(nm)
            if not ch:
                continue
            v = self._at(ch, f)
            r = self.dyn[nm].regs
            if [r[f"bgcnt{b}"] for b in range(4)] != v:
                for b in range(4):
                    r[f"bgcnt{b}"] = v[b]
                self.dyn[nm].invalidate()


DS_FPS = 33513982 / (6 * 355 * 263)                 # the DS's real frame rate, 59.826 Hz (the game's timers count frames: the 60"00 of the leaf challenge is 3600 of them)
FLOWER_FRAMES = ("stage_bg", 72)                    # the garden's flowers (back-layer tiles 1020..1023): 8 frames of 4 tiles, shown 7 frames each in the order 1,2,..,7,0 (measured in the game's BG VRAM)
FLOWER_ORDER, FLOWER_STEP = (1, 2, 3, 4, 5, 6, 7, 0), 7


def flower_stages(assets, st, patches):
    """The room as patched_stage() builds it, once for each frame of the flowers' animation (index with flower_frame)."""
    blob = assets.pack(FLOWER_FRAMES[0])[FLOWER_FRAMES[1]]
    return [patched_stage(assets, st, patches, blob[i * 128:i * 128 + 128]) for i in FLOWER_ORDER]


def flower_frame(n):
    return (n // FLOWER_STEP) % len(FLOWER_ORDER)


def patched_stage(assets, st, patches, flowers=None):
    """The room as the game shows it after it changed some map entries: `patches` = {layer: [[stage tile x, y, new entry], ...]} (recorded from the game's BG VRAM)."""
    from rspc.rom import bgdata
    from rspc.engine.assets import pil_to_surface
    _surf, _col, ld = assets.load_stage(st)
    base = None
    for li, lay in enumerate(ld.layers):
        lay = list(lay)
        for x, y, v in patches.get(str(li), ()):
            lay[y * st.w + x] = v
        tiles = ld.layer_tiles(li)
        if flowers is not None and li == 0:
            tiles = tiles[:1020 * 32] + flowers
        im = bgdata.render_map(lay, st.w, tiles, ld.pal)
        base = im if base is None else (base.alpha_composite(im) or base)
    return pil_to_surface(base)


class StoryScene(Scene):
    """A scripted scene on one of the game's own rooms, replayed from a recording: the room is built from the ROM like any stage (the data names it), what the game does on top of it -
    where the view is, the objects drawn (with the ROM location of their tiles and the palette row of that frame) and the fade registers - comes from rspc/data/scenes/<DATA_FILE>
    (tools/build_story_scene.py). The dialogue is the game's: its box, its words from msgdata.bin (ported text routine) typed by the ported message step (Typewriter), and like the game it waits for A
    when a page is typed: the objects keep moving while it waits. Pages: [message, page, box opens, last glyph in the recording, A press in the recording, box top y, name tag mode]."""
    DATA_FILE = "boingburg.json"
    NEXT = "garden"
    TAG_CELLS = None
    MSG_ENTRY = 38
    MSG_SKIP = 4                                     # bytes before the first message of the entry (a header)
    CHECK_CAMERA = False                             # take back camera jumps that the sprites on screen disprove (written for the Wise scene; NOT verified against the real game, so off)
    DESPIKE = False                                  # drop camera readings that are undone within 4 frames (only where checked against the real game: the cart scene)
    LAST = None                                      # end the replay earlier than the recording (frame number)
    END_DIR = None                                   # Rocket's facing when the script ends, where it differs from what he had before (else the last Rocket's facing carries on)
    HUD_FILE = None                                  # a recorded upper screen (CinematicScene data) shown still, for scenes recorded without the BG tracking

    def __init__(self, game):
        super().__init__(game)
        from rspc import cli
        from rspc.engine import text
        from rspc.engine.dialogue import DialogueBox
        from rspc.engine.oamreplay import OamReplay
        if self.END_DIR is not None:
            from rspc.engine.player import Rocket
            Rocket.carry_dir = self.END_DIR
        self.d = json.loads((DATA / self.DATA_FILE).read_text())
        self.oam = OamReplay(self.d, game.assets)
        self.t = self.d["timeline"]
        mode, sid = self.d["stage"]
        st = next(s for s in game.assets.stage_table(mode) if s.id == sid)
        self.stage = game.assets.load_stage(st)[0]
        if self.d.get("tiles"):
            self.stage = patched_stage(game.assets, st, self.d["tiles"])
        self.anim = flower_stages(game.assets, st, self.d["tiles"]) if (mode, sid) == ("versus", 1) and self.d.get("tiles") else None
        ents = cli._entries(game.rom, "msgdata.bin")[1]
        self.msgs = []
        for entry in (self.MSG_ENTRY if isinstance(self.MSG_ENTRY, tuple) else (self.MSG_ENTRY,)):     # several entries: message numbers run on from one to the next
            self.msgs += text.parse_script(ents[entry][self.MSG_SKIP:], text.encode("Rocket"))
        self.box = DialogueBox(game.assets, game.rom, y0=2)
        self.box.TAG_MODE = 2                            # the name tag over the scene has a clear background
        self.cam = self._despike(self.d["camera"]) if self.DESPIKE else self.d["camera"]
        if self.CHECK_CAMERA:
            self.cam = self._check_camera(self.cam)
        fixes = json.loads((DATA / "camera_fix.json").read_text()).get(self.DATA_FILE, []) if (DATA / "camera_fix.json").exists() else []
        for f0, f1, cx, cy, *_note in fixes:                    # stretches where the camera was measured on the real game's pictures (tools/scene_diff.py) and the recorded pointer is wrong
            after = [k for k in self.cam if k[0] > f1][:1]
            before = next((k for k in reversed(self.cam) if k[0] <= f1), None)
            self.cam = [k for k in self.cam if k[0] < f0] + [[f0, cx, cy], [f1, cx, cy]] + ([] if after and after[0][0] == f1 + 1 else ([[f1 + 1] + list(before[1:])] if before and False else [])) + [k for k in self.cam if k[0] > f1]
        self.pages = self.d["pages"]
        self.last = min(self.LAST if self.LAST is not None else self.d["last"], len(self.d["oam"]) - 1)
        self.f = self.d["first"]
        self.page = 0
        self.released = False
        self.tw = None
        self._tw_page = -1
        self._hud_still = None
        self.hud = None                                  # the upper screen, when the recording has it (RSPC_VRAM): replayed like a CinematicScene's sub engine
        if "vram" in self.d:
            cls = type("Hud", (CinematicScene,), dict(PRELOADED=self.d))
            self.hud = cls(game, start=0)
            self.hud.fade = 0
            self._hud_f = 0

    @staticmethod
    def _at(changes, f):
        v = changes[0][1]
        for ff, vv in changes:
            if ff > f:
                break
            v = vv
        return v

    def _camera(self, f):
        c = self.cam
        if f <= c[0][0]:
            return c[0][1], c[0][2]
        for (f0, x0, y0), (f1, x1, y1) in zip(c, c[1:]):
            if f0 <= f <= f1:
                if abs(x1 - x0) + abs(y1 - y0) > 60:       # a cut, not a pan
                    return (x0, y0) if f < f1 else (x1, y1)
                k = (f - f0) / (f1 - f0)
                return round(x0 + (x1 - x0) * k), round(y0 + (y1 - y0) * k)
        return c[-1][1], c[-1][2]

    @staticmethod
    def _despike(cam, span=4, jump=8):
        """The recorded camera has single readings that are not the camera (y 790 / 786 for a few frames inside a steady 824); interpolated they made the view drift up and snap back
        (the cart scene of room 2). A keyframe that the next ones undo within `span` frames is dropped."""
        out = list(cam)
        i = 1
        while i < len(out) - 1:
            f1, x1, y1 = out[i]
            _f0, x0, y0 = out[i - 1]
            drop = None
            if abs(x1 - x0) + abs(y1 - y0) > jump:
                for j in range(i + 1, len(out)):
                    if out[j][0] - f1 > span:
                        break
                    if abs(out[j][1] - x0) <= 2 and abs(out[j][2] - y0) <= 2:
                        drop = j
                        break
            if drop is None:
                i += 1
            else:
                del out[i:drop]
        return out

    def _check_camera(self, cam, jump=30):
        """The recorded camera is the pointer the game's camera code had at that moment; where a script hands the camera to another actor the reading can jump (384,720 -> 384,874 for the whole of
        a Babbo page in the Wise scene) while the room on screen does not move. A jump the picture disproves - the same scenery sprites (cart, trees, chests) stand at the same screen positions on
        both sides of it - is taken back."""
        skip = {"ds_data.bin", "win_data.bin", "cons_data.bin", "efc_data.bin"}

        def still(f):
            row = self.d["oam"][min(f, len(self.d["oam"]) - 1)]
            ents = row[0][0] if row and row[0] else []
            return {(self.d["srcs"][e[3]][0], self.d["srcs"][e[3]][1], e[1] & 511, e[0] & 255) for e in ents if e[3] is not None and self.d["srcs"][e[3]][0] not in skip}
        out = [list(cam[0])]
        for f1, x1, y1 in cam[1:]:
            f0, x0, y0 = out[-1]
            if abs(x1 - x0) + abs(y1 - y0) > jump:
                a, b = still(f1 - 1), still(f1 + 1)
                same = len(a & b)
                if same >= 3 and same >= 0.6 * min(len(a), len(b)):
                    continue
            out.append([f1, x1, y1])
        return out

    def _lines(self, pg):
        mi, pi = pg[0], pg[1]
        return self.msgs[mi]["pages"][pi]

    @staticmethod
    def _wait_start(pg):
        """The frame the objects loop back to while the game waits for A: the last 24 frames before the recorded press, but only when the recording really waited that long after the last glyph;
        with a shorter wait the frames before it are the typing, not the waiting (the Warrior Flute scene flickered and Rocket gasped), so the last frame before the press is held."""
        press = pg[4]
        return press - 24 if press - 24 >= pg[3] else press - 1

    def _first_change(self, pg):
        """First frame after the last glyph in which another set of sprite sheets is drawn than when the text had just finished (a figure appears or goes); None if the scene is steady until the press."""
        cache = self.__dict__.setdefault("_chg_cache", {})
        key = (pg[3], pg[4])
        if key not in cache:
            def sig(f):
                row = self.d["oam"][min(f, len(self.d["oam"]) - 1)]
                ents = row[0][0] if row else []
                return sorted({self.d["srcs"][e[3]][0] for e in ents if e[3] is not None} - {"ds_data.bin"})        # which sprite sheets are drawn (shadows and sparkles come and go all the time)
            base, res = sig(pg[3] + 1), None
            for f in range(pg[3] + 2, pg[4]):
                if sig(f) != base:
                    res = f
                    break
            cache[key] = res
        return cache[key]

    def _wait_frame(self, pg):
        """_wait_start, except that a window in which the figures travel (the cart rolling Stony along the rail) is not looped - the figures would run back and forth - but held on its last frame."""
        press, start = pg[4], self._wait_start(pg)
        change = self._first_change(pg)
        if change is not None and change > start:
            return change - 1                                # a figure appears / goes (the Warrior Flute flying back into Rocket's mouth) before the recorded press: the game does that after A, not before
        if start == press - 1:
            return start
        key = (start, press)
        cache = self.__dict__.setdefault("_wait_cache", {})
        if key not in cache:
            def mean(f):
                row = self.d["oam"][min(f, len(self.d["oam"]) - 1)]
                ents = row[0][0] if row else []
                pts = [((e[1] & 511) if (e[1] & 511) < 256 else (e[1] & 511) - 512, e[0] & 255) for e in ents]
                cx, cy = StoryScene._camera(self, f)      # the pieces are screen positions: add the camera to see the figures travel through the room
                return (sum(p[0] for p in pts) / len(pts) + cx, sum(p[1] for p in pts) / len(pts) + cy) if pts else (0.0, 0.0)
            a, b = mean(start), mean(press - 1)
            cache[key] = start if abs(a[0] - b[0]) <= 10 and abs(a[1] - b[1]) <= 10 else press - 1
        return cache[key]

    def update(self, pressed):
        super().update(pressed)
        from rspc.engine.text import Typewriter
        adv = bool(pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z})
        if self.page < len(self.pages):
            pg = self.pages[self.page]
            a, press = pg[2], pg[4]
            if self._tw_page != self.page and self.f > a:
                self.tw = Typewriter([len(l) for l in self._lines(pg)])
                self._tw_page = self.page
            if self.tw is not None and self._tw_page == self.page and not self.tw.done and self.f > a:
                self.tw.step(adv)                      # the box types as the game's message routine does; A only speeds it up
                adv = False
            if not self.released and self.f > a:
                if adv and self.tw is not None and self.tw.done:
                    self.released = True
                    chg = self._first_change(pg)
                    self.f = (chg - 1) if chg is not None and self._wait_start(pg) < chg < press else max(self.f, press)      # the reaction plays from where the wait held
                elif self.f >= press:
                    self.f = self._wait_frame(pg)      # the game waits for A: the objects keep moving
            if self.released and self.f > press + 6:
                from rspc.engine.audio import play_se
                play_se(100)
                self.page += 1
                self.released = False
        self.f += 1
        if self.f >= self.last:
            self.done = self.NEXT

    def draw(self, top, bottom):
        f = self.f
        cf = f                                             # camera / fade frame: while the game waits for A the objects loop (the last 24 frames before the recorded press) but the room does not move
        if self.page < len(self.pages) and not self.released and f > self.pages[self.page][2]:
            cf = min(f, self._wait_start(self.pages[self.page]))
        top.fill((0, 0, 0))
        if self.hud is None and self.HUD_FILE:
            if self._hud_still is None:
                d = json.loads((DATA / self.HUD_FILE).read_text())
                h = type("Hud", (CinematicScene,), dict(PRELOADED=d))(self.game, start=0)
                h.fade = 0
                h.f = d["end"] - 1
                h.draw(top, pygame.Surface((SW, SH)))
                self._hud_still = top.copy()
            top.blit(self._hud_still, (0, 0))
        if self.hud is not None:
            self._hud_f = max(self._hud_f, f)            # the HUD is built by tile writes: it only runs forward (the waits for A rewind the objects, not the screen)
            self.hud.f = self._hud_f + 1
            self.hud.draw(top, pygame.Surface((SW, SH)))
        cx, cy = self._camera(cf)
        bottom.fill((0, 0, 0))
        self._an = getattr(self, "_an", -1) + 1           # the flowers run on their own clock (the frame f rewinds while the game waits for A)
        bottom.blit(self.anim[flower_frame(self._an)] if self.anim else self.stage, (0, 0), pygame.Rect(cx, cy, 256, 192))
        if self.d["oam"][min(f, len(self.d["oam"]) - 1)] is not None:
            for p, im in sorted(self.oam.by_priority(f, 0).items(), reverse=True):
                bottom.blit(im, (0, 0))
        if self.page < len(self.pages):
            pg = self.pages[self.page]
            a, press = pg[2], pg[4]
            if self.page > 0 and self.pages[self.page - 1][0] == pg[0]:
                a = self.pages[self.page - 1][4]          # the box stays up between the pages of one message
            if a <= f <= press + 5:
                m = self.msgs[pg[0]]
                self.box.scr.regs["vofs2"] = 512 - pg[5]
                typing = self.tw is not None and self._tw_page == self.page
                from rspc.engine.text import window
                self.box.arrow = bool(typing and self.tw.done and pg[1] + 1 < len(m["pages"]) and not self.released)      # the page-turn arrow on the box's lower edge (animated tiles)
                self.box.draw(bottom, m["speaker"], window(self._lines(pg), self.tw.glyphs if typing else 0), 10 ** 6)
        tl = self.t["main"]
        br = self._at(tl["bright"], cf - 1)
        bld, y = self._at(tl["bld"], cf - 1), self._at(tl["bldy"], cf - 1)
        eff = (bld >> 6) & 3
        level = 0
        if eff == 3 and bld & 1:
            level = -y
        elif eff == 2 and bld & 1:
            level = y
        level = level or br
        if level:
            ov = pygame.Surface((SW, SH)); ov.fill((0, 0, 0) if level < 0 else (255, 255, 255)); ov.set_alpha(int(255 * min(16, abs(level)) / 16)); bottom.blit(ov, (0, 0))


class BoingburgScene(StoryScene):
    """Rocket leaves his house in Boingburg and Bo talks to him on the way to the palace (versus stage 0 of the ROM; recording rspc/data/scenes/boingburg.json)."""
    DATA_FILE = "boingburg.json"
    NEXT = "garden"


class Garden(StoryScene):
    """The palace garden before the challenge: Hooly, Swotsy and Bo around the leaf bed (versus stage 1 of the ROM, recording rspc/data/scenes/garden_story.json). The box sits at the top for
    Hooly and at the bottom for Swotsy and Bo, as the game places it."""
    DATA_FILE = "garden_story.json"
    NEXT = "tutorial"


class OldTitle(Scene):
    """Title screen: the sunrise castle on both screens, the logo on top, PRESS START and the crowd of slimes below."""
    TOP_ENTRIES = {132, 134}                 # the logo sprites sit on the top screen, everything else on the bottom one

    def __init__(self, game):
        super().__init__(game)
        self.plan, self.scr = _screens(game, "title")
        self.obj_pal = {nm: ds2d.palette(self.plan["obj_pal"][nm], game.assets) for nm in ("main", "sub")}
        self.sprites = [(_Sprite(game.assets, r, self.obj_pal["sub" if r["entry"] in self.TOP_ENTRIES else "main"])) for r in self.plan["sprites"]]
        self.fade = 16

    def update(self, pressed):
        super().update(pressed)
        for s in self.sprites:
            s.tick()
        if self.fade > 0:
            self.fade -= 1
        if self.fade == 0 and pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z}:
            self.done = "nameentry"

    def draw(self, top, bottom):
        for scr, surf, top_side in ((self.scr["sub"], top, True), (self.scr["main"], bottom, False)):
            objs = []
            for s in self.sprites:
                if (s.rec["entry"] in self.TOP_ENTRIES) != top_side:
                    continue
                im = s.image()
                if im:
                    objs.append((s.rec["prio"], int(im[1]), int(im[2]), im[0]))
            scr.draw(surf, objs, brightness=self.fade)


class FileSelect(Scene):
    """'Rocket's Adventure' panel on top, the two buttons below. Up/Down chooses, Z/Enter confirms.
    Both screens are rebuilt from ROM load plans of the two real states (cursor on 'Venture forth!' / on 'Delete adventure log', rspc/data/scenes/fileselect_v2.json).
    The highlight is the game's own effect: WIN0 covers the chosen button (WIN0H 22..234, WIN0V 24..80 or 112..168), WININ has no colour effect and WINOUT does, and BLDCNT = 0xcf
    (brightness decrease on BG0-3) with BLDY = 8, so everything outside the window is darkened by 8/16."""
    WIN = {"venture": (22, 24, 234, 80), "delete": (22, 112, 234, 168)}
    BLDY = 8
    KEYS = ("venture", "delete")

    def __init__(self, game):
        super().__init__(game)
        d = json.loads((DATA / "fileselect_v2.json").read_text())
        self.screens = {}
        for key, plan in d.items():
            top = ds2d.Screen(ds2d.vram_from_plan(plan["bg"]["sub"], game.assets, 0x20000, plan.get("lits", {}).get("sub", ())),
                              ds2d.palette(plan["pal"]["sub"], game.assets), plan["regs"]["sub"])
            bot = ds2d.Screen(ds2d.vram_from_plan(plan["bg"]["main"], game.assets, 0x80000), ds2d.palette(plan["pal"]["main"], game.assets), plan["regs"]["main"])
            self.screens[key] = (top, bot)
        self.sel = 0
        self.fade = 16
        from rspc import cli
        from rspc.engine import text
        self.text = text
        fonts = cli._entries(game.rom, "font_data.bin")[1]
        self.gfont = text.Font(fonts[1], game.rom.arm9())
        self.ink = {0: {2: (208, 208, 208), 3: (120, 120, 176), 4: (48, 48, 96)}}
        # the name banner: the game composes the letters of the name one by one (font sheet 1, style 0) into BG2 tiles it does not take from the ROM;
        # the letters' left edges inside the 96 px strip that starts at x = 56 were read off the real VRAM (5, 21, 38, 54, 70, 86)
        self.name = []
        for ch, x in zip("Rocket", (5, 21, 38, 54, 70, 86)):
            img = text.render_line(self.gfont, [(c, 0) for c in text.encode(ch)], self.ink)
            left = next((cx for cx in range(img.get_width()) if any(img.get_at((cx, cy))[3] for cy in range(16))), 0)
            self.name.append((img, 56 + x - left))

    def update(self, pressed):
        super().update(pressed)
        if self.fade > 0:
            self.fade -= 1
        if pygame.K_UP in pressed or pygame.K_DOWN in pressed:
            self.sel ^= 1
        if self.fade == 0 and pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z}:
            if self.sel == 0:
                self.done = "intro"

    def draw(self, top, bottom):
        key = self.KEYS[self.sel]
        tscr, bscr = self.screens[key]
        tscr.draw(top)
        for img, x in self.name:
            top.blit(img, (x, 16))
        if self.fade:
            ov = pygame.Surface((256, 192), pygame.SRCALPHA); ov.fill((255, 255, 255, min(255, 255 * self.fade // 16)))
            top.blit(ov, (0, 0))
        bscr.draw(bottom)
        x0, y0, x1, y1 = self.WIN[key]
        shade = pygame.Surface((256, 192), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 255 * self.BLDY // 16))
        shade.fill((0, 0, 0, 0), (x0, y0, x1 - x0, y1 - y0))
        bottom.blit(shade, (0, 0))
        if self.fade:
            ov = pygame.Surface((256, 192)); ov.set_alpha(min(255, 255 * self.fade // 16))
            bottom.blit(ov, (0, 0))


class NameEntry(Scene):
    """'Enter your name': the letter board on the lower screen, the name field above it, the gears and the swimming slimes on the upper screen.
    Both screens' backgrounds are rebuilt from the ROM load plan of the real screen (rspc/data/scenes/nameentry.json, tools/gen_nameentry.py) and the objects replay a 400-frame
    recording of it (nameentry_obj.json: gears and slimes as they move, plus the cursor box and the field's underline, which are re-placed here to follow the input).
    Arrows move the cursor over the two 5-column letter blocks, Z types the letter (up to 8), X takes the last one back, Enter asks 'Are you sure?' (Yes goes on, an empty name stays 'Rocket')."""
    LEFT = ("ABCDE", "FGHIJ", "KLMNO", "PQRST", "UVWXY", "Z.\u201c\u201d")
    RIGHT = ("abcde", "fghij", "klmno", "pqrst", "uvwxy", "z\u2018\u2019'")
    MAXLEN = 8
    CELL0 = (97, 104)                    # centre of the cell the recorded cursor sat on (column 3, row 3)
    FIELD = (71, 23)                     # first letter of the name field
    INK = {0: {2: (150, 150, 190), 3: (72, 72, 128), 4: (24, 24, 72)}}
    WHITE = {0: {2: (160, 160, 190), 3: (225, 225, 245), 4: (255, 255, 255)}}

    def __init__(self, game):
        super().__init__(game)
        from rspc.engine.oamreplay import OamReplay
        d = json.loads((DATA / "nameentry.json").read_text())
        o = json.loads((DATA / "nameentry_obj.json").read_text())
        a = game.assets
        lits = d.get("lits", {})
        self.top = ds2d.Screen(ds2d.vram_from_plan(d["bg"]["sub"], a, 0x20000, lits.get("sub", ())), ds2d.palette(d["pal"]["sub"], a), d["regs"]["sub"])
        self.bot = ds2d.Screen(ds2d.vram_from_plan(d["bg"]["main"], a, 0x80000, lits.get("main", ())), ds2d.palette(d["pal"]["main"], a), d["regs"]["main"])
        mover = {i for i, sr in enumerate(o["srcs"]) if sr[1] == 57}              # win_data entry 57: the cursor box and the field underline
        self.rec = []                                                               # per frame: the cursor/underline objects as recorded
        for fr in o["oam"]:
            ents = fr[0][0]
            self.rec.append([e for e in ents if e[3] in mover])
            fr[0][0] = [e for e in ents if e[3] not in mover]
        self.end = o["end"]
        self.oam = OamReplay(o, a)
        ov = {"end": 1, "pals": o["pals"], "srcs": o["srcs"], "oam": [[[[], {}, 0], [[], {}, 0]]]}
        self.over = OamReplay(ov, a)
        from rspc import cli
        from rspc.engine import text
        self.text = text
        self.gfont = text.Font(cli._entries(game.rom, "font_data.bin")[1][1], game.rom.arm9())
        self.name = ""
        self.row = self.col = 0
        self.sure = None                 # None, or 0 / 1 = Yes / No highlighted in the dialog
        self.fade = 16
        self._glyph = {}

    def cell(self):
        """-> the character under the cursor, and its centre"""
        rows = self.LEFT if self.col < 5 else self.RIGHT
        c = self.col % 5
        return rows[self.row][c] if c < len(rows[self.row]) else None

    def centre(self):
        c = self.col
        return ((49 + 16 * c) if c < 5 else (144 + 16 * (c - 5))), 56 + 16 * self.row

    def _valid(self, row, col):
        rows = self.LEFT if col < 5 else self.RIGHT
        return col % 5 < len(rows[row])

    def _step(self, dr, dc):
        for _ in range(12):
            self.row = (self.row + dr) % 6
            self.col = (self.col + dc) % 10
            if self._valid(self.row, self.col):
                return

    def update(self, pressed):
        super().update(pressed)
        if self.fade:
            self.fade -= 1
            return
        if self.sure is not None:
            if pygame.K_UP in pressed or pygame.K_DOWN in pressed:
                self.sure ^= 1
            if pressed & {pygame.K_x, pygame.K_ESCAPE}:
                self.sure = None
            elif pressed & {pygame.K_z, pygame.K_RETURN, pygame.K_SPACE}:
                if self.sure == 0:
                    self.game.player_name = self.name or "Rocket"
                    self.done = "intro"
                else:
                    self.sure = None
            return
        if pygame.K_LEFT in pressed:
            self._step(0, -1)
        if pygame.K_RIGHT in pressed:
            self._step(0, 1)
        if pygame.K_UP in pressed:
            self._step(-1, 0)
        if pygame.K_DOWN in pressed:
            self._step(1, 0)
        if pressed & {pygame.K_z, pygame.K_SPACE}:
            ch = self.cell()
            if ch and len(self.name) < self.MAXLEN:
                self.name += ch
        if pygame.K_x in pressed or pygame.K_BACKSPACE in pressed:
            self.name = self.name[:-1]
        if pygame.K_RETURN in pressed:
            self.sure = 0

    def _letter(self, ch, ink):
        key = (ch, id(ink))
        if key not in self._glyph:
            try:
                code = {"\u201c": 66, "\u201d": 66, "\u2018": 65, "\u2019": 65}.get(ch)
                codes = [code] if code else self.text.encode(ch)
                self._glyph[key] = self.text.render_line(self.gfont, [(c, 0) for c in codes], ink)
            except Exception:
                self._glyph[key] = None
        return self._glyph[key]

    def draw(self, top, bottom):
        f = self.frame % self.end
        self.top.draw(top)
        for p, im in sorted(self.oam.by_priority(f, 1).items(), reverse=True):
            top.blit(im, (0, 0))
        self.bot.draw(bottom)
        for p, im in sorted(self.oam.by_priority(f, 0).items(), reverse=True):
            bottom.blit(im, (0, 0))
        cx, cy = self.centre()
        ents = []
        for a0, a1, a2, sid, pid in self.rec[min(f, len(self.rec) - 1)]:
            if (a0 & 0xFF) < 60:                             # the field's underline: under the next letter to type
                dx, dy = 16 * min(len(self.name), self.MAXLEN - 1), 0
            else:                                            # the cursor box
                dx, dy = cx - self.CELL0[0], cy - self.CELL0[1]
            ents.append([(a0 & ~0xFF) | ((a0 + dy) & 0xFF), (a1 & ~0x1FF) | ((a1 + dx) & 0x1FF), a2, sid, pid])
        self.over.d["oam"][0][0][0] = ents
        for p, im in sorted(self.over.by_priority(0, 0).items(), reverse=True):
            bottom.blit(im, (0, 0))
        for k, ch in enumerate(self.name):
            g = self._letter(ch, self.INK)
            if g:
                top_or_bottom = bottom
                top_or_bottom.blit(g, (self.FIELD[0] + 16 * k - 2, self.FIELD[1] - 6))
        if self.sure is not None:
            box = pygame.Rect(33, 50, 190, 92)
            pygame.draw.rect(bottom, (250, 245, 225), box, border_radius=6)
            pygame.draw.rect(bottom, (60, 40, 30), box, 2, border_radius=6)
            q = self._line("Are you sure?  ", self.INK)
            if q:
                bottom.blit(q, (box.centerx - q.get_width() // 2, 54))
            for i, label in enumerate(("Yes", "No")):
                r = pygame.Rect(92, 82 + 28 * i, 72, 20)
                pygame.draw.rect(bottom, (255, 255, 255), r, border_radius=4)
                pygame.draw.rect(bottom, (210, 40, 40) if self.sure == i else (120, 120, 140), r, 2, border_radius=4)
                im = self._line(label, self.INK)
                if im:
                    bottom.blit(im, (r.centerx - im.get_width() // 2, r.y + 1))
        if self.fade:
            for surf in (top, bottom):
                ov = pygame.Surface((256, 192)); ov.set_alpha(min(255, 255 * self.fade // 16))
                surf.blit(ov, (0, 0))

    def _line(self, s, ink):
        try:
            return self.text.render_line(self.gfont, [(c, 0) for c in self.text.encode(s)], ink)
        except Exception:
            return None


class Intro(Scene):
    """The story crawl after 'Venture forth!': black screen, white text typed out in the game's own font (text.py), A turns the page. Lines come from msgdata.bin[38]."""
    COLORS = {0: {2: (120, 120, 170), 3: (225, 225, 245), 4: (255, 255, 255)},
              1: {5: (60, 80, 170), 6: (80, 115, 235), 7: (95, 135, 255)},          # style 1 (Rocket): blue
              2: {8: (140, 45, 30), 9: (210, 70, 35), 10: (255, 95, 45)}}          # style 2 (Boingburg): orange-red
    PER_CHAR = 3
    NEXT = "boingburg"
    MESSAGE = None                                       # None: the opening crawl; a number: that message of msgdata.bin[38] (the chapter's closing card is 63)

    def __init__(self, game):
        super().__init__(game)
        from rspc import cli
        from rspc.engine import text
        self.text = text
        rom = game.rom
        font = text.Font(cli._entries(rom, "font_data.bin")[1][1], rom.arm9())
        msg = cli._entries(rom, "msgdata.bin")[1][38]
        if self.MESSAGE is None:
            self.pages = text.parse_message(msg, text.encode("Rocket"), msg.find(bytes([0xF9, 25, 50, 39, 41])))
        else:
            self.pages = text.parse_script(msg[4:], text.encode("Rocket"))[self.MESSAGE]["pages"]
        self.font = font
        self.page = 0
        from rspc.engine.text import Typewriter
        self.tw = Typewriter([len(l) for l in self.pages[0]])
        self.fade = 16
        self._cache = {}

    def _total(self):
        return sum(len(l) for l in self.pages[self.page])

    def update(self, pressed):
        super().update(pressed)
        if self.fade > 0:
            self.fade -= 1
        adv = bool(pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z})
        if not self.tw.done:
            self.tw.step(adv)                          # A while typing: 2 frames per character instead of 3
        elif adv:
            from rspc.engine.text import Typewriter
            from rspc.engine.audio import play_se
            play_se(100)                               # the game's page-turn sound (PlaySE 0x0202fdc0 id 100, measured)
            self.page += 1
            if self.page >= len(self.pages):
                self.done = self.NEXT
            else:
                self.tw = Typewriter([len(l) for l in self.pages[self.page]])

    def draw(self, top, bottom):
        top.fill((0, 0, 0)); bottom.fill((0, 0, 0))
        if self.page >= len(self.pages):
            return
        left = self.tw.glyphs
        y = 80
        for line in self.pages[self.page]:
            part = line[:max(0, left)]
            if part:
                key = (self.page, id(line), len(part))
                if key not in self._cache:
                    self._cache = {key: self.text.render_line(self.font, part, self.COLORS)}
                bottom.blit(self._cache[key], (16, y))
            left -= len(line)
            y += 16
        if self.fade:
            ov = pygame.Surface((SW, SH)); ov.set_alpha(int(255 * self.fade / 16)); bottom.blit(ov, (0, 0))


class Handoff(Scene):
    """What comes between 'Venture forth!' and the leaf challenge in the real game (story crawl, Boingburg, Hooly's lesson) is not ported yet."""

    def __init__(self, game):
        super().__init__(game)
        self.font = pygame.font.SysFont(None, 16)

    def update(self, pressed):
        super().update(pressed)
        if pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z}:
            self.done = "leaf"

    def draw(self, top, bottom):
        top.fill((0, 0, 0)); bottom.fill((0, 0, 0))
        lines = ["Story intro, Boingburg and the Elasto-Blast lesson",
                 "are not ported yet.", "", "Press Z to go straight to", "Hooly's leaf challenge."]
        for k, t in enumerate(lines):
            bottom.blit(self.font.render(t, True, (230, 230, 230)), (20, 40 + 16 * k))


class Game:
    def __init__(self, assets, rom, start="title"):
        self.assets, self.rom = assets, rom
        pygame.display.set_caption("Rocket Slime PC")
        self.screen = pygame.display.set_mode((SW * SCALE, SH * 2 * SCALE))
        self.top, self.bottom = pygame.Surface((SW, SH)), pygame.Surface((SW, SH))
        self.audio = None
        if os.environ.get("RSPC_AUDIO", "1") != "0":
            from rspc.engine.audio import Audio
            self.audio = Audio(rom)
        self.arrival = None                              # (x, y, layer) set by the exit a generic room (ForestRoomN) is entered through
        self.scene = self._make(start)

    def _make(self, name):
        if name.startswith("room:"):
            return ForestRoomN(self, int(name.split(":")[1]))
        if self.audio is not None:
            from rspc.engine.audio import bgm_for
            self.audio.bgm(bgm_for(name, self.audio.cur))
        return {"garden_lose": GardenLose, "intro_challenge": ChallengeIntro, "tutorial": Tutorial, "garden": Garden, "garden_after": GardenAfter, "garden_free": GardenFree, "garden_town": GardenTown, "town_attack": TownAttack, "town_tank": TownTank, "town_attack2": TownAttack2, "town_script2": TownScript2, "chapter_card": ChapterCard, "world_map": WorldMap, "forest_intro": ForestIntro, "forest_play": ForestPlay, "forest_box": ForestBox, "forest_box2": ForestBox2, "forest_play2": ForestPlay2, "forest_carry": ForestCarry, "forest_results": ForestResults, "forest_mother": ForestMother, "forest_room2": ForestRoom2, "forest_wise": ForestWise, "forest_stony": ForestStony, "forest_room2c": ForestRoom2Stony, "forest_cart": ForestCart, "day2_house": DayTwoHouse, "day2_town": DayTwoTown, "day3_house": DayThreeHouse, "day3_town": DayThreeTown, "day2_trip": DayTwoTrip, "forest_trip2": ForestTrip2, "forest_trip2_room2": ForestRoom2Trip, "forest_trip2_room3": ForestRoom3Trip, "forest_room4_entry": ForestRoom4Entry, "forest_room4": ForestRoom4, "forest_room5": ForestRoom5, "forest_gameover": ForestGameOver, "forest_tank_prep": ForestTankPrep, "forest_room4_rescue": ForestRoom4Rescue, "forest_room4_after": ForestRoom4After, "forest_return": ForestReturn, "forest_back3": ForestRoom3Back, "forest_back2": ForestRoom2Back, "forest_back1": ForestRoom1Back, "day2_balls": DayTwoBalls, "day2_town2": DayTwoTown2, "forest_room2d": ForestRoom2Done, "forest_room3": ForestRoom3, "forest_look": ForestLook, "forest_room3b": ForestRoom3b, "forest_gate": ForestGate, "forest_room3c": ForestRoom3c, "forest_room2b": ForestRoom2After, "result": ResultScene, "leaf_challenge": LeafChallenge, "end": End, "opening": OpeningScene, "boingburg": BoingburgScene, "title": TitleScene, "fileselect": FileSelect, "nameentry": NameEntry, "intro": Intro, "handoff": Handoff}[name](self)

    FADE_FRAMES = 16
    # the changes of screen that are fades to black on the DS (a new place / card / menu); the cuts inside one room (a recorded scene hands over to the live room and back) stay hard cuts
    FADE_INTO = frozenset({"tutorial", "intro_challenge", "leaf_challenge", "result", "garden_lose", "garden", "world_map", "chapter_card", "day2_house", "day2_town", "day2_town2", "day3_house",
                           "day3_town", "boingburg", "title", "fileselect", "nameentry", "forest_results", "forest_return", "forest_gameover", "day2_trip", "forest_trip2", "end", "opening", "intro", "garden_town"})
    _fade_out = None
    _fade_in = 0
    map_zoom = 0                                         # 0 = the whole level, 1 = zoomed in on Rocket (X / Y buttons)

    def run(self, max_frames=0, shot=None, script=None):
        clock = pygame.time.Clock()
        n = 0
        while True:
            pressed = set()
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    return None
                if ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_ESCAPE:
                        return None
                    pressed.add(ev.key)
            if script:
                pressed |= set(script.get(n, ()))
            if pygame.K_a in pressed:                            # keyboard A = the DS X button, S = Y: the minimap on the upper screen zooms in / out (the live minimap reads Game.map_zoom)
                self.map_zoom = 1
            if pygame.K_s in pressed:
                self.map_zoom = 0
            if self._fade_out is not None:                       # the old screen goes to black before the next one is built: nothing of it stays in memory
                self._fade_out[0] += 1
                if self._fade_out[0] >= self.FADE_FRAMES:
                    name = self._fade_out[1]
                    self._fade_out = None
                    self.top.fill((0, 0, 0)); self.bottom.fill((0, 0, 0))
                    self.scene = self._make(name)
                    self._fade_in = self.FADE_FRAMES
            else:
                self.scene.update(pressed)
                if self.scene.done:
                    if self.scene.done in ("leaf", "quit"):
                        return self.scene.done
                    if self.scene.done in self.FADE_INTO:
                        self._fade_out = [0, self.scene.done]
                    else:
                        self.scene = self._make(self.scene.done)
            if self.audio is not None:
                self.audio.tick()
            if self._fade_out is None:
                self.scene.draw(self.top, self.bottom)
            frame = pygame.Surface((SW, SH * 2))
            frame.blit(self.top, (0, 0)); frame.blit(self.bottom, (0, SH))
            k = None
            if self._fade_out is not None:
                k = self._fade_out[0] / self.FADE_FRAMES
            elif self._fade_in:
                k = self._fade_in / self.FADE_FRAMES
                self._fade_in -= 1
            if k:
                ov = pygame.Surface((SW, SH * 2)); ov.fill((0, 0, 0)); ov.set_alpha(int(255 * min(1.0, k)))
                frame.blit(ov, (0, 0))
            pygame.transform.scale(frame, self.screen.get_size(), self.screen)
            pygame.display.flip()
            clock.tick(DS_FPS)
            n += 1
            if max_frames and n >= max_frames:
                if shot:
                    pygame.image.save(self.screen, shot)
                return None


def play(rom):
    """python main.py game: opening -> title -> file select -> story crawl -> garden dialogue -> tutorial -> challenge intro -> the 60-second leaf challenge
    -> (cleared) Hooly's / Swotsy's reaction, or (time up) Hooly's complaint and another try."""
    from rspc.engine.assets import Assets
    pygame.init()
    assets = Assets(rom)
    frames = int(os.environ.get("RSPC_FRAMES", "0")) or None
    g = Game(assets, rom, start=os.environ.get("RSPC_SCENE", "opening"))
    g.run(max_frames=frames, shot=os.environ.get("RSPC_SHOT"))      # one window and one two-screen frame for the whole story, the leaf challenge included


class TitleScene(OpeningScene):
    """The title screen = the recorded power-on sequence from the fully built title on (OpeningScene with start=TITLE): the logo, the PRESS START letters, the crowd of monsters and the
    ones that fly across, all as the game's own OAM output (rspc/data/scenes/boot.json), looping where the recording repeats."""

    def __init__(self, game):
        super().__init__(game, start=OpeningScene.TITLE)



class LegacyGarden(Replay):
    """Palace garden before the leaf challenge: the scene replayed from the real game (Rocket, Bo, Hooly with the flute, Swotsy), dialogue from msgdata.bin[38]
    in the game's dialogue box. Z / Enter finishes typing, then turns the page. Message numbers are positions in that entry."""
    DATA_FILE = "garden.json"
    LOOP = True
    START = 0
    HIDE = {"main": (0, 1, 2, 3), "sub": (0, 1, 2, 3)}      # the game builds its garden map in VRAM at run time: the stage is drawn from the ROM's stage data instead
    TOP_BLANK = True
    SEQ = (2, 3, 4, 5, 6, 7)
    NEXT = "tutorial"
    CPF = 0.5

    def __init__(self, game, seq=None, next_scene=None):
        super().__init__(game)
        from rspc import cli
        from rspc.engine import text
        from rspc.engine.dialogue import DialogueBox
        self.box = DialogueBox(game.assets, game.rom)
        msgs = text.parse_script(cli._entries(game.rom, "msgdata.bin")[1][38], text.encode("Rocket"))
        self.msgs = [msgs[i] for i in (seq or self.SEQ)]
        if next_scene:
            self.NEXT = next_scene
        self.mi, self.pi = 0, 0
        self._page()
        st = next(x for x in game.assets.stage_table("versus") if x.id == 33)
        img, _col, _ld = game.assets.load_stage(st)
        self.stage = img if isinstance(img, pygame.Surface) else None
        if self.stage is None:
            from rspc.engine.assets import pil_to_surface
            self.stage = pil_to_surface(img)

    def backdrop(self, nm):
        return self.stage if nm == "main" else None

    def _lines(self):
        return self.msgs[self.mi]["pages"][self.pi]

    def _page(self):
        from rspc.engine.text import Typewriter
        self.tw = Typewriter([len(l) for l in self.msgs[self.mi]["pages"][self.pi]]) if self.mi < len(self.msgs) else None

    def key(self, pressed):
        if self.tw is None or not pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z}:
            return
        if not self.tw.done:
            return                                    # A while typing only speeds the typing up (Typewriter.step in update)
        self.pi += 1
        if self.pi >= len(self.msgs[self.mi]["pages"]):
            self.pi = 0
            self.mi += 1
            if self.mi >= len(self.msgs):
                self.done = self.NEXT
        self._page()

    def update(self, pressed):
        adv = bool(pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z})
        if self.tw is not None and not self.tw.done:
            self.tw.step(adv)
            adv = False
        Scene.update(self, pressed if not adv else pressed)
        self.f = (self.f + 1) % self.d["end"]
        if adv:
            self.key(pressed)

    def draw(self, top, bottom):
        super().draw(top, bottom)
        if self.TOP_BLANK:
            top.fill((0, 0, 0))
        if self.mi < len(self.msgs):
            self.box.draw(bottom, self.msgs[self.mi]["speaker"], self._lines(), self.tw.glyphs)


class Tutorial(Replay):
    """Hooly's lesson: the Elasto Blast explanation panel on the upper screen (replayed), the orange practice room below where the player steers the ported Rocket. START leaves for the challenge.
    The room's boundary is the screen edge."""
    DATA_FILE = "tutorial.json"
    LOOP = True
    START = 0
    HIDE = {"main": (2,)}
    SKIP_PACKS = ("sl_data.bin", "toy_setumei_1.bin", "toy_setumei_2.bin")      # the recorded Rocket, sign and text: the player's Rocket and the knockable props are drawn instead
    NEXT = "intro_challenge"

    def __init__(self, game):
        super().__init__(game)
        from rspc import cli
        from rspc.engine import text
        from rspc.engine.dialogue import DialogueBox
        from rspc.engine.player import Rocket
        self.box = DialogueBox(game.assets, game.rom, y0=2)      # Hooly's tutorial message sits at the top of the lower screen
        msgs = text.parse_script(cli._entries(game.rom, "msgdata.bin")[1][38], text.encode("Rocket"))
        self.msg = msgs[10]
        self.pi, self.talking = 0, True
        from rspc.engine.text import Typewriter
        self.tw = Typewriter([len(l) for l in self.msg["pages"][0]])
        from rspc.engine.oamreplay import OamReplay
        self.start_text = OamReplay(json.loads((DATA / "tutorial_start_text.json").read_text()), game.assets)       # "Press START to exit tutorial": the game's own objects on the upper screen (recorded OAM, 160-frame blink loop)
        self.rocket = Rocket(game.assets.sprite_sets("sl_data.bin"), (203.0, 160.0))
        self.keys = None
        # The sign ("Try controlling your slime!") and the "See upper screen" text are actors Rocket can hit with an Elasto Blast. Measured on the real room (actor table at 0x02143b20, slots 48
        # and 49): the hit box is the actor class's half sizes (+0x28/+0x2a of its class record: 56 x 28 and 60 x 19) plus Rocket's 8; on contact the prop takes Rocket's velocity >> 2 (8.8 px
        # -> 2.2) and its counter (+0xc4) is set to 119; it moves at that velocity while the counter is above 36, then at half of it minus 26/256 per axis, and stops at 0; the room edge reflects
        # a component (x 8..248, y 2..178).
        from rspc.engine.effects import Stars
        self.stars = Stars(game.rom)
        self.props = []
        for rec in self.d["sprites"]["0"]:
            if self.d["packs"][rec[1]] in ("toy_setumei_1.bin", "toy_setumei_2.bin"):
                half = (56, 28) if self.d["packs"][rec[1]] == "toy_setumei_1.bin" else (60, 19)
                self.props.append(dict(rec=rec, x=float(rec[4]), y=float(rec[5]), z=0.0, vx=0.0, vy=0.0, half=half))
        self._setup_props()

    PROP_X, PROP_Y = (8.0, 248.0), (2.0, 178.0)
    PROP_GRAVITY, PROP_KNOCK_SPEED = 28, 5              # measured on the real signs (slots 48 / 49, types 75 / 76): z 769, 1509, ... (vz 0x300 less 28 a frame), 1.25 px/frame along the dash

    def _setup_props(self):
        """The two signs are grabbable objects like Stony (carry.py): the dash knocks them up and away (state 128), Rocket catches them in the air, carries them over his head and throws them with B."""
        from rspc.engine import carry
        self.carrier = carry.Carrier(box_z=6)
        self.lock = 0
        self.nokeys = _NoKeys()
        for p in self.props:
            p["c"] = carry.Carryable(int(p["x"] * 256), int(p["y"] * 256), 0, g=self.PROP_GRAVITY, direction=0)
        self.rocket.on_throw = self._on_throw

    def _on_throw(self):
        if self.carrier.held and not self.lock:
            self.carrier.held[0].throw(self.carrier)
            self.lock = 21                                # Rocket's throwing pose lasts about 21 frames

    def _blocked(self, x, y):
        """The room edge (x 8..248, y 2..178) turns a flying sign round."""
        return not (self.PROP_X[0] <= x / 256.0 <= self.PROP_X[1] and self.PROP_Y[0] <= y / 256.0 <= self.PROP_Y[1])

    def _props_step(self):
        from rspc.engine import carry
        r = self.rocket
        self.stars.step()
        c = self.carrier
        c.x, c.y, c.z = int(r.x * 256), int(r.y * 256), int(r.z)
        c.vx, c.vy, c.dir = int(r.vx * 256), int(r.vy * 256), r.dir
        dashing = r.state == "launch" and r.dash and r.dash["mode"] in ("burst", "fly", "slow") and not r.dash.get("freeze", 0)
        for p in self.props:
            o = p["c"]
            hw, hh = p["half"]
            if dashing and o.state == carry.IDLE and abs(r.x - p["x"]) <= hw + 8 and abs(r.y - p["y"]) <= hh + 8:
                o.knock(r.dir, self.PROP_KNOCK_SPEED)
                o.z = max(o.z, 1)                         # measured: a knocked sign is at z 1 + 0x300 after its first step (769)
                o.step(self._blocked)                     # it takes one normal step at once ...
                o.freeze = 10                             # ... and is held like Rocket for 10 frames (hit-stop, both measured)
                p["skip"] = True
                r.hit_stop()
                self.stars.spawn((r.x + p["x"]) / 2, (r.y + p["y"]) / 2)
        if r.state in ("idle", "walk") and not self.lock:
            if carry.try_catch(c, [p["c"] for p in self.props], rocket_z=int(r.z)):
                self.lock = 16
        for p in self.props:
            if p.pop("skip", False):
                pass
            elif p["c"].state != carry.CARRIED or p["c"].carrier is not c:
                p["c"].step(self._blocked)
            else:
                p["c"].step()
            p["x"], p["y"], p["z"] = p["c"].x / 256.0, p["c"].y / 256.0, p["c"].z / 256.0
            flying = p["c"].state in (carry.KNOCKED, carry.THROWN)
            p["vx"], p["vy"] = (p["c"].vx / 256.0, p["c"].vy / 256.0) if flying else (0.0, 0.0)
        if self.lock:
            self.lock -= 1

    @staticmethod
    def solid(x, y):
        return not (6 <= x < 250 and 10 <= y < 186)

    def key(self, pressed):
        if self.talking:
            if pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z} and self.tw.done:
                from rspc.engine.text import Typewriter
                self.pi += 1
                if self.pi >= len(self.msg["pages"]):
                    self.talking = False
                else:
                    self.tw = Typewriter([len(l) for l in self.msg["pages"][self.pi]])
        elif pygame.K_RETURN in pressed:
            self.done = self.NEXT

    def update(self, pressed):
        if self.talking:
            if not self.tw.done:
                self.tw.step(bool(pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z}))
                pressed = pressed - {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z}
        else:
            keys = self.keys if self.keys is not None else pygame.key.get_pressed()
            self.rocket.update(1 / 60, self.nokeys if self.lock else keys, self.solid)
            self._props_step()
        Scene.update(self, pressed)
        self.f = (self.f + 1) % self.d["end"]
        self.key(pressed)

    def draw(self, top, bottom):
        super().draw(top, bottom)
        from rspc.engine import carry

        now = {r[1]: r for r in self.records(min(self.f, self.d["end"] - 1))}        # the signs animate in the recording (frame 0 / 1 every ~16-32 frames: the text bobs, the arrows move)

        def draw_prop(p):
            rec = p["rec"]
            cur = now.get(rec[1], rec)
            im = self._sprite("main", rec[1], rec[2], cur[3], None if ((rec[6] >> 2) & 31) == 16 else (rec[6] >> 2) & 31)
            if im:
                bottom.blit(im[0], (int(p["x"]) + im[1], int(p["y"] - p["z"]) + im[2]))
        for p in self.props:
            if p["c"].state != carry.CARRIED:
                draw_prop(p)
        self.rocket.draw(bottom, (0, 0))
        for p in self.props:
            if p["c"].state == carry.CARRIED:
                draw_prop(p)                               # carried: over Rocket's head
        self.stars.draw(bottom)
        if self.talking:
            top.fill((0, 0, 0))                          # the explanation panel appears when the message is closed
            self.box.draw(bottom, "", self.msg["pages"][self.pi], self.tw.glyphs)
        else:
            top.blit(self.start_text.frame(self.f % self.start_text.end, 1), (0, 0))


class ChallengeIntro(Scene):
    """From START in the tutorial to the first leaf: the arena fades in, the Stretch'n'Shoot Sweepstakes banner, the 'Beat Hooly's record of 60 seconds!' card and the 3-2-1 countdown.
    Objects replayed from rspc/data/scenes/challenge_intro.json (tools/emu_record_oam.py: where each object's tiles came from in the ROM), the card is BG2 rebuilt from a load plan, the
    upper screen keeps the Elasto Blast panel."""
    CARD = (270, 560)

    def __init__(self, game):
        super().__init__(game)
        from rspc.engine.oamreplay import OamReplay
        d = json.loads((DATA / "challenge_intro.json").read_text())
        self.oam = OamReplay(d["oam"], game.assets)
        self.end = d["oam"]["end"]
        a = game.assets
        self.top_scr = ds2d.Screen(ds2d.vram_from_plan(d["tut"]["bg"]["sub"], a, 0x20000), ds2d.palette(d["tut"]["pal"]["sub"], a), d["tut"]["regs"]["sub"])
        self.card_scr = ds2d.Screen(ds2d.vram_from_plan(d["card"]["bg"]["main"], a, 0x80000), ds2d.palette(d["card"]["pal"]["main"], a), d["card"]["regs"]["main"])
        st = next(x for x in a.stage_table("versus") if x.id == 33)
        img, _col, _ld = a.load_stage(st)
        if not isinstance(img, pygame.Surface):
            from rspc.engine.assets import pil_to_surface
            img = pil_to_surface(img)
        self.stage = img
        from rspc import cli
        from rspc.engine import text
        self.count = OamReplay(json.loads((DATA / "countdown.json").read_text()), game.assets)

    COUNTDOWN = 596          # intro frame at which the 3 appears (the game's own OBJ output for 3, 2, 1 and START!: rspc/data/scenes/countdown.json, bitmap tiles in efc_data.bin)

    def update(self, pressed):
        super().update(pressed)
        if self.frame >= self.COUNTDOWN + self.count.end or pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z}:
            self.done = "leaf_challenge"

    def draw(self, top, bottom):
        f = min(self.frame, self.end - 1)
        self.top_scr.draw(top, hide=(2, 3))
        top.blit(self.oam.frame(f, 1), (0, 0))
        bottom.blit(self.stage, (0, 0))
        if self.CARD[0] <= f <= self.CARD[1]:
            self.card_scr.draw(bottom, hide=(0, 1, 3), clear=False)
        bottom.blit(self.oam.frame(f, 0), (0, 0))
        c = self.frame - self.COUNTDOWN
        if 0 <= c < self.count.end:
            bottom.blit(self.count.frame(c, 0), (0, 0))


class LeafChallenge(Scene):
    """Hooly's 60-second leaf challenge (versus stage 33) inside the same two-screen window as the rest of the story: the upper screen keeps the Elasto Blast panel, the lower one is the arena with the
    recorded HUD objects (Hooly's record 60"00 and the running time, rspc/data/scenes/challenge_hud.json). It continues straight from the countdown - same arena, same Rocket - so nothing is torn down
    or re-opened between the two. Cleared: the CLEAN SWEEP banner (CLEAN_SWEEP_FRAMES), then the record cards (ResultScene). Time up (3600 frames): Hooly's complaint (garden_lose)."""
    START = (64.0, 56.0)
    STAGE = 33
    TIME_LIMIT = 3600
    CLEAN_SWEEP_FRAMES = 210                     # the banner stays up this long before the result cards (measured in the emulator)

    def __init__(self, game):
        super().__init__(game)
        from rspc.engine.leaves import LeafField, FxRenderer
        from rspc.engine.oamreplay import OamReplay
        from rspc.engine.player import Rocket
        from rspc.rom import palettes
        a = game.assets
        d = json.loads((DATA / "challenge_intro.json").read_text())
        self.top_scr = ds2d.Screen(ds2d.vram_from_plan(d["tut"]["bg"]["sub"], a, 0x20000), ds2d.palette(d["tut"]["pal"]["sub"], a), d["tut"]["regs"]["sub"])
        self.top_obj = OamReplay(d["oam"], a).frame(d["oam"]["end"] - 1, 1)             # the two objects the panel keeps once the intro is over
        self.st = next(x for x in a.stage_table("versus") if x.id == self.STAGE)
        surf, self.col, self.ld = a.load_stage(self.st)
        self.field = LeafField.from_loaded(self.ld, self.st)
        fx_sets = a.sprite_sets("efc_data.bin")
        self.field.attach_fx(fx_sets)
        pal12 = palettes.rom_defaults().get(12)
        self.fx = FxRenderer(fx_sets, pal12) if pal12 else None
        self.rocket = Rocket(a.sprite_sets("sl_data.bin"), self.START)
        self.hud = OamReplay(json.loads((DATA / "challenge_hud.json").read_text()), a)
        from rspc.engine.app import clean_sweep_banner
        self.banner = clean_sweep_banner(a)
        self.stage = surf if isinstance(surf, pygame.Surface) else __import__("rspc.engine.assets", fromlist=["pil_to_surface"]).pil_to_surface(surf)
        self.keys = None
        self.frames, self.started, self.cleared, self.after = 0, True, False, 0
        self.dirty = False

    def update(self, pressed):
        from rspc.engine.assets import pil_to_surface
        super().update(pressed)
        keys = self.keys if self.keys is not None else pygame.key.get_pressed()
        r = self.rocket
        r.update(1 / 60, keys, self.col.solid if self.col else None)
        if not self.cleared:
            self.frames += 1
        dsh = r.dash
        if self.field.step(r.x, r.y, r.state, (dsh["dx"], dsh["dy"]) if dsh else None,
                           flying=bool(dsh) and dsh["mode"] in ("fly", "slow") and r.state == "launch"):
            self.dirty = True
        if self.field.dirty:
            self.field.dirty.clear()
            self.dirty = True
        if self.dirty:
            self.stage = pil_to_surface(self.field.composite(self.ld, self.st))
            self.dirty = False
        if not self.cleared and self.field.swept():
            self.cleared = True
            self.game.clear_frames = self.frames
        if self.cleared:
            self.after += 1
            if self.after > self.CLEAN_SWEEP_FRAMES:
                self.done = "result"
        elif self.frames >= self.TIME_LIMIT:
            self.done = "garden_lose"                    # Hooly's 60 seconds are up

    def draw(self, top, bottom):
        self.top_scr.draw(top, hide=(2, 3))
        top.blit(self.top_obj, (0, 0))
        bottom.blit(self.stage, (0, 0))
        if self.fx:
            self.fx.draw(bottom, self.field.particles, (0, 0), layer="low")         # landed leaves: behind Rocket
        self.rocket.draw(bottom, (0, 0))
        if self.fx:
            self.fx.draw(bottom, self.field.particles, (0, 0), layer="high")        # leaves above 16 px and the dust
        bottom.blit(self.hud.frame(67 + min(self.frames, self.TIME_LIMIT), 0), (0, 0))
        if self.cleared:
            bottom.blit(self.banner, (0, 0))


class ResultScene(Scene):
    """Cleared challenge, after the CLEAN SWEEP banner (drawn by the leaf room): the record card (Hooly's 60"00 against your time), then 'Hooly's record is history!', then a fade.
    Both cards are BG tile layouts rebuilt from the ROM (rspc/data/scenes/challenge_win.json: load plans + the tile-map layout numbers of two states of a real win, tools/vram_plan.py).
    The time plates are made the way the game makes them: BG2 map entries pointing at the pre-rendered digit tiles of the card sheet (win_data.bin entry 72: digit d is tile 982 + d on
    top of tile 1014 + d, the " mark 732 over 545), laid out in the plate cells (tile columns 13-17, rows 9-10 and 15-16).
    Timeline measured in the emulator (frames after the banner): card 1 for 320, card 2 for 310, fade-out 40."""
    CARD1, CARD2, FADE = 320, 310, 40
    PLATE_ROWS = (9, 15)
    DIGIT_TOP, DIGIT_BOTTOM, QUOTE_TOP, QUOTE_BOTTOM = 982, 1014, 732, 545
    CELLS = (13, 14, 15, 16, 17)
    MAP_BASE = 0x3000                                   # BG2's map (screen block 6)

    def __init__(self, game, frames=None):
        super().__init__(game)
        if frames is None:
            frames = getattr(game, "clear_frames", 2129)             # the time of the clear the challenge scene left on the game
        a = game.assets
        d = json.loads((DATA / "challenge_win.json").read_text())
        mk = lambda c: ds2d.Screen(ds2d.vram_from_plan(c["bg"]["main"], a, 0x80000, c.get("lits", {}).get("main", ())), ds2d.palette(c["pal"]["main"], a), c["regs"]["main"])
        self.top_scr = ds2d.Screen(ds2d.vram_from_plan(d["tut"]["bg"]["sub"], a, 0x20000), ds2d.palette(d["tut"]["pal"]["sub"], a), d["tut"]["regs"]["sub"])
        self.cards = (mk(d["record"]), mk(d["history"]))
        for row, label in zip(self.PLATE_ROWS, (format_time(3600), format_time(frames))):
            self._plate(self.cards[0], row, label)

    def _plate(self, scr, row, label):
        """Write the time (like '35"48') into the plate's map cells of a card screen."""
        vram = scr.vram
        chars = [c for c in label if c.isdigit() or c == '"']
        for tx, ch in zip(self.CELLS, chars):
            for dy, tn in ((0, self.QUOTE_TOP if ch == '"' else self.DIGIT_TOP + int(ch)), (1, self.QUOTE_BOTTOM if ch == '"' else self.DIGIT_BOTTOM + int(ch))):
                o = self.MAP_BASE + ((row + dy) * 32 + tx) * 2
                e = vram[o] | vram[o + 1] << 8
                e = (e & 0xFC00) | tn
                vram[o], vram[o + 1] = e & 255, e >> 8
        scr.invalidate()

    def update(self, pressed):
        super().update(pressed)
        if self.frame >= self.CARD1 + self.CARD2 + self.FADE or (pressed & {pygame.K_RETURN, pygame.K_SPACE} and self.frame > 60):
            self.done = "garden_after"

    def draw(self, top, bottom):
        self.top_scr.draw(top, hide=(2, 3))
        self.cards[0 if self.frame < self.CARD1 else 1].draw(bottom)
        fade = self.frame - (self.CARD1 + self.CARD2)
        if fade > 0:
            ov = pygame.Surface((SW, SH)); ov.set_alpha(min(255, int(255 * fade / self.FADE)))
            bottom.blit(ov, (0, 0)); top.blit(ov, (0, 0))


def format_time(frames):
    """Frames at 60 Hz -> the game's record text: seconds, the " mark, hundredths (35"48)."""
    cs = frames * 100 // 60
    return '%d"%02d' % (cs // 100, cs % 100)


class GardenAfter(StoryScene):
    """After a cleared challenge: the garden fades in and Hooly, Swotsy and Bo talk about the record and the Warrior Flute, Big Daddy comes and is fooled by Bo's "bat" (messages 12-30, then the camera pans to Rocket, where the player gets control), replayed from the real game on versus stage 1
    (rspc/data/scenes/garden_win.json: recorded from a real clean sweep, A pressed whenever a page was typed). Hooly's and the shout's box is at the top, Swotsy's and Bo's at the bottom."""
    DATA_FILE = "garden_win.json"
    NEXT = "garden_free"
    LAST = 5888                                      # the last page's box has closed (A at 5879 + 7): the real game leaves Rocket where he stands - the recording goes on to walk him down and pan the camera, which the free-walk scene must not repeat


class GardenFree(Scene):
    """The palace garden after the cut scene: the player walks Rocket (flat as he is now) round the garden; Hooly, Swotsy and Bo stand where the scene left them.
    The rules are the game's scene director for this room (ARM9 0x0209de08, the branch for room 1 of the chapter flags 0xcb/0xcc):
      * a frame counter (0x0213afb8) runs; at 1200 frames the script at offset 0xdc8 starts: message 39 ("You shouldn't hang around here any longer ...");
      * Rocket's position in x 256..320, y 232..240 (the palace door) starts the script at 0xd8a: message 38 ("You don't seem to be the right shape ..."), then Rocket is walked 32 px back;
      * Rocket's position in x 224..352, y 368..416 (the way out to the south) starts the script at 0xb03 (GardenTown: messages 31-37).
    Rocket's speed (1.5 px/frame, x0.8 on diagonals), the camera (Rocket centred, kept inside the room) and the solid actors (the three standing at 540,256 / 528,292 / 560,292) as measured on the real game;
    the walls are the room's terrain plane (bit 3). The figures are the recorded OBJ output of the last frame of the cut scene (garden_win.json), Rocket's own pieces moved with him."""
    DATA_FILE = "garden_win.json"
    LOOP, REF_CAM = (5849, 5872), (392, 176)         # the figures idle while the last page waits for A (frames before the camera pan starts at 5872); Rocket stays where the cut scene left him
    NEXT = "garden_town"
    ZONE_TOWN, ZONE_DOOR, IDLE = (224, 352, 368, 416), (256, 320, 232, 240), 1200
    NPCS = ((540, 256, 8, 10), (528, 292, 8, 8), (560, 292, 8, 8))
    MARGIN = (8, 3, 11)                               # left/right, up, down reach of Rocket's terrain probes
    SPEED = 1.5
    HOP_FRAMES = 22                                    # a bounce lasts 21 frames (z 385 .. 81 then 0) and starts again at once while a key is held
    HOP_Z0, HOP_VZ0, HOP_G = 385, 344, 40              # measured on the real game: z (1/256 px) of the first frame, its rise, the loss per frame

    @classmethod
    def hop_z(cls, n):
        """Rocket's height (1/256 px) on frame n (1..21) of a bounce, as the actor's +0x14 reads in the real game."""
        z = cls.HOP_Z0
        for k in range(1, n):
            z += cls.HOP_VZ0 - cls.HOP_G * (k - 1)
        return max(z, 0) if n < cls.HOP_FRAMES - 1 else 0

    def __init__(self, game):
        super().__init__(game)
        from rspc import cli
        from rspc.engine import text
        from rspc.engine.dialogue import DialogueBox
        from rspc.engine.oamreplay import OamReplay
        d = json.loads((DATA / self.DATA_FILE).read_text())
        st = next(s for s in game.assets.stage_table("versus") if s.id == 1)
        self.stage = patched_stage(game.assets, st, d["tiles"])
        self.anim = flower_stages(game.assets, st, d["tiles"])
        self.n = 0
        self.col = game.assets.load_stage(st)[1]
        self.size = self.stage.get_size()
        def src(e):
            return tuple(d["srcs"][e[3]][:3]) if e[3] is not None else None

        def split(f):
            """(figures without Rocket, Rocket's body, Rocket's shadow) of recorded frame f, each as the pieces of a one-frame replay."""
            row = d["oam"][f][0]
            body = [e for e in row[0] if src(e) and src(e)[0] == "sl_data.bin"]          # Rocket's own pieces
            bx = sum(e[1] & 511 for e in body) / len(body) + 16
            by = sum(e[0] & 255 for e in body) / len(body)
            shadows = [e for e in row[0] if src(e) == ("ds_data.bin", 1, 32)]
            mine = min(shadows, key=lambda e: abs((e[1] & 511) + 4 - bx) + abs((e[0] & 255) - by))   # the shadow nearest to him is his
            out = []
            for keep in (lambda e: e is not mine and not any(e is q for q in body), lambda e: any(e is q for q in body), lambda e: e is mine):
                dd = dict(d, oam=[[[[e for e in row[0] if keep(e)], row[1], row[2]], [[], {}, row[2]]]], end=1)
                out.append(OamReplay(dd, game.assets).by_priority(0, 0))
            return out, bx, by

        f0, f1 = self.LOOP
        self.npc_frames = [split(f)[0][0] for f in range(f0, f1)]                      # Hooly, Swotsy and Bo keep animating
        (_npc, body, shadow), bx, by = split(f1 - 1)
        self.layers = {"npc": self.npc_frames[-1], "rocket": body, "shadow": shadow}
        self.REF_POS = (self.REF_CAM[0] + bx - 3.0, self.REF_CAM[1] + by + 12.0)       # where the cut scene left Rocket (same mapping as the old end-of-scene frame: 547,320 -> 544,332)
        self.cam = [float(self.REF_CAM[0]), float(self.REF_CAM[1])]
        raw = cli._entries(game.rom, "msgdata.bin")[1][38]
        self.msgs = text.parse_script(raw[4:], text.encode("Rocket"))
        self.box = DialogueBox(game.assets, game.rom, y0=2)
        self.box.TAG_MODE = 2
        self.x, self.y = self.REF_POS
        self.t = 0
        self.msg = None                                # (message number, typewriter)
        self.walk_back = 0
        self.face = 1
        self.hop = 0                                   # frame of Rocket's walking bounce (0 = on the ground)

    # -- the room -------------------------------------------------------------------------------------------
    def _free(self, x, y):
        lr, up, dn = self.MARGIN
        if any(self.col.solid(x + dx, y + dy) for dx in (-lr, lr) for dy in (-up, dn)):
            return False
        return not any(abs(x - nx) < 8 + hw and abs(y - ny) < hh + 4 for nx, ny, hw, hh in self.NPCS)

    def _target(self):
        return (min(max(int(self.x) - 128, 0), 415), min(max(int(self.y) - 96, 0), 224))

    def camera(self):
        return int(self.cam[0]), int(self.cam[1])

    def _start(self, number):
        from rspc.engine.text import Typewriter
        self.msg = (number, Typewriter([len(l) for l in self.msgs[number]["pages"][0]]))

    def update(self, pressed):
        super().update(pressed)
        self.n += 1
        tx, ty = self._target()
        for i, t in enumerate((tx, ty)):                 # the game's camera follows Rocket at a pan of 1.5 px a frame after the scene
            self.cam[i] += max(-1.5, min(1.5, t - self.cam[i]))
        adv = bool(pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z})
        if self.msg is not None:
            number, tw = self.msg
            if not tw.done:
                tw.step(adv)
            elif adv:
                self.msg = None
                self.hop = 0
                if number == 38:
                    self.walk_back = 32                      # the script's next command walks Rocket 32 px south
                elif number == 39:
                    self.t = 0                               # the counter restarts: the message comes again after 1200 more frames
            return
        if self.walk_back:
            self.y += 1.0
            self.walk_back -= 1
            return
        self.t += 1
        if self.t == self.IDLE:
            self._start(39)
            return
        keys = pygame.key.get_pressed()
        ix = (1 if keys[pygame.K_RIGHT] else 0) - (1 if keys[pygame.K_LEFT] else 0)
        iy = (1 if keys[pygame.K_DOWN] else 0) - (1 if keys[pygame.K_UP] else 0)
        k = int(self.SPEED * 256 * 0.8) / 256.0 if ix and iy else self.SPEED          # 24.8 fixed point: 307 / 256 on diagonals
        if self.hop == 0:
            self.hop = 1 if (ix or iy) else 0
        else:
            self.hop += 1
            if self.hop == self.HOP_FRAMES:
                self.hop = 1 if (ix or iy) else 0
        if ix:
            self.face = ix
        nx, ny = actor_move.move_by(self.x, self.y, ix * k, iy * k, lambda px, py: self.col.blocked(px, py, 0, False))   # the game's own actor move (diagonals cancelled whole, corner slip)
        if not any(abs(nx - sx) < 8 + hw and abs(ny - sy) < hh + 4 for sx, sy, hw, hh in self.NPCS):
            self.x, self.y = nx, ny
        x0, x1, y0, y1 = self.ZONE_DOOR
        if x0 <= self.x < x1 and y0 <= self.y < y1:
            self._start(38)
            return
        x0, x1, y0, y1 = self.ZONE_TOWN
        if x0 <= self.x < x1 and y0 <= self.y < y1:
            self.done = self.NEXT

    def draw(self, top, bottom):
        top.fill((0, 0, 0))
        cx, cy = self.camera()
        bottom.blit(self.anim[flower_frame(self.n)], (0, 0), pygame.Rect(cx, cy, 256, 192))
        ox, oy = self.REF_CAM[0] - cx, self.REF_CAM[1] - cy
        lift = self.hop_z(self.hop) // 256 if self.hop else 0
        rx, ry = ox + int(self.x - self.REF_POS[0]), oy + int(self.y - self.REF_POS[1])
        layers = dict(self.layers, npc=self.npc_frames[self.n % len(self.npc_frames)])
        for nm, (dx, dy) in (("npc", (ox, oy)), ("shadow", (rx, ry)), ("rocket", (rx, ry - lift))):
            for p, im in sorted(layers[nm].items(), reverse=True):
                bottom.blit(im, (dx, dy))
        if self.msg is not None:
            number, tw = self.msg
            m = self.msgs[number]
            self.box.scr.regs["vofs2"] = 512 - 2
            self.box.draw(bottom, m["speaker"], m["pages"][0], tw.glyphs)


class GardenTown(StoryScene):
    """Rocket reaches the way out: Hooly, Swotsy, Bo and Big Daddy feel the earthquake and go to see what happens in town (script 0xb03 of ppt_data.bin[6], messages 31-37; recorded from the
    real game, rspc/data/scenes/garden_town.json, including the camera shake). The script's last command is at frame 2221."""
    DATA_FILE = "garden_town.json"
    NEXT = "town_attack"


class TownAttack(StoryScene):
    """Rocket leaves the garden by the road and arrives in Boingburg - the attacked one (versus stage 4; the room changes ~30 frames after he walks past y 391): the Platypunks have taken the square, Big Daddy
    stands up to them (messages 40-48, scripts 0xe03 which sets the scene up and 0x105d from ppt_data.bin[6]; recorded from the real game, rspc/data/scenes/town_attack.json: the camera follows the
    cut scene's own moves, the map entries the game changed are listed per layer). Ends where the Platypunks' flash starts (frame 2884: the tank arrives; not ported yet)."""
    DATA_FILE = "town_attack.json"
    NEXT = "town_tank"


class TownAttack2(StoryScene):
    """Back in the square after the shelling: Big Daddy cannot let Boingburg fall (messages 49-51, frames 3776-4890 of the attack; the camera swings back from the right to the square)."""
    DATA_FILE = "town_attack2.json"
    NEXT = "town_script2"


class TownScript2(StoryScene):
    """The Platypunks carry Hooly and Bo off at the castle gate; Carlo the Claw's gang finds Rocket's "slime" and sends it flying (messages 52-62; the second script of the attack, from frame 4946;
    recorded from the real game, rspc/data/scenes/town_script2.json). Ends where the picture fades out for the closing card."""
    DATA_FILE = "town_script2.json"
    NEXT = "chapter_card"


class ChapterCard(Intro):
    """The chapter's closing card (message 63: the town attacked, the slimes snatched up, Rocket thrown all the way to Forewood Forest): the same text crawl as the story's opening."""
    MESSAGE = 63
    NEXT = "world_map"


class WorldMap(CinematicScene):
    """After the card: the map of the island with Rocket's landing place (both screens), then black until Forewood Forest's level starts (recorded from the real game, world_map.json, frames 528-848 of
    the recording, which began mid-card). The chapter ends here; the forest is the next chapter's first level."""
    DATA_FILE = "world_map.json"
    NEXT = "forest_intro"
    START = 528
    LAST = 848


class ForestResultsEnd(CinematicScene):
    pass


class ForestResults(CinematicScene):
    """The trip ends after Mother Glooperior's rescue: the Results board ("Slimes Saved 3, Slimes Left 14, Slimes in Town 3") over the scrolling rails, then the items / monsters collected panel
    and the night card ("After arriving home, exhausted from your hard day's slurp, you go straight to bed."), recorded from the real game (forest_results.json, both screens built by the game's own
    tile writes; A pressed at the pages the game waits on). In the real game the card stays up here: the next day (the town) is the next part of the game."""
    DATA_FILE = "forest_results.json"
    NEXT = "day2_house"
    START = 30                                       # the first frames still show the last page of the scene


class ForestReturn(CinematicScene):
    """The end of the second trip, recorded from the real game (forest_return.json, 1700 frames): Rocket carries Baron Blubba into the entrance (x < 158, script 0x4df), "Return to town?" (msgdata.bin[7]
    message 32, Yes picked), the Results board and the night card. Only the Yes branch is replayed; the real game also lets you answer No and walks Rocket back 32 px."""
    DATA_FILE = "forest_return.json"
    NEXT = "day3_house"
    START = 0


class ForestIntro(StoryScene):
    END_DIR = 2                                      # Rocket faces right at the end of the script (read from the real game)
    """Forewood Forest, level 1: Rocket lands, the Warrior Flute pops out of his mouth and is broken, "some of the gang are nearby" (messages 0-2 of msgdata.bin[53]; versus stage 64; the upper screen
    is the game's level HUD, built by its own tile writes). Recorded from the real game (forest_intro.json); the script ends at frame 954 and the player gets control."""
    DATA_FILE = "forest_intro.json"
    MSG_ENTRY = 53
    NEXT = "forest_play"


class ForestBox(StoryScene):
    END_DIR = 2                                      # Rocket faces right at the end of the script (read from the real game)
    """Rocket walks into the clearing: a voice from the orange box (Swotsy shut in it, messages 4-5 of msgdata.bin[53], script 0x1ff of ppt_data.bin[12]; started when Rocket's x reaches 496,
    director 0x0209c32c, flag 0x119). Recorded from the real game (forest_box.json): the camera swings to the box. The text scrolls line by line (0xf6 0xf5), see text.Page."""
    DATA_FILE = "forest_box.json"
    MSG_ENTRY = 53
    NEXT = "forest_play2"


class ForestBox2(StoryScene):
    END_DIR = 2                                      # Rocket faces right at the end of the script (read from the real game)
    """The Elasto Blast breaks the box: Swotsy flutters out, thanks Rocket and asks to be carried back to town (message 9, script 0x2bf; forest_box2.json recorded from the real game)."""
    DATA_FILE = "forest_box2.json"
    MSG_ENTRY = 53
    NEXT = "forest_carry"


class ForestPlay(Scene):
    """Forewood Forest with Rocket under the player's control (versus stage 64, 1152 x 256 px). Terrain: plane 0 bit 3; Rocket's start (283, 144) and the camera rule (Rocket centred, kept inside the room)
    as read from the real game when the script ended; the upper screen shows the level HUD as it was then (the minimap is not live yet). The level director (ARM9 0x0209c044, room 0x40) is ported
    as far as the first events: x 496..544 (flag 0x119 clear) starts the box scene, and while Swotsy is shut in the box (the orange chest at 584,144, actor type 9, half sizes 20 x 16) an Elasto
    Blast that reaches it (|dx| <= 44, |dy| <= 40 while dashing) breaks it open. The chest is the recorded OBJ output of the end of the box scene (forest_box.json), without Rocket's pieces."""
    START = (283.25, 144.0)
    PHASE = 1                                        # 1: before the box scene, 2: after it (the box can be hit)
    NEXT = "forest_box"
    TRIGGER = (496.0, 544.0, 0.0, 224.0)             # director 0x0209c32c..: x 0x1f000..0x22000, y 0..0xe000
    REF_FRAME, REF_CAM, REF_POS = 1405, (368, 48), (496.0, 144.0)
    BOX = (584.0, 144.0, 20.0, 16.0)

    def __init__(self, game):
        super().__init__(game)
        from rspc.engine.player import Rocket
        from rspc.engine.oamreplay import OamReplay
        st = next(s for s in game.assets.stage_table("versus") if s.id == 64)
        self.stage, self.col, _ld = game.assets.load_stage(st)
        self.size = self.stage.get_size()
        self.rocket = Rocket(game.assets.sprite_sets("sl_data.bin"), self.START)
        self.rocket.post_step = self.track_layer(self.col)
        self.keys = None
        intro = json.loads((DATA / ForestIntro.DATA_FILE).read_text())
        cls = type("Hud", (CinematicScene,), dict(PRELOADED=intro))
        self.hud = cls(game, start=0)
        self.hud.fade = 0
        self.hud.f = intro["last"] + 1
        self._hud_img = None
        box = json.loads((DATA / "forest_box.json").read_text())
        row = box["oam"][self.REF_FRAME][0]
        keep = [e for e in row[0] if e[3] is not None and box["srcs"][e[3]][0] != "sl_data.bin"]
        dd = dict(box, oam=[[[keep, row[1], row[2]], [[], {}, row[2]]]], end=1)
        self.chest = OamReplay(dd, game.assets).by_priority(0, 0)           # the box, as seen from REF_CAM
        self.hit = False

    WALK_BOX = (-8.0, 8.0, -3.0, 11.0)                              # the forest rooms were fitted with this box (tests/test_text.py ForestLayerTests); the garden measured (-7.625, 7.625, -2, 12)

    def probe(self, x, y):
        """The game's tile test of one terrain probe (pixel x, y) for Rocket's layer and height."""
        r = self.rocket
        return self.col.blocked(x, y, r.layer, r.z >= 0x800)       # +0x14 >= 8 px: the airborne branch of the tile test

    def solid(self, x, y):
        return any(self.probe(x + dx, y + dy) for dx in (-8, 8) for dy in (-3, 11))      # dash / jump probes as measured in the garden (the walk uses rspc.engine.actor_move on probe())

    @staticmethod
    def track_layer(col):
        """Post-step hook: the terrain codes 0x23 / 0x24 of plane 1 under the actor put it on layer 1 / 0 (ARM9 0x020327e0)."""
        def hook(r):
            lay = terrain.effect(col.layer_code(r.x, r.y)).get("layer")
            if lay is not None:
                r.layer = lay
        return hook

    def camera(self):
        w, h = self.size
        return min(max(int(self.rocket.x) - 128, 0), w - 256), min(max(int(self.rocket.y) - 96, 0), h - 192)

    def update(self, pressed):
        super().update(pressed)
        keys = self.keys if self.keys is not None else pygame.key.get_pressed()
        r = self.rocket
        r.update(1 / 60, keys, self.solid)
        x0, x1, y0, y1 = self.TRIGGER
        if self.PHASE == 1 and x0 <= r.x < x1 and y0 <= r.y < y1:
            self.done = self.NEXT
        elif self.PHASE == 2:
            bx, by, hw, hh = self.BOX
            dashing = r.state == "launch" and r.dash and r.dash["mode"] in ("burst", "fly", "slow") and not r.dash.get("freeze", 0)
            if dashing and abs(r.x - bx) <= hw + 24 and abs(r.y - by) <= hh + 24:
                self.done = "forest_box2"

    def draw(self, top, bottom):
        if self._hud_img is None:
            self.hud.draw(top, pygame.Surface((SW, SH)))
            self._hud_img = top.copy()
        top.blit(self._hud_img, (0, 0))
        cx, cy = self.camera()
        bottom.blit(self.stage, (0, 0), pygame.Rect(cx, cy, 256, 192))
        for p, im in sorted(self.chest.items(), reverse=True):
            bottom.blit(im, (self.REF_CAM[0] - cx, self.REF_CAM[1] - cy))
        self.rocket.draw(bottom, (cx, cy))
        self.draw_hearts(bottom)

    def draw_hearts(self, bottom):
        """Rocket's hit points as the game's heart row (hud_hearts)."""
        if getattr(self, "hearts", None) is None:
            from rspc.engine.hud_hearts import HeartHud
            self.hearts = HeartHud(self.game.assets)
        self.hearts.draw(bottom, getattr(self, "hp", 7))


class ForestPlay2(ForestPlay):
    """The same after the box scene: Rocket stands at 496,144 and has to hit the box with an Elasto Blast.
    Swotsy's impatience (director 0x0209c32c.., measured with emu_trace_script from the end of the box scene): 3600 frames after the scene's end (the chapter counter 0x0213afb8, only reset by
    scripts) script 0x25.. starts and shows message 7 ("One Elasto Blast is all I'm asking for"), 3600 frames after that message 8 ("Rocket! You're still there, aren't you?" ...), and message 8 again
    every 3600 frames from then on."""
    START = (496.0, 144.0)
    PHASE = 2
    IDLE_FRAMES = 3600
    IDLE_MSGS = (7, 8)

    def __init__(self, game):
        super().__init__(game)
        from rspc import cli
        from rspc.engine import text
        from rspc.engine.dialogue import DialogueBox
        raw = cli._entries(game.rom, "msgdata.bin")[1][53]
        self.msgs = text.parse_script(raw[4:], text.encode("Rocket"))
        self.box = DialogueBox(game.assets, game.rom, y0=2)
        self.box.TAG_MODE = 2
        self.talk, self.idle, self.hints = None, 0, 0

    def update(self, pressed):
        from rspc.engine.forest import Talk
        if self.talk is not None:
            adv = pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z}
            self.talk.update(adv)
            if self.talk.done:
                self.talk = None
            keys, self.keys = self.keys, _NoKeys()
            try:
                super().update(pressed)
            finally:
                self.keys = keys
            return
        super().update(pressed)
        self.idle += 1
        if self.idle >= self.IDLE_FRAMES and self.done is None:
            self.idle = 0
            self.talk = Talk(self.msgs, self.IDLE_MSGS[min(self.hints, len(self.IDLE_MSGS) - 1)], self.box, y=2)
            self.hints += 1

    def draw(self, top, bottom):
        super().draw(top, bottom)
        if self.talk is not None:
            self.talk.draw(bottom)


class _NoKeys:
    """Key state with nothing pressed (Rocket frozen by a script)."""
    def __getitem__(self, k):
        return False


class ForestCarry(ForestPlay):
    """Forewood Forest after the box: Swotsy (actor type 156, standing next to the open chest at 608,144) has to be knocked into the air with an Elasto Blast, caught, carried to the entrance
    (the left end of the level) and thrown towards town with B. The rules are the level director's (ARM9 0x0209c044, flags 0x119..0x11f of the chapter, see rspc/engine/forest.py):
      * a dash that reaches him (class half sizes 8 + Rocket's 8) knocks him up (state 0x80, speed 5 along the dash, Rocket's hit-stop and the starburst) and sets flag 0x11b;
      * Rocket catches him in the air (carry.try_catch); once he is in the arms (flag 0x11c) script 0x384 runs: message 13, the camera swings to the entrance (actor 63 moving at speed 12), message 19
        (how to throw), the camera comes back, message 18; Rocket then faces left;
      * flag 0x11b set and Swotsy lying on the ground without being caught: script 0x317, message 12 ("bad luck"), then both are put back at 560,144 / 608,144 behind a mosaic fade;
      * 0xe10 frames of nothing: his hint (message 10, then 11);
      * carrying him into x < 192: message 19 once (0x55b); into x < 160: message 17 and Rocket is walked 32 px back (without him: message 3); the exit in the north east: 16 / 6;
      * thrown (B) so that he is below 4 px and x < 152: script 0x3bc, message 14, he flies off to the left; after that the letter (message 15, script 0x44d) when Rocket reaches x 640..736, y < 96.
    The box is the open chest (toy_sbox.bin, set 1 frame 4)."""
    START = (560.0, 144.0)
    PHASE = 3
    NEXT = "forest_room2"
    SWOTSY = (608.0, 144.0)
    CHEST = (584.0, 144.0)
    MSG_ENTRY = 53

    def __init__(self, game):
        super().__init__(game)
        from rspc import cli
        from rspc.engine import carry, text
        from rspc.engine.dialogue import DialogueBox
        from rspc.engine.effects import Stars
        from rspc.engine.forest import SwotsyActor
        self.rocket.dir = 2
        self.rocket.x, self.rocket.y = self.START
        raw = cli._entries(game.rom, "msgdata.bin")[1][self.MSG_ENTRY]
        self.msgs = text.parse_script(raw[4:], text.encode("Rocket"))
        self.box = DialogueBox(game.assets, game.rom, y0=2)
        self.box.TAG_MODE = 2
        self.sw = SwotsyActor(game.assets.sprite_sets("npc0A_dorao.bin"), *self.SWOTSY)
        self.carrier = carry.Carrier(box_z=6)
        self.chest_sprite = game.assets.sprite_sets("toy_sbox.bin")[1]
        self.stars = Stars(game.rom)
        self.flags = set()
        self.talk = None
        self.task = None
        self.cam = None                                  # a script's camera actor (world centre), None = follows Rocket
        self.lock = 0                                    # frames Rocket cannot be steered (catching, throwing)
        self.idle = 0                                    # the director's frame counter (0x0213afb8)
        self.hinted = False                              # 0x022106b4: the first hint has been given
        self.fade = 0                                    # mosaic fade of the reset (0..30)
        self.rocket.on_throw = self._on_throw
        self.nokeys = _NoKeys()
        self._walking = False
        self._finish = False
        self.fade_black = 0
        self._sync()

    # ---- helpers ----------------------------------------------------------------------------
    def _sync(self):
        r, c = self.rocket, self.carrier
        c.x, c.y, c.z = int(r.x * 256), int(r.y * 256), int(r.z)
        c.vx, c.vy, c.dir = int(r.vx * 256), int(r.vy * 256), r.dir

    def _ok(self):
        r = self.rocket
        return r.state in ("idle", "walk", "charge") and r.z <= 0 and r.vz <= 0 and not self.lock

    def _blocked(self, x, y):
        return self.col.solid(x / 256.0, y / 256.0)

    def _on_throw(self):
        if self.task is None and self.carrier.held and not self.lock:
            self.carrier.held[0].throw(self.carrier)
            self.lock = 21                                # Rocket's throwing pose (state 10) lasts about 21 frames

    def camera(self):
        w, h = self.size
        cx, cy = (self.cam if self.cam is not None else (self.rocket.x, self.rocket.y))
        return min(max(int(cx) - 128, 0), w - 256), min(max(int(cy) - 96, 0), h - 192)

    # ---- script tasks (generators: one `yield` = one frame) ------------------------------------
    def _say(self, index):
        from rspc.engine.forest import Talk
        self.talk = Talk(self.msgs, index, self.box, y=2)
        while not self.talk.done:
            yield
        self.talk = None

    def _wait(self, n):
        for _ in range(n):
            yield

    def _pan(self, target, speed=12):
        from rspc.engine.forest import step_toward
        if self.cam is None:
            self.cam = [self.rocket.x, self.rocket.y]
        while True:
            t = target() if callable(target) else target
            if step_toward(self.cam, t, speed):
                break
            yield

    def _walk(self, direction, dist):
        """Script command 3: Rocket walks `dist` px (1 px per frame at speed byte 4) in an 8-way direction, ignoring input."""
        from rspc.engine.actor import DIR_SIGNS
        sx, sy = DIR_SIGNS[direction]
        r = self.rocket
        x0, y0 = r.x, r.y
        self._walking = True
        for k in range(1, dist + 1):
            r.step(sx, sy, False, self.solid)
            r.x, r.y = x0 + sx * k, y0 + sy * k
            yield
        self._walking = False
        r.vx = r.vy = 0.0

    def _fade_to(self, level):
        step = 1 if level > self.fade else -1
        while self.fade != level:
            self.fade += step
            yield

    def _s_zone(self, message, direction):
        yield from self._say(message)
        yield from self._walk(direction, 32)

    def _s_caught(self):
        r = self.rocket
        yield from self._say(13)
        self.cam = [r.x, r.y]
        yield from self._pan((128.0, 144.0))
        yield from self._say(19)
        r.dir = 6
        yield from self._pan(lambda: (r.x, r.y))
        self.cam = None
        yield from self._say(18)

    def _s_throw_hint(self):
        yield from self._say(19)

    def _s_miss(self):
        yield from self._say(12)
        yield from self._fade_to(30)
        r, c = self.rocket, self.sw.c
        r.x, r.y, r.vx, r.vy, r.dir = self.START[0], self.START[1], 0.0, 0.0, 2
        c.x, c.y, c.z, c.vx, c.vy, c.vz = int(self.SWOTSY[0] * 256), int(self.SWOTSY[1] * 256), 0, 0, 0, 0
        c.state, c.dir, c.spd = 0, 6, 4
        self._sync()
        yield from self._fade_to(0)

    def _s_landed(self):
        from rspc.engine.forest import step_toward
        r, c, sw = self.rocket, self.sw.c, self.sw
        c.state, c.z, c.vx, c.vy, c.vz, c.dir = 157, 0, 0, 0, 0, 2
        self.cam = [sw.x, sw.y]
        r.dir = 6
        yield from self._say(14)
        pos = [sw.x, sw.y]
        c.dir = 6
        while not step_toward(pos, (-32.0, 144.0), 8):
            c.x, c.y = int(pos[0] * 256), int(pos[1] * 256)
            self.cam = [pos[0], pos[1]]
            yield
        sw.gone = True
        yield from self._pan(lambda: (r.x, r.y))
        self.cam = None

    def _s_letter(self):
        yield from self._say(15)

    def _s_exit(self):
        """Script 0x0ee6: the way north (the sand path at x 694, y < 12) is a room change: fade to black, the next room (versus stage 65)."""
        for _ in range(20):
            self.fade_black += 1
            yield
        self._finish = True

    def _s_hint(self, message):
        yield from self._say(message)

    # ---- the director --------------------------------------------------------------------------
    def _carrying(self):
        return bool(self.carrier.held)

    def _director(self):
        from rspc.engine import carry
        from rspc.engine import forest as F
        r, c, f = self.rocket, self.sw.c, self.flags
        if not self._ok():
            return None
        if not self.sw.gone and 0x128 not in f and F.inside(F.ZONE_LEFT, r.x, r.y) and r.state != "charge":
            return self._s_zone(17 if self._carrying() else 3, 2)
        if 0x11f not in f and F.inside(F.ZONE_NE, r.x, r.y) and 0x11e not in f:
            return self._s_zone(16 if self._carrying() else 6, 4)
        if 0x11c not in f:
            if c.state == carry.KNOCKED or c.state == 0x80:
                f.add(0x11b)
            if 0x11b in f and c.state == carry.IDLE:
                f.discard(0x11b)
                return self._s_miss()
            if self._carrying():
                f.add(0x11c)
                self.idle = 0
                return self._s_caught()
            if self.idle >= F.IDLE_FRAMES and 0x11b not in f and c.state == carry.IDLE:
                self.idle = 0
                msg = 11 if self.hinted else 10
                self.hinted = True
                return self._s_hint(msg)
            self.idle = min(self.idle + 1, F.IDLE_FRAMES)
        elif 0x11e not in f:
            if 0x11d not in f and self._carrying() and F.inside(F.ZONE_THROW, r.x, r.y):
                f.add(0x11d)
                return self._s_throw_hint()
            if self.sw.z <= F.LAND_Z and self.sw.x < F.LAND_X and self.sw.y < 224 and c.state in (carry.THROWN, carry.KNOCKED):
                f.add(0x11e)
                return self._s_landed()
        elif 0x11f not in f and F.inside(F.ZONE_LETTER, r.x, r.y):
            f.add(0x11f)
            return self._s_letter()
        if 0x11f in f and r.y <= 12 and 650 <= r.x <= 740:
            return self._s_exit()
        return None

    # ---- frame ------------------------------------------------------------------------------------
    def update(self, pressed):
        from rspc.engine import carry
        Scene.update(self, pressed)
        r, sw, c = self.rocket, self.sw, self.sw.c
        keys = self.keys if self.keys is not None else pygame.key.get_pressed()
        adv = pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z}
        self.stars.step()
        if not sw.gone:
            c.step(self._blocked)                         # carried / flying objects read the carrier's position of the frame before
            sw.tick()
        if self.talk is not None:
            self.talk.update(adv)
        if self.task is not None:
            if not self._walking:
                r.update(1 / 60, self.nokeys, self.solid)
            try:
                next(self.task)
            except StopIteration:
                self.task = None
                if self._finish:
                    self.done = self.NEXT
        else:
            r.update(1 / 60, self.nokeys if self.lock else keys, self.solid)
            if self.lock:
                self.lock -= 1
            self._hit_and_catch()
            self.task = self._director()
        self._sync()

    def _hit_and_catch(self):
        from rspc.engine import carry
        r, sw, c = self.rocket, self.sw, self.sw.c
        dashing = r.state == "launch" and r.dash and r.dash["mode"] in ("burst", "fly", "slow") and not r.dash.get("freeze", 0)
        if dashing and c.state == carry.IDLE and not sw.gone and abs(r.x - sw.x) <= 16 and abs(r.y - sw.y) <= 16:
            c.knock(r.dir, 5)
            c.step(self._blocked)
            r.hit_stop()
            self.stars.spawn((r.x + sw.x) / 2, (r.y + sw.y) / 2)
        if r.state in ("idle", "walk") and not self.lock and not sw.gone:
            if carry.try_catch(self.carrier, [c], rocket_z=int(r.z)):
                self.lock = 16                                # Rocket stands in his catching pose (state 8) for 16 frames

    def draw(self, top, bottom):
        if self._hud_img is None:
            self.hud.draw(top, pygame.Surface((SW, SH)))
            self._hud_img = top.copy()
        top.blit(self._hud_img, (0, 0))
        cx, cy = self.camera()
        bottom.blit(self.stage, (0, 0), pygame.Rect(cx, cy, 256, 192))
        img, (ox, oy) = self.chest_sprite.frame(4, 0)
        bottom.blit(img, (int(self.CHEST[0] - cx) + ox, int(self.CHEST[1] - cy) + oy))
        shadow = self.rocket._shadow_surface()
        sw, r = self.sw, self.rocket
        carried = sw.c.state == 138
        if carried or sw.c.y > r.y:
            r.draw(bottom, (cx, cy))
            sw.draw(bottom, (cx, cy), shadow)
        else:
            sw.draw(bottom, (cx, cy), shadow)
            r.draw(bottom, (cx, cy))
        fx = self.stars.fx
        self.stars.fx = [[x - cx, y - cy, a] for x, y, a in fx]
        self.stars.draw(bottom)
        self.stars.fx = fx
        if self.fade:
            k = self.fade / 30.0
            block = 1 + int(k * 15)
            if block > 1:
                small = pygame.transform.scale(bottom, (SW // block + 1, SH // block + 1))
                bottom.blit(pygame.transform.scale(small, (small.get_width() * block, small.get_height() * block)), (0, 0))
            ov = pygame.Surface((SW, SH)); ov.fill((0, 0, 0)); ov.set_alpha(int(255 * k)); bottom.blit(ov, (0, 0))
        if self.fade_black:
            ov = pygame.Surface((SW, SH)); ov.fill((0, 0, 0)); ov.set_alpha(min(255, self.fade_black * 13)); bottom.blit(ov, (0, 0))
        if self.talk is not None:
            self.talk.draw(bottom)


class ForestRoom2(ForestPlay):
    """The second room of Forewood Forest (versus stage 65, 640 x 1088): Rocket comes in from the south (230.6, 1068) after a fade; the HUD is the level's with its new minimap and "16 slimes to go"
    (forest_hud2.json: the game's own tile writes, replayed). Terrain only so far: the room's director (ARM9 0x0209c844: flags 0x121 / 0x122, the scripts at 0x77c, 0xf7f, 0x1202 ...) and its
    actors are not ported."""
    START = (230.625, 1068.0)
    PHASE = 4
    OBJ_FILE = None
    OBJ_CAM = (0, 0)
    STAGE_ID = 65
    HUD_ROOM = "forest_hud2.json"
    FADE_IN = 20
    SEEN = frozenset()                                  # director flags already set (0x120: the Wiseguy / Babbo scene was played)
    ZONE_WISE = (256.0, 592.0, 784.0, 1024.0)           # 0x0209ca3c: x 0x10000..0x25000, y 0x31000..0x40000, flag 0x120 clear -> script 0x795

    def __init__(self, game):
        Scene.__init__(self, game)
        self.seen = set(self.SEEN)
        from rspc.engine.player import Rocket
        st = next(s for s in game.assets.stage_table("versus") if s.id == self.STAGE_ID)
        self.stage, self.col, _ld = game.assets.load_stage(st)
        self.size = self.stage.get_size()
        self.rocket = Rocket(game.assets.sprite_sets("sl_data.bin"), self.START)
        self.rocket.post_step = self.track_layer(self.col)
        self.rocket.dir = 0
        self.keys = None
        d = json.loads((DATA / self.HUD_ROOM).read_text())
        self.hud = type("Hud", (CinematicScene,), dict(PRELOADED=d))(game, start=0)
        self.hud.fade = 0
        self.hud.f = d["end"] - 1
        self._hud_img = None
        self.fade_in = self.FADE_IN
        self.leaving = 0
        self.static = None
        if self.OBJ_FILE:                                   # the room's fixed figures: the recorded OBJ output of one frame (without Rocket), drawn from the camera of that frame
            from rspc.engine.oamreplay import OamReplay
            self.static = OamReplay(json.loads((DATA / self.OBJ_FILE).read_text()), game.assets).by_priority(0, 0)

    def update(self, pressed):
        Scene.update(self, pressed)
        keys = self.keys if self.keys is not None else pygame.key.get_pressed()
        if self.leaving:
            self._leave()
            return
        if self.fade_in:
            self.fade_in -= 1
            return
        self.rocket.update(1 / 60, keys, self.solid)
        x0, x1, y0, y1 = self.ZONE_WISE
        if 0x120 not in self.seen and x0 <= self.rocket.x < x1 and y0 <= self.rocket.y < y1:
            self.done = "forest_wise"
        self._leave()

    def _leave(self):
        """Fade-out and room change once the way out is taken (subclasses set EXIT_ZONE / EXIT_NEXT)."""
        if getattr(self, "EXIT_ZONE", None):
            x0, x1, y0, y1 = self.EXIT_ZONE
            if self.leaving or (0x122 in self.seen and x0 <= self.rocket.x < x1 and y0 <= self.rocket.y < y1):
                self.leaving += 1
                if self.leaving > 20:
                    self.done = self.EXIT_NEXT

    def draw(self, top, bottom):
        if self._hud_img is None:
            self.hud.draw(top, pygame.Surface((SW, SH)))
            self._hud_img = top.copy()
        top.blit(self._hud_img, (0, 0))
        cx, cy = self.camera()
        bottom.blit(self.stage, (0, 0), pygame.Rect(cx, cy, 256, 192))
        if self.static:
            for _p, im in sorted(self.static.items(), reverse=True):
                bottom.blit(im, (self.OBJ_CAM[0] - cx, self.OBJ_CAM[1] - cy))
        self.rocket.draw(bottom, (cx, cy))
        k = self.fade_in or self.leaving
        if k:
            ov = pygame.Surface((SW, SH)); ov.fill((0, 0, 0)); ov.set_alpha(min(255, k * 13)); bottom.blit(ov, (0, 0))


class ForestWise(StoryScene):
    """Room 2, script 0x795: Wiseguy bullies Babbo, who is worn out, into heaving a load; it goes too far (messages 21-28, recorded from the real game:
    forest_wise.json). Started when Rocket enters x 256..592, y 784..1024 (director 0x0209ca3c)."""
    DATA_FILE = "forest_wise.json"
    MSG_ENTRY = 53
    NEXT = "forest_room2b"


class ForestStony(StoryScene):
    """Room 2: the Elasto Blast opens the box at 527,873 and Stony, the rock fellow, climbs out and asks to be carried home (script 0x0e38, messages 29 and 34; recorded from the real game)."""
    DATA_FILE = "forest_stony.json"
    MSG_ENTRY = 53
    NEXT = "forest_room2c"


from rspc.engine import terrain          # noqa: E402


class LiveScripts:
    """Mixin: the game's scripted texts over a running room - a message box (forest.Talk) and Rocket walked by a script (command 3), as generator tasks advanced once a frame."""
    MSG_ENTRY = 53

    def _init_scripts(self, game):
        from rspc import cli
        from rspc.engine import text
        from rspc.engine.dialogue import DialogueBox
        self.msgs = text.parse_script(cli._entries(game.rom, "msgdata.bin")[1][self.MSG_ENTRY][4:], text.encode("Rocket"))
        self.box = DialogueBox(game.assets, game.rom, y0=2)
        self.box.TAG_MODE = 2
        self.talk, self.task, self._walking = None, None, False

    def _say(self, index):
        from rspc.engine.forest import Talk
        self.talk = Talk(self.msgs, index, self.box, y=2)
        while not self.talk.done:
            yield
        self.talk = None

    def _walk(self, direction, dist):
        from rspc.engine.actor import DIR_SIGNS
        sx, sy = DIR_SIGNS[direction]
        r = self.rocket
        x0, y0 = r.x, r.y
        self._walking = True
        for k in range(1, dist + 1):
            r.step(sx, sy, False, self.solid)
            r.x, r.y = x0 + sx * k, y0 + sy * k
            yield
        self._walking = False
        r.vx = r.vy = 0.0

    def _tasking(self, pressed):
        """True while a script owns the frame (Rocket frozen or walked by it)."""
        if self.talk is not None:
            self.talk.update(pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z})
        if self.task is None:
            return False
        if not self._walking:
            self.rocket.update(1 / 60, _NoKeys(), self.solid)
        try:
            next(self.task)
        except StopIteration:
            self.task = None
        return True

    def _draw_talk(self, bottom):
        if self.talk is not None:
            self.talk.draw(bottom)


class DayTwoHouse(LiveScripts, ForestRoom2):
    """Day 2, Rocket's house (versus stage 6, 256 x 448): he wakes up in the bedroom (the night card ends, script 0x12c: one short line of text, not ported), the stairs switch the terrain layer
    (plane 1 code 0x23), the door is the exit tile at x 112..136, y 432..440 (0x10) -> the town."""
    STAGE_ID = 6
    HUD_ROOM = "day2_hud_house.json"
    OBJ_FILE = "day2_house_obj.json"
    OBJ_CAM = (0, 8)
    START = (206.8, 104.0)
    SEEN = frozenset({0x122})
    ZONE_WISE = (-1.0, -1.0, -1.0, -1.0)
    EXIT_ZONE = (-100.0, -99.0, -100.0, -99.0)
    EXIT_NEXT = "day2_town"
    MSG_ENTRY = 99                                       # msgdata.bin[99]: the day-2 messages

    def __init__(self, game):
        super().__init__(game)
        self._init_scripts(game)
        self.opening = True

    def update(self, pressed):
        if self.opening and not self.fade_in:
            self.opening = False
            self.task = self._say(1)                     # "There's a lot of noise outside. Sounds like something's going on."
        if self.talk is not None or self.task is not None:
            Scene.update(self, pressed)
            if self.fade_in:
                self.fade_in -= 1
            self._tasking(pressed)
            return
        if not self.leaving and not self.opening:
            self.leaving = 1                             # stage 6's upper-floor collision plane (the game's second copy of the terrain, built at load) is not understood yet: the morning in the house
                                                         # is the one line, then the door (fade) instead of a walk down the stairs
        super().update(pressed)

    def draw(self, top, bottom):
        super().draw(top, bottom)
        self._draw_talk(bottom)


class DayTwoTown(ForestRoom2):
    """Day 2, outside (versus stage 4, 960 x 608, the town after the Platypunk raid): Rocket comes out of his door at 256,248 and is walked to 256,275 (script 0x12d). Walking east past x 296
    (flag 0xd0 branch of the town director, script 0x132) starts the iron-ball scene."""
    STAGE_ID = 4                                         # the raided town (the art of day 2); stage 0 is the intact one
    HUD_ROOM = "day2_hud_town.json"
    OBJ_FILE = "day2_town_obj.json"
    OBJ_CAM = (128, 179)
    START = (256.0, 275.0)
    SEEN = frozenset({0x122})
    ZONE_WISE = (-1.0, -1.0, -1.0, -1.0)
    ZONE_BALLS = 296.0                                   # x >= 296: script 0x132, the iron balls (DayTwoBalls)

    def update(self, pressed):
        super().update(pressed)
        if self.rocket.x >= self.ZONE_BALLS and not self.done:
            self.done = "day2_balls"


class DayTwoBalls(StoryScene):
    """Day 2, outside the house (script 0x132 of ppt_data.bin[21], messages 2-17 of msgdata.bin[99]): the town is littered with iron balls marked "St" (slime tons); Mother Glooperior, Stony and Swotsy,
    who were rescued in the forest and are living in town now, clear them away one by one - the 3St ball together, then Rocket is asked to help with the 10St one. Recorded from the real game
    (day2_balls.json, 7,600 frames, the upper screen is the still board of day2_hud_town.json)."""
    DATA_FILE = "day2_balls.json"
    MSG_ENTRY = 99
    HUD_FILE = "day2_hud_town.json"
    NEXT = "day2_town2"


class DayTwoTrip(CinematicScene):
    """Day 2 -> the second trip: Rocket walks east out of the town over the bridge (x 792, the east exit tiles 0x18), the island map comes up on both screens with Swotsy's hint ("There are still slimes
    trapped in Forewood Forest. You jolly well have to save them!"), the cursor (D-pad, starts on the house) goes to the Forewood icon (120,136; icons are hit within 16 px) and A starts the trip:
    fade, the forest's first room again with everything kept (script 0x04b1: Rocket walks in at 176,136). Recorded from the real game (day2_trip2.json, 1,070 frames, map screen built by the game's own
    tile writes). The player has control at frame 1067, Rocket at 200,144, and the HUD says 14 slimes to go."""
    DATA_FILE = "day2_trip2.json"
    NEXT = "forest_trip2"
    LAST = 1067


class DayTwoTown2(DayTwoTown):
    """The town after the iron-ball scene: Rocket stands where the script left him (control returns at frame 7614 of the recording)."""
    START = (416.0, 436.0)
    OBJ_FILE = "day2_town2_obj.json"
    OBJ_CAM = (288, 340)
    ZONE_BALLS = 99999.0
    EAST = 790.0                                         # the east exit tiles (0x18, x >= 792): the bridge, the island map, the second trip

    def update(self, pressed):
        super().update(pressed)
        if self.rocket.x >= self.EAST and not self.done:
            self.done = "day2_trip"


class DayThreeHouse(DayTwoHouse):
    """Day 3: after the night card Rocket wakes in the same bedroom (versus stage 6, 206.8,104.2 facing down, state 0: measured from the real game, no script runs - no message) and walks out of
    the front door into the town (room 0 at 256,248, control straight away)."""
    EXIT_NEXT = "day3_town"

    def __init__(self, game):
        super().__init__(game)
        self.opening = False                             # day 3 has no morning line

    def update(self, pressed):
        if self.talk is None and self.task is None and not self.leaving:
            self.leaving = 1
        super().update(pressed)


class DayThreeTown(DayTwoTown2):
    """Day 3 outside: the town of the day before with the iron balls cleared away. Rocket comes out at 256,248 (measured) with control; the east bridge (x >= 792) leads to the island map and the
    next trip (the same recorded map scene as day 2; the forest rooms are the second trip's - the later trips are not recorded yet).
    Measured start 256,248, but the port's terrain test puts the door row (y <= 248) in the wall, so Rocket could not take a single step there (found by the input-only bot); he starts 4 px lower."""
    START = (256.0, 252.0)


class ForestCart(StoryScene):
    """Stony lands on the cart: script 0x1234 - the cart rolls him left along the rail to the end of the line, Stony thanks Rocket (message 35) and is gone (recorded: forest_cart.json). The rescue counter
    goes down to 15."""
    DATA_FILE = "forest_cart.json"
    DESPIKE = True
    MSG_ENTRY = 53
    NEXT = "forest_room2d"


class ForestRoom2After(LiveScripts, ForestRoom2):
    """Room 2 after the scene: Rocket stands where it started (257.6, 1002)."""
    START = (257.625, 1002.0)
    FADE_IN = 0
    SEEN = frozenset({0x120})
    BOX = (527.0, 873.0, 20.0, 16.0)                    # actor type 9 (the same box as Swotsy's); the blast reaches it from |dx| <= 44 (measured: hit at x 492 for the box at 527)
    STONY = None                                        # (x, y) once he is out
    BOX_OPEN = False
    CART = None                                         # (x, y) of the cart the game brings in with Stony's scene
    HUD_FILE = None

    ZONE_EXIT = (608.0, 640.0, 768.0, 848.0)             # 0x0209c96c: x 0x26000..0x28000, y 0x30000..0x35000 while flag 0x122 (Stony delivered) is clear

    def __init__(self, game):
        super().__init__(game)
        self._init_scripts(game)
        self.box_sprites = game.assets.sprite_sets("toy_sbox.bin")[1]
        if self.HUD_FILE:
            d = json.loads((DATA / self.HUD_FILE).read_text())
            self.hud = type("Hud", (CinematicScene,), dict(PRELOADED=d))(game, start=0)
            self.hud.fade = 0
            self.hud.f = d["end"] - 1
        if self.CART:
            self.cart_sprites = game.assets.sprite_sets("toy_toro.bin")[0]
        if self.STONY is not None:
            self._make_stony()

    def _make_stony(self):
        from rspc.engine import carry
        from rspc.engine.forest import SwotsyActor
        from rspc.engine.effects import Stars
        self.stony = SwotsyActor(self.game.assets.sprite_sets("npc0C_stone.bin"), *self.STONY, direction=4, g=28)
        self.carrier = carry.Carrier(box_z=6)
        self.cart = carry.Cart(x=int(self.CART[0] * 256), y=int(self.CART[1] * 256), box_z=0, slot=55)
        self.stars = Stars(self.game.rom)
        self.lock = 0
        self.rocket.on_throw = self._throw

    def _throw(self):
        if self.STONY is not None and self.carrier.held and not self.lock:
            self.carrier.held[0].throw(self.carrier)
            self.lock = 21

    def _dashing(self):
        r = self.rocket
        return r.state == "launch" and r.dash and r.dash["mode"] in ("burst", "fly", "slow") and not r.dash.get("freeze", 0)

    def _exit_zone(self):
        """Director 0x0209c950: the way east is shut until Stony has been sent home: message 33 (20 when carrying him), then Rocket is walked 32 px back to the left."""
        x0, x1, y0, y1 = self.ZONE_EXIT
        r = self.rocket
        if 0x122 in self.seen or not (x0 <= r.x < x1 and y0 <= r.y < y1) or r.state == "charge":
            return None
        carrying = self.STONY is not None and bool(self.carrier.held)
        msg = 20 if carrying else 33

        def task():
            yield from self._say(msg)
            yield from self._walk(6, 32)
        return task()

    def update(self, pressed):
        if self.STONY is None:
            if self.talk is not None or self.task is not None:
                Scene.update(self, pressed)
                self._tasking(pressed)
                return
            super().update(pressed)
            self.task = self._exit_zone()
            bx, by, hw, hh = self.BOX
            r = self.rocket
            if self._dashing() and abs(r.x - bx) <= hw + 24 and abs(r.y - by) <= hh + 24:
                self.done = "forest_stony"
            return
        from rspc.engine import carry
        Scene.update(self, pressed)
        r, st, c = self.rocket, self.stony, self.stony.c
        keys = self.keys if self.keys is not None else pygame.key.get_pressed()
        self.stars.step()
        c.step(lambda x, y: self.col.solid(x / 256.0, y / 256.0))
        st.tick()
        if self._tasking(pressed):
            cr = self.carrier
            cr.x, cr.y, cr.z, cr.dir = int(r.x * 256), int(r.y * 256), int(r.z), r.dir
            return
        self.cart.scan([c])                               # 0x020924d8: an airborne object over the cart's bed (16..48 px up, within 40 px) is taken aboard
        if c.carrier is self.cart:
            self.done = "forest_cart"
        _nk = _NoKeys()
        r.update(1 / 60, _nk if self.lock else keys, self.solid)
        if self.lock:
            self.lock -= 1
        if self._dashing() and c.state == carry.IDLE and abs(r.x - st.x) <= 16 and abs(r.y - st.y) <= 16:
            c.knock(r.dir, 5)
            c.step(lambda x, y: self.col.solid(x / 256.0, y / 256.0))
            r.hit_stop()
            r._wall_hit(abs(r.dash["dx"]) > 0.3, abs(r.dash["dy"]) > 0.3); r.dash["left"] = min(r.dash["left"], 4); r.dash["left"] = min(r.dash["left"], 3); r.dash["left"] = min(r.dash["left"], 2); r.dash["left"] = min(r.dash["left"], 1)       # Stony is heavy: Rocket bounces off him (state 6)
            self.stars.spawn((r.x + st.x) / 2, (r.y + st.y) / 2)
        if r.state in ("idle", "walk") and not self.lock:
            if carry.try_catch(self.carrier, [c], rocket_z=int(r.z)):
                self.lock = 16
        cr = self.carrier
        cr.x, cr.y, cr.z, cr.dir = int(r.x * 256), int(r.y * 256), int(r.z), r.dir
        if not self.lock:
            self.task = self._exit_zone()

    def draw(self, top, bottom):
        if self._hud_img is None:
            self.hud.draw(top, pygame.Surface((SW, SH)))
            self._hud_img = top.copy()
        top.blit(self._hud_img, (0, 0))
        cx, cy = self.camera()
        bottom.blit(self.stage, (0, 0), pygame.Rect(cx, cy, 256, 192))
        img, (ox, oy) = self.box_sprites.frame(4 if (self.STONY is not None or self.BOX_OPEN) else 1, 0)
        bottom.blit(img, (int(self.BOX[0] - cx) + ox, int(self.BOX[1] - cy) + oy))
        if self.CART and self.STONY is not None:
            im, (ox, oy) = self.cart_sprites.frame(0, 0)
            bottom.blit(im, (int(self.CART[0] - cx) + ox, int(self.CART[1] - cy) + oy))
        if self.STONY is None:
            self.rocket.draw(bottom, (cx, cy))
            self._draw_talk(bottom)
            return
        shadow = self.rocket._shadow_surface()
        st, r = self.stony, self.rocket
        if st.c.state == 138 or st.c.y > r.y:
            r.draw(bottom, (cx, cy)); st.draw(bottom, (cx, cy), shadow)
        else:
            st.draw(bottom, (cx, cy), shadow); r.draw(bottom, (cx, cy))
        fx = self.stars.fx
        self.stars.fx = [[x - cx, y - cy, a] for x, y, a in fx]
        self.stars.draw(bottom)
        self.stars.fx = fx
        self._draw_talk(bottom)


class ForestRoom2Stony(ForestRoom2After):
    """Room 2 once Stony is out of his box: he stands at 552,873 (heavy: Rocket bounces off when the dash hits him) and is carried like Swotsy. The carts / rail are not ported."""
    STONY = (552.0, 873.0)
    START = (504.0, 873.0)
    SEEN = frozenset({0x120, 0x121})
    BOX_OPEN = True
    CART = (528.0, 920.0)                               # actor type 4 in state 9, brought in by the box scene (slot 55)


class ForestRoom2Done(ForestRoom2After):
    """Room 2 after Stony's ride: Rocket where he threw (532.4, 882), 15 slimes to go."""
    START = (532.375, 882.0)
    SEEN = frozenset({0x120, 0x121, 0x122})
    BOX_OPEN = True
    HUD_FILE = "forest_hud3.json"
    EXIT_ZONE = (624.0, 700.0, 768.0, 848.0)             # the way east, open once Stony is delivered (script 0x12b7: fade, room change to stage 66)
    EXIT_NEXT = "forest_room3"


class ForestLook(StoryScene):
    """Room 3 (versus stage 66, 1088 x 688), zone x 176..208, y 384..544 (flag 0x126 clear, director 0x0209cccc): script 0x17e9 - the camera looks over the stronghold ahead and a voice
    speaks (messages 42 and 43), recorded from the real game."""
    DATA_FILE = "forest_look.json"
    MSG_ENTRY = 53
    NEXT = "forest_room3b"


class ForestGate(StoryScene):
    """Room 3, script 0x13c0 (zone x 592..608, y < 256, flag 0x125): Wiseguy and Babbo again, now at the stronghold (messages 37-41), recorded from the real game."""
    DATA_FILE = "forest_gate.json"
    MSG_ENTRY = 53
    NEXT = "forest_room3c"


class ForestMother(StoryScene):
    """Room 3, the box on the raised floor (240,432; script 0x1867, reached over the stairs): Mother Glooperior climbs out, three speeches (messages 44-46), the rail cart takes her and Rocket
    away to the end of the line (recorded from the real game: forest_mother.json, frames 136-2525). Then the Results board (ForestResults)."""
    DATA_FILE = "forest_mother.json"
    MSG_ENTRY = 53
    NEXT = "forest_results"


class ForestRoom3(LiveScripts, ForestRoom2):
    """The third room of the forest (stage 66, a fenced mound with a rail round it): Rocket enters at 13.5, 474. Terrain only; its director (ARM9 0x0209cc34): x 592..608 / y < 256 (flag 0x125) starts the script
    at 0x13c0 - not ported."""
    START = (13.5, 474.0)
    STAGE_ID = 66
    HUD_ROOM = "forest_hud4.json"
    SEEN = frozenset({0x120, 0x121, 0x122})
    ZONE_WISE = (-1.0, -1.0, -1.0, -1.0)
    ZONE_LOOK = (176.0, 208.0, 384.0, 544.0)
    ZONE_GATE = (592.0, 608.0, 0.0, 256.0)               # 0x0209cc7c: flag 0x125 clear -> script 0x13c0
    LOOKED = False
    GATED = False
    PYLON = (952.0, 48.0, 20.0, 26.5)                    # the post in the north corridor: actor class 0x2123208 (half 12 x 12), Rocket stops at y 74.5 below it (measured); nothing moves it

    def probe(self, x, y):
        px, py, hw, hh = self.PYLON                      # the post as seen by one terrain probe: the centre-point extent (20 x 26.5) minus Rocket's box (8 wide, 3 above)
        if abs(x - px) < hw - 8 and abs(y - py) < hh - 3:
            return True
        return super().probe(x, y)

    def solid(self, x, y):
        px, py, hw, hh = self.PYLON
        if abs(x - px) < hw and abs(y - py) < hh:
            return True
        return super().solid(x, y)

    CART_PHASES = (837, 1437, 445)                       # laps travelled by the three carts when the room is entered (actor table, 5 frames after the change)
    T0 = 0                                               # frames since entering the room (the recorded scenes do not run the carts: later starts add their length)

    def __init__(self, game):
        super().__init__(game)
        from rspc.engine.forest import CartLoop
        self._init_scripts(game)
        self.carts = [CartLoop(p) for p in self.CART_PHASES]
        self.cart_sprites = game.assets.sprite_sets("toy_toro.bin")[0]
        self.box_sprites = game.assets.sprite_sets("toy_sbox.bin")[1]
        self.t = self.T0
        self.ride = None                                 # the cart Rocket sits on
        self.bounce = 0

    def _cart_step(self):
        """Rocket hops onto a cart (z 16..48 px, within 40 px: the cart scan 0x020924d8) and is carried; at the end of the line the script says it is too early to go home and throws him back."""
        r = self.rocket
        if self.ride is not None:
            cx, cy = self.ride.pos(self.t)
            r.x, r.y, r.vx, r.vy = cx, cy, 0.0, 0.0
            if cx <= self.carts[0].STOP_X and cy == 104:
                self.task = self._s_end_of_line()
            return
        zpx = r.z / 256.0
        if 16 <= zpx <= 48:
            for c in self.carts:
                cx, cy = c.pos(self.t)
                if abs(cx - r.x) < 40 and abs(cy - r.y) < 40:
                    self.ride = c
                    return

    def _s_end_of_line(self):
        r = self.rocket
        yield from self._say(36)
        self.ride = None
        for k in range(100):                              # he is sent flying back along the rail: x 162 -> 248
            r.x = min(248.0, r.x + max(0.5, 1.6 * (1 - k / 100.0)))
            yield
        r.x, r.vx, r.vy = 248.0, 0.0, 0.0

    BOX = (240.0, 432.0, 20.0, 16.0)                     # the prisoner box on the raised floor (actor type 9): hit from layer 1 within |dx| <= 44

    def _box_hit(self):
        r = self.rocket
        dashing = r.state == "launch" and r.dash and r.dash["mode"] in ("burst", "fly", "slow") and not r.dash.get("freeze", 0)
        bx, by, hw, hh = self.BOX
        if dashing and r.layer == 1 and abs(r.x - bx) <= hw + 24 and abs(r.y - by) <= hh + 24:
            self.done = "forest_mother"

    def update(self, pressed):
        self.t += 1
        if self.talk is not None or self.task is not None:
            Scene.update(self, pressed)
            self._tasking(pressed)
            return
        if self.ride is not None:
            Scene.update(self, pressed)
            self._cart_step()
            return
        self._room_update(pressed)
        self._cart_step()
        self._box_hit()

    def draw(self, top, bottom):
        super().draw(top, bottom)
        cx, cy = self.camera()
        im, (ox, oy) = self.box_sprites.frame(1, 0)
        bottom.blit(im, (int(self.BOX[0] - cx) + ox, int(self.BOX[1] - cy) + oy))
        for c in self.carts:
            x, y = c.pos(self.t)
            im, (ox, oy) = self.cart_sprites.frame(0, 0)
            bottom.blit(im, (int(x - cx) + ox, int(y - cy) + oy))
        if self.ride is not None:
            self.rocket.draw(bottom, (cx, cy))
        self._draw_talk(bottom)

    def _room_update(self, pressed):
        super().update(pressed)
        x0, x1, y0, y1 = self.ZONE_LOOK
        if not self.LOOKED and x0 <= self.rocket.x < x1 and y0 <= self.rocket.y < y1:
            self.done = "forest_look"
        x0, x1, y0, y1 = self.ZONE_GATE
        if not self.GATED and x0 <= self.rocket.x < x1 and y0 <= self.rocket.y < y1:
            self.done = "forest_gate"


class ForestRoom3b(ForestRoom3):
    START = (178.5, 474.0)
    FADE_IN = 0
    LOOKED = True
    T0 = 2050


class ForestRoom3c(ForestRoom3):
    """After the gate scene Rocket stands at 594,154."""
    START = (594.0, 154.0)
    FADE_IN = 0
    LOOKED = True
    GATED = True
    T0 = 5300


class ForestRoom4Entry(StoryScene):
    """The room north of room 3 (versus stage 67, 512 x 384): Rocket arrives at 248,344; script 0x1a00 - the camera shows the prisoner behind the boulder and he calls for help
    (message 48: "a rockbomb should get rid of it"). Recorded from the real game (forest_room4.json)."""
    DATA_FILE = "forest_room4.json"
    MSG_ENTRY = 53
    NEXT = "forest_room4"


class ForestRoom4Rescue(StoryScene):
    """Room 4: touching the prisoner box (script ppt_data.bin[20] + 0x18): Baron Blubba climbs out and is carried off by Rocket (message 53, recorded from the real game)."""
    DATA_FILE = "forest_room4_rescue.json"
    MSG_ENTRY = 53
    NEXT = "forest_room4_after"


class PotMixin:
    """Pots: a 2 x 2 block of terrain plane-1 code 0x58 (stages 65, 67, 71, 76). A dash passes through, breaks the pot and is held POT_FREEZE frames at the same speed (measured). The pot's picture (4 x 4 map tiles from the block's
    corner) turns into the plain floor: POT_FLOOR holds the recorded tile numbers per stage ({stage: 2 x 2 pattern indexed [y % 2][x % 2]}); stages without a record keep the picture (only the collision goes)."""
    POT_CODE = 0x58
    POT_FREEZE = 10
    POT_ART = 4
    POT_FLOOR = {67: ((0x51EA, 0x51EB), (0x520A, 0x520B))}          # recorded: the map entries the game writes over a broken pot in room 67 (layer 0)

    def _pot_cells(self, x, y):
        """The 2 x 2 block of pot cells containing pixel (x, y), or None."""
        col = self.col
        if col.plane1 is None or col.layer_code(x, y) != self.POT_CODE:
            return None
        tx, ty = int(x) >> 3, int(y) >> 3
        if col.layer_code((tx - 1) * 8, ty * 8) == self.POT_CODE:
            tx -= 1
        if col.layer_code(tx * 8, (ty - 1) * 8) == self.POT_CODE:
            ty -= 1
        return [(tx + dx, ty + dy) for dy in (0, 1) for dx in (0, 1)]

    def _pot_tiles(self, cells):
        """[(x, y, entry)] map patches for the broken pot (layer 0) - [] when the stage's floor pattern is not recorded."""
        pat = self.POT_FLOOR.get(self.st.id)
        if not pat:
            return []
        x0, y0 = cells[0]
        return [(x, y, pat[y % 2][x % 2]) for y in range(y0, y0 + self.POT_ART) for x in range(x0, x0 + self.POT_ART)]

    def _break_pot(self, cells):
        """The pot is gone: its cells become plain floor (plane 0 and 1 cleared) and its picture is replaced. Not ported: what a pot drops, the break sound."""
        col = self.col
        if not isinstance(col.plane1, bytearray):
            import copy
            col = self.col = copy.copy(col)
            col.plane, col.plane1 = bytearray(col.plane), bytearray(col.plane1)
            if hasattr(self.rocket, "post_step"):
                self.rocket.post_step = self.track_layer(col)
        for tx, ty in cells:
            i = ty * col.w + tx
            col.plane[i] = 0
            col.plane1[i] = 0
        self.pots_broken = getattr(self, "pots_broken", 0) + 1
        tiles = self._pot_tiles(cells)
        if tiles:
            self._apply_pot_tiles(tiles)

    def _apply_pot_tiles(self, tiles):
        from rspc.engine.assets import pil_to_surface
        field = getattr(self, "field", None)
        if field is not None:                                      # leaf room: the live BG0 map
            for x, y, v in tiles:
                field.bg0[y * self.st.w + x] = v
                field.dirty.append((0, x, y))
            return
        self.pot_patch = getattr(self, "pot_patch", [])
        self.pot_patch += [[x, y, v] for x, y, v in tiles]
        self._restage()

    def pot_step(self):
        r = self.rocket
        if r.state == "launch" and r.dash and r.dash["mode"] in ("fly", "slow") and not r.dash.get("freeze", 0):
            for fx_, fy_ in ((r.x, r.y + 8), (r.x + 8 * r.dash["dx"], r.y + 8 + 8 * r.dash["dy"])):
                cells = self._pot_cells(fx_, fy_)
                if cells:
                    self._break_pot(cells)
                    r.hit_stop(self.POT_FREEZE)
                    break

    DASH_PASS = (0x58,)                                  # plane-1 codes a dash goes through (pots; the leaf room adds the tall-grass objects)

    def solid(self, x, y):
        r = self.rocket
        if not (r.state == "launch" and r.dash and self.col.plane1 is not None):
            return super().solid(x, y)
        col = self.col
        air = r.z >= 0x800
        for dx in (-8, 8):                               # the same four terrain probes as ForestPlay.solid, but a probe on a pot / bush cell does not block a dash
            for dy in (-3, 11):
                px, py = x + dx, y + dy
                if col.blocked(px, py, r.layer, air) and col.layer_code(px, py) not in self.DASH_PASS:
                    return True
        return False


class ForestRoom4(PotMixin, ForestPlay):
    """Room 4 under control (Rocket at 248,344 when the opening script ends; HUD "14 slimes to go"). The prisoner box that calls is the actor at 352,268 behind the boulder; a second box (type 9) stands
    on the wooden deck at 312,56. The rockbomb (actor type 5, forest.BombActor) sleeps at 64,112: a dash wakes it, Rocket catches it, B throws it and 40 frames later it blows the boulder open (the 96 terrain
    cells and 96 map entries the game changed, forest_room4_blast.json; the blast's own OBJ output is the recording forest_blast.json). Touching the box then starts the rescue scene.
    Not ported: the blast's damage to Rocket, the monsters (types 8 and 26), the pots, the hint scripts (messages 49-52 / 0x1d57 after 3600 idle frames), the second box and the deck."""
    START = (248.0, 344.0)
    PHASE = 0
    NEXT = None
    OPEN = False                                        # the boulder is gone
    BOXES = ((352.0, 268.0), (312.0, 56.0))
    BOX_OPEN = False
    BLAST_REF = (263.0, 300.0)                          # where the recorded bomb went off (camera 117,204)
    BLAST_CAM = (117, 204)
    BLAST_RADIUS = 32.0                                 # how close to the boulder a blast must be (the recorded one lay 9 px from it)

    def __init__(self, game):
        Scene.__init__(self, game)
        import copy
        from rspc.engine import carry
        from rspc.engine.effects import Stars
        from rspc.engine.forest import BombActor
        from rspc.engine.oamreplay import OamReplay
        from rspc.engine.player import Rocket
        self.st = next(s for s in game.assets.stage_table("versus") if s.id == 67)
        self.stage, col, _ld = game.assets.load_stage(self.st)
        self.col = copy.copy(col)
        self.col.plane = bytearray(col.plane)
        self.size = self.stage.get_size()
        self.rocket = Rocket(game.assets.sprite_sets("sl_data.bin"), self.START)
        self.rocket.post_step = self.track_layer(self.col)
        self.keys = None
        d = json.loads((DATA / ForestRoom4Rescue.DATA_FILE).read_text())
        if "vram" not in d:
            d = json.loads((DATA / DayTwoTrip.DATA_FILE).read_text())
        self.hud = type("Hud", (CinematicScene,), dict(PRELOADED=d))(game, start=0)
        self.hud.fade = 0
        self.hud.f = d["end"] - 1
        self._hud_img = None
        self.box_sprites = game.assets.sprite_sets("toy_sbox.bin")[1]
        self.blast = json.loads((DATA / "forest_room4_blast.json").read_text())
        self.blast_fx = OamReplay(json.loads((DATA / "forest_blast.json").read_text()), game.assets)
        self.carrier = carry.Carrier(box_z=6)
        self.bomb = BombActor(game.assets.sprite_sets("toy_bomb.bin"))
        self.stars = Stars(game.rom)
        self.lock = 0
        self.rocket.on_throw = self._on_throw
        self.nokeys = _NoKeys()
        self.rock_open = False
        self._links = json.loads((DATA.parent / "forest_rooms.json").read_text()).get("67", {})
        if game.arrival and type(self) is ForestRoom4:
            self.rocket.x, self.rocket.y = game.arrival[0], game.arrival[1]
            self.rocket.layer = game.arrival[2]
            game.arrival = None
            self._open_rock_pending = True
        self.fx = None                                  # [frame, x, y] of the blast being shown
        self.rock_timer = None
        if self.OPEN or getattr(self, "_open_rock_pending", False):
            self._open_rock()
        self._sync()

    # ---- the boulder ---------------------------------------------------------------------
    def _open_rock(self):
        self.rock_open = True
        for x, y in self.blast["plane"]:
            self.col.plane[y * self.col.w + x] = 0
        self._restage()

    def _restage(self):
        """Room picture = the stage + the boulder's blast tiles (once it is open) + the broken pots' floor."""
        tiles = {k: list(v) for k, v in self.blast["tiles"].items()} if self.rock_open else {}
        tiles["0"] = tiles.get("0", []) + getattr(self, "pot_patch", [])
        self.stage = patched_stage(self.game.assets, self.st, tiles)

    def _sync(self):
        r, c = self.rocket, self.carrier
        c.x, c.y, c.z = int(r.x * 256), int(r.y * 256), int(r.z)
        c.vx, c.vy, c.dir = int(r.vx * 256), int(r.vy * 256), r.dir

    def _blocked(self, x, y):
        return self.col.solid(x / 256.0, y / 256.0)

    def _on_throw(self):
        if self.carrier.held and not self.lock:
            b = self.carrier.held[0]
            b.throw(self.carrier)
            if b is self.bomb.c:
                self.bomb.thrown()
            self.lock = 21

    def _boulder_dist(self, x, y):
        x0, y0, x1, y1 = self.blast["rock"]
        return math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1))

    # ---- frame -----------------------------------------------------------------------------
    def update(self, pressed):
        from rspc.engine import carry
        Scene.update(self, pressed)
        keys = self.keys if self.keys is not None else pygame.key.get_pressed()
        r, b = self.rocket, self.bomb
        self.stars.step()
        if self.fx is not None:
            self.fx[0] += 1
            if self.fx[0] >= self.blast_fx.end:
                self.fx = None
        if self.rock_timer is not None:
            self.rock_timer -= 1
            if self.rock_timer <= 0:
                self.rock_timer = None
                self._open_rock()
        if not b.gone:
            b.c.step(self._blocked)
        if b.tick() == "boom":
            self.fx = [0, b.x, b.y]
            if not self.rock_open and self._boulder_dist(b.x, b.y) <= self.BLAST_RADIUS:
                self.rock_timer = 10
        r.update(1 / 60, self.nokeys if self.lock else keys, self.solid)
        self.pot_step()
        if self.lock:
            self.lock -= 1
        dashing = r.state == "launch" and r.dash and r.dash["mode"] in ("burst", "fly", "slow") and not r.dash.get("freeze", 0)
        if dashing and b.c.state == carry.IDLE and not b.gone and abs(r.x - b.x) <= 16 and abs(r.y - b.y) <= 16:
            b.hit(r.dir)
            b.c.step(self._blocked)
            r.hit_stop()
            self.stars.spawn((r.x + b.x) / 2, (r.y + b.y) / 2)
        if r.state in ("idle", "walk") and not self.lock and not b.gone:
            if carry.try_catch(self.carrier, [b.c], rocket_z=int(r.z)):
                self.lock = 16
        self._sync()
        if not self.done and not getattr(self, "king", None):
            code = self.col.layer_code(r.x, r.y)
            link = self._links.get(str(code)) if 0x10 < code <= 0x1C else None
            if link and link.get("to") is not None:       # east (0x11) -> the leaf room, north (0x12) -> the platform room
                self.game.arrival = (link["x"], link["y"], link["layer"])
                self.done = "room:%d" % link["to"]
        if self.rock_open and not self.done:
            bx, by = self.BOXES[0]
            if not self.BOX_OPEN and abs(r.x - bx) <= 28 and abs(r.y - by) <= 28:
                self.done = "forest_room4_rescue"

    def draw(self, top, bottom):
        if self._hud_img is None:
            self.hud.draw(top, pygame.Surface((SW, SH)))
            self._hud_img = top.copy()
        top.blit(self._hud_img, (0, 0))
        cx, cy = self.camera()
        bottom.blit(self.stage, (0, 0), pygame.Rect(cx, cy, 256, 192))
        img, (ox, oy) = self.box_sprites.frame(4 if self.BOX_OPEN else 1, 0)
        for i, (bx, by) in enumerate(self.BOXES):
            if i == 0 and self.BOX_OPEN:
                img0, (ox0, oy0) = self.box_sprites.frame(4, 0)
                bottom.blit(img0, (int(bx - cx) + ox0, int(by - cy) + oy0))
            else:
                im, (a, b_) = self.box_sprites.frame(1, 0)
                bottom.blit(im, (int(bx - cx) + a, int(by - cy) + b_))
        shadow = self.rocket._shadow_surface()
        r, b = self.rocket, self.bomb
        if b.c.state == 138 or b.y > r.y:
            r.draw(bottom, (cx, cy))
            b.draw(bottom, (cx, cy), shadow)
        else:
            b.draw(bottom, (cx, cy), shadow)
            r.draw(bottom, (cx, cy))
        if self.fx is not None:
            f, ex, ey = self.fx
            ox = self.BLAST_CAM[0] - cx + (ex - self.BLAST_REF[0])
            oy = self.BLAST_CAM[1] - cy + (ey - self.BLAST_REF[1])
            for p, im in sorted(self.blast_fx.by_priority(f, 0).items(), reverse=True):
                bottom.blit(im, (int(ox), int(oy)))
        fx = self.stars.fx
        self.stars.fx = [[x - cx, y - cy, a] for x, y, a in fx]
        self.stars.draw(bottom)
        self.stars.fx = fx


class ForestRoom4After(ForestRoom4):
    """After the rescue: the boulder is gone, the box is open and Rocket carries Baron Blubba (actor type 168, npc07_king.bin) at 352.5,296. Delivering him to the way out is not ported."""
    START = (352.5, 296.0)
    OPEN = True
    BOX_OPEN = True

    def __init__(self, game):
        super().__init__(game)
        from rspc.engine.forest import SwotsyActor
        self.rocket.dir = 4
        self.king = SwotsyActor(game.assets.sprite_sets("npc07_king.bin"), self.START[0], self.START[1], g=30)
        self.king.c.grab(self.carrier, 0)

    def update(self, pressed):
        super().update(pressed)
        self.king.c.step(self._blocked)
        self.king.tick()
        r = self.rocket
        if 224.0 <= r.x <= 264.0 and r.y >= 368.0 and not self.done:
            self.done = "forest_back3"            # the south exit (terrain code 0x10): back to room 3 with Blubba

    def draw(self, top, bottom):
        super().draw(top, bottom)
        cx, cy = self.camera()
        self.king.draw(bottom, (cx, cy), self.rocket._shadow_surface())


class ForestTankPrep(StoryScene):
    """Room 81 (stage 81, 512 x 208, the room at the end of the platform rooms): Guaca Moly beside the Schleiman Tank asks "Ready to fight?" (msgdata.bin[68] messages 0 and 2) and offers to blow the Warrior Flute
    (msgdata.bin[102] message 1, Yes / No; the recording says Yes). Recorded from the real game (forest_tank_prep.json). The tank battle that follows is not ported -> End."""
    DATA_FILE = "forest_tank_prep.json"
    MSG_ENTRY = (68, 102)                                # message numbers run on: entry 68 has 20, so entry 102's message 1 is number 21
    NEXT = "end"


class ForestGameOver(CinematicScene):
    """Rocket's last heart is gone (recorded from the real game in room 70, forest_gameover.json, 1000 frames): after the knock-back the screen closes to a black oval, GAME OVER, Hooly's line
    (msgdata.bin[17] message 3, "Come on, Rocket! You can do better than that.") and the Results board with 0 slimes saved. Both screens are the game's own output. What follows the board
    (back to town) was not recorded -> End."""
    DATA_FILE = "forest_gameover.json"
    NEXT = "end"
    START = 0


class ForestRoom5(PotMixin, ForestPlay):
    """Room 5 (versus stage 70, 400 x 352; director id 0x46 has no code in the level director 0x0209c044): a leaf-covered clearing. Rocket arrives from room 4's east exit at 22,268.
    The leaf bed is the garden challenge's: a dash clears the 0x40 cells of terrain plane 1 and throws leaves (leaves.LeafField, ARM9 0x020c434c). Two moles (actor type 8, obj_mogu.bin) live here at
    136,208 and 194,208. Not ported yet: the moles' behaviour, whatever starts the Bough Beater scripts (messages 60-68, none of them started by 14 sweeps of the whole bed), the exits (0x10 at the west side)."""
    START = (22.0, 268.0)
    PHASE = 0
    NEXT = None
    STAGE_ID = 70
    MOLES = ((136.0, 208.0, 5), (194.5, 208.0, 0))              # (x, y, state): the first sits burrowed, the second is up and walking (it chases Rocket - not ported); positions read from the real game

    def __init__(self, game):
        Scene.__init__(self, game)
        from rspc.engine.leaves import LeafField, FxRenderer
        from rspc.engine.player import Rocket
        from rspc.rom import palettes
        self.st = next(s for s in game.assets.stage_table("versus") if s.id == self.STAGE_ID)
        self.stage, self.col, self.ld = game.assets.load_stage(self.st)
        self.size = self.stage.get_size()
        self.rocket = Rocket(game.assets.sprite_sets("sl_data.bin"), self.START)
        self.rocket.post_step = self.track_layer(self.col)
        self.keys = None
        d = json.loads((DATA / ForestRoom4Rescue.DATA_FILE).read_text())
        self.hud = type("Hud", (CinematicScene,), dict(PRELOADED=d))(game, start=0)
        self.hud.fade = 0
        self.hud.f = d["end"] - 1
        self._hud_img = None
        self.field = LeafField.from_loaded(self.ld, self.st)
        fx_sets = game.assets.sprite_sets("efc_data.bin")
        self.field.attach_fx(fx_sets)
        pal12 = palettes.rom_defaults().get(12)
        self.fx = FxRenderer(fx_sets, pal12) if pal12 else None
        self.mole_sets = game.assets.sprite_sets("obj_mogu.bin")[0]
        from rspc.engine.forest import MoleActor
        self.moles = [MoleActor(self.mole_sets, m[:2], m[2]) for m in self.MOLES]
        self.knock = None                                   # Rocket thrown by a mole's jump (start_knock)
        self.hp = 7                                         # hit points (the recorded state: 7 of 8); drawn as hearts (hud_hearts)
        self.invuln = 0                                     # actor +0xb0: counts down after a hit; Rocket blinks (hidden on odd values) and cannot be hurt meanwhile
        from rspc.engine.hud_hearts import HeartHud
        self.hearts = HeartHud(game.assets)

    def mole_step(self):
        """A dash that reaches a mole hits it (held 10 frames, like a bomb or a pot)."""
        r = self.rocket
        if not hasattr(self, "knock"):
            self.knock = None
        self.mole_fc = getattr(self, "mole_fc", 0) + 1
        if not hasattr(self, "mole_rng"):
            from rspc.engine.rng import GameRng
            self.mole_rng = GameRng()
        for i, m in enumerate(self.moles):
            m.update()
            dashing = r.state == "launch" and r.dash and r.dash["mode"] in ("fly", "slow") and not r.dash.get("freeze", 0)
            if dashing and abs(r.x - m.x) <= 16 and abs(r.y - m.y) <= 16 and m.hit((r.dash["dx"], r.dash["dy"])):
                r.hit_stop()
                continue
            m.think((r.x, r.y), self.mole_fc, getattr(self, "MOLE_SLOTS", [8 + k for k in range(len(self.moles))])[i], self.mole_rng)
            # the jump reaches Rocket (measured: contact when the mole is ~4 px from him along the jump, ~12 px across): he is knocked along the jump (rocket_knock.json)
            if m.state == 2 and not self.knock and self.invuln == 0 and not getattr(m, "hit_rocket", False):
                ax, ay = (abs(r.y - m.y), abs(r.x - m.x)) if m.atk["dir"][1] else (abs(r.x - m.x), abs(r.y - m.y))
                if ax <= 4.25 and ay <= 12:
                    m.hit_rocket = True
                    self.start_knock(m.atk["dir"])
            if m.state != 2:
                m.hit_rocket = False

    def start_knock(self, direction):
        """Rocket is hurt (hit points -1) and thrown along `direction`: the recorded two-hop slide (rspc/data/rocket_knock.json: offset along the direction, height 24.8, 44 frames); no input meanwhile."""
        if not hasattr(self, "_knock_frames"):
            self._knock_frames = json.loads((DATA.parent / "rocket_knock.json").read_text())["frames"]
        r = self.rocket
        self.knock = {"t": 0, "dir": direction, "x0": r.x, "y0": r.y}
        self.invuln = 59                                    # measured: 59 in the frame after the hit, one less per frame
        r.state, r.dash, r.vx, r.vy = "hurt", None, 0.0, 0.0
        self.hp = max(getattr(self, "hp", 7) - 1, 0)

    def knock_step(self):
        k = self.knock
        if not k:
            return False
        frames = self._knock_frames
        dx, z = frames[min(k["t"], len(frames) - 1)]
        r = self.rocket
        r.x, r.y, r.z = k["x0"] + dx * k["dir"][0], k["y0"] + dx * k["dir"][1], z
        from rspc.engine.player import WALK
        r._play("hurt", WALK, 8 + r.dir % 8)                # measured: the hurt pose is anim 8 + facing of the walking set (anim 9 while facing 1)
        k["t"] += 1
        self.invuln = max(self.invuln - 1, 0)
        if k["t"] >= len(frames):
            self.knock, r.state, r.z = None, "idle", 0
            if self.invuln < 30:                            # back in the normal state the game raises a short timer to its minimum (the type's +0x52 = 30) before counting on
                self.invuln = 30
            if self.hp <= 0 and not self.done:
                self.done = "forest_gameover"
        return True

    BUSH_CODES = (0x5C, 0x5D, 0x5E)                      # terrain plane 1: tall-grass objects. 0x5c = the object's corner cell, 0x5d = a cell right of it, 0x5e = a cell below it (plane 0 marks them solid)
    BUSH_FREEZE = 9                                      # frames a dash is held up by a bush (measured in room 1: actor +0xc2 = 9, then counting down); the game also plays sound 0x93

    def _bush_origin(self, x, y):
        """ARM9 0x020c191c: walk from a 0x5d / 0x5e cell to the object's 0x5c corner cell (0x5e: one row up, 0x5d: one column left); None when the cell is not a bush."""
        tx, ty = int(x) >> 3, int(y) >> 3
        for _ in range(16):
            code = self.col.layer_code(tx * 8, ty * 8)
            if code == 0x5E:
                ty -= 1
            elif code == 0x5D:
                tx -= 1
            elif code == 0x5C:
                return tx, ty
            else:
                return None
        return None

    DASH_PASS = (0x58, 0x5C, 0x5D, 0x5E)                 # a dash goes through bushes (it is held up in them, see update); walking does not

    def update(self, pressed):
        from rspc.engine.assets import pil_to_surface
        Scene.update(self, pressed)
        keys = self.keys if self.keys is not None else pygame.key.get_pressed()
        r = self.rocket
        if not self.knock_step():
            r.update(1 / 60, keys, self.solid)
            self.invuln = max(self.invuln - 1, 0)
        if r.state == "launch" and r.dash and r.dash["mode"] in ("fly", "slow") and not r.dash.get("freeze", 0):
            origin = self._bush_origin(r.x, r.y + 8)
            if origin is not None and origin != getattr(self, "_bush_hit", None):
                self._bush_hit = origin
                r.bush_hit(self.BUSH_FREEZE)
                from rspc.engine.audio import play_se
                play_se(0x93)
        elif r.state != "launch":
            self._bush_hit = None
        self.pot_step()
        self.mole_step()
        dsh = r.dash
        dirty = self.field.step(r.x, r.y, r.state, (dsh["dx"], dsh["dy"]) if dsh else None,
                                flying=bool(dsh) and dsh["mode"] in ("fly", "slow") and r.state == "launch")
        if self.field.dirty or dirty:
            self.field.dirty.clear()
            self.stage = pil_to_surface(self.field.composite(self.ld, self.st))

    def draw(self, top, bottom):
        if self._hud_img is None:
            self.hud.draw(top, pygame.Surface((SW, SH)))
            self._hud_img = top.copy()
        top.blit(self._hud_img, (0, 0))
        cx, cy = self.camera()
        bottom.blit(self.stage, (0, 0), pygame.Rect(cx, cy, 256, 192))
        for m in self.moles:
            m.draw(bottom, (cx, cy))
        if not (self.invuln & 1):                           # the blink after a hit: hidden on odd timer values (measured)
            self.rocket.draw(bottom, (cx, cy))
        if self.fx:
            self.fx.draw(bottom, self.field.particles, (cx, cy))
        self.hearts.draw(bottom, self.hp)


class ForestRoomN(ForestRoom5):
    """Any further room of Forewood Forest as a walkable room (versus stage `sid`; the rooms north / east of room 4, found by walking the real game's exits - rspc/data/forest_rooms.json: for every
    exit code of a stage (terrain plane 1, 0x10..0x1c) the room it leads to and where Rocket appears). Terrain, leaf beds (0x40 cells) and exits only: actors, scripts and enemies of these rooms
    are not ported. Rooms 64..67 (the story rooms) are entered through their own scenes."""
    SCENES = {67: "forest_room4"}                       # coming back to room 4 the boulder is already gone

    def __init__(self, game, sid):
        self.STAGE_ID = sid
        arr = game.arrival or (22.0, 268.0, 0)
        game.arrival = None                                # consumed
        self.START = (arr[0], arr[1])
        from rspc.rom.spawns import room_spawns
        spawn0 = room_spawns(game.rom, sid)
        self.MOLE_SLOTS = [e["slot"] for e in spawn0 if e["type"] == 8 and e["slot"] < 63]
        self.MOLES = tuple((float(e["x"]), float(e["y"]), 0) for e in spawn0 if e["type"] == 8 and e["slot"] < 63)     # type 8 spawns (slot 63 is a special one: left out)
        super().__init__(game)
        self.rocket.layer = arr[2]
        for m in self.moles:                                # a mole standing on a leaf bed starts burrowed (state 5, as the real one at 136,208 in room 70)
            if self.col.layer_code(m.x, m.y) in (0x40, 0x41):
                m.state = 5
                m.sprite.set_anim(4)
        info = json.loads((DATA.parent / "forest_rooms.json").read_text()).get(str(sid), {})
        self.links = {k: v for k, v in info.items() if k != "actors"}
        from rspc.rom.spawns import room_spawns
        spawn = spawn0
        self.statics = self._make_statics(game, [(e["type"], e["x"], e["y"]) for e in spawn if e["type"] not in self.ITEM_TYPES and e["type"] != 8])     # the room's own spawn list, read from mon_data.bin
        self._make_items(game, [e for e in spawn if e["type"] in self.ITEM_TYPES])
        self.leaf = bool(self.field.leaf_tiles)

    def update(self, pressed):
        super().update(pressed)
        self._items_update()
        r = self.rocket
        code = self.col.layer_code(r.x, r.y)
        if self.STAGE_ID == 81 and not self.done and 200.0 <= r.x <= 300.0 and 90.0 <= r.y <= 150.0:
            self.done = "forest_tank_prep"
        if 0x10 <= code <= 0x1C and not self.done:
            link = self.links.get(str(code))
            if link and link.get("to") is not None:
                nxt = link["to"]
                self.game.arrival = (link["x"], link["y"], link["layer"])
                self.done = self.SCENES.get(nxt, "room:%d" % nxt)

    ITEM_TYPES = (41, 38, 72)                           # the generic object family (handler 0x020961f8) seen in the forest rooms: apple, arrow, club

    def _make_items(self, game, entries):
        from rspc.engine import carry
        from rspc.engine.effects import Stars
        from rspc.engine.forest import ItemActor
        from rspc.rom import actors as A
        types = getattr(game, "_actor_types", None)
        if types is None:
            types = game._actor_types = {t.id: t for t in A.read_types(game.rom.arm9())}
        self.items = [ItemActor(game.assets.sprite_sets(types[e["type"]].pack), e["x"], e["y"], types[e["type"]].gravity) for e in entries]
        self.item_carrier = carry.Carrier(box_z=6)
        self.item_stars = Stars(game.rom)
        self.item_lock = 0
        self.rocket.on_throw = self._item_throw

    def _item_throw(self):
        if self.item_carrier.held and not self.item_lock:
            self.item_carrier.held[0].throw(self.item_carrier)
            self.item_lock = 21

    def _items_update(self):
        from rspc.engine import carry
        r, c = self.rocket, self.item_carrier
        blocked = lambda x, y: self.col.solid(x / 256.0, y / 256.0)
        self.item_stars.step()
        for it in self.items:
            it.c.step(blocked)
            it.tick()
        if self.item_lock:
            self.item_lock -= 1
        dashing = r.state == "launch" and r.dash and r.dash["mode"] in ("burst", "fly", "slow") and not r.dash.get("freeze", 0)
        if dashing:
            for it in self.items:
                if it.c.state == carry.IDLE and abs(r.x - it.x) <= 16 and abs(r.y - it.y) <= 16:
                    it.c.knock(r.dir, 5)
                    it.c.step(blocked)
                    r.hit_stop()
                    self.item_stars.spawn((r.x + it.x) / 2, (r.y + it.y) / 2)
                    break
        if r.state in ("idle", "walk") and not self.item_lock:
            carry.try_catch(c, [it.c for it in self.items], rocket_z=int(r.z))
        c.x, c.y, c.z = int(r.x * 256), int(r.y * 256), int(r.z)
        c.vx, c.vy, c.dir = int(r.vx * 256), int(r.vy * 256), r.dir

    PACKS = {1: "obj_momo.bin", 2: "obj_ikke.bin", 4: "toy_toro.bin", 5: "toy_bomb.bin", 8: "obj_mogu.bin", 25: "obj_nyan.bin", 26: "toy_jyalasi.bin", 37: "toy_takara.bin", 38: "toy_allow.bin",
             41: "toy_apple.bin", 64: "obj_p_momo2.bin", 65: "obj_p_mogu2.bin", 66: "obj_p_nyan2.bin", 72: "toy_konbou.bin", 9: "toy_sbox.bin"}

    def _make_statics(self, game, actors):
        """The room's actors as they stand when it is entered (spawn list of mon_data.bin): drawn still, first frame of their first animation, whatever the type (sprite pack from the actor
        type table). Their behaviour is not ported (rspc/engine/registry.py says which types are)."""
        from rspc.engine.player import SpriteActor
        from rspc.rom import actors as A
        types = getattr(game, "_actor_types", None)
        if types is None:
            types = game._actor_types = {t.id: t for t in A.read_types(game.rom.arm9())}
        out = []
        for typ, x, y in actors:
            ty = types.get(typ)
            if ty is None or typ == 12 or typ == 115 or not ty.pack.endswith(".bin") or ty.pack.startswith("?"):
                continue
            try:
                sets = game.assets.sprite_sets(ty.pack)
                sset = sets[1] if typ == 9 and len(sets) > 1 else sets[0]
                out.append((SpriteActor(sset, (x, y), 0), typ))
            except Exception:
                continue
        return out

    def draw(self, top, bottom):
        super().draw(top, bottom)
        cx, cy = self.camera()
        for sa, typ in sorted(self.statics, key=lambda a: a[0].y):
            if cx - 40 <= sa.x <= cx + 296 and cy - 40 <= sa.y <= cy + 232:
                sa.draw(bottom, (cx, cy))
        shadow = self.rocket._shadow_surface()
        for it in self.items:
            it.draw(bottom, (cx, cy), shadow)
        fx = self.item_stars.fx
        self.item_stars.fx = [[x - cx, y - cy, a] for x, y, a in fx]
        self.item_stars.draw(bottom)
        self.item_stars.fx = fx


class ForestTrip2(ForestPlay):
    """The second trip, first room (versus stage 64) with everything as it was left: the box open, Swotsy gone, Rocket at 200,144 after the entry script; the way north (x 650..740, y <= 12) leads on
    to room 2, whose scenes are all done. The HUD is the recorded one (14 slimes to go)."""
    START = (200.0, 144.0)
    PHASE = 0
    NEXT = "forest_trip2_room2"

    def __init__(self, game):
        super().__init__(game)
        d = json.loads((DATA / DayTwoTrip.DATA_FILE).read_text())
        self.hud = type("Hud", (CinematicScene,), dict(PRELOADED=d))(game, start=0)
        self.hud.fade = 0
        self.hud.f = d["end"] - 1
        self._hud_img = None
        self.box_sprites = game.assets.sprite_sets("toy_sbox.bin")[1]
        self.leaving = 0

    def update(self, pressed):
        if self.leaving:
            self.leaving += 1
            if self.leaving > 20:
                self.done = self.NEXT
            Scene.update(self, pressed)
            return
        super().update(pressed)
        r = self.rocket
        if r.y <= 12 and 650 <= r.x <= 740:
            self.leaving = 1

    def draw(self, top, bottom):
        if self._hud_img is None:
            self.hud.draw(top, pygame.Surface((SW, SH)))
            self._hud_img = top.copy()
        top.blit(self._hud_img, (0, 0))
        cx, cy = self.camera()
        bottom.blit(self.stage, (0, 0), pygame.Rect(cx, cy, 256, 192))
        img, (ox, oy) = self.box_sprites.frame(4, 0)
        bottom.blit(img, (int(self.BOX[0] - cx) + ox, int(self.BOX[1] - cy) + oy))
        self.rocket.draw(bottom, (cx, cy))
        if self.leaving:
            ov = pygame.Surface((SW, SH)); ov.fill((0, 0, 0)); ov.set_alpha(min(255, self.leaving * 13)); bottom.blit(ov, (0, 0))


class ForestRoom2Trip(ForestRoom2Done):
    """Second trip, room 2: nothing left to trigger; the way east is open (Stony is home) -> room 3."""
    START = (230.625, 1068.0)
    FADE_IN = 20
    EXIT_NEXT = "forest_trip2_room3"


class ForestRoom3Trip(ForestRoom3):
    """Second trip, room 3: the scenes are done, the box is empty, the carts run, the post at 952,48 is gone: the corridor north (x 928..968, y <= 8) leads to the room that is not ported yet -> End."""
    START = (13.5, 474.0)
    FADE_IN = 20
    LOOKED = True
    GATED = True
    T0 = 9000
    PYLON = (952.0, -9999.0, 0.0, 0.0)
    BOX = (240.0, -9999.0, 0.0, 0.0)

    def update(self, pressed):
        super().update(pressed)
        r = self.rocket
        if r.y <= 8 and 928 <= r.x <= 968 and not self.done:
            self.done = "forest_room4_entry"


class KingBack:
    """Rocket carries Baron Blubba (actor type 168, npc07_king.bin, gravity 30) back through the rooms (measured: leaving room 4 at its south exit x 224..264, y >= 368 puts Rocket at 944,21 in room 3
    (script 0x138b, fade); room 3's west exit (x <= 8, y 448..504) at 616,812 in room 2 (script 0x1199); room 2's south exit (x 192..248, y >= 1072) at 684,13 in room 1 (script 0x497)).
    Mixed in before a room class; BACK_ZONE = (x0, x1, y0, y1, scene) is the exit towards the entrance."""
    BACK_ZONE = None
    HOLD_Y = None                                      # a room whose far exit is shut while he is carried

    def __init__(self, game):
        super().__init__(game)
        from rspc.engine import carry
        from rspc.engine.forest import SwotsyActor
        self.king_carrier = carry.Carrier(box_z=6)
        self.king = SwotsyActor(game.assets.sprite_sets("npc07_king.bin"), self.rocket.x, self.rocket.y, g=30)
        self.king.c.grab(self.king_carrier, 0)
        self.king.c.state = carry.CARRIED
        self.king.c.flags |= carry.F_ATTACHED
        self.rocket.dir = 4

    def _king_sync(self):
        r, c = self.rocket, self.king_carrier
        c.x, c.y, c.z = int(r.x * 256), int(r.y * 256), int(r.z)
        c.vx, c.vy, c.dir = int(r.vx * 256), int(r.vy * 256), r.dir

    def update(self, pressed):
        self.king.c.step(lambda x, y: False)
        self.king.tick()
        super().update(pressed)
        if self.HOLD_Y is not None and self.rocket.y < self.HOLD_Y:
            self.rocket.y = self.HOLD_Y
            self.done = None
        self._king_sync()
        if self.BACK_ZONE and not self.done:
            x0, x1, y0, y1, nxt = self.BACK_ZONE
            if x0 <= self.rocket.x <= x1 and y0 <= self.rocket.y <= y1:
                self.done = nxt

    def draw(self, top, bottom):
        super().draw(top, bottom)
        cx, cy = self.camera()
        self.king.draw(bottom, (cx, cy), self.rocket._shadow_surface())


class ForestRoom3Back(KingBack, ForestRoom3Trip):
    """Room 3 on the way back with Blubba: in at 944,21; the corridor north is shut (the rescue is done), the way west (x <= 8, y 448..504) leads to room 2."""
    START = (944.0, 21.0)
    BACK_ZONE = (0.0, 9.5, 448.0, 504.0, "forest_back2")      # (measured exit x <= 8; the port's Rocket stops at x 9.0 against the room edge - found by the input-only bot - so the zone is widened to the wall)
    HOLD_Y = 10.0


class ForestRoom2Back(KingBack, ForestRoom2Trip):
    """Room 2 on the way back: in at 616,812; the way south (x 192..248, y >= 1072) leads to room 1."""
    START = (616.0, 812.0)
    BACK_ZONE = (192.0, 248.0, 1072.0, 1200.0, "forest_back1")
    EXIT_ZONE = (-9.0, -8.0, -9.0, -8.0)


class ForestRoom1Back(KingBack, ForestTrip2):
    """Room 1 on the way back: in at 684,13; the entrance (x < 160: measured, the script 0x4df starts at x 158) asks "Return to town?" (msgdata.bin[7] message 32, Yes / No);
    Yes -> the recorded return (ForestReturn)."""
    START = (684.0, 13.0)
    BACK_ZONE = (-50.0, 158.0, 100.0, 180.0, "forest_return")
    HOLD_Y = 13.0


class TownTank(CinematicScene):
    """The Platypunks' tank rolls in and Boingburg's skyline shows the shelling (frames 2884-3775 of the attack, recorded from the real game)."""
    DATA_FILE = "town_tank.json"
    NEXT = "town_attack2"
    START = 14                                       # the recording began 14 frames before TownAttack's last (the flash begins at 14)
    LAST = 906                                       # frame 3776 of the attack: Big Daddy and the square again


class GardenLose(StoryScene):
    """Time is up: the screen fades to the garden (leaves still lying there), Hooly complains and Bo cheers Rocket on (messages 8 and 9), then the game goes back to the Elasto Blast
    lesson ("Give Elasto Blast a go!") before the next try - as recorded from a real time-out (rspc/data/scenes/garden_lose.json)."""
    DATA_FILE = "garden_lose.json"
    NEXT = "tutorial"


class End(Scene):
    def __init__(self, game):
        super().__init__(game)
        self.font = pygame.font.SysFont(None, 16)

    def update(self, pressed):
        super().update(pressed)
        if pressed & {pygame.K_RETURN, pygame.K_SPACE, pygame.K_z}:
            self.done = "quit"

    def draw(self, top, bottom):
        top.fill((0, 0, 0)); bottom.fill((0, 0, 0))
        for k, t in enumerate(["Day 2 and the second trip into Forewood", "Forest are in as far as the corridor north", "of the third room; the rooms beyond it (the", "other 14 prisoners) are not ported yet.", "", "Press Z to quit."]):
            bottom.blit(self.font.render(t, True, (230, 230, 230)), (16, 60 + 16 * k))
