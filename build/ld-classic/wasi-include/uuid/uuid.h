/* uuid/uuid.h for the WebAssembly (WASI) build of the classic ld: uuid_generate_random is in port.c. */
#ifndef LD_CLASSIC_WASI_UUID_H
#define LD_CLASSIC_WASI_UUID_H
#ifdef __cplusplus
extern "C" {
#endif
typedef unsigned char uuid_t[16];
void uuid_generate_random(uuid_t out);
#ifdef __cplusplus
}
#endif
#endif
