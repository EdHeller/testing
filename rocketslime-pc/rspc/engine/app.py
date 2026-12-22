# app.py -- dev viewer + tiny room scene
import os, sys, pygame
from rspc.engine.assets import Assets
from rspc.engine.player import SpriteActor, Rocket
from rspc.engine.leaves import LeafField, FxRenderer

DS_W, DS_H, SCALE = 256, 192, 3
HELP_VIEWER = ("TAB pack  [ ] set  A/D or </> anim  W/S or ^/v palette  H flip  Q/E rotate  "
               "SPACE pause  F2 room  ESC quit")
HELP_LEAF = "Z=A: hop; Z+arrow 16f+ then release = dash  X=B toss  R restart  F2 mode"
HELP_ROOM = "arrows/WASD move  Z=A (hop / Z+arrow charge)  X=B toss  G bg  F2 mode"


LAST_CLEAR_FRAMES = 3600          # frames the last cleared challenge took (the result card shows them)
CLEAN_SWEEP_FRAMES = 210          # the CLEAN SWEEP banner stays up this long (measured in the emulator) before the result cards


def clean_sweep_banner(assets):
    """The CLEAN SWEEP lettering is a pre-rendered bitmap in the ROM (efc_data.bin entry 70), drawn by the game as three 64x32 objects at (31, 69), (95, 69), (159, 69);
    the three objects and where their tiles come from are in rspc/data/scenes/clean_sweep.json (tools/emu_record_oam.py)."""
    import json
    from pathlib import Path
    from rspc.engine.oamreplay import OamReplay
    d = json.loads((Path(__file__).resolve().parent.parent / "data" / "scenes" / "clean_sweep.json").read_text())
    return OamReplay(d, assets).frame(0, 0)


