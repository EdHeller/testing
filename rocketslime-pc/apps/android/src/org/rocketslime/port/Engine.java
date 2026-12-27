package org.rocketslime.port;

import android.graphics.Bitmap;

/** The C engine. It keeps one machine; only one thread may be inside at a time (GameLoop's lock). */
final class Engine {
    static final int A = 1, B = 2, SELECT = 4, START = 8, RIGHT = 16, LEFT = 32, UP = 64, DOWN = 128, R = 256, L = 512, X = 1024, Y = 2048;
    static final int RATE = 32728;

    static { System.loadLibrary("rocketslime"); }

    static native String open(String rom, String save);
    static native int frame(int keys, boolean touch, int x, int y, boolean draw, short[] sound);
    static native void picture(Bitmap b);
    static native void flush();
    static native boolean store(String file);
    static native boolean load(String file);

    private Engine() { }
}
