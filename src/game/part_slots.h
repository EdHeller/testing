/*
 * part_slots.h - names for the per-part state slots.
 *
 * Every part object in the exe carries a block of fields after its common
 * header (offsets +0x74 upwards); the port keeps them in SimPart.v[], one
 * 32-bit slot per 4 bytes (v[0] = +0x74, v[1] = +0x78, ...). What a slot
 * means depends on the part type, so each type gets its own names here.
 * Some slots pack a byte or word with another value, as in the exe; the
 * comment says which bits hold what.
 */
#ifndef COROPATA_PART_SLOTS_H
#define COROPATA_PART_SLOTS_H

#define SLOT(p, n) ((p)->v[n])

/* banana (1) */
#define BANANA_STATE(p)            SLOT(p, 3)   /* +0x80: 0 lying, 1 stepped on, 2 flying off */
/* fan (2) */
#define FAN_ON(p)                  SLOT(p, 1)   /* +0x78 */
#define FAN_JUST_SWITCHED(p)       SLOT(p, 2)   /* +0x7c */
/* butterfly (5) */
#define BUTTERFLY_SINCE_TURN(p)    SLOT(p, 1)   /* +0x78: frames since the last turn */
#define BUTTERFLY_TOUCHED(p)       SLOT(p, 2)   /* +0x7c: touched something solid */
/* Fuji-2 (13) */
#define FUJI_HIT(p)                SLOT(p, 9)   /* +0x98: strongest hit this frame (0x50001 for a blast) */
#define FUJI_STATE_FRAMES(p)       SLOT(p, 10)  /* +0x9c word: frames in the current state */
#define FUJI_STATE(p)              SLOT(p, 11)  /* +0xa0: 0 parked, 1 driving, 2 braking, 4 turning, 3 turned */
#define FUJI_SINCE_WHEEL_TOUCH(p)  SLOT(p, 12)  /* +0xa4: frames since a wheel touched something solid */
#define FUJI_BOARDING(p)           SLOT(p, 13)  /* +0xa8 word boarding timer, +0xaa byte side */
#define FUJI_ENGINE_SOUND(p)       SLOT(p, 14)  /* +0xac word: engine sound timer */
/* geotail (21) */
#define GEOTAIL_HIT(p)             SLOT(p, 1)   /* +0x78: strongest impulse this frame */
#define GEOTAIL_STATE_FRAMES(p)    SLOT(p, 2)   /* +0x7c word: frames in the state */
#define GEOTAIL_STATE(p)           SLOT(p, 3)   /* +0x80 */
/* balloon / big balloon (22) */
#define BALLOON_DART_HIT(p)        SLOT(p, 4)   /* +0x84 */
#define BALLOON_STATE(p)           SLOT(p, 5)   /* +0x88: 0 floating, 1 burst, 2 gone */
#define BALLOON_SINCE_BURST(p)     SLOT(p, 6)   /* +0x8c word */
/* bridge (36): the creak (frame 0x41cd90) */
#define BRIDGE_TURNED(p)           SLOT(p, 0)   /* +0x74: rotation since the last creak, 16.16 rad */
#define BRIDGE_LAST_ANGLE(p)       SLOT(p, 1)   /* +0x78: bodies[0]'s angle last frame */
/* cart (24): wheel angles, for the wheel sounds only */
#define CART_WHEEL2_ANGLE(p)       SLOT(p, 5)   /* +0x88: bodies[2] */
#define CART_WHEEL1_ANGLE(p)       SLOT(p, 6)   /* +0x8c: bodies[1] */
/* flashlight (25) */
#define FLASH_ON(p)                SLOT(p, 0)   /* +0x74 */
#define FLASH_PRESSED(p)           SLOT(p, 1)   /* +0x78 */
#define FLASH_BEAM_SEGS(p)         SLOT(p, 2)   /* +0x7c byte: beam segment count */
#define FLASH_FOCUSED(p)           SLOT(p, 3)   /* +0x80: focused by a lens this frame */
/* candle (29) */
#define CANDLE_CAUGHT_FIRE(p)      SLOT(p, 3)   /* +0x80 */
/* paper plane (34) */
#define PLANE_AIRBORNE(p)          SLOT(p, 0)   /* +0x74: cleared by any solid contact */
/* catapult (39) */
#define CATAPULT_STATE(p)          SLOT(p, 4)   /* +0x84 byte: 0 armed, 1 fire, 2 fired */
#define CATAPULT_FIRED(p)          SLOT(p, 5)   /* +0x88 */
/* spring (40) */
#define SPRING_COOLDOWN(p)         SLOT(p, 9)   /* +0x98: 8 cooldown bytes */
#define SPRING_FIRED(p)            SLOT(p, 11)  /* +0xa0: pushed something this frame */
#define SPRING_PUSH_X(p)           SLOT(p, 12)  /* +0xa4: push direction */
#define SPRING_PUSH_Y(p)           SLOT(p, 13)  /* +0xa8 */
#define SPRING_FIRE_COUNT(p)       SLOT(p, 14)  /* +0xac word */
/* egg (41) */
#define EGG_STATE(p)               SLOT(p, 6)   /* +0x8c byte: 0 whole, 1 hit, 2 broken */
/* iron ball (47) and board on a string: hung from a rope */
#define IRONBALL_ROPE(p)           SLOT(p, 2)   /* +0x7c: rope index + 1 */
#define IRONBALL_ANCHOR_X(p)       SLOT(p, 4)   /* +0x84 */
#define IRONBALL_ANCHOR_Y(p)       SLOT(p, 5)   /* +0x88 */
#define IRONBALL_CUT_LINK(p)       SLOT(p, 6)   /* +0x8c word: link a cutter crossed, -1 none */
#define IRONBALL_CUT_DONE(p)       SLOT(p, 7)   /* +0x90 */
/* pin left where a cut rope hung */
#define PIN_ROPE(p)                SLOT(p, 0)   /* +0x74: rope index + 1 */
#define PIN_X(p)                   SLOT(p, 1)   /* +0x78 */
#define PIN_Y(p)                   SLOT(p, 2)   /* +0x7c */
/* characters (48-53) */
#define CHARACTER_TIMER(p)         SLOT(p, 1)   /* +0x78 */
/* jack-in-the-box (56) */
#define JACK_TIMER(p)              SLOT(p, 5)   /* +0x88 word */
#define JACK_HEAD_TRANSLATION(p)   SLOT(p, 6)   /* +0x8c: head joint translation */
/* unstable floor (58) */
#define FLOOR_SHAKE_FRAMES(p)      SLOT(p, 0)   /* +0x74 */
/* bubble (61) */
#define BUBBLE_FLOAT_FRAMES(p)     SLOT(p, 0)   /* +0x74 word */
/* bubble machine (62) */
#define BUBBLER_WAIT(p)            SLOT(p, 0)   /* +0x74 word: wait timer */
#define BUBBLER_PRESSED(p)         SLOT(p, 1)   /* +0x78 */
#define BUBBLER_PROBE_TOUCHED(p)   SLOT(p, 2)   /* +0x7c: the probe touched something this step */
#define BUBBLER_NOZZLE_ANIM(p)     SLOT(p, 6)   /* +0x8c */
/* star marker (63) */
#define STAR_COLLECTED(p)          SLOT(p, 1)   /* +0x78 */
#define STAR_SINCE(p)              SLOT(p, 2)   /* +0x7c word: frames since collected */
/* watermelon (69) */
#define MELON_STATE(p)             SLOT(p, 3)   /* +0x80 byte state, high word timer */

#endif
