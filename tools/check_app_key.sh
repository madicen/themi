#!/usr/bin/env bash
# Can a release sign the Android app? The Release workflow asks before it tags anything
# (docs/DEVELOPMENT.md, "The Android app"). THEMI_APP_KEY is the keystore in base64, and
# THEMI_APP_KEY_PASSWORD its password. It never prints either.
set -euo pipefail

bad() {
  echo "::error::$1 See The Android app in docs/DEVELOPMENT.md, or set the repo's variable THEMI_NO_APP to true to release without the app."
  exit 1
}

[ -n "${THEMI_APP_KEY:-}" ] || bad "The secret THEMI_APP_KEY is missing or empty."
[ -n "${THEMI_APP_KEY_PASSWORD:-}" ] || bad "The secret THEMI_APP_KEY_PASSWORD is missing or empty."
command -v keytool >/dev/null || bad "There is no keytool here to try the key with."

file="$(mktemp)"
trap 'rm -f "$file"' EXIT
base64 -d <<<"$THEMI_APP_KEY" > "$file" 2>/dev/null || bad "THEMI_APP_KEY isn't a keystore in base64."
[ -s "$file" ] || bad "THEMI_APP_KEY has an empty file in it."
keytool -list -keystore "$file" -storepass:env THEMI_APP_KEY_PASSWORD >/dev/null 2>&1 \
  || bad "THEMI_APP_KEY_PASSWORD doesn't open the keystore in THEMI_APP_KEY."
keytool -list -keystore "$file" -storepass:env THEMI_APP_KEY_PASSWORD -alias themi >/dev/null 2>&1 \
  || bad "The keystore in THEMI_APP_KEY has no key called themi."
echo "The signing key opens."
