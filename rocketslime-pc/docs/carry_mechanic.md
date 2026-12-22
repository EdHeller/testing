# Catch / carry / toss / ride a cart (traced in DeSmuME from the `cart.dst` and `Caught.dst` saves)

Actors: Rocket = type 115 (slot 0), "Stony" the rock guy = type 167 (`npc0C_stone`, a grabbable NPC), the cart = type 4 (`toy_toro`, update `0x020924d8`).
The behaviour of every grabbable object is one large state machine, `0x02040a4c`, dispatched on the state byte `+0xb6` (0x80..0xcd). Notable states:
`0x80` (128) knocked up by a dash, `0x83` thrown, `0x8a` (138) carried, `0x8d` (141) free / riding a carrier, `0x89` carried-and-struggling (heavy objects).

## Controls (verified)
* **A alone never charges**: Rocket stands still (state 1) while A is held and **hops on release** (state 2). A second A press in the air = hover.
* **A + a direction**: held for >= 16 frames with a direction held -> charge (state 0x71); a direction added late charges at once; releasing the direction drops back to state 1; A released early = hop.
* **B = throw** (toss the carried object). B is not a hop. X / Y / L / R / Start / Select did nothing in the tutorial room.

## Catch
* The dash hits the object -> state 128 (it is thrown up: z 3 -> ~40 px and pushed along the dash) while Rocket bounces off it (wall-style bounce, state 6).
* `0x0203d79c` (Rocket's catch check, run while Rocket is in a catching state) scans all 64 actors: candidate must be in the same zone (+0x3e) and terrain layer (+0x23), state in {0x80, 0x82, 0x85, 0x96, 0x97, 0xa8},
  `+0xc1 == 0`, `+0xb0 == 0`, `+0xef == 0`, `+0xc2 == 0`, `+0xb8 != 0`, not already carried; |dx| <= 0x1800 (24 px), |dy| <= 0x1400 (20 px), and |obj.z - (rocket.z + 0xa00)| <= 0x1000 (16 px).
  It then sets `obj.+0xc5 = rocket slot`, plays sound 0x82 and Rocket enters state 8. (`GrabObject`, `0x020312c8`.)
* `GrabObject(obj, index)`: obj state = 0x8a, `+0xb2` = type timer, flags |= 0x10 (carried) and &= ~0x60, `+0xd0` (hover offset) = index * 0xe00 + (carrier type box z << 9) (= 0xc00 for the first object),
  `vz >>= 1`, `+0xe4` = 0x100 (approach step), `+0xec` = stack index, and Rocket's `+0xf0 + index` = the object's slot (up to 3 carried objects stack).

## Carried (state 0x8a, per frame)
1. Not yet attached (flags bit 5 clear): `+0xe4 += 0x10`; move the object toward the carrier's x,y by `+0xe4` per axis per frame (`0x02037778`); when both axes are reached set bit 5 (attached) and spawn a small effect.
   Attached: `obj.x = carrier.x; obj.y = carrier.y` every frame.
2. Height (z in 24.8): phase A (bit 6 clear): `z += vz; vz += 0x40`; once `z > carrier.z + off` (off = `+0xd0`): `vz >>= 2`, set bit 6.
   Phase B (bit 6 set): `z += vz; vz -= g` (g = the type's gravity, 28 for Stony); if `z < carrier.z + off`: `z = carrier.z + off; vz = 0xc0`. This is the gentle bobbing on Rocket's head (about 13-15 px).
3. The object copies the carrier's facing (`+0x1f`, `+0xc0`) and terrain layer.
* A hop while carrying: the object rides with Rocket's z (it follows `carrier.z + off`).

## Throw (B) - `0x0202fbc8`
`held = actor[rocket.+0xf0]`: `held.+0x20 (speed) = 8; held.vz = 0x180; held.flags |= 2, &= ~0x10; held.x,y = rocket.x,y; held.dir = rocket.dir; held.layer = rocket.layer; held.+0xef = 10;
held.+0xc3 = rocket slot; held.state = 0x83` and sound 0x6a. Next frames: velocity from the direction and speed byte (`0x02037984`: 64 * 8 = 512 = 2 px per axis per frame, x 8/10 diagonal), `z += vz; vz -= g`
(Stony: 384, 356, 328, ... g = 28). Measured: y 876 -> 878 -> 880 -> 882 while z 14.6 -> 16.1 -> 17.5 -> 18.8.

## Landing on the cart (cart handler `0x020924d8`) and riding
* Every frame the cart scans all 64 slots. A candidate attaches when: same zone (+0x3e) and terrain layer, state not 0x82/0x85, `+0xc1 == 0`, flags bit 5 clear and bit 4 clear (not carried / not attached),
  |dx| < 0x2800 (40 px), |dy| < 0x2800 (40 px), and **0x1000 < candidate.z < 0x3000 (16..48 px)**; the cart has room (up to 3 passengers: `+0xec` count, slots in `+0xf0..0xf2`).
  Attaching: `cand.+0xc1 = 12`, **`cand.+0xc3 = cart slot`**, `cand.+0xec = passenger index`, `cand.+0xb0 = 4`, cart `+0xec += 1`, and the object's hover offset `+0xd0` becomes the cart-bed height (0x400 = 4 px).
  Measured: thrown on frame 0, attached on frame 4 (z 18.8 -> 20.75), state 0x83 -> 0x8d.
* Riding (state 0x8d with `+0xc3 != -1`, per frame): `obj.x += carrier.vx; obj.y += carrier.vy` (the carrier's velocity); not yet locked: approach the carrier's x,y by 0x100 per axis per frame (`0x02037778`),
  when aligned set flags bit 5 (locked) and from then on `obj.x = carrier.x; obj.y = carrier.y`. z: `z += vz; vz -= g`, and `if z <= carrier.z + off: z = carrier.z + off; vz = 0xc0`.
  Because the rider is updated before the cart each frame it trails the cart by exactly one frame of the cart's velocity (1 px at the tutorial cart's speed: Stony 521 vs cart 520).
* In the tutorial the cart switches from state 9 to 10 (starts moving, vx = -256 = 1 px/frame) once loaded; that part is the tutorial script's.

## Open
Porting this into the engine (carry module with replay tests against the recorded Stony traces) is in `TASKS.md`; B currently calls `Rocket.on_throw` so rooms can plug it in.
