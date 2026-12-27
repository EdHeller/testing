#!/bin/bash
# build_android.sh : makes apps/dist/RocketSlimePort.apk. Needs ANDROID_HOME (platform 35, build-tools 35, NDK 27) and a JDK 11+.
# KEYSTORE / KEYPASS: your signing key; without them a new one is made in apps/dist/ (keep it: updates need the same key).
set -e
H=$(cd "$(dirname "$0")" && pwd); A=$H/android; R=$H/../recomp; T=$(mktemp -d); mkdir -p "$H/dist"
BT=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1); PL=$ANDROID_HOME/platforms/android-35/android.jar; N=$(ls -d "$ANDROID_HOME"/ndk/* | sort -V | tail -1)/toolchains/llvm/prebuilt/linux-x86_64/bin
for x in "arm64-v8a aarch64-linux-android24" "armeabi-v7a armv7a-linux-androideabi24" "x86_64 x86_64-linux-android24"; do set -- $x; mkdir -p "$T/apk/lib/$1"
  "$N/clang" --target=$2 -O3 -fPIC -shared -s -w -fno-strict-aliasing -fwrapv -fvisibility=hidden -Wl,-z,max-page-size=16384 -I "$R" "$R"/{cpu,hw,gpu,run,dst}.c "$H/core/host.c" "$A/jni/glue.c" -lm -ljnigraphics -o "$T/apk/lib/$1/librocketslime.so" &
done; wait
"$BT/aapt2" compile --dir "$A/res" -o "$T/res.zip"
"$BT/aapt2" link -o "$T/base.apk" -I "$PL" --manifest "$A/AndroidManifest.xml" --java "$T/gen" "$T/res.zip"
mkdir "$T/cls"; javac -Xlint:-options -source 11 -target 11 -classpath "$PL" -d "$T/cls" $(find "$A/src" "$T/gen" -name '*.java')
"$BT/d8" --release --min-api 24 --lib "$PL" --output "$T/apk" $(find "$T/cls" -name '*.class')
cd "$T/apk"; zip -q -r "$T/base.apk" classes.dex lib; "$BT/zipalign" -f -P 16 4 "$T/base.apk" "$T/aligned.apk"
K=${KEYSTORE:-$H/dist/rocketslime-port.jks}; P=${KEYPASS:-rocketslime}
[ -f "$K" ] || keytool -genkeypair -keystore "$K" -storepass "$P" -keypass "$P" -alias port -keyalg RSA -keysize 3072 -validity 20000 -dname "CN=Rocket Slime Port"
"$BT/apksigner" sign --ks "$K" --ks-pass "pass:$P" --out "$H/dist/RocketSlimePort.apk" "$T/aligned.apk"; rm -f "$H"/dist/*.idsig; "$BT/apksigner" verify -v "$H/dist/RocketSlimePort.apk" | head -4; ls -l "$H/dist/RocketSlimePort.apk"; rm -rf "$T"
