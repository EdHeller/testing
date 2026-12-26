/* The machine around the two CPUs: memory map, DMA, timers, FIFO, card, save chip, SPI devices, clock, sound. Hand-written, no game data. */
#include "nds.h"
NDS g;
uint8_t fw[0x40000];
uint8_t *rom; uint32_t rom_size;
int16_t snd_buf[8192 * 2]; int snd_n;
int log_on; uint32_t unk_io;
int cpi9 = 2, cpi7 = 3;                            /* average cycles per instruction (tunable) */
uint32_t rtc_base[7] = {0x06, 0x11, 0x01, 0x03, 0x12, 0x00, 0x00};  /* fixed start date, so runs repeat exactly */

uint8_t *pg_abg[32], *pg_bbg[8], *pg_aobj[16], *pg_bobj[8], *pg_lcdc[64], *pg_arm7[16];
uint8_t *xp_abg[4], *xp_bbg[4], *xp_aobj, *xp_bobj, *pg_tex[4], *pg_texpal[8];

/* ------------------------------------------------------------ memory */
static void pages(uint8_t **t, int at, int n, uint8_t *p) { for (int i = 0; i < n; i++) t[at + i] = p + i * 0x4000; }
void vram_remap(void) {
    static const uint32_t of[9] = {0, 0x20000, 0x40000, 0x60000, 0x80000, 0x90000, 0x94000, 0x98000, 0xA0000};
    static const int sz[9] = {8, 8, 8, 8, 4, 1, 1, 2, 1};
    memset(pg_abg, 0, sizeof pg_abg); memset(pg_bbg, 0, sizeof pg_bbg); memset(pg_aobj, 0, sizeof pg_aobj); memset(pg_bobj, 0, sizeof pg_bobj); memset(pg_lcdc, 0, sizeof pg_lcdc); memset(pg_arm7, 0, sizeof pg_arm7);
    memset(xp_abg, 0, sizeof xp_abg); memset(xp_bbg, 0, sizeof xp_bbg); xp_aobj = xp_bobj = 0; memset(pg_tex, 0, sizeof pg_tex); memset(pg_texpal, 0, sizeof pg_texpal);
    for (int b = 8; b >= 0; b--) {
        uint32_t v = g.vcnt[b], m = v & (b < 2 || b > 6 ? 3 : 7), o = v >> 3 & 3; uint8_t *p = g.vram + of[b];
        if (!(v & 0x80)) continue;
        if (m == 0) { pages(pg_lcdc, (int)(of[b] >> 14), sz[b], p); continue; }
        if (b < 4) {
            if (m == 1) pages(pg_abg, (int)o * 8, 8, p);
            else if (m == 2 && b < 2) pages(pg_aobj, (int)(o & 1) * 8, 8, p);
            else if (m == 2) pages(pg_arm7, (int)(o & 1) * 8, 8, p);
            else if (m == 3) pg_tex[o] = p;
            else if (m == 4) pages(b == 2 ? pg_bbg : pg_bobj, 0, 8, p);
        } else if (b == 4) {
            if (m == 1) pages(pg_abg, 0, 4, p); else if (m == 2) pages(pg_aobj, 0, 4, p); else if (m == 3) pages(pg_texpal, 0, 4, p); else if (m == 4) for (int i = 0; i < 4; i++) xp_abg[i] = p + i * 0x2000;
        } else if (b < 7) {
            int s = (int)((o & 1) + (o >> 1) * 4);
            if (m == 1) { pg_abg[s] = p; pg_abg[s + 2] = p; } else if (m == 2) { pg_aobj[s] = p; pg_aobj[s + 2] = p; } else if (m == 3) pg_texpal[s] = p; else if (m == 4) { xp_abg[(o & 1) * 2] = p; xp_abg[(o & 1) * 2 + 1] = p + 0x2000; } else if (m == 5) xp_aobj = p;
        } else if (b == 7) { if (m == 1) { pages(pg_bbg, 0, 2, p); pages(pg_bbg, 4, 2, p); } else if (m == 2) for (int i = 0; i < 4; i++) xp_bbg[i] = p + i * 0x2000; }
        else { if (m == 1) { for (int i = 2; i < 8; i += (i & 1) ? 3 : 1) pg_bbg[i] = p; } else if (m == 2) for (int i = 0; i < 8; i++) pg_bobj[i] = p; else if (m == 3) xp_bobj = p; }
    }
}
static uint8_t zero[16], sink[16];
static uint8_t *vram9(uint32_t a) {
    uint8_t *p; uint32_t o = a & 0x3FFF;
    switch (a >> 21 & 7) { case 0: p = pg_abg[a >> 14 & 31]; break; case 1: p = pg_bbg[a >> 14 & 7]; break; case 2: p = pg_aobj[a >> 14 & 15]; break; case 3: p = pg_bobj[a >> 14 & 7]; break; default: p = pg_lcdc[a >> 14 & 63]; }
    return p ? p + o : 0;
}
uint8_t *slow9(uint32_t a, int wr) {
    uint8_t *p = 0;
    switch (a >> 24) {
    case 3: { uint32_t m = g.wramcnt & 3; p = m == 0 ? g.swram + (a & 0x7FFF) : m == 1 ? g.swram + 0x4000 + (a & 0x3FFF) : m == 2 ? g.swram + (a & 0x3FFF) : 0; break; }
    case 4: return 0;
    case 5: if (wr != 1) p = g.pal + (a & 0x7FF); break;
    case 6: if (wr != 1) p = vram9(a); break;
    case 7: if (wr != 1) p = g.oam + (a & 0x7FF); break;
    }
    if (p) return p;
    if (wr) return sink;
    memset(zero, a >> 24 >= 8 && a >> 24 < 11 ? 0xFF : 0, 16); return zero;
}
uint8_t *slow7(uint32_t a, int wr) {
    uint8_t *p = 0;
    switch (a >> 24) {
    case 3: { uint32_t m = g.wramcnt & 3; p = m == 0 ? g.wram7 + (a & 0xFFFF) : m == 1 ? g.swram + (a & 0x3FFF) : m == 2 ? g.swram + 0x4000 + (a & 0x3FFF) : g.swram + (a & 0x7FFF); break; }
    case 4: if (a >= 0x04800000u) { p = g.wifi + (a & 0x7FFF & ~0u); break; } return 0;
    case 6: p = pg_arm7[a >> 14 & 15]; if (p) p += a & 0x3FFF; break;
    }
    if (p) return p;
    if (wr) return sink;
    memset(zero, a >> 24 >= 8 && a >> 24 < 11 ? 0xFF : 0, 16); return zero;
}
void raise_irq(CPU *c, uint32_t bits) { c->IF |= bits; if (c->IE & c->IF) c->halted = 0; }

