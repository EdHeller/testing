package io.rocketruckus.game

import java.util.Random
import org.junit.Assert.*
import org.junit.Test

private const val PARTS = 8

/** Split up so the parts run in parallel. */
abstract class LevelChecks(private val part: Int) {
    private val mine = Levels.all.withIndex().filter { it.index % PARTS == part }

    @Test fun nothingHappensUntilYouShoot() {
        val moving = mine.filterNot { Scout.stable(it.value, 600) }.map { it.index + 1 }
        assertTrue("levels that fall apart by themselves: $moving", moving.isEmpty())
    }

    /** Take five minutes to think, and everyone must still be standing. */
    @Test fun nothingFallsWhileYouThink() {
        val fell = mine.filterNot { Scout.stable(it.value, 18_000) }.map { it.index + 1 }
        assertTrue("levels that fall over in the end: $fell", fell.isEmpty())
    }

    /** Each level has a winning set of shots on record, within its three-star target. */
    @Test fun everyLevelCanBeWonAtPar() {
        val problems = ArrayList<String>()
        for ((i, level) in mine) {
            val shots = Solutions.all[level.id]
            if (shots == null) problems += "level ${i + 1} has no solution"
            else if (shots.size > level.par) problems += "level ${i + 1} par ${level.par}, solution ${shots.size}"
            else if (Scout.play(level, shots).enemiesLeft > 0) problems += "level ${i + 1} solution fails"
        }
        assertTrue(problems.joinToString("; "), problems.isEmpty())
    }

    /** The recorded wins must also work on other screens, where the edges are elsewhere, and on the iPhone, without edges. */
    @Test fun winsWorkOnEveryScreen() {
        val problems = mine.flatMap { (i, level) -> Solutions.failures(level, Solutions.all.getValue(level.id)).map { "level ${i + 1} on $it" } }
        assertTrue("$problems", problems.isEmpty())
    }

