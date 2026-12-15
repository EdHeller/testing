// The run-time check behind __builtin_available / @available, for programs that must start on Mac OS X 10.4 and 10.5.
// compiler-rt's own version needs dispatch_once (10.6) and CoreFoundation; this one asks the kernel for its version:
// Darwin 8 is 10.4, Darwin 9 is 10.5 ... Darwin 19 is 10.15, Darwin 20 is macOS 11, and the Darwin minor number is the
// 10.x update (Darwin 9.8 is 10.5.8).
#include <stdint.h>
#include <stdlib.h>
#include <sys/types.h>
#include <sys/sysctl.h>

static volatile int32_t os_major, os_minor, os_sub;  // 0 until read; reading twice at once gives the same answer

static void read_version(void) {
  char rel[64];
  size_t len = sizeof rel;
  int mib[2] = {CTL_KERN, KERN_OSRELEASE};
  int dmaj = 0, dmin = 0;
  if (sysctl(mib, 2, rel, &len, NULL, 0) == 0) {
    char *p = rel;
    dmaj = (int)strtol(p, &p, 10);
    if (*p == '.') dmin = (int)strtol(p + 1, NULL, 10);
  }
  int32_t maj, min, sub;
  if (dmaj >= 20) { maj = dmaj - 9; min = dmin > 0 ? dmin - 1 : 0; sub = 0; }  // 20.1 is 11.0, 20.2 is 11.1
  else if (dmaj >= 5) { maj = 10; min = dmaj - 4; sub = dmin; }
  else { maj = 10; min = 0; sub = 0; }
  os_minor = min;
  os_sub = sub;
  os_major = maj;
}

int32_t __isOSVersionAtLeast(int32_t major, int32_t minor, int32_t subminor) {
  if (!os_major) read_version();
  if (os_major != major) return os_major > major;
  if (os_minor != minor) return os_minor > minor;
  return os_sub >= subminor;
}

int32_t __isPlatformVersionAtLeast(uint32_t platform, uint32_t major, uint32_t minor, uint32_t subminor) {
  if (platform != 1) return 0;  // PLATFORM_MACOS
  return __isOSVersionAtLeast((int32_t)major, (int32_t)minor, (int32_t)subminor);
}
