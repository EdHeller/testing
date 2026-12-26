package io.rocketruckus.game

/** The page and its worker both start here. With arguments, replays recorded wins instead; see test/engine.js. */
fun main(args: Array<String>) = when {
    args.isNotEmpty() -> replay(args)
    Js.inWorker() -> StageBuilder.serve()
    else -> MainActivity().launch()
}

private fun replay(wins: Array<String>) {
    for (line in wins) {
        val level = Levels.stored[line.substringBefore('|').toInt()]
        val left = Scout.play(level, line.substringAfter('|').split(";").map(Shot::parse)).enemiesLeft
        if (left > 0) println("FAILED ${level.name}: $left left")
    }
    println("replayed ${wins.size}")
}
