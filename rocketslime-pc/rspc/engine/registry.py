"""What the port implements, in one place, so tools/port_status.py can turn the ROM's own data (script command usage, actor spawn counts, rooms) into a ranked work queue.
Update an entry when a piece is ported; `python tools/port_status.py` regenerates docs/COVERAGE.md.

levels: "full" = ported and checked against the game, "partial" = behaves in the cases seen, "static" = drawn only, absent = nothing."""

# script command types (ppt_data.bin) the live VM / scene mixins run themselves; the rest only play inside recorded scenes
COMMANDS = {1: "full", 5: "full", 9: "full", 11: "partial", 12: "full", 17: "partial", 3: "partial",
            26: "full", 47: "full", 43: "full", 44: "full", 42: "full", 39: "full", 10: "partial", 18: "partial", 21: "full", 55: "full", 2: "full", 16: "full", 22: "partial", 23: "full", 4: "full", 19: "partial", 24: "partial", 27: "full", 40: "partial", 54: "partial", 31: "partial", 35: "full", 36: "partial"}      # 26..39: rspc/engine/script_cmds.py (from the lifted drafts)   # 3 = walk (LiveScripts._walk)

# actor types (mon_data spawn lists / actor type table)
ACTORS = {
    115: ("full", "Rocket: walk, hop, charge, dash, catch, throw (player.py, carry.py)"),
    156: ("full", "Swotsy: knock / catch / carry / throw (forest.SwotsyActor)"),
    167: ("full", "Stony: carried, cart ride (carry.py)"),
    168: ("partial", "Baron Blubba: carried (SwotsyActor with npc07_king)"),
    5: ("partial", "rockbomb (forest.BombActor)"),
    9: ("partial", "prisoner box: drawn, hit-open scenes recorded"),
    4: ("partial", "cart on rails (forest.CartLoop)"),
    44: ("partial", "pylon: solid post"),
    37: ("static", "chest: drawn only"),
    41: ("partial", "apple: knock / catch / carry / throw (forest.ItemActor); eating not ported"),
    1: ("static", "obj_momo: drawn only"),
    2: ("static", "obj_ikke: drawn only"),
    8: ("static", "obj_mogu mole: drawn only"),
    25: ("static", "obj_nyan: drawn only"),
    26: ("static", "toy_jyalasi: drawn only"),
    38: ("partial", "arrow item: carry only (forest.ItemActor)"),
    72: ("partial", "club item: carry only (forest.ItemActor)"),
    64: ("static", "obj_p_momo2: drawn only"),
    65: ("static", "obj_p_mogu2: drawn only"),
    66: ("static", "obj_p_nyan2: drawn only"),
}

# scenes that exist per room id (bespoke scene name) - rooms 64..84 are playable through the generic ForestRoomN
ROOM_SCENES = {64: "forest_play*", 65: "forest_room2*", 66: "forest_room3*", 67: "forest_room4*"}
GENERIC_ROOMS = frozenset({69, 70, 78, 79, 80, 81, 82, 83})
