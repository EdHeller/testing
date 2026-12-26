/* cp932.h - Shift-JIS (code page 932) text to UTF-8 */
#ifndef CP932_H
#define CP932_H
#include <stddef.h>
/* converts in (NUL-terminated) into out, at most n bytes with the NUL */
void cp932_to_utf8(const char *in, char *out, size_t n);
#endif
