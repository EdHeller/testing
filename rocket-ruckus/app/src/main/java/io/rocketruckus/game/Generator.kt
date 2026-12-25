package io.rocketruckus.game

import java.util.Random

/**
 * Builds level maps out of modules: towers, bunkers, pits, walls, ledges and hanging balls.
 * The result always parses, but whether it can be won is for [Scout] to find out.
 *
 * Every module shares one set of storeys. Planks lie only between storeys, in thin rows.
 */
class Generator(seed: Long, private val tier: Int) {
    private val r = Random(seed * 7919 + tier)
    private val width = Sim.WIDTH

    /** Rows from the ground up. */
    private val rows = ArrayList<CharArray>()
    private val storeys = 3
    private val floor = IntArray(storeys) // first row of each storey
    private val high = IntArray(storeys) // full rows in each storey
    private val deck = IntArray(storeys) // thin row on top of each storey
    private val sky: Int // first row above the last deck

    init {
        for (s in 0 until storeys) {
            floor[s] = rows.size
            high[s] = if (r.nextInt(100) < 30) 2 else 1
            repeat(high[s]) { rows.add(blank()) }
            deck[s] = rows.size
            rows.add(blank())
        }
        sky = rows.size
        repeat(6) { rows.add(blank()) }
    }

    private fun blank() = CharArray(width) { '.' }
    private fun chance(percent: Int) = r.nextInt(100) < percent
    private fun <T> pick(vararg options: T) = options[r.nextInt(options.size)]

    fun make(name: String, shots: String): Level {
        player()
        var c = 3 + r.nextInt(3)
        while (c < width) c = module(c)
        if (tier >= 2 && chance(12 + tier * 2)) floaters()
        return Level(name, shots, shots.length, render(), 0)
    }

    private fun player() {
        if (chance(if (tier < 2) 10 else 28)) {
            val top = floor[1 + r.nextInt(2)]
            for (y in 0 until top) { rows[y][0] = '#'; rows[y][1] = '#' }
            rows[top][0] = 'P'
        } else rows[0][0] = 'P'
    }

    /** Places something at column [c] and returns the next free column. */
    private fun module(c: Int): Int {
        val room = width - c
        val roll = r.nextInt(100)
        val w = minOf(room, 3 + r.nextInt(3))
        if (room >= 3) when {
            roll < 44 -> { tower(c, w); return c + w + 1 }
            roll < 54 + tier -> { bunker(c, w); return c + w + 1 }
            roll < 62 + tier && room >= 4 && tier >= 1 -> { pit(c, minOf(room, 4 + r.nextInt(2))); return c + 5 }
            roll < 72 + tier && tier >= 1 -> { stack(c, 3); return c + 4 }
            roll < 80 + tier && tier >= 1 -> { ledge(c, w); return c + w }
        }
        if (roll > 88 && tier >= 1 && room >= 4) {
            wall(c)
            return c + 1 + r.nextInt(2)
        }
        ground(c)
        return c + 1 + r.nextInt(2)
    }

    private fun enemy() = if (tier >= 3 && chance(8 + tier * 2)) 'A' else 'E'

    private fun support(): Char {
        val roll = r.nextInt(100)
        return when {
            roll < 52 - tier * 3 -> 'I'
            roll < 62 - tier * 2 -> 'W'
            roll < 72 -> 'G'
            roll < 90 - tier -> 'S'
            else -> '#'
        }
    }

    private fun column(c: Int, storey: Int, what: Char) {
        for (y in 0 until high[storey]) rows[floor[storey] + y][c] = what
    }

    private fun tower(c: Int, w: Int) {
        val levels = 1 + r.nextInt(minOf(storeys, 2 + tier / 3))
        for (s in 0 until levels) {
            val side = support()
            val other = if (chance(75)) side else support()
            column(c, s, side)
            column(c + w - 1, s, other)
            val plank = when {
                tier >= 2 && chance(6 + tier) && side == '#' && other == '#' -> '-'
                chance(14) && s == levels - 1 -> '~'
                else -> '='
            }
            for (x in c until c + w) rows[deck[s]][x] = plank
            inside(c + 1, w - 2, s)
        }
        crown(c, w, if (levels < storeys) floor[levels] else sky)
    }

    /** Fills the gap between two supports. */
    private fun inside(c: Int, w: Int, s: Int) {
        for (x in c until c + w) {
            val roll = r.nextInt(100)
            rows[floor[s]][x] = when {
                roll < 46 -> enemy()
                roll < 56 -> 'T'
                roll < 62 -> 'W'
                else -> '.'
            }
        }
    }

    /** Puts something on the top deck. */
    private fun crown(c: Int, w: Int, y: Int) {
        when (r.nextInt(10)) {
            0, 1 -> { rows[y][c + w / 2] = pick('W', 'S'); rows[y + 1][c + w / 2] = enemy() }
            2 -> { rows[y][c + w / 2] = 'T'; rows[y][c] = enemy() }
            3, 4, 5 -> { rows[y][c] = enemy(); rows[y][c + w - 1] = enemy() }
            else -> rows[y][c + w / 2] = enemy()
        }
        if (tier >= 1 && chance(14 + tier) ) hang(c, w, y + 2)
    }

