package io.rocketruckus.game

import java.util.Random
import org.junit.Assert.*
import org.junit.Test

class RunTest {
    private fun cheapest(r: Run) = r.offers.indices.filter { r.offers[it] != null }.minByOrNull { r.offers[it]!!.runPrice(r.kit[r.offers[it]!!]) }

    @Test fun shopRules() {
        for (seed in 1L..200L) {
            val run = Run(seed)
            val random = Random(seed)
            repeat(30) {
                assertTrue(run.offers.filterNotNull().let { it.size == it.toSet().size })
                val before = run.scrap
                val slot = random.nextInt(4)
                val u = run.offers.getOrNull(slot)
                val price = u?.runPrice(run.kit[u])
                if (run.buy(slot)) {
                    assertEquals(before - price!!, run.scrap)
                    assertNull(run.offers[slot])
                    assertFalse("sold twice", run.buy(slot))
                } else assertEquals(before, run.scrap)
                if (random.nextInt(4) == 0) run.reroll()
                assertTrue(run.scrap >= 0)
                for (x in Upgrade.entries) assertTrue(run.kit[x] <= x.max)
                val copy = Run.load(run.save())!!
                assertEquals(run.save(), copy.save())
                run.win(3, 1)
            }
        }
    }

    @Test fun threeLossesEndIt() {
        val run = Run(5)
        repeat(3) { assertFalse(run.over); run.lose() }
        assertTrue(run.over)
        assertNull(Run.load(run.save()))
        for (bad in listOf(null, "", "1|2", "a|b|c|d|e|f|g|h|i")) assertNull(Run.load(bad))
    }

    @Test fun slowPhonesGetAKnownLevel() {
        for (stage in 1..40) {
            val map = Run.build(9, stage, Kit(), patience = 0)!!
            assertTrue(Levels.all.any { it.map.trimIndent().trim() == map && it.shots in Run.SHOTS })
        }
        assertNull(Run.build(9, 1, Kit()) { true })
    }

    /** The first shop must always sell something you can afford. */
    @Test fun firstShopIsUseful() {
        for (seed in 1L..2000L) Run(seed).let { r -> assertTrue("seed $seed", r.offers.filterNotNull().any { it.runPrice(0) <= r.scrap }) }
    }
}

/** Whole runs, played by the bot, buying as it goes. Split so they run in parallel. */
abstract class RunPlaythrough(private val seeds: LongRange) {
    @Test fun stagesCanBeBuiltAndBeaten() {
        for (seed in seeds) {
            val run = Run(seed)
            val random = Random(seed)
            val log = StringBuilder()
            var slowest = 0L
            while (run.stage <= 12) {
                while (true) {
                    val slot = run.offers.indices.filter { run.offers[it] != null }
                        .minByOrNull { run.offers[it]!!.runPrice(run.kit[run.offers[it]!!]) } ?: break
                    if (!run.buy(slot)) break
                }
                run.leaveShop()
                val t = System.nanoTime()
                val map = Run.build(seed, run.stage, run.kit, 60_000)!!
                slowest = maxOf(slowest, (System.nanoTime() - t) / 1_000_000)
                val level = Level("", Run.SHOTS + run.kit.shots, 1, map)
                assertTrue("seed $seed stage ${run.stage} moves by itself", Scout.stable(level, 300))
                val win = (1..40).firstNotNullOfOrNull { Scout.attempt(level, random, 12, run.kit.mods) }
                assertNotNull("seed $seed stage ${run.stage} cannot be won:\n$map", win)
                val shotsLeft = level.shots.length - win!!.size
                val gain = run.win(Generator.enemies(map), shotsLeft)
                log.append(" ${Generator.enemies(map)}e+$gain")
            }
            println("RUN $seed scrap ${run.scrap} slowest build ${slowest}ms kit ${run.kit.save()}:$log")
        }
    }
}

class RunATest : RunPlaythrough(1L..3L)
class RunBTest : RunPlaythrough(4L..6L)
class RunCTest : RunPlaythrough(7L..9L)

/** Plays runs with bots of different skill. A run should end sooner or later, and skill should matter. */
abstract class RunDifficulty(private val skill: Int) {
    protected fun averageCleared(): Double {
        val cleared = (1L..5L).map { seed ->
            val run = Run(seed + 50)
            val random = Random(seed)
            while (!run.over && run.stage <= 25) {
                run.offers.indices.shuffled(random).forEach { run.buy(it) }
                run.leaveShop()
                val map = Run.build(run.seed, run.stage, run.kit, 60_000)!!
                val level = Level("", Run.SHOTS + run.kit.shots, 1, map)
                while (!run.over) {
                    val win = Scout.attempt(level, random, skill, run.kit.mods)
                    if (win != null) { run.win(Generator.enemies(map), level.shots.length - win.size); break }
                    run.lose()
                }
            }
            run.cleared
        }
        println("SKILL $skill cleared $cleared")
        return cleared.average()
    }
}

class CasualRunTest : RunDifficulty(2) {
    @Test fun casualPlayersGetSomewhereButNotForever() = averageCleared().let { assertTrue("$it", it in 1.5..14.0) }
}

class SkilledRunTest : RunDifficulty(6) {
    @Test fun skilledPlayersGetFurther() = averageCleared().let { assertTrue("$it", it > 4) }
}
