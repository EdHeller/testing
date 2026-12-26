/*
 * huff.c - static Huffman decoder used by DW_PACK entries and filelists.
 *
 * Stream layout (see docs/FORMATS.md, exe 0x45e780):
 *   - bits are read MSB-first from consecutive bytes;
 *   - the code tree comes first, serialised pre-order: a 1 bit is an
 *     internal node (left subtree, then right subtree follow), a 0 bit is a
 *     leaf followed by its 8-bit symbol;
 *   - then one code per output byte: from the root, bit 0 = left,
 *     bit 1 = right, until a leaf is reached.
 * Reading past the end of the input yields zero bits (the original reader
 * does not bounds-check; shipped files never rely on it).
 *
 * The decoder is table driven: the first HUFF_TB bits of every code are
 * resolved with one lookup, longer codes continue bit by bit.
 */
#include "assets.h"
#include <string.h>

#define HUFF_TB 11
#define HUFF_MAX_NODES 512     /* 255 internal nodes are enough for 256 leaves */

typedef struct {
    const uint8_t *p, *end;
    uint64_t buf;              /* next bit is bit 63 */
    int cnt;                   /* valid bits in buf */
} BitReader;

static void br_refill(BitReader *br)
{
    while (br->cnt <= 56) {
        uint64_t b = br->p < br->end ? *br->p++ : 0;
        br->buf |= b << (56 - br->cnt);
        br->cnt += 8;
    }
}

static unsigned br_bits(BitReader *br, int n)
{
    if (br->cnt < n) br_refill(br);
    unsigned v = (unsigned)(br->buf >> (64 - n));
    br->buf <<= n;
    br->cnt -= n;
    return v;
}

typedef struct {
    uint16_t child[HUFF_MAX_NODES][2];   /* values < 0x100 are leaves */
    int next;                            /* next internal node id - 0x100 */
} Tree;

/* Returns node id (< 0x100 leaf symbol, >= 0x100 internal) or -1. */
static int read_tree(BitReader *br, Tree *t, int depth)
{
    if (depth > 300) return -1;
    if (br_bits(br, 1)) {
        if (t->next >= HUFF_MAX_NODES) return -1;
        int id = t->next++;
        int l = read_tree(br, t, depth + 1);
        if (l < 0) return -1;
        int r = read_tree(br, t, depth + 1);
        if (r < 0) return -1;
        t->child[id][0] = (uint16_t)l;
        t->child[id][1] = (uint16_t)r;
        return 0x100 + id;
    }
    return (int)br_bits(br, 8);
}

int huff_decompress(const uint8_t *src, size_t srcsize, uint8_t *dst, size_t dstsize)
{
    static _Thread_local Tree t;
    static _Thread_local uint16_t table[1 << HUFF_TB];
    BitReader br = { src, src + srcsize, 0, 0 };
    t.next = 0;
    int root = read_tree(&br, &t, 0);
    if (root < 0) return -1;
    if (root < 0x100) {                  /* degenerate: single symbol */
        memset(dst, root, dstsize);
        return (int)dstsize;
    }

    /* table entry: bit 15 set -> leaf: (len << 8) | sym
                    bit 15 clear -> internal node id reached after HUFF_TB bits */
    for (unsigned code = 0; code < (1u << HUFF_TB); code++) {
        int n = root, len = 0;
        while (len < HUFF_TB && n >= 0x100) {
            int bit = (code >> (HUFF_TB - 1 - len)) & 1;
            n = t.child[n - 0x100][bit];
            len++;
        }
        table[code] = n < 0x100 ? (uint16_t)(0x8000 | (len << 8) | n) : (uint16_t)n;
    }

    for (size_t i = 0; i < dstsize; i++) {
        if (br.cnt < HUFF_TB) br_refill(&br);
        unsigned e = table[br.buf >> (64 - HUFF_TB)];
        if (e & 0x8000) {
            int len = (e >> 8) & 0x7f;
            br.buf <<= len;
            br.cnt -= len;
            dst[i] = (uint8_t)e;
        } else {
            br.buf <<= HUFF_TB;
            br.cnt -= HUFF_TB;
            int n = (int)e;
            while (n >= 0x100) {
                if (br.cnt < 1) br_refill(&br);
                int bit = (int)(br.buf >> 63);
                br.buf <<= 1;
                br.cnt--;
                n = t.child[n - 0x100][bit];
            }
            dst[i] = (uint8_t)n;
        }
    }
    return (int)dstsize;
}

