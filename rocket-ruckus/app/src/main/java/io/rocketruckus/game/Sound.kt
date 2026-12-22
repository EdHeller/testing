package io.rocketruckus.game

import android.content.Context
import android.media.AudioAttributes
import android.media.SoundPool
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.concurrent.thread
import kotlin.math.PI
import kotlin.math.exp
import kotlin.math.sin
import kotlin.random.Random

/** Sound effects, synthesised on first use so the app ships no audio files. */
class Sound(context: Context) {
    enum class Clip { LAUNCH, BOOM, WOOD, STONE, GLASS, KILL, VORTEX, TICK, WIN, LOSE }

    @Volatile var on = true
    private val pool = SoundPool.Builder().setMaxStreams(10).setAudioAttributes(
        AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_GAME)
            .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()).build()
    private val ids = IntArray(Clip.entries.size)
    private val lastAt = LongArray(Clip.entries.size)

    init {
        val dir = context.applicationContext.cacheDir
        thread(name = "sound", isDaemon = true) {
            for (clip in Clip.entries) {
                val file = File(dir, "fx1_${clip.name}.wav")
                try {
                    file.writeBytes(wav(render(clip)))
                    ids[clip.ordinal] = pool.load(file.path, 1)
                } catch (_: java.io.IOException) {
                    // No space for the cache: play on without this sound.
                }
            }
        }
    }

    fun play(clip: Clip, volume: Float = 1f, rate: Float = 1f) {
        val now = System.nanoTime() / 1_000_000
        // Many pieces break at once; do not stack identical sounds.
        if (!on || ids[clip.ordinal] == 0 || now - lastAt[clip.ordinal] < 45) return
        lastAt[clip.ordinal] = now
        val v = volume.coerceIn(0f, 1f)
        pool.play(ids[clip.ordinal], v, v, 1, 0, rate.coerceIn(0.5f, 2f))
    }

    fun release() = pool.release()

    private fun render(clip: Clip): FloatArray {
        val r = Random(clip.ordinal)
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
        return when (clip) {
            Clip.LAUNCH -> make(0.35f) { t -> rumble(0.35f) * 1.6f * exp(-9 * t) + sweep(420 - 700 * t) * 0.3f * exp(-12 * t) }
            Clip.BOOM -> make(0.9f) { t -> rumble(0.12f) * 3.2f * exp(-5 * t) + sweep(40 + 90 * exp(-12 * t)) * 0.9f * exp(-5.5f * t) }
            Clip.WOOD -> make(0.18f) { t -> rumble(0.5f) * 1.2f * exp(-32 * t) + tone(230f, t) * 0.5f * exp(-30 * t) }
            Clip.STONE -> make(0.28f) { t -> rumble(0.2f) * 2.4f * exp(-18 * t) + tone(95f, t) * 0.5f * exp(-20 * t) }
            Clip.GLASS -> make(0.4f) { t ->
                (tone(2450f, t) + tone(3370f, t) + tone(4810f, t)) * 0.16f * exp(-13 * t) + (r.nextFloat() - 0.5f) * 0.7f * exp(-40 * t)
            }
            Clip.KILL -> make(0.22f) { t -> sweep(760 - 2400 * t) * 0.6f * exp(-9 * t) }
            Clip.VORTEX -> make(1.2f) { t -> (sweep(70 + 160 * t * t) * 0.5f + rumble(0.06f)) * minOf(1f, t * 5) * minOf(1f, (1.2f - t) * 8) }
            Clip.TICK -> make(0.06f) { t -> tone(900f, t) * 0.4f * exp(-60 * t) }
            Clip.WIN -> make(0.9f) { t ->
                val notes = floatArrayOf(523f, 659f, 784f, 1047f)
                notes.withIndex().sumOf { (i, hz) ->
                    val s = t - i * 0.11f
                    if (s < 0) 0.0 else (tone(hz, s) * 0.32f * exp(-5 * s)).toDouble()
                }.toFloat()
            }
            Clip.LOSE -> make(0.7f) { t ->
                val s = if (t < 0.25f) t else t - 0.25f
                tone(if (t < 0.25f) 294f else 208f, s) * 0.45f * exp(-5 * s)
            }
        }
    }

    private fun wav(samples: FloatArray): ByteArray {
        val size = samples.size * 2
        val b = ByteBuffer.allocate(44 + size).order(ByteOrder.LITTLE_ENDIAN)
        b.put("RIFF".toByteArray()).putInt(36 + size).put("WAVEfmt ".toByteArray()).putInt(16)
        b.putShort(1).putShort(1).putInt(RATE).putInt(RATE * 2).putShort(2).putShort(16)
        b.put("data".toByteArray()).putInt(size)
        for (s in samples) b.putShort((s.coerceIn(-1f, 1f) * 32000).toInt().toShort())
        return b.array()
    }

    private companion object { const val RATE = 22050 }
}
