/*
 * clear.c - stage clear conditions (exe table 0x49b310, one function per
 * condition number; stagedata_u.csv column 3 holds the number, which equals
 * the stage id for every shipped stage). The game scene calls the stage's
 * function every running frame right after the world step (0x436af0).
 */
#include "game.h"

/* 0x436bc0: Himawari is still on the stage area and has not collapsed */
static bool hima_ok(const Game *g)
{
    if (g->collecting) return true;
    if (!g->haveHima) return false;
    const Himawari *h = &g->hima;
    return h->pos.x > -0xa000 && h->pos.x < 0x1da000 &&
           h->pos.y > 0x3000 && h->pos.y < 0x1bd000 &&
           g->counters[GC_COLLAPSE] == 0;
}

/* port-only: remember a touch pair the clear test asks about (solver goal) */
static bool note_goal(const Game *cg, uint32_t a, uint32_t b)
{
    Game *g = (Game *)cg;
    for (int i = 0; i < g->ngoal; i++) if (g->goal[i][0] == a && g->goal[i][1] == b) return g->collecting;
    if (g->ngoal < 8 && a < 256 && b < 256) {
        g->goal[g->ngoal][0] = (uint8_t)a;
        g->goal[g->ngoal][1] = (uint8_t)b;
        g->ngoal++;
    }
    return g->collecting;
}

/* 0x436b20: a part of type a touched (category 0x200 shape) one of type b */
static bool touched(const Game *g, uint32_t a, uint32_t b)
{
    if (note_goal(g, a, b)) return true;
    for (int i = 0; i < g->ntouch; i++) {
        SimPart *pa = game_part_of_shape((Game *)g, g->touch[i].shape1);
        SimPart *pb = game_part_of_shape((Game *)g, g->touch[i].shape2);
        if (pa && pb && pa->obj.type == a && pb->obj.type == b) return true;
    }
    return false;
}

/* 0x437880 / 0x437bd0 / 0x4380d0 / 0x438190: walk the touch records
   counting (a, b) pairs; true once the count reaches n */
static bool touched_n(const Game *g, uint32_t a, uint32_t b, int n)
{
    if (note_goal(g, a, b)) return true;
    int c = 0;
    for (int i = 0; i < g->ntouch; i++) {
        SimPart *pa = game_part_of_shape((Game *)g, g->touch[i].shape1);
        SimPart *pb = game_part_of_shape((Game *)g, g->touch[i].shape2);
        if (pa && pb && pa->obj.type == a && pb->obj.type == b && ++c == n) return true;
    }
    return false;
}

/* port-only: read event counter k, noting it for the solver while collecting */
static int cnt(const Game *g, int k)
{
    if (g->collecting && k != GC_COLLAPSE) ((Game *)g)->wantCounters |= 1u << k;
    return g->counters[k];
}

