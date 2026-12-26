#!/bin/sh
# Builds the Android APK of the Coropata port with the Android SDK's own
# tools (no Gradle): SDL3 and the game for each ABI with the NDK and CMake,
# SDL's Java activity with javac and d8, then aapt2, zipalign and apksigner.
#
#   android/build.sh [--assets DIR] [--abis "arm64-v8a armeabi-v7a"] [OUT.apk]
#
# Needs ANDROID_HOME holding platforms;android-35, build-tools;35.0.0 (or
# later) and an NDK (ndk;28.2.13676358 is the one SDL 3.4 names), a JDK
# (javac, keytool) and CMake. Builds go to android/build/.
#
# Without --assets the APK holds no game data: on first start it shows where
# to copy your own (Android/data/org.coropataport.app/files/assets/). With
# --assets DIR the exported assets folder DIR is packed in and unpacked
# there on first start: an APK for your own phone only, not to share.
#
# The APK is signed with ~/.android/debug.keystore (made if missing), or
# with $APK_KEYSTORE / $APK_KEY_ALIAS / $APK_KEY_PASS when set. Android
# installs an update only when it is signed with the same key.
set -e

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)
ASSETS=
ABIS="arm64-v8a armeabi-v7a"
OUT=
while [ $# -gt 0 ]; do
    case "$1" in
    --assets) ASSETS=$(cd "$2" && pwd); shift 2 ;;
    --abis) ABIS=$2; shift 2 ;;
    *) OUT=$1; shift ;;
    esac
done
[ -n "$ANDROID_HOME" ] || { echo "set ANDROID_HOME to the Android SDK" >&2; exit 1; }
[ -n "$OUT" ] || OUT="$HERE/build/coropata-port.apk"
case "$OUT" in /*) ;; *) OUT="$(pwd)/$OUT" ;; esac

PLATFORM=android-35
JAR="$ANDROID_HOME/platforms/$PLATFORM/android.jar"
BT="$ANDROID_HOME/build-tools/$(ls "$ANDROID_HOME/build-tools" | sort -V | tail -1)"
NDK=${ANDROID_NDK_HOME:-"$ANDROID_HOME/ndk/$(ls "$ANDROID_HOME/ndk" | sort -V | tail -1)"}
SDL="$ROOT/third_party/SDL3"
B="$HERE/build"
[ -f "$JAR" ] || { echo "missing $JAR (sdkmanager \"platforms;$PLATFORM\")" >&2; exit 1; }
mkdir -p "$B"
JOBS=$(nproc 2>/dev/null || echo 4)

# --- native code: SDL3 and libmain.so per ABI ---
rm -rf "$B/apk" && mkdir -p "$B/apk/lib" "$B/apk/assets"
for abi in $ABIS; do
    tc="-DCMAKE_TOOLCHAIN_FILE=$NDK/build/cmake/android.toolchain.cmake -DANDROID_ABI=$abi -DANDROID_PLATFORM=android-21 -DCMAKE_BUILD_TYPE=Release"
    if [ ! -f "$B/sdl3-$abi/lib/libSDL3.so" ]; then
        cmake -S "$SDL" -B "$B/sdl-build-$abi" $tc -DCMAKE_INSTALL_PREFIX="$B/sdl3-$abi" \
            -DSDL_SHARED=ON -DSDL_STATIC=OFF -DSDL_TEST_LIBRARY=OFF -DSDL_TESTS=OFF \
            -DSDL_EXAMPLES=OFF -DSDL_ANDROID_JAR=OFF >/dev/null
        cmake --build "$B/sdl-build-$abi" -j"$JOBS" >/dev/null
        cmake --install "$B/sdl-build-$abi" >/dev/null
    fi
    cmake -S "$ROOT" -B "$B/game-$abi" $tc -DSDL3_DIR="$B/sdl3-$abi/lib/cmake/SDL3" \
        -DCMAKE_FIND_ROOT_PATH="$B/sdl3-$abi" >/dev/null
    cmake --build "$B/game-$abi" -j"$JOBS" --target main >/dev/null
    mkdir -p "$B/apk/lib/$abi"
    cp "$B/sdl3-$abi/lib/libSDL3.so" "$B/game-$abi/libmain.so" "$B/apk/lib/$abi/"
    "$NDK"/toolchains/llvm/prebuilt/*/bin/llvm-strip "$B/apk/lib/$abi/"*.so
    echo "built $abi"
done

# --- SDL's Java activity ---
rm -rf "$B/classes" && mkdir -p "$B/classes"
javac -nowarn -source 8 -target 8 -bootclasspath "$JAR" -classpath "$JAR" -d "$B/classes" \
    $(find "$SDL/android-project/app/src/main/java" -name '*.java') 2>&1 | grep -v "^warning\|^Note\|^[0-9] warning" || true
"$BT/d8" --release --min-api 21 --lib "$JAR" --output "$B/apk" $(find "$B/classes" -name '*.class')

# --- packed files: the stored solutions, and the game data when asked ---
for f in "$ROOT/solutions.tsv" "$ROOT/build/solutions.tsv"; do
    [ -f "$f" ] && { cp "$f" "$B/apk/assets/"; break; }
done
if [ -n "$ASSETS" ]; then
    [ -f "$ASSETS/coropata-assets.txt" ] || { echo "$ASSETS is not an exported assets folder" >&2; exit 1; }
    mkdir -p "$B/apk/assets/gamedata"
    cp -R "$ASSETS/." "$B/apk/assets/gamedata/"
    (cd "$ASSETS" && find . -type f | sed 's|^\./||' | sort) > "$B/apk/assets/gamedata.lst"
    echo "packed $(wc -l < "$B/apk/assets/gamedata.lst") game files"
fi

# --- resources, manifest, the APK ---
rm -rf "$B/res.zip" "$B/unsigned.apk" "$B/aligned.apk"
"$BT/aapt2" compile --dir "$HERE/res" -o "$B/res.zip"
"$BT/aapt2" link -o "$B/unsigned.apk" -I "$JAR" --manifest "$HERE/AndroidManifest.xml" \
    -A "$B/apk/assets" "$B/res.zip"
(cd "$B/apk" && zip -q -r "$B/unsigned.apk" classes.dex lib)
"$BT/zipalign" -f -p 4 "$B/unsigned.apk" "$B/aligned.apk"

KS=${APK_KEYSTORE:-"$HOME/.android/debug.keystore"}
ALIAS=${APK_KEY_ALIAS:-androiddebugkey}
PASS=${APK_KEY_PASS:-android}
if [ ! -f "$KS" ]; then
    mkdir -p "$(dirname "$KS")"
    keytool -genkeypair -keystore "$KS" -alias "$ALIAS" -storepass "$PASS" -keypass "$PASS" \
        -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Android Debug,O=Android,C=US" >/dev/null 2>&1
fi
"$BT/apksigner" sign --ks "$KS" --ks-key-alias "$ALIAS" --ks-pass "pass:$PASS" \
    --key-pass "pass:$PASS" --out "$OUT" "$B/aligned.apk"
rm -f "$OUT.idsig"
echo "wrote $OUT"
