"""Script command handlers (ppt_data.bin) written for people, from the lifted drafts in docs/lifted/script_handlers.py (tools/arm_lift.py) and checked against them.

Each handler is `start(env, cmd)`: `cmd` = the command's argument bytes (after its 2 header bytes); `env` is the scene: flag_get / flag_set / flag_clear(n), actor(slot) -> object with
poke(offset, value) / peek(offset), `alias(0x64 / 0x65)`, `result()`. A handler returns how many argument bytes it used (the draft's returned pointer) so the VM can check the command's length.

Argument encoding (ARM9 0x020aa294 .. 0x020aa1f4; checked against every command of ppt_data.bin - the lengths match): the handler's pointer is at the command's header, 0x020aa294 stores the type byte in the slot (+0x1a) and skips
type + length; the arguments that follow are read in order: 0x020aa264 actor id u8 (resolved, slot +0x1b), 0x020aa254 async byte u8 (nonzero sets the slot's async bit), 0x020aa1c4 u8, 0x020aa1dc u16 (big endian) ...
Actor ids: 0..0x3e = actor-table slots, 0x3f (checked), 0x64 / 0x65 = the two "current actor" variables of the level (0x0213af30 / 0x0213af50), 0xff = none.
"""

ACTOR_FIELDS = {0xB4: "type", 0xB6: "state", 0x23: "layer", 0xC2: "field_c2", 0xFA: "field_fa"}


def resolve_actor(env, ident):
    """0x020aa088"""
    if ident in (0, 0xFF):
        return ident
    if ident == 0x64:
        return env.alias(0x64)
    if ident == 0x65:
        return env.alias(0x65)
    if ident >= 0x40 and ident != 0x3F:
        raise ValueError("actor id %#x" % ident)
    return ident


class Args:
    def __init__(self, b):
        self.b, self.p = bytes(b), 0

    def u8(self):
        v = self.b[self.p]; self.p += 1; return v

    def u16(self):
        v = int.from_bytes(self.b[self.p:self.p + 2], "big"); self.p += 2; return v

    def u32(self):
        v = int.from_bytes(self.b[self.p:self.p + 4], "big"); self.p += 4; return v


def _head(env, cmd):
    return Args(cmd)                                      # `cmd` = the bytes after the command's [type][length] header


def set_flag(env, cmd):
    """type 26 (0x020a8ec0): [mode u8][flag u16]: mode 1 sets the chapter flag, anything else clears it."""
    a = _head(env, cmd)
    mode, flag = a.u8(), a.u16()
    (env.flag_set if mode == 1 else env.flag_clear)(flag)
    return a.p


def _poke_u8(offset):
    def handler(env, cmd):
        a = _head(env, cmd)
        who = resolve_actor(env, a.u8())
        env.actor(who).poke(offset, a.u8())
        return a.p
    return handler


def delete_actor(env, cmd):
    """type 39 (0x020a841c): the actor's type byte is zeroed (the actor is gone)."""
    a = _head(env, cmd)
    who = resolve_actor(env, a.u8())
    env.actor(who).poke(0xB4, 0)
    return a.p


def place_actor(env, cmd):
    """type 2 (0x020a9fb8): [actor][direction u8][x u32][y u32][z u32] (pixels): the actor is put at x, y (24.8: x << 8 at +0x00, y << 8 at +0x04) with height z << 8 (+0x14); a direction other than 0xff is stored
    as the actor's facing (+0x1f and +0xc0)."""
    a = _head(env, cmd)
    who = resolve_actor(env, a.u8())
    direction = a.u8()
    x, y, z = a.u32(), a.u32(), a.u32()
    act = env.actor(who)
    if direction != 0xFF:
        act.poke(0x1F, direction)
        act.poke(0xC0, direction)
    act.poke(0x00, (x << 8) & 0xFFFFFFFF)
    act.poke(0x04, (y << 8) & 0xFFFFFFFF)
    act.poke(0x14, (z << 8) & 0xFFFFFFFF)
    return a.p


