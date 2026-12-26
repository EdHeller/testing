# Rocket Ruckus

A bazooka physics puzzler for Android 7.0 and later. 279 levels, 4 weapons, an endless run mode
with generated stages and a shop, and a workshop with permanent upgrades. Kotlin, no permissions, no network.

- `Levels.kt`: the 20 handmade levels, drawn as text maps (legend at the top). Add new
  levels at the end of `LevelPack.kt` instead, and their ids to `LevelOrder.kt`, or saved stars move to other levels
- `LevelPack.kt`: 259 more levels, picked from the generator's output by `tools/curate.sh` (never reorder it)
- `LevelOrder.kt`: the campaign's order, easiest first, from how often a clumsy bot wins each level. Saved stars
  belong to a level's id (its place in `Levels.stored`), so the order can change but ids must not
- `Generator.kt`: makes random levels from building blocks, harder with each tier
- `Scout.kt`: a bot that plays levels. The endless mode uses it to make sure a stage can be won before you see it
- `Run.kt`: rules of an endless run: stages, hearts, scrap, shop
- `Upgrades.kt`: every upgrade, with its prices and effects
- `Sim.kt`: physics, damage, ragdolls, winning and losing. No Android code, so tests can play it.
- `Edges.kt`: on Android, shots bounce off the left, right and top of the screen; on the iPhone they do not
- `GameView.kt`: drawing, effects, aiming
- `Sound.kt`: sound effects, generated in code
- `MainActivity.kt`: menus, weapon buttons, progress

Build: `./gradlew assembleRelease` (or open the folder in Android Studio).
Test: `./gradlew testDebugUnitTest`. A bot plays every level, checks it can be won within its three-star
target, and prints how often random shooting wins, which is a handy difficulty gauge for new levels. It also
plays whole endless runs. Recorded wins are in `app/src/test/resources/solutions.txt`; if you change the physics
or a level, run `SECONDS_PER_PART=0 tools/curate.sh` to record new ones and sort the campaign again. Without
that setting it also searches for new levels.

The iPhone version is in `ios/` and uses the same code.

Physics: JBox2D, BSD license (see `app/src/main/assets/licenses.txt`).

The release build is signed with the local debug key. Set up your own signing key and application ID
before publishing to a store.
