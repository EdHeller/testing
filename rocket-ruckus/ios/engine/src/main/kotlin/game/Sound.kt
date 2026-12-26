package io.rocketruckus.game

import android.content.Context
import org.teavm.jso.JSObject

/** Plays the [Clip]s through the browser. */
class Sound(@Suppress("UNUSED_PARAMETER") context: Context) {
    var on = true
    private val buffers = arrayOfNulls<JSObject>(Clip.entries.size)
    private val lastAt = DoubleArray(Clip.entries.size)

    init {
        Js.onFirstTouch {
            // One at a time, so the game keeps moving meanwhile.
            for (clip in Clip.entries) Js.later({
                val samples = clip.render()
                for (i in samples.indices) samples[i] = samples[i].coerceIn(-1f, 1f)
                buffers[clip.ordinal] = Js.buffer(samples, Clip.RATE)
            }, 30 * clip.ordinal)
        }
    }

    fun play(clip: Clip, volume: Float = 1f, rate: Float = 1f) {
        val now = Js.now()
        val buffer = buffers[clip.ordinal]
        // Many pieces break at once; do not stack identical sounds.
        if (!on || buffer == null || now - lastAt[clip.ordinal] < 45) return
        lastAt[clip.ordinal] = now
        Js.playBuffer(buffer, volume.coerceIn(0f, 1f), rate.coerceIn(0.5f, 2f))
    }

    fun release() {}
}
