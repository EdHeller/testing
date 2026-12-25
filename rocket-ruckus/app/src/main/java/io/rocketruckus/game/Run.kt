package io.rocketruckus.game

import java.util.Random

/** One endless run: stages get harder, scrap buys upgrades, three failures end it. No Android code. */
class Run(val seed: Long) {
    var stage = 1
        private set
    var hearts = 3
        private set
    var scrap = START_SCRAP
        private set
    var kit = Kit()
        private set
    /** What the shop is selling. A null slot has been sold. */
    var offers: List<Upgrade?> = emptyList()
        private set
    var rerolls = 0
        private set
    /** True between stages, while the shop is open. */
    var shopping = true
        private set
    /** Map of the current stage, once it is built. */
    var map: String? = null

    val over get() = hearts <= 0
    val cleared get() = stage - 1
    val rerollPrice get() = 5 + 5 * rerolls

    init { stock() }

    fun reward(enemies: Int, shotsLeft: Int): Int =
        8 + enemies * (4 + 2 * kit[Upgrade.BOUNTY]) + shotsLeft * 3 + if (elite(stage)) 15 else 0

    fun win(enemies: Int, shotsLeft: Int): Int {
        val gain = reward(enemies, shotsLeft)
        scrap += gain
        stage++
        map = null
        rerolls = 0
        shopping = true
        stock()
        return gain
    }

    fun lose() { hearts-- }

    fun leaveShop() { shopping = false }

    fun buy(slot: Int): Boolean {
        val u = offers.getOrNull(slot) ?: return false
        val price = u.runPrice(kit[u])
        if (scrap < price) return false
        scrap -= price
        if (u == Upgrade.HEART) hearts++
        kit += u
        offers = offers.toMutableList().also { it[slot] = null }
        return true
    }

    fun reroll(): Boolean {
        if (scrap < rerollPrice) return false
        scrap -= rerollPrice
        rerolls++
        stock()
        return true
    }

    private fun stock() {
        val r = Random(seed * 31 + stage * 1009L + rerolls * 17L)
        val open = Upgrade.entries.filter { kit[it] < it.max && (it != Upgrade.HEART || hearts < 5) }
        offers = open.shuffled(r).take(4)
    }

    /** Coins for the workshop when the run ends. */
    val coins get() = cleared * 8 + cleared / 5 * 20

    fun save(): String = listOf(
        seed, stage, hearts, scrap, rerolls, shopping, kit.save(),
        offers.joinToString(",") { it?.name ?: "-" }, map?.replace('\n', '/') ?: "",
    ).joinToString("|")

    companion object {
        const val START_SCRAP = 45
        const val SHOTS = "RRR"

        fun elite(stage: Int) = stage % 5 == 0
        fun tier(stage: Int) = (stage - 1) * 3 / 5 + if (elite(stage)) 2 else 0

        fun load(text: String?): Run? = try {
            val f = text!!.split("|")
            Run(f[0].toLong()).apply {
                stage = f[1].toInt()
                hearts = f[2].toInt()
                scrap = f[3].toInt()
                rerolls = f[4].toInt()
                shopping = f[5].toBooleanStrict()
                kit = Kit.load(f[6])
                offers = f[7].split(",").map { n -> Upgrade.entries.firstOrNull { it.name == n } }
                map = f[8].replace('/', '\n').ifEmpty { null }
                map?.let { Sim(Level("", SHOTS, 1, it)) } // throws if the map is damaged
            }.takeIf { !it.over && it.stage > 0 }
        } catch (_: RuntimeException) {
            null
        }

        /**
         * Builds a stage the bot has beaten with this [kit]. Takes seconds, at most about [patience] ms, so call it off the main thread.
         * Upgrades bought later only make it easier. Returns null only if [stop] says so.
         */
        fun build(seed: Long, stage: Int, kit: Kit, patience: Long = 15_000, stop: () -> Boolean = { false }): String? {
            val deadline = System.nanoTime() + patience * 1_000_000
            fun late() = System.nanoTime() > deadline
            val shots = SHOTS + kit.shots
            val random = Random(seed + stage)
            for (attempt in 0 until 15) {
                if (stop()) return null
                if (late()) break
                val tier = maxOf(0, minOf(14, tier(stage)) - attempt / 2)
                val level = Generator.level(seed * 100 + stage * 20L + attempt, tier, "", shots)
                if (!Scout.stable(level, 300)) continue
                // One win can be a fluke. Two from separate tries mean the stage is fair.
                fun wins() = Scout.attempt(level, random, 10, kit.mods) { stop() || late() } != null
                if ((wins() || wins()) && wins()) return level.map
            }
            if (stop()) return null
            // Rare, or a slow phone. Campaign levels with no more than a run's basic rockets are known to be winnable.
            val known = Levels.all.filter { it.shots in SHOTS }
            return known[minOf(known.lastIndex, stage + random.nextInt(4))].map.trimIndent().trim()
        }
    }
}
