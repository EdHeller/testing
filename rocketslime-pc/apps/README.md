# Ready-to-use apps: Android, Windows, Linux

The apps hold only the engine (`recomp/` built without translated code, `core/host.c`) and a window or screen around it.
**No part of the game is inside**: the player chooses their own ROM of Dragon Quest Heroes: Rocket Slime (USA), an unpacked `.nds` file.

| | file (in `apps/dist/`, not in git) | build |
|---|---|---|
| Android 7+ (arm64, arm32, x86_64) | `RocketSlimePort.apk` | `ANDROID_HOME=... bash apps/build_android.sh` |
| Windows x64 | `RocketSlimePort-windows-x64.zip` | `python apps/build_desktop.py --zig ... --include ... --win SDL2.dll --linux libSDL2-2.0.so` |
| Linux x64 | `RocketSlimePort-linux-x64.tar.gz` | same command, both are made together |

- Desktop: keys and save folders are in `desktop/README.txt`. zig comes from PyPI (`ziglang`), SDL2 from the `pysdl2-dll` wheels.
- Android: buttons on the screen, portrait and landscape, controllers and keyboards; the button with the three lines (or Back) opens the menu:
  quick save/load, fast forward, swap screens, hide the buttons, copy the game's save out or in, other ROM.
  Leaving the app keeps the exact place. Removing the app deletes ROM copy and saves, so copy the save out first.
- An Android update must be signed with the same key. `build_android.sh` makes a key in `apps/dist/` if none is given (`KEYSTORE`, `KEYPASS`); never commit it.
- Quick saves belong to one version of the engine; the game's own save (`rocketslime.sav`, 8 KB) works everywhere.
