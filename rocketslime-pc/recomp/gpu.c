/* 2D picture units of the DS, one line at a time. Hand-written, no game data. */
#include "nds.h"
uint32_t fb[2][192 * 256];
static uint32_t *line3d(int y) { (void)y; return 0; }

typedef struct { uint8_t **pg; int mask; uint8_t *pal; uint8_t **xp; uint8_t *oxp; uint8_t **opg; int omask; uint8_t *io; int e; } Eng;
static inline uint32_t v8(uint8_t **pg, int mask, uint32_t a) { uint8_t *p = pg[a >> 14 & (uint32_t)mask]; return p ? p[a & 0x3FFF] : 0; }
static inline uint32_t v16(uint8_t **pg, int mask, uint32_t a) { uint8_t *p = pg[a >> 14 & (uint32_t)mask]; return p ? (uint32_t)(p[a & 0x3FFE] | p[(a & 0x3FFE) + 1] << 8) : 0; }
static inline uint32_t p16(const uint8_t *p, uint32_t i) { return p ? (uint32_t)(p[i * 2] | p[i * 2 + 1] << 8) : 0; }
#define OP 0x8000u
#define REG16(o) ((uint32_t)(E->io[o] | E->io[(o) + 1] << 8))
#define REG32(o) (REG16(o) | REG16((o) + 2) << 16)

