#!/usr/bin/env bash
# Build IntPad for macOS (.app + .dmg).
# Run on a Mac from this folder:  bash build_mac.sh
set -euo pipefail
cd "$(dirname "$0")"

APP_VERSION="1.0.20"
DMG_NAME="IntPad++-${APP_VERSION}.dmg"

echo "==> Preparing Python environment"
python3.14 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip pyinstaller pillow tkinterdnd2

echo "==> Generating icons"
python make_icon.py

echo "==> Building IntPad++.app"
pyinstaller --noconfirm --clean --windowed \
  --name "IntPad++" \
  --icon "assets/icon.icns" \
  --add-data "assets/icon.png:assets" \
  --add-data "assets/logo.png:assets" \
  --add-data "assets/meaning.bin:assets" \
  --collect-all tkinterdnd2 \
  --osx-bundle-identifier com.intpad.notepad \
  smart_notepad.py

# Let Finder offer IntPad++ for any file (Open With) incl. extensionless ones
/usr/libexec/PlistBuddy -c "Add :CFBundleDocumentTypes array" \
  -c "Add :CFBundleDocumentTypes:0 dict" \
  -c "Add :CFBundleDocumentTypes:0:CFBundleTypeName string Text" \
  -c "Add :CFBundleDocumentTypes:0:CFBundleTypeRole string Editor" \
  -c "Add :CFBundleDocumentTypes:0:LSHandlerRank string Alternate" \
  -c "Add :CFBundleDocumentTypes:0:LSItemContentTypes array" \
  -c "Add :CFBundleDocumentTypes:0:LSItemContentTypes:0 string public.data" \
  -c "Add :CFBundleDocumentTypes:0:LSItemContentTypes:1 string public.text" \
  "dist/IntPad++.app/Contents/Info.plist"

# Finder's Get Info shows this; PyInstaller leaves it at 0.0.0
VERSION=$(sed -n 's/^APP_VERSION = "\(.*\)".*/\1/p' smart_notepad.py)
for key in CFBundleShortVersionString CFBundleVersion; do
  /usr/libexec/PlistBuddy -c "Set :$key $VERSION" \
    "dist/IntPad++.app/Contents/Info.plist" 2>/dev/null ||
  /usr/libexec/PlistBuddy -c "Add :$key string $VERSION" \
    "dist/IntPad++.app/Contents/Info.plist"
done
if [ -n "${INTPAD_SIGN_ID:-}" ]; then
  echo "==> Signing with Developer ID (hardened runtime)"
  codesign --force --deep --options runtime --timestamp \
    --sign "$INTPAD_SIGN_ID" "dist/IntPad++.app"
  codesign --verify --deep --strict "dist/IntPad++.app"
else
  echo "==> No INTPAD_SIGN_ID set: ad-hoc signing (macOS will warn on other Macs)"
  codesign --force --deep --sign - "dist/IntPad++.app"
fi

# ---------------------------------------------------------------------------
# Code signing (strongly recommended so macOS does not warn about the app).
# Requires an Apple Developer ID certificate in your keychain. Sign BEFORE
# creating the DMG so the bundled app carries the signature.
#
#   codesign --deep --force --options runtime \
#     --sign "Developer ID Application: YOUR NAME (TEAMID)" "dist/IntPad++.app"
#
# After creating the DMG, notarize and staple it:
#
#   xcrun notarytool submit "dist/IntPad++-1.0.20.dmg" \
#     --apple-id "you@example.com" --team-id "TEAMID" \
#     --password "app-specific-password" --wait
#   xcrun stapler staple "dist/IntPad++-1.0.20.dmg"
# ---------------------------------------------------------------------------

echo "==> Building DMG"
if command -v create-dmg >/dev/null 2>&1; then
  create-dmg \
    --volname "IntPad++" \
    --window-size 660 420 \
    --icon-size 120 \
    --icon "IntPad++.app" 170 180 \
    --app-drop-link 490 180 \
    "dist/${DMG_NAME}" "dist/IntPad++.app" || true
else
  STAGE="$(mktemp -d)"
  cp -R "dist/IntPad++.app" "$STAGE/"
  ln -s /Applications "$STAGE/Applications"     # drag IntPad++ onto Applications
  hdiutil create -volname "IntPad++" -srcfolder "$STAGE" \
    -ov -format UDZO "dist/${DMG_NAME}"
  rm -rf "$STAGE"
fi

if [ -n "${INTPAD_SIGN_ID:-}" ] && [ -n "${INTPAD_NOTARY_PROFILE:-}" ]; then
  echo "==> Notarizing (Apple checks the app; takes a few minutes)"
  codesign --force --timestamp --sign "$INTPAD_SIGN_ID" "dist/${DMG_NAME}"
  xcrun notarytool submit "dist/${DMG_NAME}" \
    --keychain-profile "$INTPAD_NOTARY_PROFILE" --wait
  xcrun stapler staple "dist/${DMG_NAME}"
  spctl --assess --type open --context context:primary-signature -v "dist/${DMG_NAME}" || true
else
  echo "Tip: set INTPAD_SIGN_ID and INTPAD_NOTARY_PROFILE to sign + notarize (see SIGNING.md)"
fi
echo "Done: dist/IntPad++.app and dist/${DMG_NAME}"
