/* ARMv4T / ARMv5TE interpreter: runs the sound CPU, everything the generator did not cover, and the reference run used to check the generated code. */
#include "nds.h"
#include <math.h>

static int bank(uint32_t m) { switch (m & 0x1F) { case 0x11: return 1; case 0x12: return 2; case 0x13: return 3; case 0x17: return 4; case 0x1B: return 5; } return 0; }
static void set_mode(CPU *c, uint32_t m) {
    int o = bank(c->cpsr), n = bank(m), i;
    if (o != n) {
        c->b13[o] = c->R[13]; c->b14[o] = c->R[14];
        if (o == 1) for (i = 0; i < 5; i++) { c->fiq[i] = c->R[8 + i]; c->R[8 + i] = c->usr[i]; }
        if (n == 1) for (i = 0; i < 5; i++) { c->usr[i] = c->R[8 + i]; c->R[8 + i] = c->fiq[i]; }
        c->R[13] = c->b13[n]; c->R[14] = c->b14[n];
    }
    c->cpsr = (c->cpsr & ~0x1Fu) | (m & 0x1F);
}
uint32_t get_cpsr(CPU *c) { return c->N << 31 | c->Z << 30 | c->C << 29 | c->V << 28 | c->cpsr; }
void set_cpsr(CPU *c, uint32_t v, uint32_t mask) {
    if (mask & 0xFF000000u) { c->N = v >> 31; c->Z = v >> 30 & 1; c->C = v >> 29 & 1; c->V = v >> 28 & 1; }
    if (mask & 0xFF) { set_mode(c, v); c->cpsr = (c->cpsr & 0x1F) | (v & 0xE0); }
}
int irq_check(CPU *c) {                                       /* BIOS part of an interrupt: stack r0-r3,r12,lr and jump to the installed handler */
    if (c->IE & c->IF) c->halted = 0;
    if (!c->IME || !(c->IE & c->IF) || (c->cpsr & 0x80)) return 0;
    uint32_t ps = get_cpsr(c), ret = c->R[15] + 4, sp;
    set_mode(c, 0x12); c->cpsr = (c->cpsr & ~0x20u) | 0x80; c->spsr[2] = ps; c->R[14] = ret;
    sp = c->R[13] - 24; c->R[13] = sp;
    uint32_t s[6] = {c->R[0], c->R[1], c->R[2], c->R[3], c->R[12], c->R[14]};
    for (int i = 0; i < 6; i++) if (c->is9) w32_9(sp + 4 * i, s[i]); else w32_7(sp + 4 * i, s[i]);
    if (c->is9) { c->R[14] = BIOS9_RET; c->R[15] = r32_9(0x027E3FFCu) & ~3u; }
    else { c->R[14] = BIOS7_RET; c->R[15] = r32_7(0x0380FFFCu) & ~3u; }
    return 1;
}
static void irq_ret(CPU *c) {
    uint32_t s[6], sp = c->R[13];
    for (int i = 0; i < 6; i++) s[i] = c->is9 ? r32_9(sp + 4 * i) : r32_7(sp + 4 * i);
    c->R[13] = sp + 24; memcpy(c->R, s, 16); c->R[12] = s[4];
    uint32_t pc = s[5] - 4, ps = c->spsr[2];
    set_cpsr(c, ps, ~0u); c->R[15] = pc;
}

#define RD32(a) (c->is9 ? r32_9(a) : r32_7(a))
#define RD16(a) (c->is9 ? r16_9(a) : r16_7(a))
#define RD8(a) (c->is9 ? r8_9(a) : r8_7(a))
#define WR32(a, v) do { if (c->is9) w32_9(a, v); else w32_7(a, v); } while (0)
#define WR16(a, v) do { if (c->is9) w16_9(a, v); else w16_7(a, v); } while (0)
#define WR8(a, v) do { if (c->is9) w8_9(a, v); else w8_7(a, v); } while (0)

