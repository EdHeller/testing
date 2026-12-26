package io.rocketruckus.game

import java.util.Random

class Shot(val weapon: Weapon, val angle: Float, val power: Float) {
    override fun toString() = "${weapon.name[0]} %.4f %.4f".format(java.util.Locale.ROOT, angle, power)

    companion object {
        fun parse(s: String): Shot {
            val (w, a, p) = s.trim().split(" ")
            return Shot(Weapon.entries.first { it.name[0] == w[0] }, a.toFloat(), p.toFloat())
        }
    }
}

/** A bot that plays levels, to prove they can be won. */
object Scout {
    /** Plays [shots] in order, waiting for the dust to settle after each. */
    fun play(level: Level, shots: List<Shot>, mods: Mods = Mods(), edges: Edges? = EDGES): Sim {
        val sim = Sim(level, mods, edges)
        repeat(20) { sim.step() }
        for (s in shots) {
            if (sim.status != Status.PLAYING || !sim.fire(s.weapon, s.angle, s.power)) break
            for (t in 0 until 270) {
                sim.step()
                if (sim.status != Status.PLAYING || t > 30 && sim.calm) break
            }
        }
        return sim
    }

    /** Collapses are chaotic, so shots are rounded before use, not when saved: a recorded win then replays exactly. */
    fun rounded(v: Float) = Math.round(v * 1000) / 1000f

    fun randomShot(r: Random, from: List<Weapon>, level: Level): Shot {
        // From up high it makes sense to aim down as well.
        val low = if (level.map.trim().startsWith("P")) -0.8f else -0.3f
        return Shot(from[r.nextInt(from.size)], rounded(low + r.nextFloat() * (1.45f - low)), rounded(0.25f + 0.75f * r.nextFloat()))
    }

    /** One greedy try: before each shot, imagine [options] random ones and take the best. Null if it runs out of shots. */
    fun attempt(level: Level, random: Random, options: Int = 14, mods: Mods = Mods(), stop: () -> Boolean = { false }): List<Shot>? {
        val shots = ArrayList<Shot>()
        val ammo = Sim(level, mods).ammo
        while (ammo.values.sum() > 0) {
            var best: Shot? = null
            var fewest = Int.MAX_VALUE
            for (i in 0 until options) {
                if (stop()) return null
                val s = randomShot(random, ammo.filterValues { it > 0 }.keys.toList(), level)
                val left = play(level, shots + s, mods).enemiesLeft
                if (left < fewest) {
                    fewest = left
                    best = s
                }
                if (left == 0) break
            }
            shots += best!!
            ammo[best.weapon] = ammo.getValue(best.weapon) - 1
            if (fewest == 0) return shots
        }
        return null
    }

    /** True if the level stands still, with everyone alive, until someone shoots. */
    fun stable(level: Level, ticks: Int = 420): Boolean {
        val sim = Sim(level)
        val enemies = sim.enemiesLeft
        val count = sim.things.size
        repeat(ticks) {
            sim.step()
            if (sim.enemiesLeft != enemies || sim.things.size != count) return false
        }
        return sim.calm
    }
}
