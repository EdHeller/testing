package io.rocketruckus.game

/** JavaScript runs one thing at a time anyway; stages are built in a worker with its own copy of everything. */
inline fun oneAtATime(step: () -> Unit) = step()
