package io.rocketruckus.game

import android.app.Activity
import java.util.concurrent.Executors

/** Builds stages in the background, one at a time. The iPhone version has its own copy of this file. */
class StageBuilder(private val activity: Activity) {
    private val thread = Executors.newSingleThreadExecutor { Thread(it, "stages").apply { priority = Thread.MIN_PRIORITY; isDaemon = true } }
    /** Raised to cancel whatever is being built. */
    @Volatile private var job = 0

    /** Calls [done] on the main thread, unless something else is started or [cancel] is called first. */
    fun build(seed: Long, stage: Int, kit: Kit, done: (map: String) -> Unit) {
        val mine = ++job
        thread.execute {
            val map = Run.build(seed, stage, kit) { job != mine } ?: return@execute
            activity.runOnUiThread { if (job == mine) done(map) }
        }
    }

    fun cancel() { job++ }

    fun close() {
        cancel()
        thread.shutdownNow()
    }
}