/* ------------------------------------------------------------ DMA */
static void dma_go(CPU *c, int n) {
    Dma *d = &c->dma[n]; uint32_t w = d->cnt >> 26 & 1, st = w ? 4 : 2, k = d->icnt, sc = d->cnt >> 23 & 3, dc = d->cnt >> 21 & 3;
    int32_t si = sc == 0 ? (int32_t)st : sc == 1 ? -(int32_t)st : 0, di = dc == 1 ? -(int32_t)st : dc == 2 ? 0 : (int32_t)st;
    while (k--) {
        if (c->is9) { if (w) w32_9(d->idst, r32_9(d->isrc)); else w16_9(d->idst, r16_9(d->isrc)); }
        else { if (w) w32_7(d->idst, r32_7(d->isrc)); else w16_7(d->idst, r16_7(d->isrc)); }
        d->isrc += (uint32_t)si; d->idst += (uint32_t)di;
    }
}
static uint32_t dma_count(CPU *c, int n) { uint32_t k = c->dma[n].cnt & (c->is9 ? 0x1FFFFF : n == 3 ? 0xFFFF : 0x3FFF); return k ? k : c->is9 ? 0x200000 : n == 3 ? 0x10000 : 0x4000; }
static int dma_timing(CPU *c, int n) { uint32_t v = c->dma[n].cnt; if (c->is9) return (int)(v >> 27 & 7); static const int m[4] = {0, 1, 5, 6}; return m[v >> 28 & 3]; }
static void dma_done(CPU *c, int n) {
    Dma *d = &c->dma[n];
    if ((d->cnt >> 25 & 1) && dma_timing(c, n)) { d->icnt = dma_count(c, n); if ((d->cnt >> 21 & 3) == 3) d->idst = d->dst; }
    else d->cnt &= ~0x80000000u;
    if (d->cnt >> 30 & 1) raise_irq(c, 0x100u << n);
}
void dma_event(CPU *c, int t) { for (int n = 0; n < 4; n++) if (c->dma[n].cnt >> 31 && dma_timing(c, n) == t) { dma_go(c, n); dma_done(c, n); } }
static void dma_w(CPU *c, uint32_t a, uint32_t v, uint32_t mask) {
    int n = (int)((a - 0xB0) / 12), r = (int)((a - 0xB0) % 12) / 4; Dma *d = &c->dma[n]; uint32_t *p = r == 0 ? &d->src : r == 1 ? &d->dst : &d->cnt, o = *p;
    *p = (o & ~mask) | (v & mask);
    if (r == 2 && !(o >> 31) && *p >> 31) {
        d->isrc = d->src & ((d->cnt >> 26 & 1) ? ~3u : ~1u); d->idst = d->dst & ((d->cnt >> 26 & 1) ? ~3u : ~1u); d->icnt = dma_count(c, n);
        int t = dma_timing(c, n);
        if (t == 0 || t == 7) { dma_go(c, n); d->cnt &= ~0x80000000u; if (d->cnt >> 30 & 1) raise_irq(c, 0x100u << n); }
        else if (t == 5) { while (g.card_pos < g.card_len && d->cnt >> 31) { dma_go(c, n); dma_done(c, n); } }
    }
}

/* ------------------------------------------------------------ timers */
static void timers(CPU *c, uint32_t cyc) {
    static const int sh[4] = {10, 4, 2, 0}; uint32_t carry = 0;
    for (int n = 0; n < 4; n++) {
        Timer *t = &c->tm[n]; uint32_t ov = 0;
        if (t->ctl & 0x80) {
            t->count += (n && t->ctl & 4) ? (uint64_t)carry << 10 : (uint64_t)cyc << sh[t->ctl & 3];
            uint64_t per = (uint64_t)(0x10000 - t->reload) << 10;
            while (t->count >= 0x10000ull << 10) { t->count -= per; ov++; }
            if (ov && t->ctl & 0x40) raise_irq(c, 8u << n);
        }
        carry = ov;
    }
}

