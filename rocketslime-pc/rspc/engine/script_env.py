"""An actor-table environment for the script VM (script.ScriptVM): chapter flags, the 64 actor slots as plain field stores (what the lifted handlers poke: state +0xb6, layer +0x23, type +0xb4 ...), the two actor aliases,
messages / sounds as an event list, and the command types ported in script_cmds.py. Scenes can subclass it and map the field writes onto their own actors (`on_poke`); commands the port does not have yet are
counted in `unported` and finish at once (like the VM's default), so a whole script can be run to see how far it gets (tools/run_scripts.py)."""
from rspc.engine import script
from rspc.engine import script_cmds


class TableActor:
    def __init__(self, env, ident):
        self.env, self.ident, self.mem = env, ident, {}

    def poke(self, off, v):
        self.mem[off] = v
        self.env.on_poke(self.ident, off, v)

    def peek(self, off):
        return self.mem.get(off, 0)

    def set_anim(self, anim, direction):
        self.mem[0xA8], self.mem[0xB5] = anim, direction & 0xFF
        self.env.events.append(("anim", self.ident, anim, direction))


class ActorEnv(script.Env):
    PER_FRAME = {4, 10, 16, 22, 23, 31}

    def __init__(self, flags=(), aliases=None, language=1, arm9=None):
        self.arm9 = arm9                      # the ARM9 image, for ops that look ids up in the game's own tables
        self.flags = set(flags)
        self.actors = {}
        self.aliases = {0x64: 0, 0x65: 0, **(aliases or {})}
        self.lang = language
        self.events = []                      # ("message", entry, offset), ("sound", id), ("anim", actor, anim, dir) in order
        self.unported = {}                    # command type -> times started without a port
        self.unported_ops = {}                # script command 18 operation -> times started without a port (actor_ops.py)
        self.globals, self.display, self.ram = {}, {}, {}   # port-side state written by the ported actor ops
        self.async_next = None
        from rspc.engine.rng import GameRng
        self.rng = GameRng(1)                 # the game's random generator (seed it with the state of the room entry)

    # -- what script_cmds.py asks for ---------------------------------------------------------------
    def flag_set(self, n): self.flags.add(n)
    def flag_clear(self, n): self.flags.discard(n)
    def flag_get(self, n): return n in self.flags
    def actor(self, i): return self.actors.setdefault(i, TableActor(self, i))
    def alias(self, i): return self.aliases[i]
    def language(self): return self.lang
    def result(self): return self.ram.get((0x02213F18, 1), 1)

    def on_poke(self, ident, off, v):
        pass

    # -- the VM's hooks ---------------------------------------------------------------------------------
    def start(self, vm, slot, cmd):
        if cmd.type == 52:                                    # put the actor in the middle of the screen (0x020a7cac): [actor] x := camera x + 0x8000, y := camera y + 0x6000 (24.8)
            a = self.actor(script_cmds.resolve_actor(self, cmd.u8(0)))
            cx, cy = getattr(self, "camera", (0, 0))
            a.poke(0, (cx + 0x8000) & 0xFFFFFFFF), a.poke(4, (cy + 0x6000) & 0xFFFFFFFF)
            return None
        if cmd.type == 35:                                    # actor flags bit 1 := u8 & 1 (0x020a85fc): [actor][value]
            who = script_cmds.resolve_actor(self, cmd.u8(0))
            a = self.actor(who)
            a.poke(0x118, (a.peek(0x118) & ~2) | ((cmd.u8(1) & 1) << 1))
            return None
        if cmd.type == 36:                                    # alpha blend of the screen (0x020a8534): [async][level u8][u8][frames u16]: BLDCNT := 0x340, BLDALPHA := (16 - level) | level << 8
            self.events.append(("alpha", cmd.u8(1), cmd.u8(2), cmd.u16(3)))
            return None
        if cmd.type == 27:                                    # test a chapter flag (0x020a8e64): [flag u16] -> the script result byte := 1 when it is set, else 2
            self.ram[(0x02213F18, 1)] = 1 if self.flag_get(cmd.u16(0)) else 2
            return None
        if cmd.type == 24:                                    # sound (0x020a8fd8): [id u16][mode u8]: mode 1 starts it (0x0201bcb0), anything else stops / releases it (0x0201bc7c)
            self.events.append(("sfx", cmd.u16(0) & 0xFF, cmd.u8(2) == 1))
            return None
        if cmd.type == 19:                                    # pick (0x020a925c): the first byte when the script result is 1, else the second (0xff = none)
            self.events.append(("pick", script_cmds.language_pick(self, bytes(cmd.args))[1]))
            return None
        if cmd.type in (40, 54):                              # create an actor of type u8 in slot `actor` (0x020a8378 / 0x020a7b68; the slot must be empty)
            who = script_cmds.resolve_actor(self, cmd.u8(0))
            self.actor(who).poke(0xB4, cmd.u8(1))
            self.events.append(("spawn", who, cmd.u8(1)))
            return None
        if cmd.type == 31:                                    # hop to a point (0x020a87e4 / 0x020aaddc): [actor][async][dir u8][vz u32][speed s8][x u32][y u32][effect s8][landing s8]
            a = cmd.args
            who = script_cmds.resolve_actor(self, a[0])
            sp = a[7] - 256 if a[7] >= 128 else a[7]
            h = slot.data["hopto"] = dict(who=who, tx=cmd.u32(8) << 8, ty=cmd.u32(12) << 8, speed=sp, effect=a[16], landing=a[17])
            act = self.actor(who)
            if a[2] != 0xFF:
                act.poke(0x1F, a[2]), act.poke(0xC0, a[2])
            act.poke(0x10, (cmd.u32(3) << 8) & 0xFFFFFFFF), act.poke(0x20, sp & 0xFF)
            if a[1]:
                slot.flags |= script.ASYNC
            self.events.append(("hop_to", who, h["tx"] >> 8, h["ty"] >> 8))
            return None
        if cmd.type == 4:                                     # hop (0x020a9dc4 / 0x020ab910): [actor][async][dir u8][vz u32][speed s8]
            a = cmd.args
            who = script_cmds.resolve_actor(self, a[0])
            sp = a[7] - 256 if a[7] >= 128 else a[7]
            h = slot.data["hop"] = dict(who=who, vz=cmd.u32(3) << 8, speed=sp)
            act = self.actor(who)
            if a[2] != 0xFF:
                act.poke(0x1F, a[2]), act.poke(0xC0, a[2])
            act.poke(0x10, h["vz"]), act.poke(0x20, sp & 0xFF)
            if a[1]:
                slot.flags |= script.ASYNC
            self.events.append(("hop", who, h["vz"], sp))
            return None
        if cmd.type == 23:                                    # walk an actor to a point (0x020a9040 / 0x020ab9a8): [actor][async][dir u8][x u32][y u32][speed s8]
            a = cmd.args
            who = script_cmds.resolve_actor(self, a[0])
            sp = a[11] - 256 if a[11] >= 128 else a[11]
            w = slot.data["walk"] = dict(who=who, dir=a[2], tx=cmd.u32(3) << 8, ty=cmd.u32(7) << 8, speed=sp)
            act = self.actor(who)
            act.poke(0x20, sp & 0xFF)
            self._face(w)
            if a[1]:
                slot.flags |= script.ASYNC
            self.events.append(("walk", who, w["tx"] >> 8, w["ty"] >> 8, sp))
            return None
        if cmd.type == 22:                                    # camera focus (0x020a915c): [actor u8]
            slot.data["target"] = script_cmds.resolve_actor(self, cmd.u8(0))
            self.events.append(("camera_focus", slot.data["target"]))
            return None
        if cmd.type == 16:                                    # fade (0x020a93c8): [async][code][frames u16]
            from rspc.engine.fade import FadeOp
            slot.data["fade"] = FadeOp(cmd.u8(1), cmd.u16(2))
            if cmd.u8(0):
                slot.flags |= script.ASYNC
            return None
        self.unported[cmd.type] = self.unported.get(cmd.type, 0) + 1
        fields = script_cmds.decode(cmd.type, cmd.args)                   # a scene that models this command reads the decoded fields from the event
        self.events.append(("cmd", cmd.type, fields if fields is not None else bytes(cmd.args)))
        return None

    def _face(self, w):
        """Direction byte 10 = face the target (0x02037adc >> 5), 0xff = keep, anything else is the facing itself (+0x1f and +0xc0)."""
        from rspc.engine import angle
        act = self.actor(w["who"])
        if w["dir"] == 10:
            f = angle.facing(angle.angle_byte(w["tx"], w["ty"], act.peek(0), act.peek(4)))
        elif w["dir"] != 0xFF:
            f = w["dir"]
        else:
            return
        act.poke(0x1F, f)
        act.poke(0xC0, f)

    def _walk_step(self, w):
        """One frame of the walk command: `speed` sub-steps of 0.25 px towards the target; True when it has arrived (the actor is then put exactly on the target)."""
        import math
        from rspc.engine import angle
        act = self.actor(w["who"])
        self._face(w)
        if getattr(self, "instant_walk", False):             # coverage runs (tools/run_scripts.py) have no real actor positions: arrive at once
            act.poke(0, w["tx"]), act.poke(4, w["ty"])
            return True
        n = w["speed"]
        while n > 0:
            x, y = act.peek(0), act.peek(4)
            vx, vy = angle.walk_step(angle.angle_byte(w["tx"], w["ty"], x, y))
            x, y = x + vx, y + vy
            act.poke(0, x), act.poke(4, y)
            dist = math.isqrt(((abs(w["tx"] - x)) >> 4) ** 2 + ((abs(w["ty"] - y)) >> 4) ** 2) << 4
            if dist < 0x100:
                act.poke(0, w["tx"]), act.poke(4, w["ty"])
                return True
            n -= 1
        return False

    def _hop_step(self, h):
        """One frame of the hop command: z += vz, vz -= 0x40, and the walking velocity of the facing (speed byte) moves the actor; True once z is back at or below 0 (z := 0)."""
        from rspc.engine import ai
        act = self.actor(h["who"])
        vz = act.peek(0x10)
        vz = vz - (1 << 32) if vz >= 1 << 31 else vz
        z = act.peek(0x14) + vz
        vz -= 64
        act.poke(0x10, vz & 0xFFFFFFFF)
        face = act.peek(0x1F)
        if 0 <= face <= 7 and h["speed"]:
            vx, vy = ai.walk_velocity(face, h["speed"])
            act.poke(0, (act.peek(0) + vx) & 0xFFFFFFFF), act.poke(4, (act.peek(4) + vy) & 0xFFFFFFFF)
        if z <= 0:
            act.poke(0x14, 0)
            return True
        act.poke(0x14, z)
        return False

    def _hop_to_step(self, h):
        """One frame of 'hop to a point': velocity = (sin, -cos) of the direction to the target >> 2, times the speed byte; position += velocity; z += vz, vz -= 0x40; the hop ends when z <= 0
        (z := 0, a landing effect event when the landing flag is 1)."""
        from rspc.engine import angle
        act = self.actor(h["who"])
        x, y = act.peek(0), act.peek(4)
        vx, vy = angle.walk_step(angle.angle_byte(h["tx"], h["ty"], x, y))
        vx, vy = vx * h["speed"], vy * h["speed"]
        act.poke(0, (x + vx) & 0xFFFFFFFF), act.poke(4, (y + vy) & 0xFFFFFFFF)
        vz = act.peek(0x10)
        vz = vz - (1 << 32) if vz >= 1 << 31 else vz
        z = act.peek(0x14) + vz
        act.poke(0x10, (vz - 64) & 0xFFFFFFFF)
        if z <= 0:
            act.poke(0x14, 0)
            if h["landing"] == 1:
                self.events.append(("land_effect", h["who"]))
            return True
        act.poke(0x14, z)
        return False

    def camera_step(self, target):
        """One frame of the camera pan towards `target` (an actor id): True while it is still moving. The real pan (0x02037eb4, up to 12 sub-steps per frame, target = the actor's position clamped to
        128 / 96 px from the room edges) belongs to the scene; the default arrives at once."""
        return False

    def tick(self, vm, slot):
        if slot.type == 23:
            return not self._walk_step(slot.data["walk"])
        if slot.type == 4:
            return not self._hop_step(slot.data["hop"])
        if slot.type == 31:
            return not self._hop_to_step(slot.data["hopto"])
        if slot.type == 22:                                   # camera pan to an actor (0x020ab184): the pan itself is the scene's (camera_step), by default it arrives at once
            return bool(self.camera_step(slot.data.get("target")))
        if slot.type == 16 and "fade" in slot.data:           # script fade (fade.py): runs until its target is passed; the register value is an event
            f = slot.data["fade"]
            self.events.append(("fade", f.group, f.tick()))
            return not f.done
        return False

    def message(self, vm, slot, entry, offset, pos, flag):
        self.events.append(("message", entry, offset))

    def sound(self, sfx):
        self.events.append(("sound", sfx))


def run(blob, offset, env=None, max_frames=20000):
    """Run the sub-script at `offset` of a ppt_data entry to its end; -> (env, frames)."""
    if env is None:
        env = ActorEnv()
    vm = script.ScriptVM(script.extract(blob, offset), env)
    n = 0
    while vm.step() and n < max_frames:
        n += 1
    return env, vm