/* cond < 0: only report whether -cond-1 is known */
int game_clear_test(Game *g, int cond, bool *known)
{
    bool probe = cond < 0;
    if (probe) cond = -cond - 1;
    *known = true;
    switch (cond) {
    case 0: return 0;                                              /* 0x436c20 */
    /* converted from the exe's functions (one pattern: Himawari OK 0x436bc0,
       event counters 0x4bc3c0, touches 0x436b20, hold timer 0x4bc3e0) */
    case 1: case 19: case 20: case 21: case 68: case 119: case 126: case 138: case 141: case 154: case 156: case 159: case 160: case 165: case 175: case 176: case 181: case 186: case 189: /* 0x436c30 */
        return !probe && hima_ok(g) &&
               touched(g, 12, 0);
    case 2: case 77: case 122: case 153: /* 0x436c60 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 3;
    case 3: case 33: case 87: case 108: /* 0x436c90 */
        return !probe && hima_ok(g) &&
               touched(g, 48, 0);
    case 4: case 118: /* 0x436cc0 */
        return !probe && hima_ok(g) &&
               touched(g, 43, 18);
    case 5: /* 0x436cf0 */
        return !probe && hima_ok(g) &&
               cnt(g, 1) == 1 &&
               cnt(g, 0) == 1 &&
               touched(g, 42, 17);
    case 6: case 105: /* 0x436d40 */
        return !probe && hima_ok(g) &&
               touched(g, 52, 0);
    case 7: case 146: /* 0x436d70 */
        return !probe && hima_ok(g) &&
               touched(g, 43, 4);
    case 8: case 104: case 178: /* 0x436da0 */
        return !probe && hima_ok(g) &&
               touched(g, 42, 4);
    case 9: /* 0x436dd0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 1 &&
               touched(g, 49, 0);
    case 10: case 11: case 13: case 58: case 59: case 60: case 98: case 99: case 101: case 102: case 120: /* 0x436e10 */
        return !probe && hima_ok(g) &&
               cnt(g, 1) == 1;
    case 12: case 27: case 30: case 39: case 54: case 69: case 72: case 90: case 123: /* 0x436e40 */
        return !probe && hima_ok(g) &&
               touched(g, 50, 0);
    case 14: case 131: /* 0x436e70 */
        return !probe && hima_ok(g) &&
               cnt(g, 8) >= 1;
    case 15: /* 0x436ea0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 1 &&
               touched(g, 21, 0);
    case 16: case 161: /* 0x436ee0 */
        return !probe && hima_ok(g) &&
               touched(g, 43, 47);
    case 17: /* 0x436f10 */
        return !probe && hima_ok(g) &&
               touched(g, 12, 17) &&
               cnt(g, 7) >= 1;
    case 18: case 57: case 114: /* 0x436f50 */
        return !probe && hima_ok(g) &&
               touched(g, 53, 0);
    case 22: /* 0x436f80 */
        return !probe && hima_ok(g) &&
               cnt(g, 2) == 1;
    case 23: /* 0x436fb0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 1 &&
               touched(g, 43, 18);
    case 24: case 37: case 42: case 53: case 112: case 174: /* 0x436ff0 */
        return !probe && hima_ok(g) &&
               cnt(g, 7) == 1;
    case 25: case 134: case 136: case 155: case 157: case 162: case 171: case 179: case 182: /* 0x437020 */
        return !probe && hima_ok(g) &&
               cnt(g, 4) == 1;
    case 26: case 32: case 172: /* 0x437050 */
        return !probe && hima_ok(g) &&
               cnt(g, 3) == 1;
    case 28: case 31: case 128: /* 0x437080 */
        return !probe && hima_ok(g) &&
               cnt(g, 9) == 2;
    case 29: case 52: /* 0x4370b0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 2;
    case 34: case 82: case 103: case 129: case 133: case 145: /* 0x4370e0 */
        return !probe && hima_ok(g) &&
               touched(g, 42, 17);
    case 35: /* 0x437110 */
        return !probe && hima_ok(g) &&
               cnt(g, 6) == 1;
    case 36: case 84: case 93: /* 0x437140 */
        return !probe && hima_ok(g) &&
               touched(g, 51, 0);
    case 38: /* 0x437170 */
        return !probe && hima_ok(g) &&
               cnt(g, 10) == 2;
    case 40: case 140: /* 0x4371a0 */
        return !probe && hima_ok(g) &&
               cnt(g, 10) == 1;
    case 41: case 74: /* 0x4371d0 */
        return !probe && hima_ok(g) &&
               cnt(g, 9) == 1;
    case 43: case 109: /* 0x437200 */
        return !probe && hima_ok(g) &&
               cnt(g, 11) == 1;
    case 44: /* 0x437230 */
        return !probe && hima_ok(g) &&
               cnt(g, 12) == 1;
    case 45: /* 0x437260 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 2 &&
               touched(g, 21, 0);
    case 46: /* 0x4372a0 */
        return !probe && hima_ok(g) &&
               touched(g, 12, 34);
    case 47: case 187: /* 0x4372d0 */
        return !probe && hima_ok(g) &&
               touched(g, 42, 15);
    case 48: /* 0x437300 */
        return !probe && hima_ok(g) &&
               touched(g, 42, 4) &&
               touched(g, 43, 34);
    case 49: /* 0x437340 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 5;
    case 50: /* 0x437370 */
        return !probe && hima_ok(g) &&
               touched(g, 43, 19);
    case 51: case 66: /* 0x4373a0 */
        return !probe && hima_ok(g) &&
               touched(g, 49, 0);
    case 55: /* 0x4373d0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 1 &&
               cnt(g, 4) == 1;
    case 56: /* 0x437410 */
        return !probe && hima_ok(g) &&
               touched(g, 12, 18);
    case 62: /* 0x437480 */
        return !probe && hima_ok(g) &&
               touched(g, 43, 22);
    case 63: /* 0x4374b0 */
        return !probe && hima_ok(g) &&
               touched(g, 48, 13) &&
               ++g->hold > 15;
    case 64: case 67: case 70: case 73: case 76: case 83: case 158: case 188: /* 0x437500 */
        return !probe && hima_ok(g) &&
               touched(g, 43, 41) &&
               ++g->hold > 15;
    case 65: /* 0x437550 */
        return !probe && hima_ok(g) &&
               touched(g, 12, 41) &&
               ++g->hold > 15;
    case 71: /* 0x4375a0 */
        return !probe && hima_ok(g) &&
               touched(g, 42, 4) &&
               touched(g, 43, 18);
    case 75: /* 0x4375e0 */
        return !probe && hima_ok(g) &&
               touched(g, 12, 22);
    case 78: /* 0x437610 */
        return !probe && hima_ok(g) &&
               cnt(g, 11) == 1 &&
               touched(g, 43, 41) &&
               ++g->hold > 15;
    case 79: /* 0x437670 */
        return !probe && hima_ok(g) &&
               cnt(g, 12) == 3;
    case 80: /* 0x4376a0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 7;
    case 81: /* 0x4376d0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 1 &&
               touched(g, 52, 0);
    case 85: /* 0x437710 */
        return !probe && hima_ok(g) &&
               touched(g, 12, 19);
    case 86: case 88: case 89: /* 0x437740 */
        return !probe && hima_ok(g) &&
               touched(g, 12, 69) &&
               ++g->hold > 15;
    case 91: /* 0x437790 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 4 &&
               touched(g, 12, 69) &&
               ++g->hold > 15;
    case 92: /* 0x4377f0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 1 &&
               touched(g, 12, 69) &&
               ++g->hold > 15;
    case 94: case 95: case 96: /* 0x437850 */
        return !probe && hima_ok(g) &&
               cnt(g, 13) == 1;
    case 100: /* 0x437920 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 4;
    case 106: /* 0x437950 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 1 &&
               cnt(g, 3) == 1;
    case 107: /* 0x437990 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 6 &&
               touched(g, 42, 4);
    case 110: /* 0x4379d0 */
        return !probe && hima_ok(g) &&
               touched(g, 12, 13) &&
               ++g->hold > 15;
    case 111: /* 0x437a20 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 14 &&
               touched(g, 21, 0);
    case 113: case 125: case 132: case 180: /* 0x437a60 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 1;
    case 115: /* 0x437a90 */
        return !probe && hima_ok(g) &&
               touched(g, 43, 0) &&
               ++g->hold > 30;
    case 116: /* 0x437ae0 */
        return !probe && hima_ok(g) &&
               cnt(g, 2) == 2;
    case 117: /* 0x437b10 */
        return !probe && hima_ok(g) &&
               touched(g, 75, 0);
    case 121: /* 0x437b40 */
        return !probe && hima_ok(g) &&
               cnt(g, 4) == 2;
    case 124: /* 0x437b70 */
        return !probe && hima_ok(g) &&
               cnt(g, 10) == 3;
    case 127: /* 0x437ba0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 8;
    case 135: /* 0x437c70 */
        return !probe && hima_ok(g) &&
               cnt(g, 12) == 9 &&
               touched(g, 12, 0);
    case 137: case 142: /* 0x437cb0 */
        return !probe && hima_ok(g) &&
               cnt(g, 4) == 1 &&
               touched(g, 12, 0);
    case 139: case 183: /* 0x437cf0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 1 &&
               touched(g, 12, 0);
    case 143: /* 0x437d30 */
        return !probe && hima_ok(g) &&
               cnt(g, 14) == 1 &&
               touched(g, 12, 13) &&
               ++g->hold > 30;
    case 144: /* 0x437d90 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 4 &&
               cnt(g, 4) == 1;
    case 147: /* 0x437dd0 */
        return !probe && hima_ok(g) &&
               cnt(g, 14) == 5 &&
               ++g->hold > 5;
    case 148: /* 0x437e20 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 3 &&
               cnt(g, 12) == 2;
    case 149: /* 0x437e60 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 9;
    case 150: /* 0x437e90 */
        return !probe && hima_ok(g) &&
               touched(g, 12, 4) &&
               touched(g, 43, 19);
    case 151: /* 0x437ed0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 1 &&
               cnt(g, 2) == 1;
    case 163: /* 0x437f50 */
        return !probe && hima_ok(g) &&
               cnt(g, 3) == 2;
    case 164: /* 0x437f80 */
        return !probe && hima_ok(g) &&
               touched(g, 42, 0);
    case 166: /* 0x437fb0 */
        return !probe && hima_ok(g) &&
               touched(g, 42, 37) &&
               ++g->hold > 15;
    case 167: /* 0x438000 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 1 &&
               cnt(g, 13) == 1;
    case 168: /* 0x438040 */
        return !probe && hima_ok(g) &&
               cnt(g, 9) == 5;
    case 169: /* 0x438070 */
        return !probe && hima_ok(g) &&
               cnt(g, 11) == 6;
    case 170: /* 0x4380a0 */
        return !probe && hima_ok(g) &&
               cnt(g, 1) == 2;
    case 184: /* 0x438250 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 6 &&
               touched(g, 12, 69) &&
               ++g->hold > 15;
    case 185: /* 0x4382b0 */
        return !probe && hima_ok(g) &&
               cnt(g, 2) == 1 &&
               touched(g, 12, 0);
    case 190: /* 0x4382f0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 3 &&
               touched(g, 12, 0);
    case 192: /* 0x4383a0 */
        return !probe && hima_ok(g) &&
               cnt(g, 0) == 2 &&
               cnt(g, 7) == 1;
    case 61: /* 0x437440 */
        return !probe && hima_ok(g) && cnt(g, 11) == 1 && cnt(g, 12) == 0;
    case 152: /* 0x437f10 */
        return !probe && hima_ok(g) && !touched(g, 43, 5) && touched(g, 12, 0);
    case 191: /* 0x438330 */
        return !probe && hima_ok(g) && touched(g, 43, 47) && touched(g, 42, 17) &&
               touched(g, 12, 69) && ++g->hold > 15;
    case 97:                                                       /* 0x437880 */
        return !probe && hima_ok(g) && touched_n(g, 43, 19, 4);
    case 130:                                                      /* 0x437bd0 */
        return !probe && hima_ok(g) && touched_n(g, 43, 18, 3);
    /* these two bump the hold timer (0x4bc3e0) on every frame the count is
       reached and clear once it passes 15 */
    case 173:                                                      /* 0x4380d0 */
        if (probe) return 0;
        return hima_ok(g) && touched_n(g, 43, 41, 2) && ++g->hold > 15;
    case 177:                                                      /* 0x438190 */
        if (probe) return 0;
        return hima_ok(g) && touched_n(g, 12, 34, 3) && ++g->hold > 15;
    default:
        *known = false;
        return 0;
    }
}
