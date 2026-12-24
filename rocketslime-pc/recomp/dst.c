/* Loads a DeSmuME save state (.dst, uncompressed body) into the port's machine. Fields are found by their tags. Sound channels are left silent until the game starts the next note. */
#include "nds.h"
static const uint8_t *D; static uint32_t DN;
static uint32_t le(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static const uint8_t *fld(uint32_t chunk, const char *tag, uint32_t *len) {
    for (uint32_t p = 0; p + 8 <= DN;) {
        uint32_t t = le(D + p), n = le(D + p + 4), q = p + 8, e = q + n; if (t == 0xFFFFFFFFu || n > DN || e > DN) break;
        if (t == chunk) { while (q + 12 <= e) { uint32_t s = le(D + q + 4) * le(D + q + 8); if (s > e - q) break; if (!memcmp(D + q, tag, 4)) { if (len) *len = s; return D + q + 12; } q += 12 + s; } return 0; }
        p = e;
    }
    return 0;
}
static int missing;
static uint32_t w(uint32_t ch, const char *t, uint32_t i) { uint32_t n = 0; const uint8_t *p = fld(ch, t, &n); if (!p || i * 4 + 4 > n) { missing++; return 0; } return le(p + i * 4); }
static uint32_t h(uint32_t ch, const char *t, uint32_t i) { uint32_t n = 0; const uint8_t *p = fld(ch, t, &n); if (!p || i * 2 + 2 > n) { missing++; return 0; } return p[i * 2] | p[i * 2 + 1] << 8; }
static void cp(void *o, uint32_t n, uint32_t ch, const char *t) { uint32_t k = 0; const uint8_t *p = fld(ch, t, &k); if (!p || k < n) { missing++; return; } memcpy(o, p, n); }
static void cpu(CPU *c, uint32_t ch, char d) {
    char t[5] = "0REG"; t[0] = d;
#define T(s) (memcpy(t + 1, s, 3), t)
    static const char *b13[6] = {"DUS", "DFI", "DIR", "DSV", "DAB", "DUN"}, *b14[6] = {"EUS", "EFI", "EIR", "ESV", "EAB", "EUN"}, *sp[6] = {0, "FIQ", "IRQ", "SVC", "ABT", "UND"}, *fq[5] = {"8FI", "9FI", "AFI", "BFI", "CFI"};
    for (uint32_t i = 0; i < 16; i++) c->R[i] = w(ch, T("REG"), i);
    uint32_t ps = w(ch, T("CPS"), 0); c->N = ps >> 31; c->Z = ps >> 30 & 1; c->C = ps >> 29 & 1; c->V = ps >> 28 & 1; c->cpsr = ps & 0xFF; c->R[15] = w(ch, T("INA"), 0);
    for (int i = 0; i < 6; i++) { c->b13[i] = w(ch, T(b13[i]), 0); c->b14[i] = w(ch, T(b14[i]), 0); if (sp[i]) c->spsr[i] = w(ch, T(sp[i]), 0); }
    for (int i = 0; i < 5; i++) c->fiq[i] = w(ch, T(fq[i]), 0);
    uint32_t m = ps & 31; int k = m == 0x11 ? 1 : m == 0x12 ? 2 : m == 0x13 ? 3 : m == 0x17 ? 4 : m == 0x1B ? 5 : 0; if (k) c->spsr[k] = w(ch, T("SPS"), 0);
    c->halted = w(ch, T("FRZ"), 0) & 1; c->budget = 0;
}
#define IO(b, o) le((b) + (o))
int nds_import(const uint8_t *f, uint32_t n) {
    static uint8_t r7[0x10000];
    if (n < 40 || memcmp(f, "DeSmuME SState", 14) || le(f + 28) != 0xFFFFFFFFu) return -1;
    D = f + 32; DN = n - 32; missing = 0;
    cpu(&g.a9, 1, '9'); cpu(&g.a7, 2, '7');
    cp(g.itcm, sizeof g.itcm, 4, "ITCM"); cp(g.dtcm, sizeof g.dtcm, 4, "DTCM"); cp(g.ram, sizeof g.ram, 4, "WRAM"); cp(g.io9, sizeof g.io9, 4, "9REG"); cp(g.pal, sizeof g.pal, 4, "VMEM"); cp(g.oam, sizeof g.oam, 4, "OAMS"); cp(g.vram, sizeof g.vram, 4, "LCDM");
    cp(g.wram7, sizeof g.wram7, 60, "M7ER"); cp(g.swram, sizeof g.swram, 60, "MSWI"); cp(r7, sizeof r7, 60, "M7RG"); memcpy(g.io7, r7, sizeof g.io7);
    for (int i = 0; i < 7; i++) g.vcnt[i] = g.io9[0x240 + i];
    g.vcnt[7] = g.io9[0x248]; g.vcnt[8] = g.io9[0x249]; g.wramcnt = g.io9[0x247] & 3; if (!(IO(g.io9, 0x304) & 1)) { g.io9[0x304] = 0x0F; g.io9[0x305] = 0x02; }   /* the state does not keep the display power register; this is what the game sets */
    g.exmem = IO(g.io9, 0x204) & 0xFFFF; vram_remap();
    for (int k = 0; k < 2; k++) {
        CPU *c = k ? &g.a7 : &g.a9; uint8_t *io = k ? g.io7 : g.io9; uint32_t i;
        c->IME = w(60, "MIME", (uint32_t)k) & 1; c->IE = w(60, "MIE_", (uint32_t)k); c->IF = w(60, "MIF_", (uint32_t)k) & 0x01FF3FFFu;
        for (i = 0; i < 4; i++) { c->tm[i].reload = h(60, "MTRL", (uint32_t)k * 4 + i); c->tm[i].ctl = IO(io, 0x100 + 4 * i) >> 16 & 0xC7; c->tm[i].count = (uint64_t)h(60, "MTIM", (uint32_t)k * 4 + i) << 10;
            c->dma[i].src = IO(io, 0xB0 + 12 * i); c->dma[i].dst = IO(io, 0xB4 + 12 * i); c->dma[i].cnt = IO(io, 0xB8 + 12 * i); c->dma[i].cnt &= 0x7FFFFFFFu; }
        c->sync = IO(io, 0x180) & 0x4F00; c->fifo_ctl = IO(io, 0x184) & 0x8404; c->fifo_n = c->fifo_r = 0; c->fifo_err = 0;
        c->cp15[1] = 0;
    }
    g.romctl = 0; g.auxspi = IO(g.io9, 0x1A0) & 0xE043; g.spicnt = IO(g.io7, 0x1C0) & 0xCF03; g.spi_n = 0; g.sndcnt = 0x807F; g.sndbias = 0x200; memset(g.ch, 0, sizeof g.ch); g.bk_n = 0;
    return missing;
}