def nothing(env, cmd):
    """type 21 (0x020a91fc): reads the command's one argument byte and does nothing else."""
    return 1


def remove_actor(env, cmd):
    """type 55 (0x020a7ae8): [actor]: when that actor slot is in use (type byte +0xb4 != 0) its type's resource is released (0x020185c4, event 'free') and the type byte is zeroed - like 39 plus the release."""
    a = _head(env, cmd)
    who = resolve_actor(env, a.u8())
    act = env.actor(who)
    if act.peek(0xB4) != 0:
        env.events.append(("free", who))
        act.poke(0xB4, 0)
    return a.p


def language_pick(env, cmd):
    """type 19 (0x020a925c): two one-byte values, the first when the script result byte (0x02213f18, read by 0x020de52c, written by 0x020de514: actor ops 104 / 106 ... set it to 1 or 2) is 1, the second
    otherwise; 0xff = none. (Earlier named after a language switch; the byte is the result of the actor ops' tests.)"""
    a = _head(env, cmd)
    first, second = a.u8(), a.u8()
    v = first if env.result() == 1 else second
    return a.p, (None if v == 0xFF else v)


def set_anim(env, cmd):
    """type 10 (0x020a9ab8): [actor u8][async u8][anim u16][direction u16 (low byte, signed)]: selects the actor (0x020346a0) and starts its animation (0x02034394: anim id -> +0xa8,
    direction -> +0xb5, then the sprite-set animation calls). A nonzero async byte lets the script carry on at once (env.async_next); otherwise the per-frame handler (0x020ab584) holds it until the
    animation-finished flag (+0x1e bit 1)."""
    a = _head(env, cmd)
    who = resolve_actor(env, a.u8())
    env.async_next = bool(a.u8())
    anim, direction = a.u16(), a.u16() & 0xFF
    if direction >= 0x80:
        direction -= 0x100
    act = env.actor(who)
    if hasattr(act, "set_anim"):
        act.set_anim(anim, direction)
    else:
        act.poke(0xA8, anim)
        act.poke(0xB5, direction & 0xFF)
    return a.p


def actor_op(env, cmd):
    """type 18 (0x020a92c4): [async u32][op u32][params u32 ...] -> rspc/engine/actor_ops.py"""
    from rspc.engine import actor_ops
    return actor_ops.run(env, cmd)


START = {
    2: place_actor,
    21: nothing,
    55: remove_actor,
    18: actor_op,
    10: set_anim,
    26: set_flag,
    47: _poke_u8(0xB6),      # actor state
    43: _poke_u8(0x23),      # terrain layer
    44: _poke_u8(0xC2),
    42: _poke_u8(0xFA),
    39: delete_actor,
}


# ---- generic decoding of every command from the layouts derived from the game's own handlers (tools/gen_arg_layouts.py -> rspc/data/script_arg_layouts.json) ----
_LAYOUTS = None
_SIZES = {"actor": 1, "flag": 1, "u8": 1, "u16": 2, "u32": 4}


def layouts():
    global _LAYOUTS
    if _LAYOUTS is None:
        import json
        from pathlib import Path
        _LAYOUTS = {int(k): v for k, v in json.loads((Path(__file__).resolve().parent.parent / "data" / "script_arg_layouts.json").read_text()).items()}
    return _LAYOUTS


def decode(ctype, args):
    """The command's argument bytes as [(kind, value), ...] (big endian) following the layout read from the game's start handler. Returns None when the command type has no layout that matches the real scripts
    (variable blocks, or a reader the scan did not model): callers then keep the raw bytes."""
    lay = layouts().get(ctype)
    if not lay or not lay["ok"]:
        return None
    out, p = [], 0
    for kind in lay["layout"]:
        n = _SIZES[kind]
        out.append((kind, int.from_bytes(args[p:p + n], "big")))
        p += n
    return out