/* ---- BIOS calls */
static void lz77(CPU *c) {
    uint32_t s = c->R[0], d = c->R[1], h = RD32(s), n = h >> 8, o = 0; s += 4;
    static uint8_t buf[0x100000]; if (n > sizeof buf) n = sizeof buf;
    while (o < n) { uint32_t f = RD8(s); s++;
        for (int i = 0; i < 8 && o < n; i++, f <<= 1) {
            if (f & 0x80) { uint32_t x = RD8(s) << 8 | RD8(s + 1); s += 2; uint32_t l = (x >> 12) + 3, k = (x & 0xFFF) + 1; while (l-- && o < n) { buf[o] = o >= k ? buf[o - k] : 0; o++; } }
            else buf[o++] = RD8(s++); } }
    for (uint32_t i = 0; i + 1 < n + 1; i += 2) WR16(d + i, buf[i] | buf[i + 1] << 8);
    c->R[0] = s; c->R[1] = d + n;
}
static void rl(CPU *c) {
    uint32_t s = c->R[0], d = c->R[1], n = RD32(s) >> 8, o = 0; s += 4; static uint8_t buf[0x100000]; if (n > sizeof buf - 200) n = sizeof buf - 200;
    while (o < n) { uint32_t f = RD8(s); s++; if (f & 0x80) { uint32_t l = (f & 0x7F) + 3, b = RD8(s); s++; while (l--) buf[o++] = b; } else { uint32_t l = f + 1; while (l--) buf[o++] = RD8(s++); } }
    for (uint32_t i = 0; i < n; i += 2) WR16(d + i, buf[i] | buf[i + 1] << 8);
}
static void huff(CPU *c) {
    uint32_t s = c->R[0], d = c->R[1], h = RD32(s), n = h >> 8, bits = h & 15, tree = s + 5, p = s + 5 + RD8(s + 4) * 2 + 1, o = 0, w = 0, wb = 0, node = tree;
    while (o < n) { uint32_t v = RD32(p); p += 4;
        for (int i = 31; i >= 0 && o < n; i--) { uint32_t x = RD8(node), b = v >> i & 1, nx = (node & ~1u) + (x & 0x3F) * 2 + 2 + b;
            if (x & (b ? 0x40 : 0x80)) { w |= (uint32_t)RD8(nx) << wb; wb += bits; node = tree; if (wb >= 32) { WR32(d + o, w); o += 4; w = 0; wb = 0; } } else node = nx; } }
}
void swi(CPU *c, uint32_t n) {
    uint32_t *R = c->R;
    switch (n) {
    case 0x03: c->budget -= (int32_t)(R[0] > 100000 ? 100000 : R[0]); R[0] = 0; return;
    case 0x04: case 0x05: {                                   /* IntrWait / VBlankIntrWait: wait for flags the game's handler sets */
        uint32_t want = n == 5 ? 1 : R[1], addr = c->is9 ? 0x027E3FF8u : 0x0380FFF8u, f = RD32(addr);
        if (n == 4 && !(R[0] & 0x100)) { if (R[0] & 1) { WR32(addr, f & ~want); f &= ~want; R[0] |= 0x100; } }
        if (n == 5 && !(R[0] & 0x200)) { WR32(addr, f & ~want); f &= ~want; R[0] = 0x200; }
        c->IME = 1;
        if (f & want) { WR32(addr, f & ~want); return; }
        c->halted = 1; c->R[15] -= (c->cpsr & 0x20) ? 2 : 4; return; }
    case 0x06: c->halted = 1; return;
    case 0x07: c->halted = 1; return;
    case 0x08: g.sndbias = R[0] ? 0x200 : 0; return;
    case 0x09: { int32_t a = (int32_t)R[0], b = (int32_t)R[1]; if (!b) { R[3] = 1; R[0] = a < 0 ? ~0u : 1; R[1] = a; return; } int64_t q = (int64_t)a / b; R[0] = (uint32_t)q; R[1] = (uint32_t)(a - q * b); R[3] = (uint32_t)(q < 0 ? -q : q); return; }
    case 0x0B: case 0x0C: { uint32_t s = R[0], d = R[1], t = R[2], k = t & 0x1FFFFF, fill = t >> 24 & 1;
        if (n == 0x0C) { k = (k + 7) & ~7u; } if (n == 0x0C || t >> 26 & 1) { for (uint32_t i = 0; i < k; i++) { uint32_t v = RD32(s); WR32(d, v); d += 4; if (!fill) s += 4; } } else for (uint32_t i = 0; i < k; i++) { uint32_t v = RD16(s); WR16(d, v); d += 2; if (!fill) s += 2; } return; }
    case 0x0D: { uint32_t v = R[0], x = (uint32_t)sqrt((double)v); while ((uint64_t)x * x > v) x--; while ((uint64_t)(x + 1) * (x + 1) <= v) x++; R[0] = x; return; }
    case 0x0E: { uint32_t crc = R[0], a = R[1], k = R[2] / 2; static const uint16_t t[8] = {0xC0C1, 0xC181, 0xC301, 0xC601, 0xCC01, 0xD801, 0xF001, 0xA001};
        while (k--) { crc ^= RD16(a); a += 2; crc &= 0xFFFF; for (int b = 0; b < 16; b++) { uint32_t cy = crc & 1; crc >>= 1; if (cy) crc ^= 0xA001; } } (void)t; R[0] = crc; return; }
    case 0x0F: R[0] = 0; return;
    case 0x10: { uint32_t s = R[0], d = R[1], p = R[2], len = RD16(p), sw = RD8(p + 2), dw = RD8(p + 3), of = RD32(p + 4), o = 0, ob = 0;
        for (uint32_t i = 0; i < len; i++) { uint32_t b = RD8(s + i); for (uint32_t k = 0; k < 8; k += sw) { uint32_t v = b >> k & ((1u << sw) - 1); if (v || of >> 31) v += of & 0x7FFFFFFF; o |= v << ob; ob += dw; if (ob >= 32) { WR32(d, o); d += 4; o = 0; ob = 0; } } } return; }
    case 0x11: case 0x12: lz77(c); return;
    case 0x13: huff(c); return;
    case 0x14: case 0x15: rl(c); return;
    case 0x1A: R[0] = R[0] < 64 ? (uint32_t)(int32_t)floor(32768.0 * sin(R[0] * M_PI / 128.0) + 0.5) : 0; return;
    case 0x1B: R[0] = R[0] < 768 ? (uint32_t)floor(65536.0 * pow(2.0, R[0] / 768.0) - 65536.0 + 0.5) : 0; return;
    case 0x1C: { if (R[0] > 723) { R[0] = 0; return; } double v = 127.0 * pow(10.0, ((double)R[0] - 723.0) / 200.0); int i = (int)R[0]; v *= i < 723 - 240 ? 16 : i < 723 - 120 ? 4 : i < 723 - 60 ? 2 : 1; R[0] = v > 127 ? 127 : (uint32_t)v; return; }
    case 0x1F: c->halted = 1; return;
    }
    if (log_on) fprintf(stderr, "swi %x on arm%d pc %08x\n", n, c->is9 ? 9 : 7, R[15]);
}
static int cond(CPU *c, uint32_t k) {
    switch (k) { case 0: return c->Z; case 1: return !c->Z; case 2: return c->C; case 3: return !c->C; case 4: return c->N; case 5: return !c->N; case 6: return c->V; case 7: return !c->V;
    case 8: return c->C && !c->Z; case 9: return !c->C || c->Z; case 10: return c->N == c->V; case 11: return c->N != c->V; case 12: return !c->Z && c->N == c->V; case 13: return c->Z || c->N != c->V; }
    return 1;
}
static uint32_t ror32(uint32_t v, uint32_t n) { n &= 31; return n ? v >> n | v << (32 - n) : v; }
static void und(CPU *c, uint32_t w, uint32_t pc) { static int n; if (n++ < 20) fprintf(stderr, "undefined %08x at %08x arm%d lr %08x\n", w, pc, c->is9 ? 9 : 7, c->R[14]); }

