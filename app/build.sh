#!/usr/bin/env bash
# Builds app/out/didit.apk. Needs a JDK (17 is known to work), zip, and Android build-tools and platform 34.
set -euo pipefail
cd "$(dirname "$0")"
sdk="${ANDROID_HOME:-$HOME/Android/Sdk}"
tools="$sdk/build-tools/34.0.0"
platform="$sdk/platforms/android-34/android.jar"
for need in "$tools/d8" "$platform"; do
  [ -e "$need" ] || { echo "Missing $need. Set ANDROID_HOME, or install build-tools;34.0.0 and platforms;android-34." >&2; exit 1; }
done
rm -rf out
mkdir -p out/classes
javac -nowarn -source 11 -target 11 -Xlint:-options -cp "$platform" -d out/classes src/dev/didit/Main.java
"$tools/d8" --min-api 26 --lib "$platform" --output out out/classes/dev/didit/*.class
"$tools/aapt2" link -o out/unsigned.apk --manifest AndroidManifest.xml -I "$platform"
(cd out && zip -q unsigned.apk classes.dex)
"$tools/zipalign" -f 4 out/unsigned.apk out/aligned.apk
[ -f debug.ks ] || keytool -genkeypair -keystore debug.ks -storepass android -alias didit \
  -keyalg RSA -dname CN=didit -validity 9999 2>/dev/null
"$tools/apksigner" sign --v4-signing-enabled false --ks debug.ks --ks-pass pass:android --out out/didit.apk out/aligned.apk
echo "Built app/out/didit.apk"
