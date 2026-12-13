#pragma once
// Stand-in for the few Emscripten calls that only matter in a browser page; they do nothing here.
#define MAIN_THREAD_EM_ASM(...)
#define EM_ASM(...)
#define EM_ASM_INT(...) 0
#define EM_ASM_PTR(...) ((void*)0)
#define EMSCRIPTEN_KEEPALIVE