static uint32_t sat(CPU *c, int64_t v) { (void)c; return v > 0x7FFFFFFF ? 0x7FFFFFFFu : v < -0x80000000LL ? 0x80000000u : (uint32_t)v; }

/* The two instruction sets are compiled once per CPU, so that "which CPU" costs nothing at run time. */
#undef RD32
#undef RD16
#undef RD8
#undef WR32
#undef WR16
#undef WR8
#define RD32(a) (nine ? r32_9(a) : r32_7(a))
#define RD16(a) (nine ? r16_9(a) : r16_7(a))
#define RD8(a) (nine ? r8_9(a) : r8_7(a))
#define WR32(a, v) do { if (nine) w32_9(a, v); else w32_7(a, v); } while (0)
#define WR16(a, v) do { if (nine) w16_9(a, v); else w16_7(a, v); } while (0)
#define WR8(a, v) do { if (nine) w8_9(a, v); else w8_7(a, v); } while (0)
static inline __attribute__((always_inline)) void arm(CPU *c, const int nine) {
    uint32_t *R = c->R, pc = R[15], w = RD32(pc), cc = w >> 28;
    R[15] = pc + 4;
#define G(n) ((n) == 15 ? pc + 8 : R[n])
    if (cc == 15) {
        if ((w >> 25 & 7) == 5 && nine) { R[14] = pc + 4; bx_to(c, (pc + 8 + (uint32_t)((int32_t)(w << 8) >> 6) + (w >> 23 & 2)) | 1); return; }
        return;
    }
    if (cc != 14 && !cond(c, cc)) return;
    uint32_t rn = w >> 16 & 15, rd = w >> 12 & 15, rs = w >> 8 & 15, rm = w & 15;
    switch (w >> 25 & 7) {
    case 0:
        if ((w & 0x90) == 0x90) {
            uint32_t sh = w >> 5 & 3;
            if (!sh) {
                if (w >> 24 & 1) { uint32_t a = R[rn], v; if (w >> 22 & 1) { v = RD8(a); WR8(a, R[rm]); } else { v = ror32(RD32(a), (a & 3) * 8); WR32(a, R[rm]); } R[rd] = v; return; }
                uint32_t op = w >> 21 & 7, s = w >> 20 & 1;
                if (op < 2) { uint32_t v = R[rm] * R[rs] + (op ? R[rd] : 0); R[rn] = v; if (s) { c->N = v >> 31; c->Z = !v; } return; }
                if (op >= 4) { uint64_t v = op & 2 ? (uint64_t)((int64_t)(int32_t)R[rm] * (int32_t)R[rs]) : (uint64_t)R[rm] * R[rs]; if (op & 1) v += (uint64_t)R[rn] << 32 | R[rd]; R[rd] = (uint32_t)v; R[rn] = (uint32_t)(v >> 32); if (s) { c->N = (uint32_t)(v >> 63); c->Z = !v; } return; }
                und(c, w, pc); return;
            }
            uint32_t off = w >> 22 & 1 ? (w >> 4 & 0xF0) | rm : R[rm], b = G(rn), a = w >> 24 & 1 ? (w >> 23 & 1 ? b + off : b - off) : b, post = w >> 23 & 1 ? b + off : b - off, v = 0, ld = w >> 20 & 1;
            int wb = !(w >> 24 & 1) || (w >> 21 & 1);
            if (ld) v = sh == 1 ? RD16(a) : sh == 2 ? (uint32_t)(int32_t)(int8_t)RD8(a) : (uint32_t)(int32_t)(int16_t)RD16(a);
            else if (sh == 1) WR16(a, G(rd));
            else if (sh == 2) { uint32_t x = RD32(a), y = RD32(a + 4); if (wb) R[rn] = post; R[rd] = x; R[rd + 1] = y; return; }
            else { WR32(a, R[rd]); WR32(a + 4, R[rd + 1]); }
            if (wb) R[rn] = post;
            if (ld) R[rd] = v;
            return;
        }
        if ((w & 0x01900000) == 0x01000000) {
            if ((w & 0x0FBF0FFF) == 0x010F0000) { R[rd] = w >> 22 & 1 ? c->spsr[bank(c->cpsr)] : get_cpsr(c); return; }
            if ((w & 0x0FB0FFF0) == 0x0120F000) { uint32_t m = (rn & 1 ? 0xFF : 0) | (rn & 8 ? 0xFF000000u : 0), v = R[rm]; if (w >> 22 & 1) { uint32_t *p = &c->spsr[bank(c->cpsr)]; *p = (*p & ~m) | (v & m); } else set_cpsr(c, (v & ~0x20u) | (c->cpsr & 0x20), m); return; }
            if ((w & 0x0FFFFFF0) == 0x012FFF10) { bx_to(c, G(rm)); return; }
            if ((w & 0x0FFFFFF0) == 0x012FFF30) { uint32_t t = G(rm); R[14] = pc + 4; bx_to(c, t); return; }
            if ((w & 0x0FFF0FF0) == 0x016F0F10) { R[rd] = clz32(R[rm]); return; }
            if ((w & 0x0F9000F0) == 0x01000050) { int64_t a = (int32_t)R[rm], b = (int32_t)R[rn]; uint32_t op = w >> 21 & 3; if (op & 2) b = (int32_t)sat(c, b * 2); R[rd] = sat(c, op & 1 ? a - b : a + b); return; }
            if ((w & 0x0F900090) == 0x01000080) {
                uint32_t op = w >> 21 & 3; int32_t x = (int16_t)(R[rm] >> (w >> 5 & 1 ? 16 : 0)), y = (int16_t)(R[rs] >> (w >> 6 & 1 ? 16 : 0));
                if (op == 0) R[rn] = (uint32_t)(x * y) + R[rd];
                else if (op == 1) { uint32_t t = (uint32_t)(((int64_t)(int32_t)R[rm] * y) >> 16); R[rn] = w >> 5 & 1 ? t : t + R[rd]; }
                else if (op == 2) { uint64_t t = ((uint64_t)R[rn] << 32 | R[rd]) + (uint64_t)(int64_t)(x * y); R[rd] = (uint32_t)t; R[rn] = (uint32_t)(t >> 32); }
                else R[rn] = (uint32_t)(x * y);
                return;
            }
            und(c, w, pc); return;
        } /* fall through */
    case 1: {
        if ((w & 0x0FB0F000) == 0x0320F000) { uint32_t v = ror32(w & 255, rs * 2), m = (rn & 1 ? 0xFF : 0) | (rn & 8 ? 0xFF000000u : 0); if (w >> 22 & 1) { uint32_t *p = &c->spsr[bank(c->cpsr)]; *p = (*p & ~m) | (v & m); } else set_cpsr(c, (v & ~0x20u) | (c->cpsr & 0x20), m); return; }
        uint32_t b, co = c->C, vo = c->V, r, op = w >> 21 & 15, a, ex = 0;
        if (w >> 25 & 1) { b = ror32(w & 255, rs * 2); if (rs) co = b >> 31; }
        else {
            uint32_t t = w >> 5 & 3, n;
            if (w >> 4 & 1) { ex = 4; uint32_t v = rm == 15 ? pc + 12 : R[rm]; n = R[rs] & 255; b = t == 0 ? lsl_c(v, n, c->C, &co) : t == 1 ? lsr_c(v, n, c->C, &co) : t == 2 ? asr_c(v, n, c->C, &co) : ror_c(v, n, c->C, &co); }
            else { uint32_t v = G(rm); n = w >> 7 & 31; b = t == 0 ? lsl_c(v, n, c->C, &co) : t == 1 ? lsr_c(v, n ? n : 32, c->C, &co) : t == 2 ? asr_c(v, n ? n : 32, c->C, &co) : n ? ror_c(v, n, c->C, &co) : rrx_c(v, c->C, &co); }
        }
        a = rn == 15 ? pc + 8 + ex : R[rn];
        switch (op) {
        case 0: case 8: r = a & b; break; case 1: case 9: r = a ^ b; break;
        case 2: case 10: r = add_cv(a, ~b, 1, &co, &vo); break; case 3: r = add_cv(b, ~a, 1, &co, &vo); break;
        case 4: case 11: r = add_cv(a, b, 0, &co, &vo); break; case 5: r = add_cv(a, b, c->C, &co, &vo); break;
        case 6: r = add_cv(a, ~b, c->C, &co, &vo); break; case 7: r = add_cv(b, ~a, c->C, &co, &vo); break;
        case 12: r = a | b; break; case 13: r = b; break; case 14: r = a & ~b; break; default: r = ~b; }
        if (w >> 20 & 1) {
            if (rd == 15 && (op < 8 || op > 11)) { uint32_t ps = c->spsr[bank(c->cpsr)]; set_cpsr(c, ps, ~0u); R[15] = r & (ps & 0x20 ? ~1u : ~3u); return; }
            c->N = r >> 31; c->Z = !r; c->C = co; c->V = vo;
        }
        if (op < 8 || op > 11) { if (rd == 15) R[15] = r & ~3u; else R[rd] = r; }
        return; }
    case 3: if (w & 0x10) { und(c, w, pc); return; } /* fall through */
    case 2: {
        uint32_t off = w & 0xFFF, dummy;
        if (w >> 25 & 1) { uint32_t v = G(rm), t = w >> 5 & 3, n = w >> 7 & 31; off = t == 0 ? v << n : t == 1 ? lsr_c(v, n ? n : 32, 0, &dummy) : t == 2 ? asr_c(v, n ? n : 32, 0, &dummy) : n ? ror32(v, n) : rrx_c(v, c->C, &dummy); }
        uint32_t b = G(rn), nb = w >> 23 & 1 ? b + off : b - off, a = w >> 24 & 1 ? nb : b, v = 0; int wb = !(w >> 24 & 1) || (w >> 21 & 1);
        if (w >> 20 & 1) v = w >> 22 & 1 ? RD8(a) : ror32(RD32(a), (a & 3) * 8);
        else { uint32_t s = rd == 15 ? pc + 12 : R[rd]; if (w >> 22 & 1) WR8(a, s); else WR32(a, s); }
        if (wb) R[rn] = nb;
        if (w >> 20 & 1) { if (rd == 15) { if (nine) bx_to(c, v); else R[15] = v & ~3u; } else R[rd] = v; }
        return; }
    case 4: {
        uint32_t list = w & 0xFFFF, n = (uint32_t)__builtin_popcount(list), b = R[rn], up = w >> 23 & 1, pre = w >> 24 & 1, a = up ? b + (pre ? 4 : 0) : b - 4 * n + (pre ? 0 : 4), nb = up ? b + 4 * n : b - 4 * n, ld = w >> 20 & 1, s = w >> 22 & 1, npc = 0, i;
        int user = s && !(ld && list >> 15), bk = bank(c->cpsr); uint32_t old = c->cpsr & 0x1F;
        if (user && bk) set_mode(c, 0x1F);                    /* ^: user registers; the base was read above */
        if (ld) {
            uint32_t tmp[16];
            for (i = 0; i < 16; i++) if (list >> i & 1) { tmp[i] = RD32(a); a += 4; }
            if (user && bk) { for (i = 0; i < 15; i++) if (list >> i & 1) R[i] = tmp[i]; set_mode(c, old); if (w >> 21 & 1) R[rn] = nb; return; }
            if (w >> 21 & 1) { if (!(list >> rn & 1) || (nine && ((list == (1u << rn)) || (list >> rn) != 1))) R[rn] = nb; if (list >> rn & 1 && !(nine && (list == (1u << rn) || (list >> rn) != 1))) R[rn] = tmp[rn]; else if (list >> rn & 1) tmp[rn] = nb; }
            for (i = 0; i < 15; i++) if (list >> i & 1) R[i] = tmp[i];
            if (list >> 15) { npc = tmp[15]; if (s) { uint32_t ps = c->spsr[bk]; set_cpsr(c, ps, ~0u); R[15] = npc & (ps & 0x20 ? ~1u : ~3u); } else if (nine) bx_to(c, npc); else R[15] = npc & ~3u; }
            return;
        }
        for (i = 0; i < 16; i++) if (list >> i & 1) { uint32_t v = i == 15 ? pc + 12 : (i == rn && user && bk && rn != 13 && rn != 14) ? b : R[i]; WR32(a, v); a += 4; }
        if (user && bk) set_mode(c, old);
        if (w >> 21 & 1) R[rn] = nb;
        return; }
    case 5: if (w >> 24 & 1) R[14] = pc + 4; R[15] = pc + 8 + (uint32_t)((int32_t)(w << 8) >> 6); return;
    case 7:
        if (w >> 24 & 1) { swi(c, w >> 16 & 255); return; }
        if (w >> 4 & 1 && rs == 15 && nine) {
            uint32_t op2 = w >> 5 & 7;
            if (w >> 20 & 1) { uint32_t v = rn == 0 ? (op2 == 1 ? 0x0F0D2112u : op2 == 2 ? 0x00140180u : 0x41059461u) : rn == 9 && rm == 1 ? (op2 ? 0x20u : 0x027E000Au) : c->cp15[rn]; if (rd != 15) R[rd] = v; }
            else { if (rn == 7 && ((rm == 0 && op2 == 4) || (rm == 8 && op2 == 2))) c->halted = 1; else if (rn != 7) c->cp15[rn] = R[rd]; }
            return;
        }
        und(c, w, pc); return;
    default: und(c, w, pc);
    }
#undef G
}

