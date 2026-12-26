package io.rocketruckus.game

import kotlin.math.PI
import kotlin.math.exp
import kotlin.math.sin
import kotlin.random.Random

/** Sound effects, made in code so the app ships no audio files. */
enum class Clip {
    LAUNCH, BOOM, WOOD, STONE, GLASS, KILL, VORTEX, TICK, WIN, LOSE;

    /** Samples from -1 to 1, though loud parts may go over. */
    fun render(): FloatArray {
        val r = Random(ordinal)
        fun make(seconds: Float, f: (Float) -> Float) = FloatArray((RATE * seconds).toInt()) { f(it / RATE.toFloat()) }
        fun tone(hz: Float, t: Float) = sin(2 * PI * hz * t).toFloat()
        var low = 0f
        fun rumble(k: Float): Float {
            low += (r.nextFloat() * 2 - 1 - low) * k
            return low
        }
        var phase = 0.0
        fun sweep(hz: Float): Float {
            phase += 2 * PI * hz / RATE
            return sin(phase).toFloat()
        }
        return when (this) {
            LAUNCH -> make(0.35f) { t -> rumble(0.35f) * 1.6f * exp(-9 * t) + sweep(420 - 700 * t) * 0.3f * exp(-12 * t) }
            BOOM -> make(0.9f) { t -> rumble(0.12f) * 3.2f * exp(-5 * t) + sweep(40 + 90 * exp(-12 * t)) * 0.9f * exp(-5.5f * t) }
            WOOD -> make(0.18f) { t -> rumble(0.5f) * 1.2f * exp(-32 * t) + tone(230f, t) * 0.5f * exp(-30 * t) }
            STONE -> make(0.28f) { t -> rumble(0.2f) * 2.4f * exp(-18 * t) + tone(95f, t) * 0.5f * exp(-20 * t) }
            GLASS -> make(0.4f) { t ->
                (tone(2450f, t) + tone(3370f, t) + tone(4810f, t)) * 0.16f * exp(-13 * t) + (r.nextFloat() - 0.5f) * 0.7f * exp(-40 * t)
            }
            KILL -> make(0.22f) { t -> sweep(760 - 2400 * t) * 0.6f * exp(-9 * t) }
            VORTEX -> make(1.2f) { t -> (sweep(70 + 160 * t * t) * 0.5f + rumble(0.06f)) * minOf(1f, t * 5) * minOf(1f, (1.2f - t) * 8) }
            TICK -> make(0.06f) { t -> tone(900f, t) * 0.4f * exp(-60 * t) }
            WIN -> make(0.9f) { t ->
                val notes = floatArrayOf(523f, 659f, 784f, 1047f)
                notes.withIndex().sumOf { (i, hz) ->
                    val s = t - i * 0.11f
                    if (s < 0) 0.0 else (tone(hz, s) * 0.32f * exp(-5 * s)).toDouble()
                }.toFloat()
            }
            LOSE -> make(0.7f) { t ->
                val s = if (t < 0.25f) t else t - 0.25f
                tone(if (t < 0.25f) 294f else 208f, s) * 0.45f * exp(-5 * s)
            }
        }
    }

    companion object { const val RATE = 22050 }
}
