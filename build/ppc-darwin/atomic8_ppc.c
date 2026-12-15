// 8-byte atomic operations for 32-bit PowerPC Mac OS X programs.
//
// A 32-bit PowerPC has no 8-byte atomic instruction, so GCC calls __atomic_load_8 and friends (libatomic's names) for
// _Atomic long long and the like. Mac OS X 10.3 and 10.4 have no libatomic; this is a small one: every operation
// takes one spinlock, made with the 4-byte atomic instructions GCC writes inline (lwarx/stwcx.).
#include <stdbool.h>
#include <stdint.h>

static int lock;
static void take(void) { while (__atomic_exchange_n(&lock, 1, __ATOMIC_ACQUIRE)) while (__atomic_load_n(&lock, __ATOMIC_RELAXED)) {} }
static void give(void) { __atomic_store_n(&lock, 0, __ATOMIC_RELEASE); }

uint64_t __atomic_load_8(const volatile void *p, int order) {
  (void)order; take(); uint64_t v = *(const volatile uint64_t *)p; give(); return v;
}
void __atomic_store_8(volatile void *p, uint64_t v, int order) {
  (void)order; take(); *(volatile uint64_t *)p = v; give();
}
uint64_t __atomic_exchange_8(volatile void *p, uint64_t v, int order) {
  (void)order; take(); uint64_t old = *(volatile uint64_t *)p; *(volatile uint64_t *)p = v; give(); return old;
}
bool __atomic_compare_exchange_8(volatile void *p, void *expected, uint64_t desired, bool weak, int success, int failure) {
  (void)weak; (void)success; (void)failure;
  take();
  uint64_t cur = *(volatile uint64_t *)p;
  bool ok = cur == *(uint64_t *)expected;
  if (ok) *(volatile uint64_t *)p = desired; else *(uint64_t *)expected = cur;
  give();
  return ok;
}
#define FETCH_OP(name, op)                                                       \
  uint64_t __atomic_fetch_##name##_8(volatile void *p, uint64_t v, int order) {  \
    (void)order; take(); uint64_t old = *(volatile uint64_t *)p;                 \
    *(volatile uint64_t *)p = op; give(); return old;                            \
  }                                                                              \
  uint64_t __atomic_##name##_fetch_8(volatile void *p, uint64_t v, int order) {  \
    (void)order; take(); uint64_t old = *(volatile uint64_t *)p;                 \
    uint64_t now = op; *(volatile uint64_t *)p = now; give(); return now;        \
  }
FETCH_OP(add, old + v)
FETCH_OP(sub, old - v)
FETCH_OP(and, old & v)
FETCH_OP(or, old | v)
FETCH_OP(xor, old ^ v)
FETCH_OP(nand, ~(old & v))