/* ------------------------------------------------------------------ */
/* Encoder, the inverse of the above: a Huffman tree over the input's byte
   counts, written pre-order, then each byte's code MSB first. Used by the
   text mod tool to write a changed file back in the game's own format. */

typedef struct { uint8_t *p; size_t cap, n; uint32_t acc; int cnt; } BitWriter;

static void bw_bits(BitWriter *bw, unsigned v, int n)
{
    for (int i = n - 1; i >= 0; i--) {
        bw->acc = (bw->acc << 1) | ((v >> i) & 1);
        if (++bw->cnt == 8) {
            if (bw->n < bw->cap) bw->p[bw->n] = (uint8_t)bw->acc;
            bw->n++;
            bw->acc = 0;
            bw->cnt = 0;
        }
    }
}

typedef struct { int child[2]; size_t weight; } EncNode;   /* child < 0x100 = leaf */

static void write_tree(BitWriter *bw, const EncNode *nodes, int n, uint32_t *code, uint8_t *len,
                       uint32_t prefix, int depth)
{
    if (n < 0x100) {
        bw_bits(bw, 0, 1);
        bw_bits(bw, (unsigned)n, 8);
        code[n] = prefix;
        len[n] = (uint8_t)depth;
        return;
    }
    bw_bits(bw, 1, 1);
    write_tree(bw, nodes, nodes[n - 0x100].child[0], code, len, prefix << 1, depth + 1);
    write_tree(bw, nodes, nodes[n - 0x100].child[1], code, len, (prefix << 1) | 1, depth + 1);
}

size_t huff_compress(const uint8_t *src, size_t n, uint8_t *dst, size_t dstcap)
{
    size_t freq[256] = { 0 };
    for (size_t i = 0; i < n; i++) freq[src[i]]++;
    /* live subtrees: ids < 0x100 are leaves, else nodes[id - 0x100] */
    int live[512], nlive = 0;
    size_t wt[512];
    EncNode nodes[256];
    int nnodes = 0;
    for (int s = 0; s < 256; s++) if (freq[s]) { live[nlive] = s; wt[nlive++] = freq[s]; }
    /* two leaves at least, so every byte gets a code of one bit or more */
    for (int s = 0; nlive < 2; s++) {
        bool used = false;
        for (int k = 0; k < nlive; k++) used |= live[k] == s;
        if (!used) { live[nlive] = s; wt[nlive++] = 0; }
    }
    while (nlive > 1) {
        int a = 0, b = 1;
        if (wt[b] < wt[a]) { a = 1; b = 0; }
        for (int k = 2; k < nlive; k++) {
            if (wt[k] < wt[a]) { b = a; a = k; }
            else if (wt[k] < wt[b]) b = k;
        }
        nodes[nnodes] = (EncNode){ { live[a], live[b] }, wt[a] + wt[b] };
        int id = 0x100 + nnodes++;
        size_t w = wt[a] + wt[b];
        int hi = a > b ? a : b, lo = a > b ? b : a;
        live[hi] = live[--nlive]; wt[hi] = wt[nlive];
        live[lo] = id; wt[lo] = w;
    }
    uint32_t code[256] = { 0 };
    uint8_t len[256] = { 0 };
    BitWriter bw = { dst, dstcap, 0, 0, 0 };
    write_tree(&bw, nodes, live[0], code, len, 0, 0);
    for (int s = 0; s < 256; s++) if (len[s] > 32) return 0;   /* can't happen for files this size */
    for (size_t i = 0; i < n; i++) bw_bits(&bw, code[src[i]], len[src[i]]);
    if (bw.cnt) bw_bits(&bw, 0, 8 - bw.cnt);
    return bw.n <= dstcap ? bw.n : 0;
}
