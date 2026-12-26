/* b2_settings.c - tuning constants as compiled into coropata.exe (16.16).
 * Every value was read from the binary ([exe] + where); evidence and the
 * stock 2.0.1 values are listed in docs/PHYSICS.md section 3. */
#include "b2.h"

const fx16 b2_pi                    = 0x3243f;  /* [exe] */
const fx16 b2_linearSlop            = 0x28f;    /* [exe] 0.01 (stock 2.0.1 uses 0.005) */
const fx16 b2_angularSlop           = 0x8ef;    /* [exe] mul(2/180, pi) */
const fx16 b2_toiSlop               = 0xa3c;    /* [exe] mul(4.0, linearSlop) */
const fx16 b2_velocityThreshold     = 0x28000;  /* [exe] 2.5 (cmp vRel, 0xfffd8000 at 0x4504a0); stock 1.0 */
const fx16 b2_maxLinearCorrection   = 0x3333;   /* [exe] 0.2 (push -0x3333 clamp at 0x450f48) */
const fx16 b2_maxAngularCorrection  = 0x23bf;   /* [exe] mul(8/180, pi) */
const fx16 b2_maxLinearVelocity     = 0xf0000;  /* [exe] 15.0 (push 0xf0000 at 0x44ce67) */
const fx16 b2_maxLinearVelocitySquared = 0xe10000; /* [exe] mul(15, 15), static init 0x401060.. -> 0x4bb0f0 */
const fx16 b2_maxAngularVelocity    = 0xa0000;  /* [exe] 10.0 (clamp at 0x44ce78) */
const fx16 b2_contactBaumgarte      = 0x3333;   /* [exe] 0.2 (push 0x3333 at 0x44d0c0, b2Island::Solve) */
const fx16 b2_timeToSleep           = 0x8000;   /* [exe] 0.5 (cmp at 0x44d264) */
const fx16 b2_linearSleepTolerance  = 0x6666;   /* [exe] 0.4 per axis (cmp at 0x44d1fc/0x44d212); stock 0.01 */
const fx16 b2_angularSleepTolerance = 0x1555;   /* [exe] 1/12 rad/s (cmp at 0x44d1e6); stock 2/180 */
