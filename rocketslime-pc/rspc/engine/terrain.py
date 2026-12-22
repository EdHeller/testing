"""What the terrain code under an actor does (second terrain plane; ARM9 0x02030514, read from the lifted draft; the code is fetched by 0x0202b5d8: tile = position >> 11 in 24.8 fixed point).

Codes (hex):
  0x23, 0x36, 0x37   put the actor on layer 1            0x24   layer 0
  0x25 / 0x26        set / clear the actor's "on rail" flag (bit 21 of +0x118)
  0x60 .. 0x63       conveyor: push the actor 768/256 = 3 px per frame left / right / down / up (0x60 -x, 0x61 +x, 0x62 +y, 0x63 -y)
  0x85 .. 0x88       forced walk in direction 0 / 4 / 2 / 6 (0x0202f71c)
  0x52, 0x53, 0x66   water edge: when the actor's height is not above the ground, mode byte +0xc1 := 14 (unless the actor's state is 143)
Everything else falls through to the generic handler 0x02030308 (not ported here).
"""
LAYER1 = (0x23, 0x36, 0x37)
LAYER0 = (0x24,)
RAIL_ON, RAIL_OFF = 0x25, 0x26
CONVEYOR = {0x60: (-3, 0), 0x61: (3, 0), 0x62: (0, 3), 0x63: (0, -3)}
FORCED_DIR = {0x85: 0, 0x86: 4, 0x87: 2, 0x88: 6}
WATER_EDGE = (0x52, 0x53, 0x66)


def effect(code):
    """-> dict of what the code does (empty for codes without an effect here)."""
    if code in LAYER1:
        return {"layer": 1}
    if code in LAYER0:
        return {"layer": 0}
    if code == RAIL_ON:
        return {"rail": True}
    if code == RAIL_OFF:
        return {"rail": False}
    if code in CONVEYOR:
        return {"push": CONVEYOR[code]}
    if code in FORCED_DIR:
        return {"walk": FORCED_DIR[code]}
    if code in WATER_EDGE:
        return {"water_edge": True}
    return {}