def run(rom):
    headless = bool(os.environ.get("RSPC_SHOT"))
    if headless:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    screen = pygame.display.set_mode((DS_W * SCALE, DS_H * SCALE))
    pygame.display.set_caption("Rocket Slime PC -- dev build")
    frame = pygame.Surface((DS_W, DS_H))
    font = pygame.font.Font(None, 14)
    assets = Assets(rom)

    packs = [p for p in assets.pack_names() if assets.sprite_sets(p)]
    pi = packs.index("sl_data.bin") if "sl_data.bin" in packs else 0
    si = 0
    mode = os.environ.get("RSPC_MODE", "viewer")
    gi = 0
    paused = False
    banner = None

    def cur_set():
        return assets.sprite_sets(packs[pi])[si]

    player = SpriteActor(cur_set(), (DS_W // 2, DS_H // 2 + 20))
    rocket = Rocket(assets.sprite_sets("sl_data.bin"), (DS_W // 2, DS_H // 2 + 20)) \
        if "sl_data.bin" in packs else None
    rooms = assets.playable_stages("story")
    gi = next((i for i, st in enumerate(rooms) if st.id == 40), 0)
    bg_surf = None
    col = None
    clock = pygame.time.Clock()
    n_frames = 0
    shot = os.environ.get("RSPC_SHOT")
    max_frames = int(os.environ.get("RSPC_FRAMES", "0")) or None

    leaf = None            # leaf challenge state: dict(field, st, ld, surf, col, frames, started)

    def start_leaf():
        sid = int(os.environ.get("RSPC_STAGE", "33"))
        st = next(x for x in assets.stage_table("versus") if x.id == sid)
        surf, col_, ld = assets.load_stage(st)
        field = LeafField.from_loaded(ld, st)
        water = None
        if len(ld.terrain) > 1 and any(v & 0x40 for v in ld.terrain[0]):
            from rspc.engine.water import WaterFx
            water = WaterFx(ld.terrain[0], ld.terrain[1], st.w, st.h)
            from rspc.engine.player import DIRS
            water.leaf_spawn = lambda x, y: field.spawn_leaf(x, y, *DIRS[rocket.dir])
        fx_sets = assets.sprite_sets("efc_data.bin")
        field.attach_fx(fx_sets)
        from rspc.rom import palettes
        pal12 = palettes.rom_defaults().get(12)
        fx = FxRenderer(fx_sets, pal12) if pal12 else None
        start = {33: (64.0, 56.0), 66: (441.0, 149.0)}.get(sid, (64.0, 56.0))
        rocket.x, rocket.y, rocket.vx, rocket.vy = start[0], start[1], 0.0, 0.0
        rocket.state, rocket.dash = "idle", None
        cart = dict(x=792.0, y=104.0, spr=next((x for x in assets.sprite_sets("toy_toro.bin")), None)) if water else None
        hud = None
        if os.environ.get("RSPC_RETURN_ON_CLEAR"):                  # story mode: the real HUD (Hooly's record + the running timer), replayed from the recorded OBJ output
            import json
            from pathlib import Path
            from rspc.engine.oamreplay import OamReplay
            hud = OamReplay(json.loads((Path(__file__).resolve().parent.parent / "data" / "scenes" / "challenge_hud.json").read_text()), assets)
        return dict(hud=hud, field=field, st=st, ld=ld, surf=surf, col=col_, frames=0, started=bool(hud), done=False, dirty=False, fx=fx,
                    water=water, cart=cart, prev=start)

    def reload_player():
        nonlocal player
        player = SpriteActor(cur_set(), (player.x, player.y))

    while True:
        dt = clock.tick(60) / 1000 if not headless else 1 / 60
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                return
            if ev.type != pygame.KEYDOWN:
                continue
            k, shift = ev.key, ev.mod & pygame.KMOD_SHIFT
            if k == pygame.K_ESCAPE:
                return
            elif k == pygame.K_TAB:
                pi = (pi + (-1 if shift else 1)) % len(packs); si = 0; reload_player()
            elif k == pygame.K_LEFTBRACKET:
                si = (si - 1) % len(assets.sprite_sets(packs[pi])); reload_player()
            elif k == pygame.K_RIGHTBRACKET:
                si = (si + 1) % len(assets.sprite_sets(packs[pi])); reload_player()
            elif mode == "viewer" and k in (pygame.K_a, pygame.K_LEFT):
                player.set_anim(player.anim_id - 1)
            elif mode == "viewer" and k in (pygame.K_d, pygame.K_RIGHT):
                player.set_anim(player.anim_id + 1)
            elif mode == "viewer" and k in (pygame.K_w, pygame.K_UP):
                player.pal_bank = (player.pal_bank + 1) % max(1, len(cur_set().pal) // 16)
            elif mode == "viewer" and k in (pygame.K_s, pygame.K_DOWN):
                player.pal_bank = (player.pal_bank - 1) % max(1, len(cur_set().pal) // 16)
            elif k == pygame.K_q:
                player.angle = (player.angle - 8) & 255
            elif k == pygame.K_e:
                player.angle = (player.angle + 8) & 255
            elif k == pygame.K_h:
                player.flip = not player.flip
            elif k == pygame.K_SPACE:
                paused = not paused
            elif k == pygame.K_F2:
                mode = {"viewer": "room", "room": "leaf", "leaf": "viewer"}[mode]
            elif k == pygame.K_r and mode == "leaf":
                leaf = None
            elif k == pygame.K_g and rooms:
                gi = (gi + 1) % len(rooms); bg_surf = None; col = None
        keys = pygame.key.get_pressed()
        actor = player
        if mode == "room" and rocket:
            actor = rocket
            if col is None:
                bg_surf, col_, _ld = assets.load_stage(rooms[gi])
                col = col_ or False
                if col:
                    rocket.x, rocket.y = col.find_open(rocket.x + 200, rocket.y + 100)
            if not paused:
                rocket.update(dt, keys, col.solid if col else None)
        elif mode == "leaf" and rocket:
            actor = rocket
            if leaf is None:
                leaf = start_leaf()
            if not paused:
                rocket.update(dt, keys, leaf["col"].solid if leaf["col"] else None)
                moved = rocket.state not in ("idle",) or any(keys[k_] for k_ in (pygame.K_z,))
                if moved:
                    leaf["started"] = True
                if leaf["started"] and not leaf["done"]:
                    leaf["frames"] += max(1, int(round(dt * 60)))
                dsh = rocket.dash
                if leaf["water"]:
                    leaf["water"].step(leaf["prev"][0], leaf["prev"][1], walking=rocket.state == "walk")
                    leaf["prev"] = (rocket.x, rocket.y)
                    c = leaf["cart"]
                    c["x"] -= 1.0
                    if c["x"] < 168:
                        c["x"] = 792.0
                    leaf["water"].cart_trail(c["x"], c["y"], 4)
                if leaf["field"].step(rocket.x, rocket.y, rocket.state, (dsh["dx"], dsh["dy"]) if dsh else None,
                                      flying=bool(dsh) and dsh["mode"] in ("fly", "slow") and rocket.state == "launch"):
                    leaf["dirty"] = True
                if leaf["field"].dirty:
                    leaf["field"].dirty.clear(); leaf["dirty"] = True
                if leaf["dirty"]:
                    from rspc.engine.assets import pil_to_surface
                    leaf["surf"] = pil_to_surface(leaf["field"].composite(leaf["ld"], leaf["st"])); leaf["dirty"] = False
                if leaf["field"].swept():
                    if not leaf["done"]:
                        global LAST_CLEAR_FRAMES
                        LAST_CLEAR_FRAMES = leaf["frames"]
                    leaf["done"] = True
                if not leaf["done"] and leaf["frames"] >= 3600 and os.environ.get("RSPC_RETURN_ON_CLEAR"):
                    return "failed"                   # Hooly's 60 seconds are up
                if leaf["done"]:
                    leaf["done_frames"] = leaf.get("done_frames", 0) + 1
                    if leaf["done_frames"] > CLEAN_SWEEP_FRAMES and os.environ.get("RSPC_RETURN_ON_CLEAR"):
                        return "cleared"          # the story shell goes on with Hooly's reaction
        elif not paused:
            player.update(dt)
        frame.fill((24, 24, 32))
        cam = (0, 0)
        if mode == "room" and rooms and bg_surf is not None:
            cam = (max(0, min(bg_surf.get_width() - DS_W, int(actor.x - DS_W // 2))),
                   max(0, min(bg_surf.get_height() - DS_H, int(actor.y - DS_H // 2))))
            frame.blit(bg_surf, (0, 0), pygame.Rect(cam, (DS_W, DS_H)))
        elif mode == "leaf" and leaf is not None:
            sw, sh = leaf["surf"].get_size()
            cam = (max(0, min(sw - DS_W, int(rocket.x - DS_W // 2))), max(0, min(sh - DS_H, int(rocket.y - DS_H // 2))))
            frame.blit(leaf["surf"], (0, 0), pygame.Rect(cam, (DS_W, DS_H)))
        elif mode == "viewer":
            player.x, player.y = DS_W // 2, DS_H // 2 + 24
        if mode == "leaf" and leaf is not None and leaf["fx"]:
            if leaf["water"]:
                leaf["fx"].draw_ripples(frame, leaf["water"].ripples, cam)
                c = leaf["cart"]
                if c["spr"] is not None:
                    img, (ox, oy) = c["spr"].frame(7, 0)
                    frame.blit(img, (int(c["x"] - cam[0]) + ox, int(c["y"] - cam[1]) + oy))
            leaf["fx"].draw(frame, leaf["field"].particles, cam, layer="low")      # landed leaves: OBJ priority 2, behind Rocket
        actor.draw(frame, cam)
        if mode == "leaf" and leaf is not None:
            if leaf["fx"]:
                leaf["fx"].draw(frame, leaf["field"].particles, cam, layer="high")  # leaves above 16 px (priority 1) and the dust
            else:                         # no palette: coloured dots
                for p_ in leaf["field"].particles:
                    pygame.draw.rect(frame, (214, 90, 24), (int(p_.x), int(p_.screen_y), 3, 3))
        if mode == "leaf" and leaf is not None and leaf.get("hud"):
            frame.blit(leaf["hud"].frame(67 + min(leaf["frames"], 3600), 0), (0, 0))
            hud = f"leaves left {leaf['field'].remaining():3d}" + ("   CLEAR!" if leaf["done"] else "")
        elif mode == "leaf" and leaf is not None:
            fr = leaf["frames"]
            hud = (f"LEAVES {leaf['field'].remaining():3d} left   time {fr // 3600}:{fr // 60 % 60:02d}.{fr % 60 * 100 // 60:02d}   "
                   f"record 1:00.00" + ("   CLEAR!" if leaf["done"] else ""))
        elif mode == "room" and rocket:
            a = rocket.actor.anim
            hud = (f"stage {rooms[gi].id}  Rocket  state {rocket.state}  dir {rocket.dir}  charge {rocket.charge:.2f}  "
                   f"anim {rocket.actor.anim_id} step {a.idx}/{a.count}  Z=stretch/launch")
        else:
            a = player.anim
            hud = (f"{cur_set().name}  anim {player.anim_id}/{len(cur_set().bank.anims) - 1}  "
                   f"step {a.idx}/{a.count}  frame {a.frame}  left {a.left}  pal {player.pal_bank}")
        frame.blit(font.render(hud, True, (255, 255, 255), (0, 0, 0)), (2, DS_H - 26 if (mode == "leaf" and leaf is not None and leaf.get("hud")) else 2))
        help_ = HELP_LEAF if mode == "leaf" else HELP_ROOM if mode == "room" else HELP_VIEWER
        frame.blit(font.render(help_, True, (200, 200, 200), (0, 0, 0)), (2, DS_H - 12))
        if mode == "leaf" and leaf is not None and leaf["done"] and os.environ.get("RSPC_RETURN_ON_CLEAR"):
            if banner is None:
                banner = clean_sweep_banner(assets)
            frame.blit(banner, (0, 0))
        pygame.transform.scale(frame, screen.get_size(), screen)
        pygame.display.flip()
        n_frames += 1
        if max_frames and n_frames >= max_frames:
            if shot:
                pygame.image.save(screen, shot)
            return


class _NoKeys:
    def __getitem__(self, _):
        return 0
