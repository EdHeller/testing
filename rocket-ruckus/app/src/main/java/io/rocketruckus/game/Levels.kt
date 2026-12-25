package io.rocketruckus.game

enum class Weapon { ROCKET, GRENADE, CLUSTER, VORTEX }

/**
 * Maps are 12 cells wide and read top to bottom; the last row stands on the ground.
 * Rows made only of planks are thin.
 *
 *  P player   E enemy    W crate   S stone   G glass   T explosive barrel   O boulder
 *  A brute, a heavy enemy   F floater, an enemy under a balloon
 *  Q iron ball hanging from the steel above it         I wooden post (joins vertically)
 *  = wooden plank   ~ glass plank   - steel plank   # steel   / \ steel ramps
 *
 * Shots: one letter per shot, R rocket, G grenade, C cluster, V vortex.
 */
class Level(val name: String, val shots: String, val par: Int, val map: String, val help: Int = 0, val id: Int = -1)

object Levels {
    /** Made by hand. The rest come from [LevelPack]. */
    private val handmade = listOf(
        Level("First Blast", "RR", 1, """
            ........E...
            ........W...
            P.......W..E"""),
        Level("The Porch", "RR", 1, """
            .........E..
            ........===.
            ........I.I.
            P....E..IEI."""),
        Level("Greenhouse", "RR", 1, """
            .......E.E..
            ......~~~~~.
            ......I...I.
            P.....I.E.IE"""),
        Level("Powder Room", "RR", 2, """
            ......E...E.
            ......=====.
            ......I...I.
            P...E.I.TEI."""),
        Level("Over the Wall", "RR", 2, """
            .....#......
            .....#......
            .....#..E...
            P..E.#.EWE.."""),
        Level("Wrecking Ball", "RR", 2, """
            ......#####.
            ............
            ............
            ........Q...
            ............
            ......E.E.E.
            ......-----.
            ......#...#.
            P...E.#...#."""),
        Level("Bounce House", "GG", 2, """
            .......E....
            ....#######.
            ..........#.
            ..........#.
            P......EE.#."""),
        Level("High Rise", "RG", 1, """
            ......E.E...
            ......===...
            ......I.I...
            ......IEI...
            ......===...
            ......I.I...
            P.....IEI.E."""),
        Level("The Bunker", "RGG", 2, """
            .......E....
            ......####..
            ......#..#..
            ......G.EG..
            P.....GTWG.."""),
        Level("Skyline", "RRR", 2, """
            P...........
            ##........E.
            ##.......===
            ##...E...I.I
            ##..===..I.I
            ##..IEI..IEI"""),
        Level("Picnic", "CR", 1, """
            P...E.E#E.EE"""),
        Level("Stone Age", "RRG", 2, """
            .......E....
            ......SSS...
            ......===...
            ......S.S...
            P..E..#E#.E."""),
        Level("Boulder Run", "RRGG", 3, """
            .........GOT
            ..####../###
            ..#..../####
            P.#EE./#####"""),
        Level("Black Hole", "VVR", 2, """
            ......E..E..
            ......~~~~..
            ......I..I..
            ......IEEI..
            ......====..
            ......#..#..
            P..E..#EE#.."""),
        Level("Two Up, Two Down", "RRV", 3, """
            .....E...E..
            ....===.===.
            ....I.I.I.I.
            ....IEI.IEI.
            ....===.===.
            ....#.#.I.I.
            P...#E#.I.IE"""),
        Level("The Vault", "GGV", 2, """
            ......#..#..
            ......#..#..
            ......#EE#..
            ......####..
            ......I..I..
            P.....IE.I.."""),
        Level("Wrecking Crew", "RRC", 2, """
            ....########
            ............
            .....Q....Q.
            ............
            ............
            ....E..E..E.
            ....========
            ....#..#...#
            P...#.E#.E.#"""),
        Level("Chimney", "RGGG", 3, """
            .........E..
            .........S..
            .....#..#S..
            P....#EE#SE."""),
        Level("Fortress", "RRC", 3, """
            .......E....
            .....SSSSS..
            .....=====..
            .....S.E.S..
            .....-----..
            .....S...S..
            P..E.SET.SE."""),
        Level("Grand Finale", "RRC", 2, """
            ..#########.
            ............
            ......Q.....
            ............
            .......E.E..
            ......=====.
            ......I.E.I.
            ......=====.
            P..E..#EEE#E"""),
    )

    /**
     * Every level in the order it was added. A level's position here is its id, which saved stars refer to,
     * so only ever add to the end.
     */
    val stored = (handmade + LevelPack.levels).mapIndexed { id, l -> Level(l.name, l.shots, l.par, l.map, 0, id) }

    private val tips = listOf(
        R.string.aim_help to { _: Level -> true },
        R.string.steel_help to { l -> "#" in l.map },
        R.string.tnt_help to { l -> "T" in l.map },
        R.string.rope_help to { l -> "Q" in l.map },
        R.string.grenade_help to { l -> "G" in l.shots },
        R.string.cluster_help to { l -> "C" in l.shots },
        R.string.vortex_help to { l -> "V" in l.shots },
        R.string.brute_help to { l -> "A" in l.map },
        R.string.floater_help to { l -> "F" in l.map },
    )

    /** The campaign, easiest first. Each tip goes to the first level that needs it. */
    val all: List<Level> = run {
        val open = tips.toMutableList()
        LevelOrder.ids.map { id ->
            val l = stored[id]
            val tip = open.firstOrNull { it.second(l) }?.also { open.remove(it) }
            if (tip == null) l else Level(l.name, l.shots, l.par, l.map, tip.first, id)
        }
    }
}
