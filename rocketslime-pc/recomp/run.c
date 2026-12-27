/* CPU loop: generated code where it exists, the interpreter everywhere else. */
#include "nds.h"
int use_recomp = 1;
int check_n;                                         /* self-check: compare the first check_n runs of every entry point with the interpreter */
uint64_t n_interp, n_checked, n_entries, n_bad;
#ifdef HAVE_GEN
extern void gen_init(rfn *main_tab, rfn *itcm_tab);
static rfn tm[0x100000], ti[0x2000];
static uint8_t seen[0x102000];
static void checked(CPU *c, rfn f, uint32_t slot, uint32_t pc) {
    static NDS *a, *b; if (!a) { a = malloc(sizeof g); b = malloc(sizeof g); }
    if (!seen[slot]) n_entries++;
    seen[slot]++; n_checked++;
    memcpy(a, &g, sizeof g); f(c); memcpy(b, &g, sizeof g); memcpy(&g, a, sizeof g);
    while (c->budget > b->a9.budget) step(c);
    if (memcmp(b, &g, sizeof g)) {
        n_bad++;
        if (n_bad < 20) { fprintf(stderr, "MISMATCH entry %08x: pc %08x/%08x flags %d%d%d%d/%d%d%d%d budget %d/%d", pc, b->a9.R[15], c->R[15], b->a9.N, b->a9.Z, b->a9.C, b->a9.V, c->N, c->Z, c->C, c->V, b->a9.budget, c->budget);
            for (int i = 0; i < 15; i++) if (b->a9.R[i] != c->R[i]) fprintf(stderr, " r%d %08x/%08x", i, b->a9.R[i], c->R[i]);
            if (memcmp(b->ram, g.ram, sizeof g.ram)) fprintf(stderr, " ram"); if (memcmp(b->dtcm, g.dtcm, sizeof g.dtcm)) fprintf(stderr, " dtcm"); fprintf(stderr, "\n"); }
    }
}
#endif
void run_cpu(CPU *c, int32_t n) {
#ifdef HAVE_GEN
    static int ready; if (!ready) { gen_init(tm, ti); ready = 1; }
#endif
    c->budget += n;
#ifdef HAVE_GEN
    if (!c->is9 || !use_recomp)
#endif
    { interpret(c); return; }
#ifdef HAVE_GEN
    while (c->budget > 0) {
        irq_check(c);
        if (c->halted) { c->budget = 0; return; }
        if (!(c->cpsr & 0x20)) {
            uint32_t p = c->R[15], s = p - 0x02000000u < 0x400000u ? (p - 0x02000000u) >> 2 : p - 0x01FF8000u < 0x8000u ? 0x100000 + ((p - 0x01FF8000u) >> 2) : ~0u;
            rfn f = s == ~0u ? 0 : s < 0x100000 ? tm[s] : ti[s - 0x100000];
            if (f) { if (check_n && seen[s] < check_n) checked(c, f, s, p); else f(c); continue; }
        }
        n_interp++;
        step(c);
    }
#endif
}
uint64_t nds_stat(int k) { uint64_t v = 0; if (k == 0) { v = n_interp; n_interp = 0; } else if (k == 1) v = n_checked; else if (k == 2) v = n_entries; else if (k == 3) v = n_bad; return v; }
void nds_check(int n) { check_n = n; }
