package io.rocketruckus.game

import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/** JBox2D keeps scratch data in static fields, so only one world may step at a time. Fair, so the screen never starves. */
private val lock = ReentrantLock(true)

/** The iPhone version has its own copy of this file, without threads. */
fun oneAtATime(step: () -> Unit) = lock.withLock(step)