    /** An iron ball on a rope under a steel beam. */
    private fun hang(c: Int, w: Int, y: Int) {
        if (y + 2 > rows.lastIndex || y in deck || y + 1 in deck || rows[y].any { it != '.' } || (0 until width).any { rows[y + 1][it] != '.' }) return
        rows[y][c + w / 2] = 'Q'
        if (rows[y + 2].any { it != '.' }) { rows[y][c + w / 2] = '.'; return }
        for (x in c until c + w) rows[y + 2][x] = if (y + 2 in deck) '-' else '#'
    }

    private fun bunker(c: Int, w: Int) {
        val open = r.nextBoolean()
        column(if (open) c else c + w - 1, 0, pick('G', 'I', 'S'))
        column(if (open) c + w - 1 else c, 0, '#')
        for (x in c until c + w) rows[deck[0]][x] = if (chance(60)) '-' else '='
        // One deck, one material: mixed planks would need their own supports.
        val plank = if (rows[deck[0]].slice(c until c + w).count { it == '-' } * 2 > w) '-' else '='
        for (x in c until c + w) rows[deck[0]][x] = plank
        rows[floor[0]][c + 1] = enemy()
        if (w > 3) rows[floor[0]][c + 2] = pick('E', 'T', '.')
        if (chance(70)) rows[floor[1]][c + r.nextInt(w)] = enemy()
    }

    private fun pit(c: Int, w: Int) {
        column(c, 0, '#')
        column(c + w - 1, 0, '#')
        for (x in c + 1 until c + w - 1) rows[floor[0]][x] = if (chance(75)) enemy() else '.'
        rows[floor[0]][c + 1] = 'E'
    }

    private fun stack(c: Int, w: Int) {
        val stuff = if (tier >= 3 && chance(45)) 'S' else 'W'
        for (x in c until c + w) rows[floor[0]][x] = stuff
        if (high[0] == 2) {
            rows[floor[0] + 1][c + 1] = pick(stuff, 'T')
            if (chance(60)) rows[floor[0] + 1][c] = enemy()
        }
        // Boards on top, but only where the whole storey is filled in.
        if (high[0] == 1) {
            for (x in c until c + w) rows[deck[0]][x] = '='
            rows[floor[1]][c + r.nextInt(w)] = enemy()
            if (chance(50)) rows[floor[1]][c + r.nextInt(w)] = enemy()
        }
    }

    /** A steel shelf in mid-air. */
    private fun ledge(c: Int, w: Int) {
        val s = 1 + r.nextInt(2)
        for (x in c until c + w - 1) rows[deck[s - 1]][x] = '-'
        val y = floor[s]
        rows[y][c] = enemy()
        if (w > 3) rows[y][c + 2] = pick('E', 'T', 'O')
        if (chance(60)) rows[0][c + r.nextInt(w - 1)] = enemy()
    }

    private fun wall(c: Int) {
        val top = if (chance(35)) floor[2] else floor[1]
        for (y in 0 until top) rows[y][c] = '#'
    }

    private fun ground(c: Int) {
        rows[0][c] = when (r.nextInt(10)) {
            0 -> 'T'
            1 -> 'W'
            2, 3 -> '.'
            else -> enemy()
        }
    }

    private fun floaters() {
        repeat(1 + r.nextInt(2)) {
            val x = 4 + r.nextInt(width - 4)
            val y = sky + r.nextInt(2)
            // Clear air around it, so it does not start inside something.
            if ((y - 1..y + 1).all { it in rows.indices && rows[it][x] == '.' }) rows[y][x] = 'F'
        }
    }

    /** Drops unused rows and writes the map top first. */
    private fun render(): String {
        val used = rows.indices.filter { y ->
            val row = rows[y]
            if (y in deck) row.any { it in "=~-" } else y < sky || row.any { it != '.' } || (y + 1..rows.lastIndex).any { u -> rows[u].any { it != '.' } }
        }
        var top = used.last()
        while (rows[top].all { it == '.' }) top--
        return used.filter { it <= top }.reversed().joinToString("\n") { String(rows[it]) }
    }

    companion object {
        /** What a map holds, for picking and pricing stages. */
        fun enemies(map: String) = map.count { it in "EAF" }

        /** A random map with a sensible number of enemies for its tier. */
        fun level(seed: Long, tier: Int, name: String, shots: String): Level {
            val low = 2 + tier / 3
            val high = 4 + tier * 2 / 3
            var n = 0L
            while (true) {
                val level = Generator(seed * 1000 + n++, tier).make(name, shots)
                if (enemies(level.map) in low..high) return level
            }
        }
    }
}
