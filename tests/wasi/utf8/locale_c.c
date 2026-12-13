// The C library's idea of UTF-8: multibyte conversions, wide characters, character classes, string functions.
#include <ctype.h>
#include <locale.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>
#include <wctype.h>

static int failures;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); ++failures; } } while (0)

int main(void) {
  const char* loc = setlocale(LC_ALL, "C.UTF-8");
  printf("locale=%s MB_CUR_MAX=%d\n", loc ? loc : "(null)", (int)MB_CUR_MAX);
  CHECK(loc != NULL);
  CHECK(MB_CUR_MAX == 4);
  const char* s = "日本語😀é";   // 3 + 1 + 1 characters
  wchar_t w[16];
  size_t n = mbstowcs(w, s, 16);
  CHECK(n == 5);
  CHECK(w[0] == 0x65E5 && w[3] == 0x1F600 && w[4] == 0xE9);
  char back[32];
  CHECK(wcstombs(back, w, sizeof back) == strlen(s) && strcmp(back, s) == 0);
  mbstate_t st = {0};
  wchar_t c;
  CHECK(mbrtowc(&c, "\xf0\x9f", 2, &st) == (size_t)-2);   // incomplete
  CHECK(mbrtowc(&c, "\x98\x80", 2, &st) == 2 && c == 0x1F600);
  memset(&st, 0, sizeof st);
  CHECK(mbrtowc(&c, "\xff", 1, &st) == (size_t)-1);       // invalid
  CHECK(mbrtowc(&c, "\xc0\x80", 2, &st) == (size_t)-1);   // overlong
  char out[8];
  CHECK(wcrtomb(out, 0x20AC, &(mbstate_t){0}) == 3 && memcmp(out, "\xe2\x82\xac", 3) == 0);
  CHECK(mbstowcs(NULL, "日本語", 0) == 3);
  CHECK(mblen("é", 4) == 2);
  CHECK(towupper(0xE9) == 0xC9 && towlower(0x416) == 0x436);   // é -> É, Ж -> ж
  CHECK(iswalpha(0xE9) && iswalpha(0x65E5) && !iswalpha('1') && iswdigit('7') && iswspace(0x3000 - 0x3000 + 0x20));
  CHECK(iswupper(0xC9) && iswlower(0xE9));
  CHECK(wcwidth(0x65E5) == 2 && wcwidth('a') == 1);
  CHECK(wcswidth(L"日本語", 3) == 6);
  CHECK(wcscmp(L"é", L"e") > 0);
  CHECK(strlen("日本語") == 9 && wcslen(L"日本語") == 3);
  wchar_t wl[16];
  swprintf(wl, 16, L"%ls-%d", L"日本", 7);
  CHECK(wcscmp(wl, L"日本-7") == 0);
  char buf[64];
  snprintf(buf, sizeof buf, "%ls|%lc", L"é日", (wint_t)0x1F600);
  CHECK(strcmp(buf, "é日|😀") == 0);
  CHECK(strncmp("日本", "日本語", 6) == 0);
  CHECK(strcoll("a", "b") < 0);
  // ASCII-only functions must leave bytes >= 0x80 alone
  CHECK(toupper(0xE9) == 0xE9 && !isalpha(0xE9));
  printf(failures ? "FAILED\n" : "ok\n");
  return failures != 0;
}
