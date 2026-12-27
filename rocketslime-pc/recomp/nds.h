/* Runtime of the static recompilation: machine state, memory map, CPU helpers. Hand-written, contains no game data. */
#ifndef NDS_H
#define NDS_H
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct { uint32_t src, dst, cnt; uint32_t isrc, idst, icnt; } Dma;
typedef struct { uint32_t reload, ctl; uint64_t count; } Timer;       /* count: 16.10 style fraction in prescaler units */

typedef struct CPU {
    uint32_t R[16];
    uint32_t N, Z, C, V;
    uint32_t cpsr;                 /* T I F mode bits only */
    int32_t budget;
    uint32_t halted, is9;
    uint32_t spsr[6], b13[6], b14[6], fiq[5], usr[5];   /* banks: 0 usr/sys 1 fiq 2 irq 3 svc 4 abt 5 und */
    uint32_t IE, IF, IME;
    Dma dma[4];
    Timer tm[4];
    uint32_t fifo[16], fifo_n, fifo_r, fifo_last, fifo_err, fifo_ctl, sync;  /* fifo: words waiting to be READ by this cpu */
    uint32_t cp15[16];
    uint64_t instrs;
} CPU;

typedef void (*rfn)(CPU *);

typedef struct NDS {
    CPU a9, a7;
    uint8_t ram[0x400000], swram[0x8000], wram7[0x10000], itcm[0x8000], dtcm[0x4000];
    uint8_t vram[0xA4000], pal[0x800], oam[0x800];
    uint8_t io9[0x2000], io7[0x1000];
    uint8_t vcnt[9], wramcnt;
    uint8_t wifi[0x8000];
    /* card */
    uint32_t romctl, card_pos, card_len, card_addr, card_mode; uint8_t card_cmd[8]; uint32_t auxspi, exmem;
    uint8_t save[0x2000]; uint32_t bk_cmd, bk_n, bk_addr, bk_wel, bk_out, save_dirty;
    /* arm7 spi, rtc */
    uint32_t spicnt, spi_out, spi_n, spi_cmd, spi_addr, fw_status; uint8_t pmic[8];
    uint32_t rtc_opos, rtc_obit, rtc_io, rtc_bit, rtc_n, rtc_cmd, rtc_out[8], rtc_st1, rtc_st2, rtc_in;
    /* video */
    uint32_t vline; int32_t affx[2][2], affy[2][2]; uint64_t cyc; uint32_t frame;
    /* sound */
    struct { uint32_t cnt, sad, tmr, pnt, len; uint32_t on, pos; uint64_t frac; int32_t adp, adi, adp0, adi0, smp; uint32_t lfsr; } ch[16];
    uint32_t sndcnt, sndbias; uint64_t spu_acc;
    uint32_t gx_cmds, gx_stat;
    /* input */
    uint32_t keys, touch, tx, ty;
} NDS;

extern NDS g;
extern uint8_t fw[0x40000];
extern uint8_t *rom; extern uint32_t rom_size;
extern uint32_t fb[2][192 * 256];                 /* [0] top screen, [1] bottom; XRGB */
extern int16_t snd_buf[8192 * 2]; extern int snd_n;
extern int log_on; extern uint32_t unk_io;
extern int use_recomp;

#define BIOS9_RET 0xFFFF0100u
#define BIOS7_RET 0x00000100u

/* ---- video memory pages (16 KB) */
extern uint8_t *pg_abg[32], *pg_bbg[8], *pg_aobj[16], *pg_bobj[8], *pg_lcdc[64], *pg_arm7[16];
extern uint8_t *xp_abg[4], *xp_bbg[4], *xp_aobj, *xp_bobj, *pg_tex[4], *pg_texpal[8];
void vram_remap(void);
extern int no_picture; void gpu_line(int line); void gpu_vblank(void);

/* ---- bus */
uint32_t io9_r(uint32_t a, int sz); void io9_w(uint32_t a, uint32_t v, int sz);
uint32_t io7_r(uint32_t a, int sz); void io7_w(uint32_t a, uint32_t v, int sz);
uint8_t *slow9(uint32_t a, int wr); uint8_t *slow7(uint32_t a, int wr);
void interpret(CPU *c); void step(CPU *c);                                /* one instruction by the interpreter */
void set_cpsr(CPU *c, uint32_t v, uint32_t mask);
void swi(CPU *c, uint32_t n);
void run_cpu(CPU *c, int32_t n);
int irq_check(CPU *c);
void raise_irq(CPU *c, uint32_t bits);
void spu_run(uint32_t cyc);
void dma_event(CPU *c, int timing);
uint32_t get_cpsr(CPU *c);

