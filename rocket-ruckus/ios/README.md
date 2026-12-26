# Rocket Ruckus for iPhone

The same game as the Android app, from the same source code. `engine/` compiles the Kotlin code in `../app` to
JavaScript with [TeaVM](https://teavm.org) and packs it into one page, `RocketRuckus/game.html`. The Xcode project
wraps that page in an app for iOS 15 and later. No network, no accounts, no tracking.

**With a Mac:** open `RocketRuckus.xcodeproj` in Xcode 16 or later, pick your team under Signing & Capabilities, plug
in the iPhone and press Run. A free Apple account works, but the app then has to be installed again every 7 days.

**Without a Mac:** `RocketRuckus.ipa` is the finished app, not signed. A sideloading tool such as AltStore or
Sideloadly signs it with your own Apple account and installs it from a Windows PC or a Mac.

- `engine/src/main/kotlin/android/`: the few Android classes the game uses, rebuilt on HTML
- `engine/src/main/kotlin/game/`: the files that differ from Android: sound, background work, start
- `engine/build.gradle.kts`: also adds 32-bit rounding, so towers fall exactly as they do on Android
- `test/engine.js`: replays the recorded win of every level
- `UITests/`: plays the app in the iPhone simulator

After changing the game, run `./gradlew -p ios/engine page` in the folder above and commit `game.html`.
GitHub then builds and tests the app (`.github/workflows/rocket-ruckus-ios.yml`) and saves it here.