static void bg_text(Eng *E, uint32_t dc, int n, int y, uint16_t *out) {
    uint32_t c = REG16(8 + 2 * n), hx = REG16(0x10 + 4 * n) & 511, vy = (REG16(0x12 + 4 * n) + (uint32_t)y) & 511, cb = (c >> 2 & 15) * 0x4000, sb = (c >> 8 & 31) * 0x800, sz = c >> 14;
    if (c & 0x40) { uint32_t mv = REG16(0x4C) >> 4 & 15; vy = (REG16(0x12 + 4 * n) + (uint32_t)y - (uint32_t)y % (mv + 1)) & 511; }
    if (!E->e) { cb += (dc >> 24 & 7) * 0x10000; sb += (dc >> 27 & 7) * 0x10000; }
    if (!(sz & 2)) vy &= 255;
    uint32_t row = sb + (vy >> 3 & 31) * 64 + (vy >> 8 ? (sz == 3 ? 0x1000 : 0x800) : 0);
    int ext = dc >> 30 & 1; uint8_t *xp = E->xp[n < 2 && c & 0x2000 ? n + 2 : n];
    for (int x = -(int)(hx & 7); x < 256; x += 8) {                                      /* tile by tile; a tile's row never crosses a page */
        uint32_t px = (hx + (uint32_t)x) & 511, m = v16(E->pg, E->mask, row + (px >> 3 & 31) * 2 + (px >> 8 && sz & 1 ? 0x800 : 0)), ty = m & 0x800 ? 7 - (vy & 7) : vy & 7, fl = m & 0x400 ? 7 : 0;
        uint32_t ta = c & 0x80 ? cb + (m & 1023) * 64 + ty * 8 : cb + (m & 1023) * 32 + ty * 4; const uint8_t *q = E->pg[ta >> 14 & (uint32_t)E->mask]; if (!q) continue; q += ta & 0x3FFF;
        int a = x < 0 ? -x : 0, b = x > 248 ? 256 - x : 8;
        if (c & 0x80) { uint64_t w; memcpy(&w, q, 8); if (!w) continue; const uint8_t *pp = ext ? (xp ? xp + (m >> 12) * 512 : 0) : E->pal;
            for (int k = a; k < b; k++) { uint32_t n8 = q[(uint32_t)k ^ fl]; if (n8) out[x + k] = (uint16_t)(OP | p16(pp, n8)); } }
        else { uint32_t w = q[0] | q[1] << 8 | q[2] << 16 | (uint32_t)q[3] << 24; if (!w) continue; const uint8_t *pp = E->pal + (m >> 12) * 32;
            for (int k = a; k < b; k++) { uint32_t n4 = w >> (((uint32_t)k ^ fl) * 4) & 15; if (n4) out[x + k] = (uint16_t)(OP | p16(pp, n4)); } }
    }
    if (c & 0x40) { uint32_t mh = REG16(0x4C) & 15; if (mh) for (int x = 0; x < 256; x++) out[x] = out[x - x % (int)(mh + 1)]; }
}
static void bg_aff(Eng *E, uint32_t dc, int n, int kind, uint16_t *out) {     /* kind 0 plain affine, 1 extended, 2 large bitmap */
    uint32_t c = REG16(8 + 2 * n), sz = c >> 14, cb = (c >> 2 & 15) * 0x4000, sb = (c >> 8 & 31) * 0x800; int k = n - 2;
    int32_t dx = (int16_t)REG16(0x20 + 16 * k), dy = (int16_t)REG16(0x24 + 16 * k), X = g.affx[E->e][k], Y = g.affy[E->e][k]; uint32_t w, h; int wrap = c >> 13 & 1, bmp = kind == 2 || (kind == 1 && c & 0x80);
    if (!bmp) { w = h = 128u << sz; if (!E->e) { cb += (dc >> 24 & 7) * 0x10000; sb += (dc >> 27 & 7) * 0x10000; } }
    else if (kind == 2) { w = sz & 1 ? 1024 : 512; h = sz & 1 ? 512 : 1024; } else { static const uint16_t W[4] = {128, 256, 512, 512}, H[4] = {128, 256, 256, 512}; w = W[sz]; h = H[sz]; sb = (c >> 8 & 31) * 0x4000; }
    for (int x = 0; x < 256; x++, X += dx, Y += dy) {
        int32_t px = X >> 8, py = Y >> 8; uint32_t i;
        if (wrap) { px &= (int32_t)w - 1; py &= (int32_t)h - 1; } else if (px < 0 || py < 0 || px >= (int32_t)w || py >= (int32_t)h) continue;
        if (bmp) {
            uint32_t o = (uint32_t)py * w + (uint32_t)px;
            if (kind == 1 && c & 4) { i = v16(E->pg, E->mask, sb + o * 2); if (i & OP) out[x] = (uint16_t)i; } else { i = v8(E->pg, E->mask, (kind == 2 ? 0 : sb) + o); if (i) out[x] = (uint16_t)(OP | p16(E->pal, i)); }
        } else if (kind == 0) { uint32_t t = v8(E->pg, E->mask, sb + ((uint32_t)py >> 3) * (w >> 3) + ((uint32_t)px >> 3)); i = v8(E->pg, E->mask, cb + t * 64 + ((uint32_t)py & 7) * 8 + ((uint32_t)px & 7)); if (i) out[x] = (uint16_t)(OP | p16(E->pal, i)); }
        else { uint32_t t = v16(E->pg, E->mask, sb + (((uint32_t)py >> 3) * (w >> 3) + ((uint32_t)px >> 3)) * 2), tx = (uint32_t)px & 7, ty = (uint32_t)py & 7; if (t & 0x400) tx = 7 - tx; if (t & 0x800) ty = 7 - ty;
            i = v8(E->pg, E->mask, cb + (t & 1023) * 64 + ty * 8 + tx); if (i) out[x] = (uint16_t)(OP | (dc >> 30 & 1 ? p16(E->xp[n], (t >> 12) * 256 + i) : p16(E->pal, i))); }
    }
}
typedef struct { uint16_t c; uint8_t pr, mode, win, al; } Obj;
static void objs(Eng *E, uint32_t dc, int y, Obj *ln) {
    static const uint8_t W[3][4] = {{8, 16, 32, 64}, {16, 32, 32, 64}, {8, 8, 16, 32}}, H[3][4] = {{8, 16, 32, 64}, {8, 8, 16, 32}, {16, 32, 32, 64}};
    uint8_t *oam = g.oam + (E->e ? 0x400 : 0);
    for (int n = 0; n < 128; n++) {
        uint32_t a0 = p16(oam, (uint32_t)n * 4), a1 = p16(oam, (uint32_t)n * 4 + 1), a2 = p16(oam, (uint32_t)n * 4 + 2), sh = a0 >> 14, mode = a0 >> 10 & 3, aff = a0 >> 8 & 1; int32_t pa = 256, pb = 0, pc = 0, pd = 256;
        if ((!aff && a0 & 0x200) || sh == 3) continue;
        int w = W[sh][a1 >> 14], h = H[sh][a1 >> 14], bw = w, bh = h; if (aff && a0 & 0x200) { bw *= 2; bh *= 2; }
        int oy = (int)(a0 & 255), ry = (y - oy) & 255; if (ry >= bh) continue;
        int ox = (int)(a1 & 511); if (ox >= 256) ox -= 512;
        if (a0 & 0x1000) { int mv = E->io[0x4D] >> 4; ry -= y % (mv + 1); if (ry < 0) ry = 0; }
        if (aff) { uint32_t q = (a1 >> 9 & 31) * 16; pa = (int16_t)p16(oam, q + 3); pb = (int16_t)p16(oam, q + 7); pc = (int16_t)p16(oam, q + 11); pd = (int16_t)p16(oam, q + 15); }
        uint32_t t = a2 & 1023, pr = a2 >> 10 & 3, pl = a2 >> 12, big = a0 >> 13 & 1;
        if (!aff && mode != 3) {                                                         /* plain sprite: one row of tiles */
            uint32_t sy = (uint32_t)(a1 & 0x2000 ? h - 1 - ry : ry), ty = sy >> 3, st = big ? 64 : 32, base = dc & 0x10 ? (t << (5 + (dc >> 20 & 3))) + ty * ((uint32_t)w >> 3) * st : (big ? (t & ~1u) : t) * 32 + ty * 1024; const uint8_t *pp = big ? (dc >> 31 ? (E->oxp ? E->oxp + pl * 512 : 0) : E->pal + 0x200) : E->pal + 0x200 + pl * 32;
            for (int bx = 0; bx < w; bx += 8) {
                if (ox + bx > 255 || ox + bx < -7) continue;
                uint32_t tx = (uint32_t)(a1 & 0x1000 ? w - 8 - bx : bx) >> 3, ad = base + tx * st + (sy & 7) * (big ? 8 : 4), fl = a1 & 0x1000 ? 7 : 0; const uint8_t *q = E->opg[ad >> 14 & (uint32_t)E->omask]; if (q) q += ad & 0x3FFF;
                for (int k = 0; k < 8; k++) {
                    int x = ox + bx + k; if (x < 0 || x > 255) continue;
                    uint32_t s = (uint32_t)k ^ fl, i = !q ? 0 : big ? q[s] : (uint32_t)q[s >> 1] >> (s & 1 ? 4 : 0) & 15; Obj *o = ln + x;
                    if (mode == 2) { if (i) o->win = 1; continue; }
                    if (!i) { if (o->c & OP && o->pr > pr) o->pr = (uint8_t)pr; continue; }
                    if ((o->c & OP) && o->pr <= pr) continue;
                    o->c = (uint16_t)(OP | p16(pp, i)); o->pr = (uint8_t)pr; o->mode = (uint8_t)mode; o->al = 0;
                }
            }
            continue;
        }
        for (int bx = 0; bx < bw; bx++) {
            int x = ox + bx, sx, sy; if (x < 0 || x > 255) continue;
            if (aff) { int cx = bx - bw / 2, cy = ry - bh / 2; sx = ((pa * cx + pb * cy) >> 8) + w / 2; sy = ((pc * cx + pd * cy) >> 8) + h / 2; if (sx < 0 || sy < 0 || sx >= w || sy >= h) continue; }
            else { sx = a1 & 0x1000 ? w - 1 - bx : bx; sy = a1 & 0x2000 ? h - 1 - ry : ry; }
            uint32_t i, col, al = 0;
            if (mode == 3) {
                uint32_t ad; if (dc & 0x40) ad = (t << (dc >> 22 & 1 ? 8 : 7)) + (uint32_t)(sy * w + sx) * 2; else if (dc & 0x20) ad = (t & 31) * 16 + (t >> 5) * 0x1000 + (uint32_t)(sy * 256 + sx) * 2; else ad = (t & 15) * 16 + (t >> 4) * 0x800 + (uint32_t)(sy * 128 + sx) * 2;
                col = v16(E->opg, E->omask, ad); if (!(col & OP) || !pl) continue; al = pl + 1;
            } else {
                uint32_t base, tx = (uint32_t)sx >> 3, ty = (uint32_t)sy >> 3;
                if (dc & 0x10) base = (t << (5 + (dc >> 20 & 3))) + (ty * ((uint32_t)w >> 3) + tx) * (big ? 64 : 32); else base = (big ? (t & ~1u) : t) * 32 + ty * 1024 + tx * (big ? 64 : 32);
                if (big) { i = v8(E->opg, E->omask, base + ((uint32_t)sy & 7) * 8 + ((uint32_t)sx & 7)); col = i ? (dc >> 31 ? p16(E->oxp, pl * 256 + i) : p16(E->pal + 0x200, i)) : 0; }
                else { i = v8(E->opg, E->omask, base + ((uint32_t)sy & 7) * 4 + (((uint32_t)sx & 7) >> 1)) >> (sx & 1 ? 4 : 0) & 15; col = i ? p16(E->pal + 0x200, pl * 16 + i) : 0; }
                if (mode == 2) { if (i) ln[x].win = 1; continue; }
                if (!i) { if (!(ln[x].c & OP) || ln[x].pr > pr) ln[x].pr = ln[x].c & OP ? (uint8_t)pr : ln[x].pr; continue; }
            }
            if ((ln[x].c & OP) && ln[x].pr <= pr) continue;
            ln[x].c = (uint16_t)(OP | col); ln[x].pr = (uint8_t)pr; ln[x].mode = (uint8_t)mode; ln[x].al = (uint8_t)al;
        }
    }
}
static inline uint32_t mix(uint32_t a, uint32_t b, uint32_t ea, uint32_t eb) { uint32_t r = 0; for (int s = 0; s < 15; s += 5) { uint32_t v = ((a >> s & 31) * ea + (b >> s & 31) * eb) >> 4; r |= (v > 31 ? 31 : v) << s; } return r; }
static inline uint32_t bright(uint32_t a, uint32_t ev, int up) { uint32_t r = 0; for (int s = 0; s < 15; s += 5) { uint32_t v = a >> s & 31; v = up ? v + ((31 - v) * ev >> 4) : v - (v * ev >> 4); r |= v << s; } return r; }
int no_picture;
static void engine(int e, int y, uint32_t *dst) {
    static uint8_t *none[4]; (void)none;
    Eng En = {e ? pg_bbg : pg_abg, e ? 7 : 31, g.pal + (e ? 0x400 : 0), e ? xp_bbg : xp_abg, e ? xp_bobj : xp_aobj, e ? pg_bobj : pg_aobj, e ? 7 : 15, g.io9 + (e ? 0x1000 : 0), e}, *E = &En;
    uint32_t dc = REG32(0), dm = dc >> 16 & (e ? 1 : 3), pw = g.io9[0x304] | g.io9[0x305] << 8; uint16_t out[256];
    static uint16_t bg[4][256]; static Obj ob[256];
    if (no_picture && (e || !(REG32(0x64) >> 31))) {                                     /* nobody looks: only what the machine itself keeps from drawing a line */
        if (dm == 1 && pw & 1 && pw & (e ? 0x200 : 2) && !(dc & 0x80)) for (int k = 0; k < 2; k++) { g.affx[e][k] += (int16_t)REG16(0x22 + 16 * k); g.affy[e][k] += (int16_t)REG16(0x26 + 16 * k); }
        return;
    }
    if (dm == 0 || !(pw & 1) || !(pw & (e ? 0x200 : 2))) { for (int x = 0; x < 256; x++) dst[x] = 0xFFFFFF; return; }
    if (dm == 2) { uint8_t *p = g.vram + (dc >> 18 & 3) * 0x20000; for (uint32_t x = 0; x < 256; x++) out[x] = (uint16_t)p16(p, (uint32_t)y * 256 + x); }
    else if (dc & 0x80) for (int x = 0; x < 256; x++) out[x] = 0x7FFF;
    else {
        memset(bg, 0, sizeof bg); for (int x = 0; x < 256; x++) { ob[x].c = 0; ob[x].pr = 4; ob[x].mode = ob[x].win = ob[x].al = 0; }
        uint32_t md = dc & 7; static const uint8_t K[7][2] = {{0, 0}, {0, 1}, {1, 1}, {0, 2}, {1, 2}, {2, 2}, {3, 0}};
        for (int n = 0; n < 4; n++) { if (!(dc >> (8 + n) & 1) || md == 7) continue;
            if (n == 0 && !e && dc & 8) { uint32_t *l3 = line3d(y); if (l3) for (int x = 0; x < 256; x++) if (l3[x] >> 24) bg[0][x] = (uint16_t)(OP | l3[x]); }
            else if (n < 2) bg_text(E, dc, n, y, bg[n]); else { int k = K[md][n - 2]; if (k == 0) { if (md != 6) bg_text(E, dc, n, y, bg[n]); } else bg_aff(E, dc, n, k - 1, bg[n]); } }
        if (dc & 0x1000) objs(E, dc, y, ob);
        uint32_t pr[4], wi = REG16(0x48), wo = REG16(0x4A), anyw = dc >> 13 & 7, bl = REG16(0x50), ev = REG16(0x52), ey = REG16(0x54) & 31, ea = ev & 31, eb = ev >> 8 & 31; if (ea > 16) ea = 16; if (eb > 16) eb = 16; if (ey > 16) ey = 16;
        for (int n = 0; n < 4; n++) pr[n] = REG16(8 + 2 * n) & 3;
        int wy[2]; for (int k = 0; k < 2; k++) { int y1 = E->io[0x45 + 2 * k], y2 = E->io[0x44 + 2 * k]; wy[k] = y1 <= y2 ? y >= y1 && y < y2 : y >= y1 || y < y2; }
        uint32_t back = p16(E->pal, 0), nl = 0, lay[4]; int plain = !anyw && !(bl >> 6 & 3);
        for (uint32_t p = 0; p < 4; p++) for (uint32_t n = 0; n < 4; n++) if (pr[n] == p && dc >> (8 + n) & 1) lay[nl++] = n;       /* the layers in use, front to back */
        for (int x = 0; plain && x < 256; x++) if (ob[x].c & OP && ob[x].mode) plain = 0;
        if (plain) {                                                                     /* no windows, nothing blended: paint back to front */
            for (int x = 0; x < 256; x++) out[x] = (uint16_t)(back & 0x7FFF);
            for (uint32_t p = 4, l = nl; p-- > 0;) {
                while (l && pr[lay[l - 1]] == p) { const uint16_t *b = bg[lay[--l]]; for (int x = 0; x < 256; x++) out[x] = b[x] & OP ? b[x] & 0x7FFF : out[x]; }
                if (dc & 0x1000) for (int x = 0; x < 256; x++) if (ob[x].c & OP && ob[x].pr == p) out[x] = ob[x].c & 0x7FFF;
            }
        } else
        for (int x = 0; x < 256; x++) {
            uint32_t en = 63;
            if (anyw) { int hit = 0; en = wo & 63; for (int k = 0; k < 2 && !hit; k++) if (anyw >> k & 1 && wy[k]) { int x1 = E->io[0x41 + 2 * k], x2 = E->io[0x40 + 2 * k]; if (x1 <= x2 ? x >= x1 && x < x2 : x >= x1 || x < x2) { en = wi >> (8 * k) & 63; hit = 1; } } if (!hit && anyw & 4 && ob[x].win) en = wo >> 8 & 63; }
            uint32_t c[2] = {back, back}, id[2] = {5, 5}; int k = 0;
            uint32_t op = ob[x].c & OP && en & 16 ? ob[x].pr : 9;
            for (uint32_t l = 0; l < nl && k < 2; l++) {
                uint32_t n = lay[l]; if (op <= pr[n]) { c[k] = ob[x].c; id[k++] = 4; op = 9; if (k == 2) break; }
                if (bg[n][x] & OP && en >> n & 1) { c[k] = bg[n][x]; id[k++] = n; }
            }
            if (k < 2 && op < 4) { c[k] = ob[x].c; id[k++] = 4; }
            uint32_t v = c[0] & 0x7FFF, fx = bl >> 6 & 3, t2 = bl >> (8 + id[1]) & 1;
            if (id[0] == 4 && ob[x].mode == 1 && t2) v = mix(v, c[1], ea, eb);
            else if (id[0] == 4 && ob[x].mode == 3 && t2) v = mix(v, c[1], ob[x].al, 16u - ob[x].al);
            else if (en & 32 && bl >> id[0] & 1) { if (fx == 1 && t2) v = mix(v, c[1], ea, eb); else if (fx >= 2) v = bright(v, ey, fx == 2); }
            out[x] = (uint16_t)v;
        }
        for (int k = 0; k < 2; k++) { g.affx[e][k] += (int16_t)REG16(0x22 + 16 * k); g.affy[e][k] += (int16_t)REG16(0x26 + 16 * k); }
    }
    if (!e && REG32(0x64) >> 31) {                                                       /* display capture, picture source only */
        uint32_t cc = REG32(0x64), s = cc >> 20 & 3, w = s ? 256 : 128, h = s ? 64 * s : 128, bk = cc >> 16 & 3;
        if ((uint32_t)y < h && (g.vcnt[bk] & 0x87) == 0x80) { uint32_t o = (cc >> 18 & 3) * 0x8000 + (uint32_t)y * w * 2; for (uint32_t x = 0; x < w; x++) { uint16_t v = (uint16_t)(out[x] | OP); memcpy(g.vram + bk * 0x20000 + ((o + x * 2) & 0x1FFFF), &v, 2); } }
    }
    uint32_t mb = REG16(0x6C), mf = mb >> 14, mv = mb & 31; if (mv > 16) mv = 16;
    static uint32_t tab[32], key = ~0u;
    if (key != (mf << 8 | mv)) { key = mf << 8 | mv; for (uint32_t i = 0; i < 32; i++) { uint32_t v = i << 3 | i >> 2; if (mf == 1) v += (255 - v) * mv >> 4; else if (mf == 2) v -= v * mv >> 4; tab[i] = v; } }
    for (int x = 0; x < 256; x++) dst[x] = tab[out[x] & 31] << 16 | tab[out[x] >> 5 & 31] << 8 | tab[out[x] >> 10 & 31];
}
void gpu_line(int y) { int sw = g.io9[0x305] >> 7; engine(0, y, fb[sw ? 0 : 1] + y * 256); engine(1, y, fb[sw ? 1 : 0] + y * 256); }
void gpu_vblank(void) {
    if (g.io9[0x67] & 0x80) g.io9[0x67] &= 0x7F;
    for (int e = 0; e < 2; e++) for (int k = 0; k < 2; k++) { int32_t v; memcpy(&v, g.io9 + e * 0x1000 + 0x28 + 16 * k, 4); g.affx[e][k] = (int32_t)((uint32_t)v << 4) >> 4; memcpy(&v, g.io9 + e * 0x1000 + 0x2C + 16 * k, 4); g.affy[e][k] = (int32_t)((uint32_t)v << 4) >> 4; }
}
