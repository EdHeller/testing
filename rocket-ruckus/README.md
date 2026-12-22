# Rocket Ruckus

A bazooka physics puzzler for Android 7.0 and later. 20 levels, 4 weapons. Kotlin, no permissions, no network.

- `Levels.kt`: the levels, drawn as text maps (legend at the top). Add one by copying a block.
- `Sim.kt`: physics, damage, ragdolls, winning and losing. No Android code, so tests can play it.
- `GameView.kt`: drawing, effects, aiming
- `Sound.kt`: sound effects, generated in code
- `MainActivity.kt`: menus, weapon buttons, progress

Build: `./gradlew assembleRelease` (or open the folder in Android Studio).
Test: `./gradlew testDebugUnitTest`. A bot plays every level, checks it can be won within its three-star
target, and prints how often random shooting wins, which is a handy difficulty gauge for new levels.

Physics: JBox2D, BSD license (see `app/src/main/assets/licenses.txt`).

The release build is signed with the local debug key. Set up your own signing key and application ID
before publishing to a store.
