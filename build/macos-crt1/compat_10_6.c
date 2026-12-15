/* mbsnrtowcs_l and wcsnrtombs_l, which libc++ calls for wide character conversions (codecvt<wchar_t>, wide streams) and which
   OS X has only from 10.7 on. Added to the OS X 10.6+ target's libc++.a (build/make_macos_legacy.sh), so a program has its own
   copy on every version; built on mbrtowc_l and wcrtomb_l, which 10.6 has. Written for this project. */
#include <errno.h>
#include <limits.h>
#include <string.h>
#include <wchar.h>
#include <xlocale.h>

size_t mbsnrtowcs_l(wchar_t *dst, const char **src, size_t nms, size_t len, mbstate_t *ps, locale_t loc) {
  static mbstate_t own;
  if (!ps) ps = &own;
  const char *s = *src;
  size_t count = 0;
  if (!dst) len = (size_t)-1;
  while (count < len) {
    wchar_t wc;
    size_t r = mbrtowc_l(&wc, s, nms, ps, loc);
    if (r == (size_t)-1) {           /* invalid sequence: errno is EILSEQ */
      if (dst) *src = s;
      return (size_t)-1;
    }
    if (r == (size_t)-2) {           /* the bytes end inside a character: they are in *ps now */
      s += nms;
      break;
    }
    if (r == 0) {                    /* the terminating null character */
      if (dst) { dst[count] = L'\0'; *src = NULL; }
      return count;
    }
    if (dst) dst[count] = wc;
    s += r;
    nms -= r;
    count++;
  }
  if (dst) *src = s;
  return count;
}

size_t wcsnrtombs_l(char *dst, const wchar_t **src, size_t nwc, size_t len, mbstate_t *ps, locale_t loc) {
  static mbstate_t own;
  if (!ps) ps = &own;
  const wchar_t *s = *src;
  size_t count = 0;
  char buf[MB_LEN_MAX];
  while (nwc > 0) {
    mbstate_t before = *ps;
    size_t r = wcrtomb_l(buf, *s, ps, loc);
    if (r == (size_t)-1) {           /* not representable: errno is EILSEQ */
      if (dst) *src = s;
      return (size_t)-1;
    }
    if (dst) {
      if (r > len - count) {         /* no room for the whole character: stop before it */
        *ps = before;
        break;
      }
      memcpy(dst + count, buf, r);
    }
    if (*s == L'\0') {               /* the terminating null character (not counted) */
      if (dst) *src = NULL;
      return count + r - 1;
    }
    s++;
    nwc--;
    count += r;
  }
  if (dst) *src = s;
  return count;
}
