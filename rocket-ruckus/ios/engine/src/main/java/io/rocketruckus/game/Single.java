package io.rocketruckus.game;

import org.teavm.jso.JSBody;

/** Rounds to 32 bits. The build adds a call to this after every float calculation; see build.gradle.kts. */
public final class Single {
    private Single() {}

    @JSBody(params = "x", script = "return Math.fround(x);")
    public static native float of(float x);
}
