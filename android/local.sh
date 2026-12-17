#!/bin/sh
# Run with a single emulator or set ANDROID_SERIAL for a particular device.
set -eu
cd "$(dirname "$0")"
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
if [ -z "${JAVA_HOME:-}" ] && [ -d "/Applications/Android Studio.app/Contents/jbr/Contents/Home" ]; then
    export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
fi
adb="$ANDROID_HOME/platform-tools/adb"
"$adb" get-state
"$adb" reverse tcp:8000 tcp:8000
./gradlew :app:assembleDebug
"$adb" install -r app/build/outputs/apk/debug/app-debug.apk
"$adb" shell am start -n com.wearflow.app/.MainActivity