/* ------------------------------------------------------------ card and save chip */
static uint32_t chip_id(void) { return 0xC2u | ((rom_size >> 20) - 1) << 8; }
static CPU *card_cpu(void) { return g.exmem & 0x800 ? &g.a7 : &g.a9; }
static void card_end(void) { g.romctl &= ~0x80800000u; if (g.auxspi & 0x4000) raise_irq(card_cpu(), 1u << 19); }
static uint32_t card_read(void) {
    uint32_t v = 0xFFFFFFFFu;
    if (g.card_pos >= g.card_len) return 0;
    if (g.card_mode == 1) { uint32_t a = (g.card_addr & ~0xFFFu) | ((g.card_addr + g.card_pos) & 0xFFF); if (a + 4 <= rom_size) memcpy(&v, rom + a, 4); }
    else if (g.card_mode == 2) v = chip_id();
    g.card_pos += 4; if (g.card_pos >= g.card_len) card_end();
    return v;
}
static void card_start(void) {
    uint32_t b = g.romctl >> 24 & 7; uint8_t *k = g.card_cmd;
    g.card_len = b == 0 ? 0 : b == 7 ? 4 : 0x100u << b; g.card_pos = 0; g.card_mode = 0;
    if (k[0] == 0xB7) { g.card_mode = 1; g.card_addr = (uint32_t)k[1] << 24 | k[2] << 16 | k[3] << 8 | k[4]; if (g.card_addr < 0x8000) g.card_addr = 0x8000 + (g.card_addr & 0x1FF); }
    else if (k[0] == 0xB8 || k[0] == 0x90) g.card_mode = 2;
    else if (k[0] == 0x00) { g.card_mode = 1; g.card_addr = 0; }
    if (!g.card_len) { card_end(); return; }
    g.romctl |= 0x80800000u;
    CPU *c = card_cpu(); uint32_t last;
    do { last = g.card_pos; dma_event(c, 5); } while (g.card_pos < g.card_len && g.card_pos != last);
}
static void save_io(uint32_t v) {
    uint32_t cs = g.auxspi & 0x40; g.bk_out = 0xFF;
    if (g.bk_n == 0) { g.bk_cmd = v; g.bk_addr = 0; if (v == 6) g.bk_wel = 2; else if (v == 4) g.bk_wel = 0; }
    else switch (g.bk_cmd) {
        case 5: g.bk_out = g.bk_wel; break;
        case 3: if (g.bk_n < 3) g.bk_addr = g.bk_addr << 8 | v; else g.bk_out = g.save[g.bk_addr++ & 0x1FFF]; break;
        case 2: if (g.bk_n < 3) g.bk_addr = g.bk_addr << 8 | v; else if (g.bk_wel) { g.save[g.bk_addr & 0x1FFF] = (uint8_t)v; g.bk_addr = (g.bk_addr & ~31u) | ((g.bk_addr + 1) & 31); g.save_dirty = 1; } break;
        case 0x9F: g.bk_out = 0xFF; break;
    }
    g.bk_n++;
    if (!cs) { if (g.bk_cmd == 2) g.bk_wel = 0; g.bk_n = 0; }
}

/* ------------------------------------------------------------ arm7 SPI: power chip, firmware flash, touch screen */
static void spi_io(uint32_t v) {
    uint32_t dev = g.spicnt >> 8 & 3, n = g.spi_n, out = 0;
    if (!(g.spicnt & 0x8000)) return;
    if (dev == 0) { if (!n) g.spi_cmd = v; else { if (g.spi_cmd & 0x80) out = g.pmic[g.spi_cmd & 7]; else g.pmic[g.spi_cmd & 7] = (uint8_t)v; } }
    else if (dev == 1) {
        if (!n) { g.spi_cmd = v; g.spi_addr = 0; if (v == 6) g.fw_status |= 2; if (v == 4) g.fw_status &= ~2u; }
        else if (g.spi_cmd == 3) { if (n < 4) g.spi_addr = g.spi_addr << 8 | v; else out = fw[g.spi_addr++ & 0x3FFFF]; }
        else if (g.spi_cmd == 0x0A || g.spi_cmd == 2) { if (n < 4) g.spi_addr = g.spi_addr << 8 | v; else fw[g.spi_addr++ & 0x3FFFF] = (uint8_t)v; }
        else if (g.spi_cmd == 5) out = g.fw_status;
        else if (g.spi_cmd == 0x9F) out = n == 1 ? 0x20 : n == 2 ? 0x40 : 0x12;
    } else if (dev == 2) {
        static uint32_t val; out = n & 1 ? val >> 5 & 0x7F : val << 3 & 0xF8;
        if (n == 0) out = 0;
        if (v & 0x80) { uint32_t ch = v >> 4 & 7; val = ch == 1 ? (g.touch ? g.ty << 4 : 0xFFF) : ch == 5 ? (g.touch ? g.tx << 4 : 0) : ch == 3 ? (g.touch ? 0x200 : 0) : ch == 4 ? (g.touch ? 0x400 : 0xFFF) : ch == 6 ? 0x800 : 0x2F0; if (v & 8) val &= 0xFF0; n = 0; }
        g.spi_n = n;
    }
    g.spi_out = out; g.spi_n++;
    if (!(g.spicnt & 0x800)) g.spi_n = 0;
    if (g.spicnt & 0x4000) raise_irq(&g.a7, 1u << 23);
}

