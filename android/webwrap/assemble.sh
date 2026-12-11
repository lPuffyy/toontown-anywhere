#!/bin/bash
# Builds the Android web-wrapper app (a WebView around the website's own WASM build) into a signed APK: out/TTAnywhere.apk
#   bash android/webwrap/assemble.sh <repo root>
# Env: PAGE_URL (default https://toontown.puffsco.com/play/?install=0), APP_VERSION (default 0.1), APP_BUILD (default 1),
#      KEYSTORE / KEYSTORE_PASS (the signing key; without one a throwaway key is made, fine for a trial, but an APK signed that way cannot update
#      one signed with the real key), ANDROID_HOME (set on the GitHub runners), GRADLE (the gradle command, default "gradle"),
#      FCM_APP_ID / FCM_API_KEY / FCM_PROJECT_ID / FCM_SENDER_ID (the Firebase app's keys; without them the app is built with notifications off).
set -eu
W="$1"
SRC="$W/android/webwrap"
OUT="$W/out"
rm -rf "$OUT"; mkdir -p "$OUT/res/values"
PAGE="${PAGE_URL:-https://toontown.puffsco.com/play/?install=0}"
VER="${APP_VERSION:-0.1}"
CODE="${APP_BUILD:-1}"
: "${ANDROID_HOME:?ANDROID_HOME is not set}"
BT=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)
echo "build-tools $BT"

cat > "$OUT/res/values/strings.xml" <<XML
<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="app_name">TT: Anywhere</string>
    <string name="page_url">${PAGE//&/&amp;}</string>
</resources>
XML

# launcher icon, drawn from the same picture as the iOS app's
python3 -m pip install --quiet pillow > /dev/null 2>&1 || true
python3 "$W/ios/panda_ios/make_icon.py" "$OUT/icon" > /dev/null
python3 - "$OUT" <<'PY'
import os, sys
from PIL import Image
out = sys.argv[1]
im = Image.open(os.path.join(out, "icon", "AppIcon-1024.png")).convert("RGBA")
for d, px in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
    p = os.path.join(out, "res", "mipmap-" + d)
    os.makedirs(p, exist_ok=True)
    im.resize((px, px), Image.LANCZOS).save(os.path.join(p, "ic_launcher.png"))
PY

# the app itself is a small Gradle project (android/), because Firebase Cloud Messaging ships as libraries; Gradle takes our drawn
# resources from out/res and gives back an unsigned APK, which is then aligned and signed below as before
rm -rf "$SRC/build" "$W/android/.gradle"
"${GRADLE:-gradle}" -p "$W/android" --no-daemon -q :app:assembleRelease   -PappVersion="$VER" -PappBuild="$CODE" -PgeneratedRes="$OUT/res"   -PfcmAppId="${FCM_APP_ID:-}" -PfcmApiKey="${FCM_API_KEY:-}" -PfcmProjectId="${FCM_PROJECT_ID:-}" -PfcmSenderId="${FCM_SENDER_ID:-}"
cp "$SRC/build/outputs/apk/release/app-release-unsigned.apk" "$OUT/unaligned.apk"
"$BT/zipalign" -f -p 4 "$OUT/unaligned.apk" "$OUT/aligned.apk"

KS="${KEYSTORE:-}"
PASS="${KEYSTORE_PASS:-}"
if [ -z "$KS" ] || [ ! -f "$KS" ]; then
  echo "WARNING: no signing key given, signing with a throwaway key (this APK cannot update an APK signed with the real key)"
  KS="$OUT/throwaway.jks"; PASS="throwaway"
  keytool -genkeypair -keystore "$KS" -storepass "$PASS" -keypass "$PASS" -alias tta -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Toontown Anywhere trial" > /dev/null 2>&1
fi
"$BT/apksigner" sign --ks "$KS" --ks-pass "pass:$PASS" --ks-key-alias tta --key-pass "pass:$PASS" --out "$OUT/TTAnywhere.apk" "$OUT/aligned.apk"
"$BT/apksigner" verify --print-certs "$OUT/TTAnywhere.apk" | head -3
ls -la "$OUT/TTAnywhere.apk"
