/*
 * test_fx - checks src/fx.c against vectors recorded from coropata.exe's own
 * fixed-point primitives (tools/golden/fx_vectors.py).
 *
 * usage: test_fx [fx_vectors.txt]
 * Without an argument the file is looked up in $CORO_TEST_DATA, then next to
 * this source file (tests/data/), then relative to the working directory.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>
#include "fx.h"

static FILE *open_data(int argc, char **argv, const char *name)
{
    char path[4096];
    FILE *f;
    if (argc > 1) return fopen(argv[1], "r");
    const char *env = getenv("CORO_TEST_DATA");
    if (env) {
        snprintf(path, sizeof path, "%s/%s", env, name);
        if ((f = fopen(path, "r"))) return f;
    }
    /* __FILE__ is absolute in CMake builds: <src>/tests/test_fx.c */
    snprintf(path, sizeof path, "%s", __FILE__);
    char *slash = strrchr(path, '/');
    if (slash) {
        snprintf(slash + 1, sizeof path - (size_t)(slash + 1 - path), "data/%s", name);
        if ((f = fopen(path, "r"))) return f;
    }
    const char *rel[] = { "tests/data/", "../tests/data/", "../../tests/data/", "data/" };
    for (size_t i = 0; i < sizeof rel / sizeof rel[0]; i++) {
        snprintf(path, sizeof path, "%s%s", rel[i], name);
        if ((f = fopen(path, "r"))) return f;
    }
    return NULL;
}

enum { OP_MUL, OP_DIV, OP_SQRT, OP_ROT, OP_DSANG, OP_DOT, OP_CROSS, OP_LEN, OP_NORM, OP_N };
static const char *opname[OP_N] = { "mul", "div", "sqrt", "rot", "dsang", "dot", "cross", "len", "norm" };

/* Reference model of the exe's b2Vec2::Length (0x408970) and Normalize
   (0x4089c0), built only from fx.h primitives. If these pass, the same
   algorithm in src/b2 is correct as long as it is written the same way:
     Length    = sqrt(mul(x,x) + mul(y,y))            (no range branches)
     Normalize = len < FX_EPSILON(5) -> return 0 (vector untouched)
                 len < 0x1000   -> v <<= 4; return mul(0x1000,   Normalize(v))
                 len > 0x100000 -> v >>= 4; return mul(0x100000, Normalize(v))
                 else v = (div(x,len), div(y,len)); return len            */
static fx16 ref_len(fx16 x, fx16 y)
{
    return fx_sqrt((fx16)((uint32_t)fx_mul(x, x) + (uint32_t)fx_mul(y, y)));
}
static fx16 ref_norm(fx16 *x, fx16 *y)
{
    fx16 len = ref_len(*x, *y);
    if (len < FX_EPSILON) return 0;
    if (len < 0x1000) {
        *x = (fx16)((uint32_t)*x << 4); *y = (fx16)((uint32_t)*y << 4);
        return fx_mul(0x1000, ref_norm(x, y));
    }
    if (len > 0x100000) {
        *x >>= 4; *y >>= 4;
        return fx_mul(0x100000, ref_norm(x, y));
    }
    *x = fx_div(*x, len); *y = fx_div(*y, len);
    return len;
}

int main(int argc, char **argv)
{
    FILE *f = open_data(argc, argv, "fx_vectors.txt");
    if (!f) { fprintf(stderr, "test_fx: cannot open fx_vectors.txt\n"); return 2; }
    long count[OP_N] = {0}, fail[OP_N] = {0};
    char line[256], op[16];
    long long a, b, c, d, e5, f6;
    int shown = 0;
    while (fgets(line, sizeof line, f)) {
        if (line[0] == '#' || line[0] == '\n') continue;
        int n = sscanf(line, "%15s %lld %lld %lld %lld %lld %lld", op, &a, &b, &c, &d, &e5, &f6);
        int k = -1, bad = 0;
        long long got1 = 0, got2 = 0, exp1 = 0, exp2 = 0;
        if (!strcmp(op, "mul") && n == 4) {
            k = OP_MUL; exp1 = c; got1 = fx_mul((fx16)a, (fx16)b); bad = got1 != exp1;
        } else if (!strcmp(op, "div") && n == 4) {
            k = OP_DIV; exp1 = c; got1 = fx_div((fx16)a, (fx16)b); bad = got1 != exp1;
        } else if (!strcmp(op, "sqrt") && n == 3) {
            k = OP_SQRT; exp1 = b; got1 = fx_sqrt((fx16)a); bad = got1 != exp1;
        } else if (!strcmp(op, "rot") && n == 4) {
            k = OP_ROT; exp1 = b; exp2 = c;
            got1 = fx_cos((fx16)a); got2 = fx_sin((fx16)a);
            bad = got1 != exp1 || got2 != exp2;
        } else if (!strcmp(op, "dsang") && n == 3) {
            k = OP_DSANG; exp1 = b; got1 = fx_from_ds_angle((uint16_t)a); bad = got1 != exp1;
        } else if (!strcmp(op, "dot") && n == 6) {
            k = OP_DOT; exp1 = e5; got1 = fx_dot64((fx16)a, (fx16)b, (fx16)c, (fx16)d); bad = got1 != exp1;
        } else if (!strcmp(op, "cross") && n == 6) {
            k = OP_CROSS; exp1 = e5; got1 = fx_cross64((fx16)a, (fx16)b, (fx16)c, (fx16)d); bad = got1 != exp1;
        } else if (!strcmp(op, "len") && n == 4) {
            k = OP_LEN; exp1 = c; got1 = ref_len((fx16)a, (fx16)b); bad = got1 != exp1;
        } else if (!strcmp(op, "norm") && n == 6) {
            fx16 x = (fx16)a, y = (fx16)b;
            k = OP_NORM; exp1 = c; got1 = ref_norm(&x, &y);
            bad = got1 != exp1 || x != (fx16)d || y != (fx16)e5;
            exp2 = d; got2 = x;
        } else {
            fprintf(stderr, "test_fx: bad line: %s", line);
            return 2;
        }
        count[k]++;
        if (bad) {
            fail[k]++;
            if (shown++ < 40) {
                if (k == OP_ROT)
                    printf("FAIL rot(%lld): expected cos=%lld sin=%lld got cos=%lld sin=%lld\n",
                           a, exp1, exp2, got1, got2);
                else if (k == OP_NORM)
                    printf("FAIL norm(%lld, %lld): expected %lld (%lld,%lld)\n", a, b, c, d, e5);
                else if (n == 6)
                    printf("FAIL %s(%lld,%lld,%lld,%lld): expected %lld got %lld\n", op, a, b, c, d, exp1, got1);
                else if (n == 4)
                    printf("FAIL %s(%lld, %lld): expected %lld got %lld\n", op, a, b, exp1, got1);
                else
                    printf("FAIL %s(%lld): expected %lld got %lld\n", op, a, exp1, got1);
            }
        }
    }
    fclose(f);
    long total_fail = 0, total = 0;
    for (int k = 0; k < OP_N; k++) {
        printf("%-6s %7ld vectors, %ld mismatches\n", opname[k], count[k], fail[k]);
        total_fail += fail[k]; total += count[k];
    }
    if (total == 0) { printf("no vectors\n"); return 2; }
    printf(total_fail ? "test_fx: FAILED\n" : "test_fx: all %ld vectors match\n", total);
    return total_fail ? 1 : 0;
}