    /** Random shooting may work on the gentle first levels, but not later on. */
    @Test fun luckIsNotEnough() {
        val problems = ArrayList<String>()
        for ((i, level) in mine) {
            val r = Random(i.toLong())
            val order = level.shots.map { c -> Weapon.entries.first { it.name[0] == c } }
            val luck = (1..50).count { Scout.play(level, order.map { Scout.randomShot(r, listOf(it), level) }).enemiesLeft == 0 } * 2
            println("LUCK ${i + 1} $luck")
            if (luck > if (i < 40) 90 else if (i < 100) 55 else if (i < 140) 40 else 28) problems += "level ${i + 1}: $luck%"
        }
        assertTrue("too easy: $problems", problems.isEmpty())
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

/** The campaign must start gently and get harder from there. */
class OrderTest {
    private val ratings = javaClass.getResource("/ratings.txt")!!.readText().trim().lines()
        .associate { it.substringBefore('|').toInt() to it.substringAfter('|').toInt() }

    @Test fun everyLevelAppearsOnce() = assertEquals(Levels.stored.indices.toList(), LevelOrder.ids.sorted())

    /** Saved stars are tied to ids, so the first hundred levels must keep theirs. */
    @Test fun oldLevelsKeepTheirIds() {
        assertEquals("First Blast", Levels.stored[0].name)
        assertEquals("Grand Finale", Levels.stored[19].name)
        assertEquals(-1968485209, Levels.stored.take(100).joinToString { it.name }.hashCode())
    }

    @Test fun getsHarder() {
        val blocks = Levels.all.chunked(25).filter { it.size == 25 }.map { b -> b.map { ratings.getValue(it.id) }.average() }
        println("CLUMSY win rate by 25 levels: ${blocks.map { it.toInt() }}")
        for ((a, b) in blocks.zipWithNext()) assertTrue("$blocks", b <= a + 1)
        assertTrue("$blocks", blocks.first() >= 80 && blocks.last() <= 30)
    }

    /** Plays the opening again with other random numbers than the rating used. */
    @Test fun openingIsEasyForAClumsyPlayer() {
        val rates = Levels.all.take(20).map { l -> val r = Random(l.id * 31L + 5); (1..20).count { Scout.attempt(l, r, 3) != null } * 5 }
        println("OPENING $rates")
        assertTrue("$rates", rates.all { it >= 60 } && rates.average() >= 80)
    }

    @Test fun newThingsArriveOneByOne() {
        val all = Levels.all
        fun first(test: (Level) -> Boolean) = all.indexOfFirst(test)
        val arrivals = listOf(first { 'Q' in it.map }, first { 'G' in it.shots }, first { 'F' in it.map }, first { 'C' in it.shots }, first { 'A' in it.map }, first { 'V' in it.shots })
        println("ARRIVALS ${arrivals.map { it + 1 }}")
        val gaps = arrivals.sorted().zipWithNext { a, b -> b - a }
        assertTrue("$arrivals", arrivals.min() >= 10 && gaps.min() >= 3)
        assertEquals("every tip is shown once", 9, all.count { it.help != 0 })
        assertEquals(R.string.aim_help, all[0].help)
    }
}

class SimTest {
    private fun shoot(map: String, mods: Mods = Mods(), angle: Float = 0f, power: Float = 1f, shots: String = "R"): Sim {
        val sim = Sim(Level("t", shots, 1, map), mods)
        assertTrue(sim.fire(Weapon.entries.first { it.name[0] == shots[0] }, angle, power))
        repeat(260) { sim.step() }
        return sim
    }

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

    @Test fun shotsBounceOffTheScreenEdges() {
        val screen = Edges(-0.1f, 12.1f, 13.5f)
        for (weapon in Weapon.entries) for (angle in listOf(0.5f, 1.2f, 1.5f, 1.7f, 2.6f)) {
            val sim = Sim(Level("t", "${weapon.name[0]}", 1, "............\n............\n............\nP....#E#...."), Mods(speed = 1.4f), screen)
            assertTrue(sim.fire(weapon, angle, 1f))
            var bounced = false
            while (true) {
                sim.step()
                val shot = sim.things.firstOrNull { it.kind == Kind.SHOT } ?: break
                bounced = bounced || sim.events.any { it.cue == Cue.BOUNCE && (it.x < 0.1f || it.x > 11.9f || it.y > 13.3f) }
                assertTrue("$weapon $angle left the screen at ${shot.x} ${shot.y}", shot.x in -0.11f..12.11f && shot.y < 13.51f)
            }
            assertTrue("$weapon $angle", bounced)
        }
    }

    /** A wall in front, and the shot comes back from the right edge to hit the enemy behind it. */
    @Test fun aBounceCanWin() {
        val map = "....#.......\n....#.......\n....#.......\nP...#.....E."
        val wins = (0..140).count { Sim(Level("t", "R", 1, map), Mods(), Edges(-0.1f, 12.1f, 13.5f)).run {
            fire(Weapon.ROCKET, it / 100f, 1f)
            var edge = false
            repeat(260) { step(); edge = edge || events.any { e -> e.cue == Cue.BOUNCE && e.x > 11.9f } }
            edge && enemiesLeft == 0
        } }
        assertTrue("$wins", wins > 0)
    }

    @Test fun steelStopsBlastsUnlessYouOwnSteelBreaker() {
        assertEquals(1, shoot("P....#E.....", Mods(blast = 1.5f)).enemiesLeft)
        assertEquals(0, shoot("P....#E.....", Mods(blast = 1.5f, pierce = true)).enemiesLeft)
    }

    @Test fun chainReactionSpreads() {
        val row = "P...EEEEEEE."
        assertTrue(shoot(row).enemiesLeft > shoot(row, Mods(chain = 2)).enemiesLeft)
    }

    @Test fun shrapnelAddsBomblets() {
        val sim = Sim(Level("t", "R", 1, "P....E.....E"), Mods(shrapnel = 3))
        sim.fire(Weapon.ROCKET, 0f, 1f)
        var most = 0
        repeat(120) { sim.step(); most = maxOf(most, sim.things.count { it.kind == Kind.BOMBLET }) }
        assertEquals(3, most)
    }

    @Test fun brutesNeedACloseHit() {
        // The rocket bursts on a crate, a little short of the enemy.
        assertEquals(0, shoot("P...WE......", Mods(blast = 1.3f)).enemiesLeft)
        assertEquals(1, shoot("P...WA......", Mods(blast = 1.3f)).enemiesLeft)
        assertEquals(0, shoot("P....A......").enemiesLeft)
    }

    @Test fun floatersHangStillAndPop() {
        val map = "......F.....\n............\n............\nP..........."
        assertTrue(Scout.stable(Level("t", "R", 1, map)))
        val r = Random(1)
        assertNotNull((1..5).firstNotNullOfOrNull { Scout.attempt(Level("t", "RR", 1, map), r, 30) })
    }

    @Test fun mapsAreDescribedCorrectly() {
        assertEquals(Levels.all.size, Levels.all.map { it.name }.toSet().size)
        assertEquals(Levels.all.size, Levels.all.map { it.map.trimIndent().trim() }.toSet().size)
        for (l in Levels.all) {
            val s = Sim(l)
            assertTrue(l.name, s.enemiesLeft > 0 && l.par in 1..l.shots.length)
            assertEquals(l.name, 1, s.things.count { it.kind == Kind.PLAYER })
        }
    }
}

class RopeTest {
    /** Swings and knocks hanging balls about for minutes; the physics library must not run out of pooled objects. */
    @Test fun ropesNeverWearOut() {
        for (level in Levels.all.filter { "Q" in it.map }.take(6)) {
            val sim = Sim(Level("t", "R".repeat(60), 1, level.map))
            val r = Random(3)
            repeat(60) {
                sim.fire(Weapon.ROCKET, r.nextFloat() * 1.4f, r.nextFloat())
                repeat(120) { sim.step() }
            }
        }
    }
}

class UpgradeTest {
    @Test fun kitSurvivesSaving() {
        var kit = Kit()
        for (u in Upgrade.entries) repeat(1 + u.ordinal % 3) { kit += u }
        val copy = Kit.load(kit.save())
        for (u in Upgrade.entries) assertEquals(kit[u], copy[u])
        for (bad in listOf(null, "", "junk", "BLAST:x", "NOPE:3", ":")) assertEquals("", Kit.load(bad).save())
    }

    @Test fun plainKitChangesNothing() = assertEquals(Mods(), Kit().mods)
}

class GeneratorTest {
    @Test fun alwaysMakesValidMaps() {
        for (tier in 0..14) for (seed in 1L..150L) {
            val level = Generator.level(seed, tier, "g", "RRR")
            val sim = Sim(level) // throws on a malformed map
            assertEquals(level.map, 1, level.map.count { it == 'P' })
            assertEquals(level.map, Generator.enemies(level.map), sim.enemiesLeft)
            assertEquals(level.map, Generator.level(seed, tier, "g", "RRR").map)
        }
    }

    @Test fun neverWinsOnItsOwnAfterFiltering() {
        val rates = (0..12 step 3).map { tier -> tier to (1L..40L).count { Scout.stable(Generator.level(it, tier, "g", "RRR")) } * 100 / 40 }
        println("STABLE by tier: $rates")
        assertTrue(rates.all { it.second > 25 })
    }
}
