#include <stdio.h>
#include <string.h>
#include "libavutil/md5.h"
#include "libavutil/adler32.h"
#include "libavutil/base64.h"
#include "libavutil/mem.h"
int main(void){
  const char *s="The quick brown fox jumps over the lazy dog";
  uint8_t h[16]; av_md5_sum(h,(const uint8_t*)s,strlen(s));
  for(int i=0;i<16;i++)printf("%02x",h[i]); printf("\n");
  printf("adler32 %08lx\n",(unsigned long)av_adler32_update(1,(const uint8_t*)s,strlen(s)));
  char b[64]; av_base64_encode(b,sizeof b,(const uint8_t*)s,strlen(s)); printf("%s\n",b);
  void *p=av_malloc(100); printf("malloc %s\n",p?"ok":"fail"); av_free(p);
  return 0;
}
