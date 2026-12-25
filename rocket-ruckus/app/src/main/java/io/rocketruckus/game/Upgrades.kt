package io.rocketruckus.game

/**
 * Things to buy. Runs sell all of them for scrap, for that run only.
 * The workshop sells the ones with a [workshop] price for coins, for good, in both modes.
 */
enum class Upgrade(val title: Int, val detail: Int, val max: Int, val price: Int, val workshop: Int = 0, val workshopMax: Int = 0) {
    BLAST(R.string.up_blast, R.string.up_blast_info, 5, 30, 100, 5),
    FORCE(R.string.up_force, R.string.up_force_info, 4, 28, 120, 3),
    SPEED(R.string.up_speed, R.string.up_speed_info, 3, 18, 80, 3),
    SIGHT(R.string.up_sight, R.string.up_sight_info, 3, 15, 60, 3),
    ROCKET(R.string.up_rocket, R.string.up_rocket_info, 3, 40, 400, 1),
    GRENADE(R.string.up_grenade, R.string.up_grenade_info, 3, 30),
    CLUSTER(R.string.up_cluster, R.string.up_cluster_info, 3, 38),
    VORTEX(R.string.up_vortex, R.string.up_vortex_info, 3, 45),
    SHRAPNEL(R.string.up_shrapnel, R.string.up_shrapnel_info, 3, 45),
    CHAIN(R.string.up_chain, R.string.up_chain_info, 2, 50),
    PIERCE(R.string.up_pierce, R.string.up_pierce_info, 1, 60),
    BOUNTY(R.string.up_bounty, R.string.up_bounty_info, 3, 25),
    HEART(R.string.up_heart, R.string.up_heart_info, 99, 35);

    /** Scrap price of the next rank. Hearts stay level so a struggling run can recover. */
    fun runPrice(owned: Int) = if (this == HEART) price else price + price * owned / 2

    /** Coin price of the next rank. */
    fun workshopPrice(owned: Int) = workshop * (owned + 1)
}

/** Ranks owned, by upgrade. */
class Kit(private val ranks: Map<Upgrade, Int> = emptyMap()) {
    operator fun get(u: Upgrade) = ranks[u] ?: 0
    operator fun plus(u: Upgrade) = Kit(ranks + (u to this[u] + 1))
    operator fun plus(other: Kit) = Kit(Upgrade.entries.associateWith { this[it] + other[it] })

    val mods get() = Mods(
        blast = 1 + 0.1f * this[Upgrade.BLAST],
        force = 1 + 0.15f * this[Upgrade.FORCE],
        speed = 1 + 0.1f * this[Upgrade.SPEED],
        shrapnel = this[Upgrade.SHRAPNEL],
        chain = this[Upgrade.CHAIN],
        pierce = this[Upgrade.PIERCE] > 0,
    )

    /** How many ticks of flight the aiming dots show. */
    val sight get() = 42 + 18 * this[Upgrade.SIGHT]

    /** Extra shots, one letter each. */
    val shots get() = "R".repeat(this[Upgrade.ROCKET]) + "G".repeat(this[Upgrade.GRENADE]) +
        "C".repeat(this[Upgrade.CLUSTER]) + "V".repeat(this[Upgrade.VORTEX])

    fun save() = Upgrade.entries.filter { this[it] > 0 }.joinToString(",") { "${it.name}:${this[it]}" }

    companion object {
        fun load(text: String?) = Kit(text.orEmpty().split(",").mapNotNull { part ->
            val (name, n) = part.split(":").takeIf { it.size == 2 } ?: return@mapNotNull null
            val u = Upgrade.entries.firstOrNull { it.name == name } ?: return@mapNotNull null
            u to (n.toIntOrNull() ?: return@mapNotNull null)
        }.toMap())
    }
}
