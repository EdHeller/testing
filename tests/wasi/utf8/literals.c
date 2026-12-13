// UTF-8 in the source: identifiers, string and character literals of every width, comments, the file name.
#include <stdio.h>
#include <string.h>
#include <uchar.h>
#include <wchar.h>
#include "ヘッダー.h"

// コメント with emoji 😀 and a combining mark e + ́
int größe = 5;
static int failures;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); ++failures; } } while (0)

int main(void) {
  CHECK(größe == 5);
  CHECK(HEADER_VALUE == 42);
  CHECK(strlen("日本語") == 9);
  CHECK(strlen(u8"héllo") == 6);
  CHECK(sizeof(u"日本語") / sizeof(char16_t) == 4);
  CHECK(sizeof(u"😀") / sizeof(char16_t) == 3);          // a surrogate pair and the NUL
  CHECK(sizeof(U"日本語😀") / sizeof(char32_t) == 5);
  CHECK(sizeof(L"日本語😀") / sizeof(wchar_t) == 5);
  CHECK(L'é' == 0xE9 && U'日' == 0x65E5 && u'é' == 0xE9);
  CHECK(strstr(__FILE__, "リテラル") != NULL);
  CHECK(strcmp(GREETING, "héllo 日本語") == 0);
  printf(failures ? "FAILED\n" : "ok\n");
  return failures != 0;
}