/* ------------------------------------------------------------ clock chip */
static uint32_t bcd(uint32_t v) { return v / 10 << 4 | v % 10; }
static uint32_t ubcd(uint32_t v) { return (v >> 4) * 10 + (v & 15); }
static void rtc_time(uint32_t *o) {
    uint32_t t = ubcd(rtc_base[4]) * 3600 + ubcd(rtc_base[5]) * 60 + ubcd(rtc_base[6]) + g.frame / 60, d = t / 86400; t %= 86400;
    for (int i = 0; i < 4; i++) o[i] = rtc_base[i];
    o[2] = bcd((ubcd(rtc_base[2]) - 1 + d) % 28 + 1); o[3] = (rtc_base[3] + d) % 7;
    uint32_t h = t / 3600; o[4] = bcd(h) | (h >= 12 ? 0x40 : 0); o[5] = bcd(t / 60 % 60); o[6] = bcd(t % 60);
}
static void rtc_byte(uint32_t v) {
    if (g.rtc_n == 0) {
        static const uint8_t rev[16] = {0x06, 0x86, 0x46, 0xC6, 0x26, 0xA6, 0x66, 0xE6, 0x16, 0x96, 0x56, 0xD6, 0x36, 0xB6, 0x76, 0xF6};
        g.rtc_cmd = (v & 0xF0) == 0x60 ? rev[v & 15] : v;
        if (g.rtc_cmd & 0x80) { uint32_t t[7]; rtc_time(t);
            switch (g.rtc_cmd & 0x70) { case 0: g.rtc_out[0] = g.rtc_st1; break; case 0x40: g.rtc_out[0] = g.rtc_st2; break; case 0x20: memcpy(g.rtc_out, t, sizeof t); break; case 0x60: memcpy(g.rtc_out, t + 4, 12); break; default: g.rtc_out[0] = 0; } }
        return;
    }
    if (!(g.rtc_cmd & 0x80)) { if ((g.rtc_cmd & 0x70) == 0 && g.rtc_n == 1) g.rtc_st1 = (g.rtc_st1 & 0xF0) | (v & 0x0E); if ((g.rtc_cmd & 0x70) == 0x40 && g.rtc_n == 1) g.rtc_st2 = v; }
}
static void rtc_w(uint32_t v) {
    if (v & 4) {
        if (!(g.rtc_io & 4)) { g.rtc_in = g.rtc_bit = g.rtc_n = g.rtc_opos = g.rtc_obit = 0; memset(g.rtc_out, 0, sizeof g.rtc_out); }
        else if (!(v & 2)) {
            if (v & 0x10) { g.rtc_in |= (v & 1) << g.rtc_bit; if (++g.rtc_bit == 8) { g.rtc_bit = 0; rtc_byte(g.rtc_in); g.rtc_in = 0; g.rtc_n++; } }
            else { g.rtc_io = (g.rtc_io & ~1u) | (g.rtc_out[g.rtc_opos] >> g.rtc_obit & 1); if (++g.rtc_obit == 8) { g.rtc_obit = 0; if (g.rtc_opos < 7) g.rtc_opos++; } }
        }
    }
    g.rtc_io = v & 0x10 ? v : (g.rtc_io & 1) | (v & ~1u);
}

/* ------------------------------------------------------------ sound: 16 channels, 32,768 Hz */
static const int16_t ima_step[89] = {7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,55,60,66,73,80,88,97,107,118,130,143,157,173,190,209,230,253,279,307,337,371,408,449,494,544,598,658,724,796,876,963,1060,1166,1282,1411,1552,1707,1878,2066,2272,2499,2749,3024,3327,3660,4026,4428,4871,5358,5894,6484,7132,7845,8630,9493,10442,11487,12635,13899,15289,16818,18500,20350,22385,24623,27086,29794,32767};
static void ch_start(int n) {
    uint32_t f = g.ch[n].cnt >> 29 & 3; g.ch[n].on = 1; g.ch[n].pos = 0; g.ch[n].frac = 0; g.ch[n].smp = 0; g.ch[n].lfsr = 0x7FFF;
    if (f == 2) { uint32_t h = r32_7(g.ch[n].sad); g.ch[n].adp = (int16_t)h; g.ch[n].adi = h >> 16 & 127; if (g.ch[n].adi > 88) g.ch[n].adi = 88; g.ch[n].pos = 8; }
    else if (f == 3) g.ch[n].pos = 0;
}
static void ch_next(int n) {
    uint32_t c = g.ch[n].cnt, f = c >> 29 & 3, rep = c >> 27 & 3, p = g.ch[n].pos, sad = g.ch[n].sad & 0x07FFFFFCu;
    if (f == 3) {
        if (n >= 14) { uint32_t x = g.ch[n].lfsr; if (x & 1) { g.ch[n].lfsr = (x >> 1) ^ 0x6000; g.ch[n].smp = -0x7FFF; } else { g.ch[n].lfsr = x >> 1; g.ch[n].smp = 0x7FFF; } }
        else if (n >= 8) { uint32_t d = c >> 24 & 7; g.ch[n].smp = d != 7 && (p & 7) >= 7 - d ? 0x7FFF : -0x7FFF; g.ch[n].pos = p + 1; }
        return;
    }
    uint32_t unit = f == 0 ? 4 : f == 1 ? 2 : 8, ls = g.ch[n].pnt * unit, end = (g.ch[n].pnt + g.ch[n].len) * unit;
    if (p >= end) { if (rep == 1 && g.ch[n].len) { p = ls; if (f == 2) { g.ch[n].adp = g.ch[n].adp0; g.ch[n].adi = g.ch[n].adi0; } } else { g.ch[n].on = 0; g.ch[n].smp = 0; g.ch[n].cnt &= 0x7FFFFFFFu; return; } }
    if (f == 0) g.ch[n].smp = (int8_t)r8_7(sad + p) * 256;
    else if (f == 1) g.ch[n].smp = (int16_t)r16_7(sad + p * 2);
    else {
        if (p == ls) { g.ch[n].adp0 = g.ch[n].adp; g.ch[n].adi0 = g.ch[n].adi; }
        uint32_t b = r8_7(sad + p / 2) >> (p & 1 ? 4 : 0) & 15; int32_t st = ima_step[g.ch[n].adi], d = st >> 3; if (b & 1) d += st >> 2; if (b & 2) d += st >> 1; if (b & 4) d += st;
        int32_t v = g.ch[n].adp + (b & 8 ? -d : d); g.ch[n].adp = v > 0x7FFF ? 0x7FFF : v < -0x7FFF ? -0x7FFF : v;
        int32_t i = g.ch[n].adi + (b & 4 ? 2 * (int32_t)(b & 3) + 2 : -1); g.ch[n].adi = i < 0 ? 0 : i > 88 ? 88 : i; g.ch[n].smp = g.ch[n].adp;
    }
    g.ch[n].pos = p + 1;
}
void spu_run(uint32_t cyc) {
    g.spu_acc += cyc;
    while (g.spu_acc >= 1024) {
        g.spu_acc -= 1024; int64_t l = 0, r = 0;
        if (g.sndcnt & 0x8000) for (int n = 0; n < 16; n++) if (g.ch[n].on) {
            uint32_t per = (0x10000 - (g.ch[n].tmr & 0xFFFF)) * 2; g.ch[n].frac += 1024;
            while (g.ch[n].frac >= per && g.ch[n].on) { g.ch[n].frac -= per; ch_next(n); }
            static const int dv[4] = {0, 1, 2, 4}; uint32_t c = g.ch[n].cnt, vol = c & 127, pan = c >> 16 & 127; if (vol == 127) vol = 128; if (pan == 127) pan = 128;
            int64_t v = ((int64_t)g.ch[n].smp * vol) >> dv[c >> 8 & 3]; l += v * (128 - pan); r += v * pan;
        }
        uint32_t mv = g.sndcnt & 127; if (mv == 127) mv = 128;
        l = (l * mv) >> 21; r = (r * mv) >> 21;
        if (snd_n < 8192) { snd_buf[snd_n * 2] = (int16_t)(l > 32767 ? 32767 : l < -32768 ? -32768 : l); snd_buf[snd_n * 2 + 1] = (int16_t)(r > 32767 ? 32767 : r < -32768 ? -32768 : r); snd_n++; }
    }
}

