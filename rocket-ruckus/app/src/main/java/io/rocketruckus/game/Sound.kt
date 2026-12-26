package io.rocketruckus.game

import android.content.Context
import android.media.AudioAttributes
import android.media.SoundPool
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.concurrent.thread

/** Plays the [Clip]s. The iPhone version has its own copy of this file. */
class Sound(context: Context) {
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
                    file.writeBytes(wav(clip.render()))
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

    private fun wav(samples: FloatArray): ByteArray {
        val size = samples.size * 2
        val b = ByteBuffer.allocate(44 + size).order(ByteOrder.LITTLE_ENDIAN)
        b.put("RIFF".toByteArray()).putInt(36 + size).put("WAVEfmt ".toByteArray()).putInt(16)
        b.putShort(1).putShort(1).putInt(Clip.RATE).putInt(Clip.RATE * 2).putShort(2).putShort(16)
        b.put("data".toByteArray()).putInt(size)
        for (s in samples) b.putShort((s.coerceIn(-1f, 1f) * 32000).toInt().toShort())
        return b.array()
    }
}
