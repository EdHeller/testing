/* Runtime for the C port of the ARM9 routines lifted by tools/arm_lift_c.py (same semantics as rspc/arm/lift.py: exact flags, DTCM/ITCM/main RAM model, BIOS calls as high-level routines).
   Generated code includes this header; nothing here is game data. */
#ifndef RT_H
#define RT_H
#include <stdint.h>
#include <stddef.h>

#define RAM_BASE 0x02000000u
#define RAM_SIZE 0x400000u
#define DTCM_BASE 0x027E0000u
#define DTCM_SIZE 0x4000u
#define ITCM_BASE 0x01000000u
#define ITCM_SIZE 0x8000u
#define RET 0xFFFF0000u

typedef struct RT {
    uint32_t R[16];
    uint32_t N, Z, C, V;
    uint32_t spsr, cpsr_c;
    uint8_t *ram, *dtcm, *itcm;
    uint32_t cp15[8 * 16 * 16 * 8];
    int unsup;                      /* set by an unsupported instruction: the routine returns and every caller returns too */
    char unsup_msg[96];
    uint32_t unsup_addr;
    uint64_t calls;
    uint32_t io_reads, io_writes;   /* hardware-space accesses (a routine that touches them cannot be checked against a RAM image) */
    uint32_t (*io_read)(struct RT *, uint32_t addr, int size);
    void (*io_write)(struct RT *, uint32_t addr, uint32_t v, int size);
    void (*hook[1])(struct RT *);   /* reserved */
} RT;

typedef void (*lift_fn)(RT *);
typedef struct { uint32_t addr; lift_fn fn; } lift_entry;
extern const lift_entry lift_table[];
extern const unsigned lift_count;

void rt_init(RT *rt);
void rt_call(RT *rt, uint32_t addr);
void rt_swi(RT *rt, unsigned n);
void rt_unsup(RT *rt, const char *msg, uint32_t addr);
uint32_t rt_run(RT *rt, uint32_t addr, const uint32_t *regs, int nregs);

static inline uint8_t *rt_where(RT *rt, uint32_t a) {
    if (a - DTCM_BASE < DTCM_SIZE) return rt->dtcm + (a - DTCM_BASE);
    if (a - RAM_BASE < 0x01000000u) return rt->ram + ((a - RAM_BASE) & (RAM_SIZE - 1));
    if (a - ITCM_BASE < 0x01000000u) return rt->itcm + ((a - ITCM_BASE) & (ITCM_SIZE - 1));
    return 0;
}
static inline uint32_t r8(RT *rt, uint32_t a) {
    uint8_t *p = rt_where(rt, a);
    if (p) return *p;
    rt->io_reads++;
    return rt->io_read ? rt->io_read(rt, a, 1) : 0;
}
static inline uint32_t r16(RT *rt, uint32_t a) {
    a &= ~1u;
    uint8_t *p = rt_where(rt, a);
    if (p) return (uint32_t)p[0] | (uint32_t)p[1] << 8;
    return r8(rt, a) | r8(rt, a + 1) << 8;
}
static inline uint32_t r32(RT *rt, uint32_t a) {
    a &= ~3u;
    uint8_t *p = rt_where(rt, a);
    if (p) return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
    return r8(rt, a) | r8(rt, a + 1) << 8 | r8(rt, a + 2) << 16 | r8(rt, a + 3) << 24;
}
static inline void w8(RT *rt, uint32_t a, uint32_t v) {
    uint8_t *p = rt_where(rt, a);
    if (p) { *p = (uint8_t)v; return; }
    rt->io_writes++;
    if (rt->io_write) rt->io_write(rt, a, v & 0xFF, 1);
}
static inline void w16(RT *rt, uint32_t a, uint32_t v) {
    a &= ~1u;
    uint8_t *p = rt_where(rt, a);
    if (p) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); return; }
    w8(rt, a, v); w8(rt, a + 1, v >> 8);
}
static inline void w32(RT *rt, uint32_t a, uint32_t v) {
    a &= ~3u;
    uint8_t *p = rt_where(rt, a);
    if (p) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24); return; }
    for (int k = 0; k < 4; k++) w8(rt, a + k, v >> (8 * k));
}

/* shifter and adder helpers: carry out through *co */
static inline uint32_t lsl_c(uint32_t v, uint32_t n, uint32_t c, uint32_t *co) {
    if (n == 0) { *co = c; return v; }
    if (n < 32) { *co = (v >> (32 - n)) & 1; return v << n; }
    *co = (n == 32) ? (v & 1) : 0; return 0;
}
static inline uint32_t lsr_c(uint32_t v, uint32_t n, uint32_t c, uint32_t *co) {
    if (n == 0) { *co = c; return v; }
    if (n < 32) { *co = (v >> (n - 1)) & 1; return v >> n; }
    *co = (n == 32) ? (v >> 31) : 0; return 0;
}
static inline uint32_t asr_c(uint32_t v, uint32_t n, uint32_t c, uint32_t *co) {
    if (n == 0) { *co = c; return v; }
    if (n < 32) { *co = (v >> (n - 1)) & 1; return (uint32_t)((int32_t)v >> n); }
    *co = v >> 31; return (v >> 31) ? 0xFFFFFFFFu : 0;
}
static inline uint32_t ror_c(uint32_t v, uint32_t n, uint32_t c, uint32_t *co) {
    if (n == 0) { *co = c; return v; }
    n &= 31;
    if (n == 0) { *co = v >> 31; return v; }
    *co = (v >> (n - 1)) & 1; return (v >> n) | (v << (32 - n));
}
static inline uint32_t rrx_c(uint32_t v, uint32_t c, uint32_t *co) { *co = v & 1; return (c << 31) | (v >> 1); }
static inline uint32_t add_cv(uint32_t a, uint32_t b, uint32_t cin, uint32_t *co, uint32_t *vo) {
    uint64_t t = (uint64_t)a + b + cin; uint32_t r = (uint32_t)t;
    *co = (uint32_t)(t >> 32) & 1; *vo = ((~(a ^ b) & (a ^ r)) >> 31) & 1; return r;
}
static inline uint32_t clz32(uint32_t v) { return v ? (uint32_t)__builtin_clz(v) : 32u; }

static inline uint32_t cp15_get(RT *rt, int op1, int crn, int crm, int op2) { return rt->cp15[(((op1 & 7) * 16 + crn) * 16 + crm) * 8 + (op2 & 7)]; }
static inline void cp15_set(RT *rt, int op1, int crn, int crm, int op2, uint32_t v) { rt->cp15[(((op1 & 7) * 16 + crn) * 16 + crm) * 8 + (op2 & 7)] = v; }

#define CALL(a) do { rt_call(rt, (a)); if (rt->unsup) return; } while (0)
#define UNSUP(msg, addr) do { rt_unsup(rt, (msg), (addr)); return; } while (0)
#endif
