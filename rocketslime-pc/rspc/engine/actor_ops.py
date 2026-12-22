"""The actor operations behind script command 18 (ARM9 0x020a92c4 reads them; 0x020a60f8 dispatches through the table at 0x0212d94c: 138 ops, [start, per-frame] each; drafts: docs/lifted/actor_ops.py).

Command 18 arguments: [async u32][op u32][param u32 ...] (big endian; the number of parameters is (length - 10) / 4, at most 3 are kept in the slot: +0x24, +0x28, +0x2c). A nonzero async word lets the
script carry on at once.

`OPS[n](env, params)` is the port of op n's start handler; the env keeps the port-side state a handler writes (`env.globals`: named game globals, `env.display`: the display flags). Ops without a port are
counted by ActorEnv.unported_ops and do nothing. Ported so far (each read from its draft):
  0   0x020a60c4  BLDCNT (0x04000050) bit 2 := param0 != 0   (a blend target flag)
  18  0x020a5818  global byte 0x0213aed8 := param0              (read back by ops 104 ...)
Plain global stores (the lifted drafts; `env.ram[(address, size)]` is the port-side copy of those game globals, named in GLOBALS):
  1 byte 0x0220ecc0 := (param0 != 0)   7 byte 0x0213aee4 := 1   19 u16 0x0213b070 := p0   41 u32 0x0213b004 := p0   58 u16 0x0213b06c := p0
  25 carried actors: items to the bag / release   90 byte 0x0213af34 := 1   101 bit 1 of u32 0x0213b000 := p0 & 1   75 bit 0x80 of u16 [0x022156f8]+0x64 set   14 slot actor := p0 (+0x1b), +0x14 := 0, +0x28 := 1
"""

GLOBALS = {0x0220ECC0: "op1 flag", 0x0213AEE4: "op7 flag", 0x0213B070: "room word +12 (op 19)", 0x0213B004: "op41 value", 0x0213B06C: "room word +8 (op 58)",
           0x0213AF34: "op90 flag", 0x0213B000: "flags word (op 101 bit 1)", 0x022156F8 + 0x64: "bit 0x80 (op 75)"}


def _store(env, addr, size, value):
    env.ram[(addr, size)] = value & ((1 << (8 * size)) - 1)


def op_0(env, p):
    env.display["bldcnt_bit2"] = bool(p[0])


def op_18(env, p):
    env.globals["aed8"] = p[0] & 0xFF
    _store(env, 0x0213AED8, 1, p[0])


def op_1(env, p):
    _store(env, 0x0220ECC0, 1, 1 if p[0] else 0)


def op_7(env, p):
    _store(env, 0x0213AEE4, 1, 1)


def op_19(env, p):
    _store(env, 0x0213B064 + 12, 2, p[0])


def op_41(env, p):
    _store(env, 0x0213B004, 4, p[0])


def op_58(env, p):
    _store(env, 0x0213B064 + 8, 2, p[0])


def op_90(env, p):
    _store(env, 0x0213AF34, 1, 1)


def op_101(env, p):
    old = env.ram.get((0x0213B000, 4), 0)
    _store(env, 0x0213B000, 4, (old & ~2) | ((p[0] & 1) << 1))


def op_75(env, p):
    old = env.ram.get((0x022156F8 + 0x64, 2), 0)
    _store(env, 0x022156F8 + 0x64, 2, old | 0x80)


ID_TABLE = 0x02127400            # ARM9: 28 x s16, the ids op 122 knows (reference into the ROM, nothing copied)
UNLOCK_FLAG0 = 944


def op_122(env, p):
    """0x020a... -> 0x020bdbc8: the id in param0 is looked up in the 28-entry table; entry i sets chapter flag 944 + i (and the game then calls 0x02113bbc: a notification, not ported)."""
    import struct
    a9 = getattr(env, "arm9", None)
    if a9 is None:
        env.unported_ops[122] = env.unported_ops.get(122, 0) + 1
        return
    ids = struct.unpack_from("<28h", a9, ID_TABLE - 0x02000000)
    for i, v in enumerate(ids):
        if v == p[0] & 0xFFFF or v == p[0]:
            env.flag_set(UNLOCK_FLAG0 + i)
            env.events.append(("unlock", UNLOCK_FLAG0 + i))


def op_54(env, p):
    """0x020a... : select actor p0 (0x020346a0, ids < 0x40), then byte +0x0f of its 0x74 sub-struct := 1 (actor +0x83)."""
    env.actor(p[0] & 0xFFFF).poke(0x74 + 15, 1)


HELD = (0xF0, 0xF1, 0xF2)         # the selected actor's three carried-actor slots (signed bytes, -1 = empty)
ITEM_TYPE0 = 152                  # actor types >= 152 are items; type - 152 is the item id handed to 0x020f28b4


def _s8(v):
    v &= 0xFF
    return v - 256 if v >= 128 else v


def op_25(env, p):
    """0x020a510c: what the selected actor (byte 0x0213af40) carries. For each held actor: an item (type >= 152) is added to the bag (0x020f28b4, event 'item'); with param0 == 2 the held actor is
    then released (its type byte zeroed, event 'free') and the slot emptied. A non-item (type < 152, e.g. a creature) is dropped (type zeroed, slot emptied) when param0 == 0."""
    cur = _s8(env.ram.get((0x0213AF40, 1), 0))
    carrier = env.actor(cur)
    for slot in HELD:
        h = _s8(carrier.peek(slot) if slot in carrier.mem else 0xFF)
        if h == -1:
            continue
        held = env.actor(h)
        t = held.peek(0xB4)
        if t >= ITEM_TYPE0:
            env.events.append(("item", t - ITEM_TYPE0))
            if p[0] == 2:
                env.events.append(("free", h))
                held.poke(0xB4, 0)
                carrier.poke(slot, 0xFF)
        elif p[0] == 0:
            held.poke(0xB4, 0)
            carrier.poke(slot, 0xFF)