static inline __attribute__((always_inline)) void thumb(CPU *c, const int nine) {
    uint32_t *R = c->R, pc = R[15], w = RD16(pc), d = w & 7, s = w >> 3 & 7, n3 = w >> 6 & 7, r, co = c->C, vo = c->V;
    R[15] = pc + 2;
#define NZ(v) do { c->N = (v) >> 31; c->Z = !(v); } while (0)
    switch (w >> 12) {
    case 0: case 1: { uint32_t op = w >> 11 & 3, i = w >> 6 & 31;
        if (op == 0) r = lsl_c(R[s], i, c->C, &co); else if (op == 1) r = lsr_c(R[s], i ? i : 32, c->C, &co); else if (op == 2) r = asr_c(R[s], i ? i : 32, c->C, &co);
        else { uint32_t b = w >> 10 & 1 ? n3 : R[n3]; r = w >> 9 & 1 ? add_cv(R[s], ~b, 1, &co, &vo) : add_cv(R[s], b, 0, &co, &vo); c->V = vo; }
        R[d] = r; NZ(r); c->C = co; return; }
    case 2: case 3: { uint32_t k = w >> 8 & 7, b = w & 255, op = w >> 11 & 3; if (!op) { R[k] = b; NZ(b); return; } r = op == 3 || op == 1 ? add_cv(R[k], ~b, 1, &co, &vo) : add_cv(R[k], b, 0, &co, &vo); if (op != 1) R[k] = r; NZ(r); c->C = co; c->V = vo; return; }
    case 4:
        if (w >> 11 & 1) { R[w >> 8 & 7] = RD32(((pc + 4) & ~3u) + (w & 255) * 4); return; }
        if (w >> 10 & 1) { uint32_t hd = d | (w >> 4 & 8), hs = w >> 3 & 15, b = hs == 15 ? pc + 4 : R[hs], a = hd == 15 ? pc + 4 : R[hd];
            switch (w >> 8 & 3) { case 0: if (hd == 15) R[15] = (a + b) & ~1u; else R[hd] = a + b; return; case 1: r = add_cv(a, ~b, 1, &co, &vo); NZ(r); c->C = co; c->V = vo; return; case 2: if (hd == 15) R[15] = b & ~1u; else R[hd] = b; return;
            default: if (w & 0x80) R[14] = (pc + 2) | 1; bx_to(c, b); return; } }
        { uint32_t a = R[d], b = R[s];
        switch (w >> 6 & 15) {
        case 0: r = R[d] = a & b; break; case 1: r = R[d] = a ^ b; break; case 2: r = R[d] = lsl_c(a, b & 255, c->C, &co); c->C = co; break; case 3: r = R[d] = lsr_c(a, b & 255, c->C, &co); c->C = co; break;
        case 4: r = R[d] = asr_c(a, b & 255, c->C, &co); c->C = co; break; case 5: r = R[d] = add_cv(a, b, c->C, &co, &vo); c->C = co; c->V = vo; break; case 6: r = R[d] = add_cv(a, ~b, c->C, &co, &vo); c->C = co; c->V = vo; break;
        case 7: r = R[d] = ror_c(a, b & 255, c->C, &co); c->C = co; break; case 8: r = a & b; break; case 9: r = R[d] = add_cv(0, ~b, 1, &co, &vo); c->C = co; c->V = vo; break;
        case 10: r = add_cv(a, ~b, 1, &co, &vo); c->C = co; c->V = vo; break; case 11: r = add_cv(a, b, 0, &co, &vo); c->C = co; c->V = vo; break; case 12: r = R[d] = a | b; break; case 13: r = R[d] = a * b; break;
        case 14: r = R[d] = a & ~b; break; default: r = R[d] = ~b; }
        NZ(r); return; }
    case 5: { uint32_t a = R[s] + R[n3]; switch (w >> 9 & 7) { case 0: WR32(a, R[d]); return; case 1: WR16(a, R[d]); return; case 2: WR8(a, R[d]); return; case 3: R[d] = (uint32_t)(int32_t)(int8_t)RD8(a); return; case 4: R[d] = ror32(RD32(a), (a & 3) * 8); return; case 5: R[d] = RD16(a); return; case 6: R[d] = RD8(a); return; default: R[d] = (uint32_t)(int32_t)(int16_t)RD16(a); return; } }
    case 6: { uint32_t a = R[s] + (w >> 6 & 31) * 4; if (w >> 11 & 1) R[d] = ror32(RD32(a), (a & 3) * 8); else WR32(a, R[d]); return; }
    case 7: { uint32_t a = R[s] + (w >> 6 & 31); if (w >> 11 & 1) R[d] = RD8(a); else WR8(a, R[d]); return; }
    case 8: { uint32_t a = R[s] + (w >> 6 & 31) * 2; if (w >> 11 & 1) R[d] = RD16(a); else WR16(a, R[d]); return; }
    case 9: { uint32_t a = R[13] + (w & 255) * 4, k = w >> 8 & 7; if (w >> 11 & 1) R[k] = ror32(RD32(a), (a & 3) * 8); else WR32(a, R[k]); return; }
    case 10: R[w >> 8 & 7] = (w >> 11 & 1 ? R[13] : ((pc + 4) & ~3u)) + (w & 255) * 4; return;
    case 11:
        if ((w & 0xFF00) == 0xB000) { uint32_t i = (w & 127) * 4; R[13] += w & 0x80 ? -i : i; return; }
        if ((w & 0xF600) == 0xB400) { uint32_t l = w & 255, a, i; if (w >> 11 & 1) { a = R[13]; for (i = 0; i < 8; i++) if (l >> i & 1) { R[i] = RD32(a); a += 4; } if (w >> 8 & 1) { uint32_t t = RD32(a); a += 4; if (nine) bx_to(c, t); else R[15] = t & ~1u; } R[13] = a; }
            else { a = R[13] - 4 * (uint32_t)__builtin_popcount(w & 0x1FF); R[13] = a; for (i = 0; i < 8; i++) if (l >> i & 1) { WR32(a, R[i]); a += 4; } if (w >> 8 & 1) WR32(a, R[14]); } return; }
        und(c, w, pc); return;
    case 12: { uint32_t k = w >> 8 & 7, a = R[k], l = w & 255, i; if (w >> 11 & 1) { for (i = 0; i < 8; i++) if (l >> i & 1) { R[i] = RD32(a); a += 4; } if (!(l >> k & 1)) R[k] = a; } else { for (i = 0; i < 8; i++) if (l >> i & 1) { WR32(a, R[i]); a += 4; } R[k] = a; } return; }
    case 13: { uint32_t k = w >> 8 & 15; if (k == 15) { swi(c, w & 255); return; } if (cond(c, k)) R[15] = pc + 4 + (uint32_t)((int32_t)(int8_t)w * 2); return; }
    case 14: if (w >> 11 & 1) { uint32_t t = R[14] + (w & 0x7FF) * 2; R[14] = (pc + 2) | 1; c->cpsr &= ~0x20u; R[15] = t & ~3u; return; } R[15] = pc + 4 + (uint32_t)((int32_t)(w << 21) >> 20); return;
    default: if (w >> 11 & 1) { uint32_t t = R[14] + (w & 0x7FF) * 2; R[14] = (pc + 2) | 1; R[15] = t & ~1u; } else R[14] = pc + 4 + (uint32_t)((int32_t)(w << 21) >> 9); return;
    }
}
#define LOOP(n, nine, bios) \
static void arm_##n(CPU *c) { arm(c, nine); } \
static void thumb_##n(CPU *c) { thumb(c, nine); } \
static void run_##n(CPU *c) { \
    while (c->budget > 0) { \
        if (c->IE & c->IF) irq_check(c); \
        if (c->halted) { c->budget = 0; return; } \
        c->budget--; \
        if (bios) { irq_ret(c); continue; } \
        if (c->cpsr & 0x20) thumb_##n(c); else arm_##n(c); \
    } \
}
LOOP(9, 1, c->R[15] >= 0xFFFF0000u)
LOOP(7, 0, c->R[15] < 0x4000u)
void interpret(CPU *c) { if (c->is9) run_9(c); else run_7(c); }          /* until the budget is used up */
void step(CPU *c) {
    c->budget--;
    if (c->is9 ? c->R[15] >= 0xFFFF0000u : c->R[15] < 0x4000u) { irq_ret(c); return; }
    if (c->cpsr & 0x20) { if (c->is9) thumb_9(c); else thumb_7(c); } else if (c->is9) arm_9(c); else arm_7(c);
}
