/* Between the Java side and the engine. */
#include "../../core/host.h"
#include <jni.h>
#include <android/bitmap.h>
#define F(t, n) JNIEXPORT t JNICALL Java_org_rocketslime_port_Engine_##n
F(jstring, open)(JNIEnv *e, jclass c, jstring rom, jstring save) {
    const char *r = (*e)->GetStringUTFChars(e, rom, 0), *s = (*e)->GetStringUTFChars(e, save, 0), *w = h_open(r, s);
    (*e)->ReleaseStringUTFChars(e, rom, r); (*e)->ReleaseStringUTFChars(e, save, s); return w ? (*e)->NewStringUTF(e, w) : 0;
}
/* one frame; fills the sound array (left, right, ...) and gives back how many numbers it holds */
F(jint, frame)(JNIEnv *e, jclass c, jint keys, jboolean touch, jint x, jint y, jboolean draw, jshortArray sound) {
    h_frame((uint32_t)keys, touch, x, y, draw); int n; const int16_t *s = h_sound(&n); n *= 2; int m = (*e)->GetArrayLength(e, sound); if (n > m) n = m;
    (*e)->SetShortArrayRegion(e, sound, 0, n, s); return n;
}
F(void, picture)(JNIEnv *e, jclass c, jobject bmp) {
    AndroidBitmapInfo i; void *p; if (AndroidBitmap_getInfo(e, bmp, &i) || i.width != 256 || i.height != 384 || i.format != ANDROID_BITMAP_FORMAT_RGBA_8888 || AndroidBitmap_lockPixels(e, bmp, &p)) return;
    const uint32_t *s = h_picture();
    for (int y = 0; y < 384; y++) { uint32_t *d = (uint32_t *)((char *)p + (size_t)y * i.stride); for (int x = 0; x < 256; x++, s++) d[x] = 0xFF000000u | (*s & 0xFF00) | *s >> 16 | (*s & 0xFF) << 16; }
    AndroidBitmap_unlockPixels(e, bmp);
}
F(void, flush)(JNIEnv *e, jclass c) { h_flush(); }
F(jboolean, store)(JNIEnv *e, jclass c, jstring f) { const char *s = (*e)->GetStringUTFChars(e, f, 0); jboolean r = (jboolean)h_store(s); (*e)->ReleaseStringUTFChars(e, f, s); return r; }
F(jboolean, load)(JNIEnv *e, jclass c, jstring f) { const char *s = (*e)->GetStringUTFChars(e, f, 0); jboolean r = (jboolean)h_load(s); (*e)->ReleaseStringUTFChars(e, f, s); return r; }
