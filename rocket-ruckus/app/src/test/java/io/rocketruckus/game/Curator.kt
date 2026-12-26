package io.rocketruckus.game

import java.io.File
import java.util.Random
import org.junit.Assume.assumeTrue
import org.junit.Test

/**
 * Not a check: tools that find and rate levels for [LevelPack]. See tools/curate.sh.
 * Each part does a quarter of the work, so the parts can run in parallel.
 */
abstract class Curator(private val part: Int) {
    private class Found(val level: Level, val solution: List<Shot>)

    /** What to look for: generator [tier], possible shots, how often luck may win, and how many shots to spare. */
    private class Goal(val tier: Int, val menu: String, val shots: IntRange, val luck: IntRange, val spare: Int, val wanted: Int)

    private val goals = listOf(
        Goal(0, "R", 2..3, 25..75, 1, 5),
        Goal(1, "RRRG", 2..4, 15..60, 1, 6),
        Goal(2, "RRRG", 3..4, 8..40, 1, 5),
        Goal(3, "RRRGGC", 3..4, 4..30, 1, 5),
        Goal(4, "RRRGC", 3..4, 2..22, 1, 4),
        Goal(5, "RRRRGGCCV", 2..4, 0..16, 0, 4),
        Goal(6, "RRRRGGCCV", 2..4, 0..13, 0, 4),
        Goal(7, "RRRRGGCCV", 2..4, 0..12, 0, 4),
        Goal(8, "RRRRGGCCV", 3..4, 0..10, 0, 4),
        Goal(9, "RRRRGGCCV", 3..5, 0..10, 0, 4),
    )

    private fun luck(level: Level, r: Random, tries: Int): Int {
        val order = level.shots.map { c -> Weapon.entries.first { it.name[0] == c } }
        return (1..tries).count { Scout.play(level, order.map { Scout.randomShot(r, listOf(it), level) }).enemiesLeft == 0 } * 100 / tries
    }

    /** Whether slightly wrong aim still wins often enough. */
    private fun forgiving(level: Level, solution: List<Shot>, r: Random) = (1..16).count {
        val near = solution.map { s ->
            Shot(s.weapon, s.angle + (r.nextFloat() - 0.5f) * 0.05f, (s.power * (1 + (r.nextFloat() - 0.5f) * 0.06f)).coerceAtMost(1f))
        }
        Scout.play(level, near).enemiesLeft == 0
    } >= 5

    private fun judge(level: Level, goal: Goal, r: Random): Found? {
        if (!Scout.stable(level)) return null
        if (luck(level, r, 30) !in goal.luck) return null
        val solution = (1..3).mapNotNull { Scout.attempt(level, r) }.minByOrNull { it.size } ?: return null
        if (solution.size > level.shots.length - goal.spare) return null
        if (goal.tier >= 5 && solution.size < 2) return null
        if (!forgiving(level, solution, r)) return null
        // A second, stricter look at the few that get this far.
        if (luck(level, r, 100) !in goal.luck || !Scout.stable(level, 1200)) return null
        return if (Scout.play(level, solution).enemiesLeft == 0) Found(level, solution) else null
    }

    @Test fun curate() {
        val dir = System.getenv("CURATE")
        assumeTrue(dir != null)
        val out = File(dir, "part$part.txt").apply { writeText("") }
        val stop = System.nanoTime() + (System.getenv("CURATE_SECONDS")?.toLong() ?: 60) * 1_000_000_000L
        val base = (System.getenv("CURATE_SEED")?.toLong() ?: 5000L) * 100_000
        val found = IntArray(goals.size)
        var n = 0L
        // Round robin, so that running out of time still leaves an even mix.
        while (System.nanoTime() < stop && goals.indices.any { found[it] < goals[it].wanted }) {
            n++
            for ((g, goal) in goals.withIndex()) {
                if (found[g] >= goal.wanted) continue
                val seed = base + (n * 4 + part) * 10 + g
                val r = Random(seed)
                val count = goal.shots.first + r.nextInt(goal.shots.last - goal.shots.first + 1)
                val shots = List(count) { goal.menu[r.nextInt(goal.menu.length)] }.sortedBy { "RGCV".indexOf(it) }.joinToString("")
                val f = judge(Generator.level(seed, goal.tier, "", shots), goal, r) ?: continue
                out.appendText("${goal.tier}|$shots|${f.solution.size}|${f.solution.joinToString(";")}|${f.level.map.replace("\n", "/")}\n")
                found[g]++
            }
        }
        println("CURATED part $part: ${found.toList()} after $n rounds")
    }

    /**
     * Rates every level by how often a clumsy player wins it: one that imagines only three random shots
     * each turn and takes the best. Output: id|win percentage.
     */
    @Test fun rate() {
        val dir = System.getenv("RATE")
        assumeTrue(dir != null)
        val out = File(dir, "rated$part.txt").apply { appendText("") }
        val done = out.readLines().map { it.substringBefore('|').toInt() } // carries on after an interruption
        for (level in Levels.stored) {
            if (level.id % 4 != part || level.id in done) continue
            val r = Random(level.id + 1L)
            val wins = (1..60).count { Scout.attempt(level, r, 3) != null }
            out.appendText("${level.id}|${wins * 100 / 60}\n")
        }
    }

    /** Finds new winning shots for levels whose recorded ones no longer work. Output: id|shots. */
    @Test fun record() {
        val dir = System.getenv("RECORD")
        assumeTrue(dir != null)
        val out = File(dir, "solved$part.txt").apply { writeText("") }
        val old = Solutions.all
        for (level in Levels.stored) {
            if (level.id % 4 != part) continue
            val known = old[level.id]
            if (known != null && known.size <= level.par && Solutions.failures(level, known).isEmpty()) continue
            val r = Random(7)
            val best = generateSequence { Scout.attempt(level, r) ?: emptyList() }.take(300).firstOrNull { it.size in 1..level.par && Solutions.failures(level, it).isEmpty() }
            out.appendText("${level.id}|${best?.joinToString(";") ?: "NONE"}\n")
        }
    }
}

object Solutions {
    /** Shots bounce off the screen edges, which differ between devices, and not at all on the iPhone. */
    private val screens = mapOf(
        "small phone" to Edges(-0.1f, 12.1f, 13.5f), "tall phone" to Edges(-0.1f, 12.1f, 22f), "tablet" to Edges(-4f, 16f, 13.5f), "iPhone" to null,
    )

    /** The screens on which these shots do not win. */
    fun failures(level: Level, shots: List<Shot>) = screens.filterValues { Scout.play(level, shots, edges = it).enemiesLeft > 0 }.keys

    /** Recorded wins by level id. */
    val all: Map<Int, List<Shot>> by lazy {
        javaClass.getResource("/solutions.txt")!!.readText().trim().lines()
            .associate { l -> l.substringBefore('|').toInt() to l.substringAfter('|').split(";").map(Shot::parse) }
    }
}

class CuratorA : Curator(0)
class CuratorB : Curator(1)
class CuratorC : Curator(2)
class CuratorD : Curator(3)
