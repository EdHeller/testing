/* Included before every file of the classic ld when it is built off macOS (-include). */
#ifndef LD_CLASSIC_PORT_H
#define LD_CLASSIC_PORT_H
#include <stddef.h>
/* BSD's qsort_r: (base, count, size, thunk, compare(thunk, a, b)); glibc and musl have (base, count, size, compare(a, b, arg), arg). */
void ld_classic_qsort_r(void *base, size_t count, size_t size, void *thunk, int (*compare)(void *, const void *, const void *));
#define qsort_r ld_classic_qsort_r
#endif