/* ------------------------------------------------------------ registers: everything is handled as a masked 32-bit access */
#define RAWR(m, o) (*(uint32_t *)(void *)((m) + ((o) & ~3u)))
static uint32_t fifo_stat(CPU *c, CPU *o) { return (o->fifo_n == 0) | (o->fifo_n == 16) << 1 | (c->fifo_n == 0) << 8 | (c->fifo_n == 16) << 9 | c->fifo_err << 14 | c->fifo_ctl; }
static uint32_t dispstat(CPU *c, uint8_t *io) { uint32_t s = RAWR(io, 4) & 0xFFB8, m = (s >> 8) | (s << 1 & 0x100); (void)c; uint32_t hb = (uint32_t)(g.cyc % 2130) >= 1606; return s | (g.vline >= 192 && g.vline < 262) | hb << 1 | (g.vline == m) << 2 | g.vline << 16; }
static int common_r(CPU *c, uint8_t *io, uint32_t o, uint32_t *v) {
    CPU *x = c->is9 ? &g.a7 : &g.a9;
    if (o >= 0xB0 && o < 0xE0) { Dma *d = &c->dma[(o - 0xB0) / 12]; uint32_t r = (o - 0xB0) % 12; *v = r == 0 ? d->src : r == 4 ? d->dst : d->cnt; return 1; }
    switch (o) {
    case 0x004: *v = dispstat(c, io); return 1;
    case 0x100: case 0x104: case 0x108: case 0x10C: { Timer *t = &c->tm[(o - 0x100) / 4]; *v = (uint32_t)(t->count >> 10 & 0xFFFF) | t->ctl << 16; return 1; }
    case 0x130: *v = (~g.keys & 0x3FF) | (RAWR(io, 0x130) & 0xFFFF0000u); return 1;
    case 0x180: *v = (x->sync >> 8 & 15) | (c->sync & 0x4F00); return 1;
    case 0x184: *v = fifo_stat(c, x); return 1;
    case 0x1A0: *v = (g.auxspi & 0xFF7F) | g.bk_out << 16; return 1;
    case 0x1A4: *v = g.romctl; return 1;
    case 0x208: *v = c->IME; return 1; case 0x210: *v = c->IE; return 1; case 0x214: *v = c->IF; return 1;
    }
    return 0;
}
static int common_w(CPU *c, uint32_t o, uint32_t v, uint32_t m) {
    CPU *x = c->is9 ? &g.a7 : &g.a9;
    if (o >= 0xB0 && o < 0xE0) { dma_w(c, o, v, m); return 1; }
    switch (o) {
    case 0x100: case 0x104: case 0x108: case 0x10C: { Timer *t = &c->tm[(o - 0x100) / 4]; if (m & 0xFFFF) t->reload = v & 0xFFFF; if (m >> 16) { uint32_t k = v >> 16 & 0xC7; if (!(t->ctl & 0x80) && k & 0x80) t->count = (uint64_t)t->reload << 10; t->ctl = k; } return 1; }
    case 0x180: if (m & 0xFF00) { c->sync = v & 0x4F00; if (v & 0x2000 && x->sync & 0x4000) raise_irq(x, 1u << 16); } return 1;
    case 0x184: { if (!(m & 0xFFFF)) return 1; uint32_t old = c->fifo_ctl; if (v & 8) { x->fifo_n = x->fifo_r = 0; x->fifo_last = 0; } if (v & 0x4000) c->fifo_err = 0; c->fifo_ctl = v & 0x8404;
        if (!(old & 4) && v & 4 && !x->fifo_n) raise_irq(c, 1u << 17);
        if (!(old & 0x400) && v & 0x400 && c->fifo_n) raise_irq(c, 1u << 18);
        return 1; }
    case 0x188: if (!(c->fifo_ctl & 0x8000)) return 1; if (x->fifo_n == 16) { c->fifo_err = 1; return 1; } x->fifo[(x->fifo_r + x->fifo_n++) & 15] = v; if (x->fifo_n == 1 && x->fifo_ctl & 0x400) raise_irq(x, 1u << 18); return 1;
    case 0x1A0: if (m & 0xFFFF) g.auxspi = (g.auxspi & ~(m & 0xE043)) | (v & m & 0xE043); if (m & 0xFF0000) save_io(v >> 16 & 255); return 1;
    case 0x1A4: { uint32_t was = g.romctl; g.romctl = (was & ~(m & 0x7F7FFFFFu)) | (v & m & 0x7F7FFFFFu); if (v & m & 0x80000000u && !(was >> 31)) card_start(); return 1; }
    case 0x1A8: case 0x1AC: for (int i = 0; i < 4; i++) if (m >> (8 * i) & 255) g.card_cmd[o - 0x1A8 + (uint32_t)i] = (uint8_t)(v >> (8 * i)); return 1;
    case 0x208: if (m & 1) c->IME = v & 1; return 1;
    case 0x210: c->IE = (c->IE & ~m) | (v & m); if (c->IE & c->IF) c->halted = 0; return 1;
    case 0x214: c->IF &= ~(v & m); return 1;
    }
    return 0;
}
static uint32_t fifo_recv(CPU *c, CPU *x) {
    if (!(c->fifo_ctl & 0x8000)) return c->fifo_last;
    if (!c->fifo_n) { c->fifo_err = 1; return c->fifo_last; }
    c->fifo_last = c->fifo[c->fifo_r]; c->fifo_r = (c->fifo_r + 1) & 15; if (!--c->fifo_n && x->fifo_ctl & 4) raise_irq(x, 1u << 17);
    return c->fifo_last;
}
static void unk(const char *w, uint32_t a, uint32_t v) { unk_io++; if (log_on) fprintf(stderr, "%s %08x %08x pc9 %08x pc7 %08x\n", w, a, v, g.a9.R[15], g.a7.R[15]); }
static uint32_t rd9(uint32_t a) {
    uint32_t o = a & 0xFFFFFF, v;
    if (o == 0x100000) return fifo_recv(&g.a9, &g.a7);
    if (o == 0x100010) return card_read();
    if (common_r(&g.a9, g.io9, o, &v)) return v;
    if (o == 0x204) return g.exmem & 0xFFFF;
    if (o == 0x240) return g.vcnt[0] | g.vcnt[1] << 8 | g.vcnt[2] << 16 | (uint32_t)g.vcnt[3] << 24;
    if (o == 0x244) return g.vcnt[4] | g.vcnt[5] << 8 | g.vcnt[6] << 16 | (uint32_t)g.wramcnt << 24;
    if (o == 0x600) return 0x06000000u | (g.gx_stat & 0xC0000000u);
    if (o == 0x300) return 1;
    if (o < 0x2000) return RAWR(g.io9, o);
    unk("r9", a, 0); return 0;
}
static void maths(void) {
    int64_t n, d, q, r; memcpy(&n, g.io9 + 0x290, 8); memcpy(&d, g.io9 + 0x298, 8); uint32_t m = RAWR(g.io9, 0x280) & 3;
    if (m == 0) { n = (int32_t)n; d = (int32_t)d; } else if (m != 2) d = (int32_t)d;
    if (!d) { q = n < 0 ? 1 : -1; r = n; if (m == 0) q ^= (int64_t)0xFFFFFFFF00000000ull; } else if (d == -1) { q = (int64_t)(0 - (uint64_t)n); r = 0; } else { q = n / d; r = n % d; }
    memcpy(g.io9 + 0x2A0, &q, 8); memcpy(g.io9 + 0x2A8, &r, 8);
    uint64_t z; memcpy(&z, g.io9 + 0x2B8, 8); uint32_t sq = RAWR(g.io9, 0x2B0) & 1; uint32_t res; int dz; memcpy(&dz, g.io9 + 0x298, 4); (void)dz;
    if (!sq) z &= 0xFFFFFFFFu;
    uint64_t lo = 0; for (int b = 31; b >= 0; b--) { uint64_t t = lo | 1ull << b; if (t * t <= z) lo = t; } res = (uint32_t)lo; memcpy(g.io9 + 0x2B4, &res, 4);
    RAWR(g.io9, 0x280) = (RAWR(g.io9, 0x280) & 3) | (*(uint64_t *)(void *)(g.io9 + 0x298) ? 0 : 0x4000); RAWR(g.io9, 0x2B0) &= 1;
}
static void wr9(uint32_t a, uint32_t v, uint32_t m) {
    uint32_t o = a & 0xFFFFFF;
    if (common_w(&g.a9, o, v, m)) return;
    if (o == 0x204) { if (m & 0xFFFF) g.exmem = (g.exmem & ~(m & 0xFFFF)) | (v & m & 0xFFFF); return; }
    if (o == 0x240 || o == 0x244 || o == 0x248) { for (int i = 0; i < 4; i++) if (m >> (8 * i) & 255) { uint32_t k = o - 0x240 + (uint32_t)i; uint8_t b = (uint8_t)(v >> (8 * i)); if (k == 7) g.wramcnt = b & 3; else if (k < 7) g.vcnt[k] = b; else if (k < 10) g.vcnt[k - 1] = b; } vram_remap(); return; }
    if (o >= 0x400 && o < 0x600) { g.gx_cmds++; return; }
    if (o == 0x600) { g.gx_stat = v; return; }
    if (o < 0x2000) {
        RAWR(g.io9, o) = (RAWR(g.io9, o) & ~m) | (v & m);
        if (o >= 0x280 && o < 0x2C0) maths();
        uint32_t e = o >> 12, q = o & 0xFFF;
        if (q == 0x28 || q == 0x2C || q == 0x38 || q == 0x3C) { int32_t x = (int32_t)(RAWR(g.io9, o) << 4) >> 4; if (q & 4) g.affy[e][q >> 4 & 1] = x; else g.affx[e][q >> 4 & 1] = x; }
        return;
    }
    unk("w9", a, v);
}
static uint32_t rd7(uint32_t a) {
    uint32_t o = a & 0xFFFFFF, v;
    if (o == 0x100000) return fifo_recv(&g.a7, &g.a9);
    if (o == 0x100010) return card_read();
    if (common_r(&g.a7, g.io7, o, &v)) return v;
    if (o >= 0x400 && o < 0x500) { int n = (int)(o >> 4 & 15); return (o & 15) == 0 ? g.ch[n].cnt : 0; }
    switch (o) {
    case 0x134: return 0x8000u | (0x3Cu | (~g.keys >> 10 & 3) | (g.touch ? 0 : 0x40)) << 16; case 0x138: return g.rtc_io & 0xFFFF; case 0x1C0: return (g.spicnt & 0xCF03) | g.spi_out << 16; case 0x204: return g.exmem & 0xFFFF;
    case 0x240: return (uint32_t)((g.vcnt[2] & 0x87) == 0x82) | ((g.vcnt[3] & 0x87) == 0x82) << 1 | g.wramcnt << 8;
    case 0x300: return 1; case 0x500: return g.sndcnt; case 0x504: return g.sndbias;
    }
    if (o < 0x1000) return RAWR(g.io7, o);
    unk("r7", a, 0); return 0;
}
static void wr7(uint32_t a, uint32_t v, uint32_t m) {
    uint32_t o = a & 0xFFFFFF;
    if (common_w(&g.a7, o, v, m)) return;
    if (o >= 0x400 && o < 0x500) {
        int n = (int)(o >> 4 & 15); uint32_t was = g.ch[n].cnt;
        switch (o & 12) { case 0: g.ch[n].cnt = (was & ~m) | (v & m); if (!(was >> 31) && g.ch[n].cnt >> 31) ch_start(n); if (!(g.ch[n].cnt >> 31)) g.ch[n].on = 0; break;
        case 4: g.ch[n].sad = (g.ch[n].sad & ~m) | (v & m); break; case 8: if (m & 0xFFFF) g.ch[n].tmr = v & 0xFFFF; if (m >> 16) g.ch[n].pnt = v >> 16; break; default: g.ch[n].len = ((g.ch[n].len & ~m) | (v & m)) & 0x3FFFFF; }
        return;
    }
    switch (o) {
    case 0x138: if (m & 0xFFFF) rtc_w(v & 0xFFFF); return;
    case 0x1C0: if (m & 0xFFFF) { uint32_t on = g.spicnt & 0x8000; g.spicnt = (g.spicnt & ~m) | (v & m & 0xFFFF); if (on && !(g.spicnt & 0x8000)) g.spi_n = 0; } if (m & 0xFF0000) spi_io(v >> 16 & 255); return;
    case 0x204: return;
    case 0x300: if (m & 0xFF00) { if ((v >> 8 & 0xC0) == 0x80) g.a7.halted = 1; } return;
    case 0x500: if (m & 0xFFFF) g.sndcnt = (g.sndcnt & ~m) | (v & m); return; case 0x504: g.sndbias = v & 0x3FF; return;
    }
    if (o < 0x1000) { RAWR(g.io7, o) = (RAWR(g.io7, o) & ~m) | (v & m); return; }
    unk("w7", a, v);
}
/* FIFO and card data are always read as whole words, so splitting by the aligned word is safe */
#define IOF(n) \
uint32_t io##n##_r(uint32_t a, int sz) { uint32_t v = rd##n(a & ~3u) >> ((a & 3) * 8); return sz == 4 ? v : sz == 2 ? v & 0xFFFF : v & 0xFF; } \
void io##n##_w(uint32_t a, uint32_t v, int sz) { uint32_t s = (a & 3) * 8, m = sz == 4 ? ~0u : sz == 2 ? 0xFFFFu : 0xFFu; wr##n(a & ~3u, v << s, m << s); }
IOF(9)
IOF(7)

