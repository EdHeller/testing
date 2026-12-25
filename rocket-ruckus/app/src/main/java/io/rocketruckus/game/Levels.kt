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
class Level(val name: String, val shots: String, val par: Int, val map: String, val help: Int = 0)

object Levels {
    /** Made by hand. The rest come from [LevelPack]. */
    private val handmade = listOf(
        Level("First Blast", "RR", 1, """
            ........E...
            ........W...
            P.......W..E""", R.string.aim_help),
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
            P...E.I.TEI.""", R.string.tnt_help),
        Level("Over the Wall", "RR", 2, """
            .....#......
            .....#......
            .....#..E...
            P..E.#.EWE..""", R.string.steel_help),
        Level("Wrecking Ball", "RR", 2, """
            ......#####.
            ............
            ............
            ........Q...
            ............
            ......E.E.E.
            ......-----.
            ......#...#.
            P...E.#...#.""", R.string.rope_help),
        Level("Bounce House", "GG", 2, """
            .......E....
            ....#######.
            ..........#.
            ..........#.
            P......EE.#.""", R.string.grenade_help),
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
            P...E.E#E.EE""", R.string.cluster_help),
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
            P..E..#EE#..""", R.string.vortex_help),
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

    val all = handmade + LevelPack.all
}
