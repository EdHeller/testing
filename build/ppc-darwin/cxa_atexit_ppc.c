// __cxa_atexit for Mac OS X 10.3, whose libSystem has none (it came in 10.4): C++ registers the destructors of static
// objects with it. They run at exit, newest first, from one atexit() handler (registered with the first of them, so they run
// after any atexit() handler registered later). Linked from libppc_compat.a on 10.4 too, where it does the same job.
#include <pthread.h>
#include <stdlib.h>

struct cxa_entry { void (*fn)(void *); void *arg; struct cxa_entry *next; };
static struct cxa_entry *cxa_head;
static pthread_mutex_t cxa_lock = PTHREAD_MUTEX_INITIALIZER;
static int cxa_registered;

static void cxa_run(void) {
  for (;;) {
    pthread_mutex_lock(&cxa_lock);
    struct cxa_entry *e = cxa_head;
    if (e) cxa_head = e->next;
    pthread_mutex_unlock(&cxa_lock);
    if (!e) return;
    e->fn(e->arg);
    free(e);
  }
}

int __cxa_atexit(void (*fn)(void *), void *arg, void *dso) {
  (void)dso;   // a program's own objects: nothing is unloaded before exit
  struct cxa_entry *e = malloc(sizeof *e);
  if (!e) return -1;
  e->fn = fn; e->arg = arg;
  pthread_mutex_lock(&cxa_lock);
  e->next = cxa_head; cxa_head = e;
  int first = !cxa_registered;
  cxa_registered = 1;
  pthread_mutex_unlock(&cxa_lock);
  return first && atexit(cxa_run) ? -1 : 0;
}
