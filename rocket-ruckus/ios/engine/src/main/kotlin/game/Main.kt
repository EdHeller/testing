package io.rocketruckus.game

/** The page and its worker both start here. With arguments, replays recorded wins instead; see test/engine.js. */
fun main(args: Array<String>) = when {
    args.isNotEmpty() -> replay(args)
    Js.inWorker() -> StageBuilder.serve()
    else -> MainActivity().launch()
}

private fun replay(wins: Array<String>) {
    val failed = wins.mapNotNull { line ->
        val level = Levels.stored[line.substringBefore('|').toInt()]
        val left = Scout.play(level, line.substringAfter('|').split(";").map(Shot::parse)).enemiesLeft
        if (left > 0) "${level.name}: $left left" else null
    }
    Js.report("replayed ${wins.size}, failed ${failed.size}. ${failed.joinToString()}")
}
