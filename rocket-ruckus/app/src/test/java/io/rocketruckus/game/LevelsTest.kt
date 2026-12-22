package io.rocketruckus.game

import java.util.Random
import org.junit.Assert.*
import org.junit.Test

private class Shot(val w: Weapon, val angle: Float, val power: Float)

private const val PARTS = 10

/** Set LEVELS=3,7 in the environment to check only those levels while tuning. */
private val only = System.getenv("LEVELS").orEmpty().split(",").mapNotNull { it.trim().toIntOrNull() }

/** Split up so the parts run in parallel. */
abstract class LevelChecks(private val part: Int) {
    private val mine = Levels.all.withIndex().filter { it.index % PARTS == part && (only.isEmpty() || it.index + 1 in only) }

    @Test fun nothingHappensUntilYouShoot() {
        for ((i, level) in mine) {
            val sim = Sim(level)
            val enemies = sim.enemiesLeft
            val count = sim.things.size
            repeat(600) { sim.step() }
            assertEquals("level ${i + 1} loses enemies by itself", enemies, sim.enemiesLeft)
            assertEquals("level ${i + 1} breaks by itself", count, sim.things.size)
        }
    }

    private fun randomShot(r: Random, from: List<Weapon>) =
        Shot(from[r.nextInt(from.size)], -0.3f + r.nextFloat() * 1.75f, 0.25f + 0.75f * r.nextFloat())

    private fun play(level: Level, shots: List<Shot>): Sim {
        val sim = Sim(level)
        repeat(20) { sim.step() }
        for (s in shots) {
            if (sim.status != Status.PLAYING) break
            sim.fire(s.w, s.angle, s.power)
            repeat(270) { if (sim.status == Status.PLAYING) sim.step() }
        }
        return sim
    }

    /** A greedy random player must be able to win inside the shot limit, and within par. */
    @Test fun everyLevelCanBeWonAtPar() {
        val problems = ArrayList<String>()
        for ((i, level) in mine) {
            val random = Random(7)
            var best = Int.MAX_VALUE
            var wins = 0
            var tries = 0
            val stop = System.nanoTime() + 30_000_000_000L
            while (System.nanoTime() < stop && tries < 40 && !(best <= level.par && tries >= 6)) {
                tries++
                val shots = ArrayList<Shot>()
                var left = Sim(level).enemiesLeft
                while (shots.size < level.shots.length && left > 0) {
                    val used = shots.groupingBy { it.w }.eachCount()
                    val ammo = Sim(level).ammo.filter { (w, n) -> n > (used[w] ?: 0) }.keys.toList()
                    val options = List(14) {
                        val s = randomShot(random, ammo)
                        s to play(level, shots + s).enemiesLeft
                    }
                    val pick = options.minBy { it.second }
                    shots += pick.first
                    left = pick.second
                }
                if (left == 0) {
                    wins++
                    best = minOf(best, shots.size)
                }
            }
            val single = (1..150).count { play(level, listOf(randomShot(random, Sim(level).ammo.keys.toList()))).enemiesLeft == 0 }
            val luck = (1..100).count {
                val order = level.shots.map { c -> Weapon.entries.first { it.name[0] == c } }
                play(level, order.map { randomShot(random, listOf(it)) }).enemiesLeft == 0
            }
            println("LEVEL ${i + 1} ${level.name}: won $wins/$tries, fewest shots ${if (wins > 0) best else "-"}, par ${level.par}, given ${level.shots.length}; random player wins $luck%, one random shot ${single * 100 / 150}%")
            // Random shooting must not be a strategy, least of all later on.
            val limit = if (i < 3) 40 else if (i < 10) 25 else 15
            if (luck > limit) problems += "level ${i + 1} too easy, random player wins $luck%"
            if (wins == 0) problems += "level ${i + 1} never won"
            else if (best > level.par) problems += "level ${i + 1} par ${level.par} but best $best"
        }
        assertTrue(problems.joinToString("; "), problems.isEmpty())
    }
}

class LevelsATest : LevelChecks(0)
class LevelsBTest : LevelChecks(1)
class LevelsCTest : LevelChecks(2)
class LevelsDTest : LevelChecks(3)
class LevelsETest : LevelChecks(4)
class LevelsFTest : LevelChecks(5)
class LevelsGTest : LevelChecks(6)
class LevelsHTest : LevelChecks(7)
class LevelsITest : LevelChecks(8)
class LevelsJTest : LevelChecks(9)

class SimTest {
    @Test fun missingEveryShotLoses() {
        val sim = Sim(Level("t", "RRR", 1, "P......E..E."))
        repeat(3) {
            assertTrue(sim.fire(Weapon.ROCKET, 3.0f, 1f))
            repeat(60) { sim.step() }
        }
        assertFalse(sim.fire(Weapon.ROCKET, 0f, 1f))
        repeat(900) { sim.step() }
        assertEquals(Status.LOST, sim.status)
        assertEquals(2, sim.enemiesLeft)
    }

    @Test fun steelStopsBlasts() {
        val sim = Sim(Level("t", "R", 1, "P...E#E....."))
        sim.fire(Weapon.ROCKET, 0f, 1f)
        repeat(200) { sim.step() }
        assertEquals(1, sim.enemiesLeft)
        assertTrue(sim.things.first { it.kind == Kind.ENEMY }.x > 6)
    }

    @Test fun mapsAreDescribedCorrectly() {
        for (l in Levels.all) {
            val s = Sim(l)
            assertTrue(l.name, s.enemiesLeft > 0 && l.par <= l.shots.length)
            assertEquals(l.name, 1, s.things.count { it.kind == Kind.PLAYER })
        }
    }
}
