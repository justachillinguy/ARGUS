#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
variant="${1:-debug}"
mode="${2:-connected}"
case "$variant" in debug) task=assembleDebug;; release) task=assembleRelease;; *) echo "Use debug or release" >&2; exit 2;; esac
: "${ANDROID_HOME:?Point ANDROID_HOME at an Android SDK with platform 34 and build-tools installed.}"
java -version 2>&1 | grep -Eq 'version "17[."]' || { echo "Use JDK 17." >&2; exit 2; }
export VITE_APP_VERSION="$(tr -d '\r\n' < "$root/VERSION")"
export VITE_BUILD_COMMIT="$(git -C "$root" rev-parse --verify HEAD)"
installer_digest="$(git -C "$root" show "$VITE_BUILD_COMMIT:install.sh" | sha256sum)"
export VITE_TERMUX_INSTALLER_SHA256="${installer_digest%% *}"
options=()
case "$mode" in
  connected) ;;
  standalone)
    : "${ARGUS_ANDROID_WHEELS:?Point ARGUS_ANDROID_WHEELS at a verified Android wheelhouse. See docs/ANDROID_STANDALONE.md.}"
    [[ -d "$ARGUS_ANDROID_WHEELS" ]] || { echo "Android wheelhouse directory not found." >&2; exit 2; }
    export ARGUS_ANDROID_WHEELS="$(cd -- "$ARGUS_ANDROID_WHEELS" && pwd)"
    export ARGUS_ANDROID_PYTHON="${ARGUS_ANDROID_PYTHON:-python3.13}"
    "$ARGUS_ANDROID_PYTHON" -c 'import sys; assert sys.version_info[:2] == (3, 13)'
    options+=("-PargusAndroidStandalone=true" "-PargusAndroidAbis=${ARGUS_ANDROID_ABIS:-arm64-v8a}")
    ;;
  *) echo "Use connected or standalone" >&2; exit 2;;
esac
(cd "$root/frontend" && npm ci && npm run build)
(cd "$root/mobile" && npm ci && npx --no-install cap sync android)
(cd "$root/mobile/android" && bash gradlew :app:clean --no-daemon "${options[@]}" && bash gradlew "$task" --no-daemon "${options[@]}")
if [[ "$variant" == release ]]; then
    apk="$root/mobile/android/app/build/outputs/apk/release/app-release-unsigned.apk"
    signing=unsigned
else
    apk="$root/mobile/android/app/build/outputs/apk/debug/app-debug.apk"
    signing=debug
fi
test -s "$apk"
version="$VITE_APP_VERSION"
out="${ARGUS_ANDROID_OUTPUT_DIR:-$root/mobile/dist}"
mkdir -p "$out"
abis=''
if [[ "$mode" == standalone ]]; then abis="-${ARGUS_ANDROID_ABIS:-arm64-v8a}"; fi
asset="$out/ARGUS-Android-$mode$abis-v$version-$signing.apk"
cp -- "$apk" "$asset"
printf '%s APK: %s\n' "$mode" "$asset"
