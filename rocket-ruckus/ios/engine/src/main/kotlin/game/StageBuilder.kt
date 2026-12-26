package io.rocketruckus.game

import android.app.Activity

/** Builds stages in a web worker, one at a time. */
class StageBuilder(@Suppress("UNUSED_PARAMETER") activity: Activity) {
    private var job = 0

    fun build(seed: Long, stage: Int, kit: Kit, done: (map: String) -> Unit) {
        val mine = ++job
        Js.askWorker("$seed|$stage|${kit.save()}", { map -> if (job == mine) done(map) }) {
            // No workers here: build on the spot, and give up early so the screen does not freeze for long.
            Js.later({ if (job == mine) done(Run.build(seed, stage, kit, 1500)!!) }, 50)
        }
    }

    fun cancel() { job++; Js.stopWorker() }
    fun close() = cancel()

    companion object {
        /** The worker's side. */
        fun serve() = Js.onRequest { request ->
            val (seed, stage, kit) = request.split("|")
            Js.answer(Run.build(seed.toLong(), stage.toInt(), Kit.load(kit))!!)
        }
    }
}