COND = 0x02213F18                 # byte the condition ops set (0x020de514): 1 = the test held, 2 = it did not; the script's branch commands read it
BITS = 0x0213B1A8                 # u16 array of bit flags tested by 0x020879e4: bit (n & 15) of word (n >> 4)


def _cond(env, ok):
    env.ram[(COND, 1)] = 1 if ok else 2


def bit_test(env, n):
    return bool(env.ram.get((BITS + 2 * (n >> 4), 2), 0) >> (n & 15) & 1)


def op_104(env, p):
    """0x020a2f00: condition := bit (byte 0x0213aed8) of the flag array is set."""
    _cond(env, bit_test(env, env.ram.get((0x0213AED8, 1), 0)))


def op_106(env, p):
    """0x020a....: condition := u16 at 0x0213b0c0 + 20 <= 0x708 (1800)."""
    _cond(env, env.ram.get((0x0213B0C0 + 20, 2), 0) <= 0x708)


def op_63(env, p):
    """0x020a....: the win_data panel (/win_data.bin entries 0x44 / 0x45 / 0x46 are loaded by 0x0201c9ec): param0 == 0 loads and shows it (flag byte 0x0220ecd8+0xa := 3, then bit 1 set), anything else hides
    it (bit 1 cleared) and frees it (flag byte := 0)."""
    if p[0] == 0:
        env.display["win_panel"] = True
    else:
        env.display["win_panel"] = False


AWARD = {2: 161, 3: 213, 8: 207, 9: 209, 10: 208, 11: 211, 13: 215, 14: 219, 21: 248, 22: 227, 23: 198, 24: 180, 25: 188, 26: 228, 27: 216, 28: 245,
         31: 237, 32: 220, 33: 222, 34: 234}      # read from the jump table at 0x020a2360 (byte 0x0213aed8 -> the number 0x0201d5b8 is called with)


def bit_set(env, n):
    k = (BITS + 2 * (n >> 4), 2)
    env.ram[k] = env.ram.get(k, 0) | (1 << (n & 15))


def op_131(env, p):
    """0x020a2330: unless flag-array bit p0 is set: the byte 0x0213aed8 (op 18) picks a number from AWARD (event 'award', 0x0201d5b8(number, 0)); then bit 0x0213aed8 is set (0x020879b8)."""
    if bit_test(env, p[0] & 0xFF):
        return
    n = env.ram.get((0x0213AED8, 1), 0)
    if n in AWARD:
        env.events.append(("award", AWARD[n]))
    bit_set(env, n)


FLAGS = 0x118                     # actor flags word (+280)


def _set_bit(env, actor, bit, on):
    a = env.actor(actor & 0xFFFF)
    v = a.peek(FLAGS)
    a.poke(FLAGS, (v & ~(1 << bit)) | ((1 if on else 0) << bit))


def op_32(env, p):
    """0x020a4ccc: actor p0, flags bit 9 := p1 & 1."""
    _set_bit(env, p[0], 9, p[1] & 1)


def op_55b(env, p):
    """0x020a44ec: select actor p0; its flags bit 4 := p1 & 1 (bit 4 is the 'dead' bit of combat.take_hit)."""
    _set_bit(env, p[0], 4, p[1] & 1)


def op_70(env, p):
    """0x020a40b8: actor p0 goes to state 161 (+0xb6) and field +0xdc := 1 with probability 1/16 (the game's RNG: rand & 15 == 0), else 0."""
    a = env.actor(p[0] & 0xFFFF)
    a.poke(0xB6, 161)
    rng = getattr(env, "rng", None)
    r = rng.next() if rng is not None else 1
    a.poke(0xDC, 1 if (r & 15) == 0 else 0)


OPS = {32: op_32, 55: op_55b, 70: op_70, 131: op_131, 63: op_63, 104: op_104, 106: op_106, 25: op_25, 54: op_54, 122: op_122, 0: op_0, 1: op_1, 7: op_7, 18: op_18, 19: op_19, 41: op_41, 58: op_58, 75: op_75, 90: op_90, 101: op_101}


def parse(cmd):
    """Command 18's argument bytes -> (async, op, params)."""
    asy = int.from_bytes(cmd[0:4], "big")
    op = int.from_bytes(cmd[4:8], "big")
    n = (len(cmd) - 8) // 4
    params = [int.from_bytes(cmd[8 + 4 * i:12 + 4 * i], "big", signed=True) for i in range(n)]
    return asy, op, params


def run(env, cmd):
    asy, op, params = parse(cmd)
    env.async_next = bool(asy)
    params = (params + [0, 0, 0])[:max(3, len(params))]
    h = OPS.get(op)
    if h is None:
        env.unported_ops[op] = env.unported_ops.get(op, 0) + 1
        env.events.append(("op", op, tuple(params)))        # a scene that models this effect (graphics / sound / camera) reacts to the event
    else:
        h(env, params)
    return len(cmd)
