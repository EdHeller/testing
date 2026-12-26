package io.rocketruckus.game

/**
 * The screen edges that shots bounce off on this platform, as the bot sees them: a small phone's.
 * The game itself uses the real screen, see GameView. The iPhone version has its own copy of this file, without edges.
 */
val EDGES: Edges? = Edges(-0.1f, 12.1f, 13.5f)