/* ------------------------------------------------------------ frame loop */
static void both(uint32_t cyc) {
    run_cpu(&g.a9, (int32_t)(cyc * 2) / cpi9); run_cpu(&g.a7, (int32_t)cyc / cpi7);
    g.cyc += cyc; timers(&g.a9, cyc); timers(&g.a7, cyc); spu_run(cyc);
}
static void line_irqs(int hb) {
    for (int k = 0; k < 2; k++) { CPU *c = k ? &g.a7 : &g.a9; uint32_t s = RAWR(k ? g.io7 : g.io9, 4);
        if (hb) { if (s & 0x10) raise_irq(c, 2); } else { if (g.vline == ((s >> 8 & 0xFF) | (s << 1 & 0x100)) && s & 0x20) raise_irq(c, 4); if (g.vline == 192 && s & 8) raise_irq(c, 1); } }
}
void nds_frame(uint32_t keys, int touch, int tx, int ty) {
    g.keys = keys; g.touch = (uint32_t)touch; g.tx = (uint32_t)tx; g.ty = (uint32_t)ty; snd_n = 0;
    for (uint32_t l = 0; l < 263; l++) {
        g.vline = l; line_irqs(0);
        if (l == 192) { gpu_vblank(); dma_event(&g.a9, 1); dma_event(&g.a7, 1); }
        both(534); both(536);
        if (l < 192) gpu_line((int)l);
        both(536); line_irqs(1); if (l < 192) dma_event(&g.a9, 2);
        both(524);
    }
    g.frame++;
}
static uint32_t crc16(uint32_t c, const uint8_t *p, uint32_t n) { while (n--) { c ^= *p++; for (int b = 0; b < 8; b++) c = c & 1 ? c >> 1 ^ 0xA001 : c >> 1; } return c; }
static void put16(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
int nds_init(const uint8_t *r, uint32_t n, const uint8_t *save, uint32_t sn) {
    rom = malloc(n); if (!rom) return 1;
    memcpy(rom, r, n); rom_size = n; memset(&g, 0, sizeof g); memset(g.save, 0xFF, sizeof g.save); if (save) memcpy(g.save, save, sn < sizeof g.save ? sn : sizeof g.save);
    memset(fw, 0, sizeof fw); put16(fw + 0x20, 0x3FE00 / 8); memcpy(fw + 8, "MACP", 4); fw[0x1D] = 0xFF;
    for (int k = 0; k < 2; k++) { uint8_t *u = fw + 0x3FE00 + 0x100 * k; u[0] = 5; u[2] = 1; u[3] = 1; u[4] = 1; memcpy(u + 6, "S\0l\0i\0m\0e\0", 10); u[0x1A] = 5;
        put16(u + 0x58, 0x200); put16(u + 0x5A, 0x200); u[0x5C] = 0x21; u[0x5D] = 0x21; put16(u + 0x5E, 0xE00); put16(u + 0x60, 0xA00); u[0x62] = 0xE1; u[0x63] = 0xA1; put16(u + 0x64, 0xFC01); u[0x70] = (uint8_t)k; put16(u + 0x72, crc16(0xFFFF, u, 0x70)); }
    uint32_t h[16]; memcpy(h, rom + 0x20, 64);
    g.wramcnt = 3; g.exmem = 0xE880; g.pmic[0] = 0x0D; g.rtc_st1 = 2; g.sndbias = 0x200; g.romctl = 0; RAWR(g.io9, 0x304) = 0x820F;
    memcpy(g.ram + 0x3FFE00, rom, 0x170);
    uint32_t id = chip_id(); uint8_t *m = g.ram + 0x3FF800; memcpy(m, &id, 4); memcpy(m + 4, &id, 4); memcpy(m + 8, rom + 0x15E, 2); memcpy(m + 10, rom + 0x6C, 2); put16(m + 0x50, 0x5835);
    m = g.ram + 0x3FFC00; memcpy(m, &id, 4); memcpy(m + 4, &id, 4); memcpy(m + 8, rom + 0x15E, 2); memcpy(m + 10, rom + 0x6C, 2); put16(m + 0x10, 0x5835); put16(m + 0x30, 0xFFFF); put16(m + 0x40, 1);
    memcpy(g.ram + 0x3FFC80, fw + 0x3FF00, 0x70);
    g.a9.is9 = 1; for (uint32_t i = 0; i < h[3]; i++) w8_9(h[2] + i, rom[h[0] + i]); for (uint32_t i = 0; i < h[7]; i++) w8_7(h[6] + i, rom[h[4] + i]);
    g.a9.cpsr = g.a7.cpsr = 0xDF; g.a9.R[15] = h[1]; g.a7.R[15] = h[5]; g.a9.R[12] = g.a9.R[14] = h[1]; g.a7.R[12] = g.a7.R[14] = h[5];
    g.a9.R[13] = 0x03002F7C; g.a9.b13[2] = 0x03003F80; g.a9.b13[3] = 0x03003FC0; g.a7.R[13] = 0x0380FD80; g.a7.b13[2] = 0x0380FF80; g.a7.b13[3] = 0x0380FFC0;
    vram_remap(); return 0;
}
/* ------------------------------------------------------------ access for the front end */
void *nds_ptr(int k) { switch (k) { case 0: return fb; case 1: return snd_buf; case 2: return g.ram; case 3: return &g; case 4: return g.save; case 5: return g.dtcm; } return 0; }
uint32_t nds_get(int k) { switch (k) { case 0: return (uint32_t)snd_n; case 1: return g.gx_cmds; case 2: return unk_io; case 3: return g.save_dirty; case 4: return sizeof g; case 5: return g.a9.R[15]; case 6: return g.a7.R[15]; case 7: return (uint32_t)g.frame; } return 0; }
void nds_set(int k, uint32_t v) { if (k == 0) log_on = (int)v; else if (k == 1) use_recomp = (int)v; else if (k == 2) g.save_dirty = v; else if (k == 3) cpi9 = (int)v; else if (k == 4) cpi7 = (int)v; else if (k == 5) vram_remap(); else if (k == 6) no_picture = (int)v; }
void nds_read(uint32_t a, uint32_t n, uint8_t *o) { if ((a >> 24) == 2 && (a + n) >> 24 == 2 && !where9(a + n)) return; for (uint32_t i = 0; i < n; i++) o[i] = (uint8_t)r8_9(a + i); }
void nds_write(uint32_t a, uint32_t v, int sz) { if (sz == 4) w32_9(a, v); else if (sz == 2) w16_9(a, v); else w8_9(a, v); }