static inline uint8_t *where9(uint32_t a) {
    if ((a & 0xFF000000u) == 0x02000000u) { if (a - 0x027E0000u < 0x4000u) return g.dtcm + (a - 0x027E0000u); return g.ram + (a & 0x3FFFFFu); }
    if (a < 0x02000000u) return g.itcm + (a & 0x7FFFu);
    return 0;
}
static inline uint8_t *where7(uint32_t a) {
    if ((a & 0xFF000000u) == 0x02000000u) return g.ram + (a & 0x3FFFFFu);
    if ((a & 0xFF800000u) == 0x03800000u) return g.wram7 + (a & 0xFFFFu);
    return 0;
}
#define BUS(n) \
static inline uint32_t r32_##n(uint32_t a) { a &= ~3u; uint8_t *p = where##n(a); if (!p) { p = slow##n(a, 0); if (!p) return io##n##_r(a, 4); } uint32_t v; memcpy(&v, p, 4); return v; } \
static inline uint32_t r16_##n(uint32_t a) { a &= ~1u; uint8_t *p = where##n(a); if (!p) { p = slow##n(a, 0); if (!p) return io##n##_r(a, 2); } uint16_t v; memcpy(&v, p, 2); return v; } \
static inline uint32_t r8_##n(uint32_t a) { uint8_t *p = where##n(a); if (!p) { p = slow##n(a, 0); if (!p) return io##n##_r(a, 1); } return *p; } \
static inline void w32_##n(uint32_t a, uint32_t v) { a &= ~3u; uint8_t *p = where##n(a); if (!p) { p = slow##n(a, 4); if (!p) { io##n##_w(a, v, 4); return; } } memcpy(p, &v, 4); } \
static inline void w16_##n(uint32_t a, uint32_t v) { a &= ~1u; uint8_t *p = where##n(a); if (!p) { p = slow##n(a, 2); if (!p) { io##n##_w(a, v & 0xFFFFu, 2); return; } } uint16_t h = (uint16_t)v; memcpy(p, &h, 2); } \
static inline void w8_##n(uint32_t a, uint32_t v) { uint8_t *p = where##n(a); if (!p) { p = slow##n(a, 1); if (!p) { io##n##_w(a, v & 0xFFu, 1); return; } } *p = (uint8_t)v; }
BUS(9)
BUS(7)

/* ---- shifter / adder */
static inline uint32_t lsl_c(uint32_t v, uint32_t n, uint32_t c, uint32_t *co) { if (!n) { *co = c; return v; } if (n < 32) { *co = (v >> (32 - n)) & 1; return v << n; } *co = n == 32 ? v & 1 : 0; return 0; }
static inline uint32_t lsr_c(uint32_t v, uint32_t n, uint32_t c, uint32_t *co) { if (!n) { *co = c; return v; } if (n < 32) { *co = (v >> (n - 1)) & 1; return v >> n; } *co = n == 32 ? v >> 31 : 0; return 0; }
static inline uint32_t asr_c(uint32_t v, uint32_t n, uint32_t c, uint32_t *co) { if (!n) { *co = c; return v; } if (n < 32) { *co = (v >> (n - 1)) & 1; return (uint32_t)((int32_t)v >> n); } *co = v >> 31; return (uint32_t)((int32_t)v >> 31); }
static inline uint32_t ror_c(uint32_t v, uint32_t n, uint32_t c, uint32_t *co) { if (!n) { *co = c; return v; } n &= 31; if (!n) { *co = v >> 31; return v; } *co = (v >> (n - 1)) & 1; return v >> n | v << (32 - n); }
static inline uint32_t rrx_c(uint32_t v, uint32_t c, uint32_t *co) { *co = v & 1; return c << 31 | v >> 1; }
static inline uint32_t add_cv(uint32_t a, uint32_t b, uint32_t ci, uint32_t *co, uint32_t *vo) { uint64_t t = (uint64_t)a + b + ci; uint32_t r = (uint32_t)t; *co = (uint32_t)(t >> 32); *vo = (~(a ^ b) & (a ^ r)) >> 31; return r; }
static inline uint32_t clz32(uint32_t v) { return v ? (uint32_t)__builtin_clz(v) : 32u; }
/* branch with ARM/Thumb interworking */
static inline void bx_to(CPU *c, uint32_t t) { if (t & 1) { c->cpsr |= 0x20; c->R[15] = t & ~1u; } else { c->cpsr &= ~0x20u; c->R[15] = t & ~3u; } }
#endif
