/* enough of SDL's configuration to use its headers with any compiler */
#ifndef SDL_config_h_
#define SDL_config_h_
#include "SDL_platform.h"
#include <stdint.h>
#include <stddef.h>
#define HAVE_STDINT_H 1
#define HAVE_STDDEF_H 1
#define HAVE_STDARG_H 1
#define HAVE_STDIO_H 1
#define HAVE_STRING_H 1
#define HAVE_LIBC 1
#define STDC_HEADERS 1
#endif
