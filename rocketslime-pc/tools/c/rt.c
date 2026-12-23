/* Runtime (BIOS calls, call dispatch) for the C port of the ARM9 routines; see rt.h. */
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "rt.h"

void rt_init(RT *rt) {
    memset(rt, 0, sizeof *rt);
    rt->ram = calloc(1, RAM_SIZE); rt->dtcm = calloc(1, DTCM_SIZE); rt->itcm = calloc(1, ITCM_SIZE);
    rt->cpsr_c = 0x1F;
}

void rt_unsup(RT *rt, const char *msg, uint32_t addr) {
    rt->unsup = 1; rt->unsup_addr = addr;
    strncpy(rt->unsup_msg, msg, sizeof rt->unsup_msg - 1);
}

#define N rt->N
void rt_swi(RT *rt, unsigned n) {
    uint32_t *R = rt->R;
    switch (n) {
    case 3: case 4: case 5: case 6: case 7: case 0x0F: return;               /* WaitByLoop / IntrWait / VBlankIntrWait / Halt / Sleep */
    case 9: case 0x0A: {                                                       /* Div / DivArm */
        int32_t a = (n == 9) ? (int32_t)R[0] : (int32_t)R[1], b = (n == 9) ? (int32_t)R[1] : (int32_t)R[0];
        if (b == 0) { rt_unsup(rt, "BIOS division by zero", 0); return; }
        int64_t q = (int64_t)a / b; int64_t r = (int64_t)a - q * b;           /* C division truncates like the BIOS */
        R[0] = (uint32_t)q; R[1] = (uint32_t)r; R[3] = (uint32_t)(q < 0 ? -q : q); return; }
    case 0x0D: { uint32_t v = R[0], x = (uint32_t)sqrt((double)v); while ((uint64_t)x * x > v) x--; while ((uint64_t)(x + 1) * (x + 1) <= v) x++; R[0] = x; return; }
    case 0x0B: case 0x0C: {                                                    /* CpuSet / CpuFastSet */
        uint32_t src = R[0], dst = R[1], ctl = R[2], cnt = ctl & 0x1FFFFF;
        int word = (n == 0x0C) || (ctl & (1u << 26)), fill = (ctl & (1u << 24)) != 0, step = word ? 4 : 2;
        for (uint32_t i = 0; i < cnt; i++) {
            uint32_t v = word ? r32(rt, src) : r16(rt, src);
            if (word) w32(rt, dst + i * step, v); else w16(rt, dst + i * step, v);
            if (!fill) src += step;
        }
        return; }
    }
    char b[48]; snprintf(b, sizeof b, "BIOS call %#x", n); rt_unsup(rt, b, 0);
}
#undef N

void rt_call(RT *rt, uint32_t addr) {
    rt->calls++;
    if (addr & 1) {                                                            /* Thumb: only the BIOS stubs "swi n; bx lr" at the start of the image */
        uint32_t a = addr & ~1u;
        uint32_t w = r16(rt, a);
        if ((w & 0xFF00) == 0xDF00 && r16(rt, a + 2) == 0x4770) { rt_swi(rt, w & 0xFF); return; }
        rt_unsup(rt, "thumb target", addr); return;
    }
    unsigned lo = 0, hi = lift_count;
    while (lo < hi) { unsigned mid = (lo + hi) / 2; if (lift_table[mid].addr < addr) lo = mid + 1; else hi = mid; }
    if (lo < lift_count && lift_table[lo].addr == addr) { lift_table[lo].fn(rt); return; }
    rt_unsup(rt, "call to an address with no lifted routine", addr);
}

uint32_t rt_run(RT *rt, uint32_t addr, const uint32_t *regs, int nregs) {
    memset(rt->R, 0, sizeof rt->R);
    for (int i = 0; i < nregs && i < 16; i++) rt->R[i] = regs[i];
    rt->R[13] = 0x02300000u; rt->R[14] = RET; rt->unsup = 0;
    rt_call(rt, addr);
    return rt->R[0];
}
