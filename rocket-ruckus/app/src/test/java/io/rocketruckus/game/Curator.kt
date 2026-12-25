package io.rocketruckus.game

import java.io.File
import java.util.Random
import org.junit.Assume.assumeTrue
import org.junit.Test

/**
 * Not a check: a tool that fills [LevelPack]. See tools/curate.sh.
 * It generates candidates and keeps those that stand still, cannot be won by luck,
 * can be won by the bot, and forgive slightly imperfect aim.
 */
abstract class Curator(private val part: Int) {
    private class Found(val level: Level, val solution: List<Shot>, val luck: Int, val forgiving: Int)

    private fun forgiving(level: Level, solution: List<Shot>, r: Random) = (1..16).count {
        val near = solution.map { s ->
            Shot(s.weapon, s.angle + (r.nextFloat() - 0.5f) * 0.05f, (s.power * (1 + (r.nextFloat() - 0.5f) * 0.06f)).coerceAtMost(1f))
        }
        Scout.play(level, near).enemiesLeft == 0
    } * 100 / 16

    private fun solve(level: Level, r: Random, tries: Int): List<Shot>? =
        (1..tries).mapNotNull { Scout.attempt(level, r) }.minByOrNull { it.size }

    private fun judge(level: Level, r: Random, lucky: IntRange): Found? {
        if (!Scout.stable(level)) return null
        val order = level.shots.map { c -> Weapon.entries.first { it.name[0] == c } }
        val luck = (1..40).count { Scout.play(level, order.map { Scout.randomShot(r, listOf(it), level) }).enemiesLeft == 0 } * 100 / 40
        if (luck !in lucky) return null
        val solution = solve(level, r, 3) ?: return null
        if (solution.size < 2 && lucky.last < 25) return null
        val forgiving = forgiving(level, solution, r)
        return if (forgiving < 30) null else Found(level, solution, luck, forgiving)
    }

    private fun write(out: File, index: Int, f: Found) = out.appendText(
        listOf(index, f.level.shots, f.solution.size, f.luck, f.forgiving, f.solution.joinToString(";"), f.level.map.replace("\n", "/")).joinToString("|") + "\n")

    @Test fun curate() {
        val dir = System.getenv("CURATE")
        assumeTrue(dir != null)
        val out = File(dir, "part$part.txt").apply { writeText("") }
        val seconds = System.getenv("CURATE_SECONDS")?.toLong() ?: 60
        var seen = 0
        for (chapter in listOf(part, part + 4)) {
            val stop = System.nanoTime() + seconds * 500_000_000L
            val tier = 2 + chapter
            val lucky = if (chapter == 0) 3..22 else 0..(18 - chapter * 2)
            var seed = (1000L + chapter) * 100_000
            var found = 0
            while (found < 14 && System.nanoTime() < stop) {
                seed++
                seen++
                val r = Random(seed)
                val menu = when (chapter) { 0 -> "RRRRG"; 1 -> "RRRGGC"; 2 -> "RRRGC"; else -> "RRRRGGCCV" }
                val shots = String(CharArray(2 + r.nextInt(if (chapter < 3) 2 else 3)) { menu[r.nextInt(menu.length)] })
                val level = Generator.level(seed, tier, "", shots.toList().sortedBy { "RGCV".indexOf(it) }.joinToString(""))
                val f = judge(level, r, lucky) ?: continue
                write(out, 20 + chapter * 10, f)
                found++
            }
            println("CURATED chapter $chapter: $found from $seen")
        }
    }

    /** A second, stricter look at the candidates in CURATE. Repairs solutions, and drops what does not hold up. */
    @Test fun audit() {
        val dir = System.getenv("AUDIT")
        assumeTrue(dir != null)
        val out = File(dir, "audited$part.txt").apply { writeText("") }
        val all = File(dir).listFiles()!!.filter { it.name.startsWith("part") }.sortedBy { it.name }.flatMap { it.readLines() }
        for ((n, line) in all.withIndex()) {
            if (n % 4 != part) continue
            val f = line.split("|")
            val level = Level("", f[1], 1, f[6].replace('/', '\n'))
            val r = Random(n.toLong())
            val order = level.shots.map { c -> Weapon.entries.first { it.name[0] == c } }
            val luck = (1..100).count { Scout.play(level, order.map { Scout.randomShot(r, listOf(it), level) }).enemiesLeft == 0 }
            if (luck > (if (f[0].toInt() < 40) 22 else 13) || !Scout.stable(level, 1200)) continue
            val recorded = f[5].split(";").map(Shot::parse)
            fun near() = recorded.map { Shot(it.weapon, Scout.rounded(it.angle + (r.nextFloat() - 0.5f) * 0.05f), Scout.rounded(it.power * (1 + (r.nextFloat() - 0.5f) * 0.06f)).coerceAtMost(1f)) }
            val solution = (sequenceOf(recorded) + generateSequence { near() }.take(80)).firstOrNull { Scout.play(level, it).enemiesLeft == 0 } ?: continue
            write(out, f[0].toInt(), Found(level, solution, luck, f[4].toInt()))
        }
    }

    /** Finds winning shots for the levels already in the game that have none on record. */
    @Test fun record() {
        val dir = System.getenv("RECORD")
        assumeTrue(dir != null)
        val out = File(dir, "solved$part.txt").apply { writeText("") }
        Levels.all.take(20).forEachIndexed { i, level ->
            if (i % 4 != part) return@forEachIndexed
            val r = Random(7)
            var best: List<Shot>? = null
            for (t in 1..40) {
                val s = Scout.attempt(level, r)
                if (s != null && s.size < (best?.size ?: 99)) best = s
                if (best != null && best.size <= level.par) break
            }
            out.appendText("$i|${best?.joinToString(";")}\n")
        }
    }
}

class CuratorA : Curator(0)
class CuratorB : Curator(1)
class CuratorC : Curator(2)
class CuratorD : Curator(3)
