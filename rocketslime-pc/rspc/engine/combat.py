"""The generic "actor takes a hit" routine (ARM9 0x02031f7c, first part; the draft is in docs/lifted/actor_handlers.py as helper_2031f7c).

What it does to the victim (the current actor), read from the code:
  * flags word +0x118: bit 25 cleared, bits 1 and 0 set, bit 4 cleared, bit 8 cleared, bit 19 set, bits 16..18 := 3; byte +0xef := 8 (a fixed reaction setup)
  * hit points +0xb8 (s16) -= the attacker's damage (attacker record +0x4a); when they are 0 or below they are set to 0 and flag bit 4 ("dead") is set - the exceptions: victims of type 0x18 (damage taken
    every hit, no attacker-kind check) and attackers of kind 1 (+0x54) that belong to the victim's own side (their owner +0x21 == the victim's +0x0f) do no damage at all
  * the victim goes to state +0xb6 := 0x80 (hit), its height +0x14 += 1 (a hop), and the hit-stop counter +0xc2 := 10 (in the versus mode 4 only when the attacker's owner is the current player)
"""
HIT_STATE = 0x80
HIT_STOP = 10
DEAD_BIT = 1 << 4


def take_hit(victim, attacker_damage, attacker_kind=0, same_side=False, victim_type=0):
    """victim: object with .hp (int), .flags (int), .state, .z, .stop. Returns True when the victim ends up dead."""
    f = victim.flags
    f &= ~(1 << 25)
    f |= 3
    f &= ~(1 << 4)
    f &= ~(1 << 8)
    f |= 1 << 19
    f = (f & ~(7 << 16)) | (3 << 16)
    if not (attacker_kind == 1 and same_side) or victim_type == 0x18:
        victim.hp -= attacker_damage
        if victim.hp <= 0:
            victim.hp = 0
            f |= DEAD_BIT
    victim.flags = f
    victim.state = HIT_STATE
    victim.z += 1
    victim.stop = HIT_STOP
    return bool(f & DEAD_BIT)
