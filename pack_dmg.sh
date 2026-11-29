#!/bin/bash
# Build a local double-clickable Jarvis.dmg (Apple Silicon, this machine's venv).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
DIST="$ROOT/dist"
STAGE="$DIST/dmg-stage"
APP="$STAGE/Jarvis.app"
RES="$APP/Contents/Resources/App"
OVERLAY="$ROOT/ui/build/Jarvis.app/Contents/MacOS/Jarvis"

if [ ! -x "$OVERLAY" ]; then
  echo "==> Building overlay"
  bash "$ROOT/ui/build.sh"
fi
if [ ! -x "$ROOT/venv/bin/python" ]; then
  echo "Missing venv. Run: python3 -m venv venv && ./venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

VERSION=$(cat "$ROOT/VERSION")
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 1
echo "==> Staging app"
rm -rf "$STAGE"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$RES" "$DIST"

# Payload: runnable project tree, no secrets / build junk / uv cache.
rsync -a \
  --exclude '__pycache__' \
  --exclude '.DS_Store' \
  --exclude '.git' \
  --exclude 'dist' \
  --exclude 'data/chat.json' \
  --exclude 'data/gmail.json' \
  --exclude 'ui/build' \
  --exclude 'ui/Jarvis.xcodeproj' \
  --exclude 'Jarvis.xcodeproj' \
  --exclude 'tools/uv-cache' \
  --exclude '*.pyc' \
  "$ROOT/" "$RES/"

mkdir -p "$RES/ui/build"
rsync -a "$ROOT/ui/build/Jarvis.app" "$RES/ui/build/"

# Keep interpreters as links. Copying them as files breaks @executable_path/../Python3.
ln -sfn cpython-3.12.16-macos-aarch64-none \
  "$RES/tools/python/cpython-3.12-macos-aarch64-none"
ln -sfn ../../tools/python/cpython-3.12-macos-aarch64-none/bin/python3.12 \
  "$RES/venv-tts/bin/python"

cp "$ROOT/ui/AppIcon.icns" "$APP/Contents/Resources/AppIcon.icns"
echo "==> Compiling native launcher"
clang -O2 -arch arm64 -mmacosx-version-min=14.0 \
  -framework ApplicationServices -framework CoreGraphics -framework CoreFoundation \
  -o "$APP/Contents/MacOS/Jarvis" "$ROOT/pack/launcher.c"
echo -n "APPL????" > "$APP/Contents/PkgInfo"

cat > "$APP/Contents/Info.plist" << 'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleDevelopmentRegion</key>
	<string>en</string>
	<key>CFBundleExecutable</key>
	<string>Jarvis</string>
	<key>CFBundleIdentifier</key>
	<string>com.rupesh.jarvis</string>
	<key>CFBundleInfoDictionaryVersion</key>
	<string>6.0</string>
	<key>CFBundleIconFile</key>
	<string>AppIcon</string>
	<key>CFBundleName</key>
	<string>Jarvis</string>
	<key>CFBundleDisplayName</key>
	<string>Jarvis</string>
	<key>CFBundlePackageType</key>
	<string>APPL</string>
	<key>CFBundleShortVersionString</key>
	<string>1.0</string>
	<key>CFBundleVersion</key>
	<string>1</string>
	<key>LSMinimumSystemVersion</key>
	<string>14.0</string>
	<key>LSRequiresNativeExecution</key>
	<true/>
	<key>LSUIElement</key>
	<false/>
	<key>NSHighResolutionCapable</key>
	<true/>
	<key>NSMicrophoneUsageDescription</key>
	<string>Jarvis listens for Hey Jarvis and for push-to-talk.</string>
	<key>NSScreenCaptureUsageDescription</key>
	<string>Jarvis reads the screen when you press Option and Shift.</string>
	<key>NSAppleEventsUsageDescription</key>
	<string>Jarvis controls Music, Reminders, and other apps you ask it to use.</string>
</dict>
</plist>
PLIST
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSION" "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion $VERSION" "$APP/Contents/Info.plist"

cat > "$STAGE/Read Me.txt" << 'README'
Jarvis — local installer (this Mac)

Drag Jarvis into Applications, then open it.

Needs:
  • Apple Silicon Mac
  • Ollama running with qwen2.5:7b
  • Microphone, Accessibility, Automation (Music / System Events), and Screen Recording in System Settings → Privacy & Security

Log: ~/Library/Logs/Jarvis.log

This disk image is a local copy of your project. It is not signed for the App Store.
README

ln -s /Applications "$STAGE/Applications"

echo "==> Signing (ad-hoc, outer app only)"
codesign --force --sign - "$APP/Contents/MacOS/Jarvis" >/dev/null 2>&1 || true
codesign --force --sign - "$APP" >/dev/null 2>&1 || true

rm -rf "$DIST/Jarvis.app"
ditto "$APP" "$DIST/Jarvis.app"
DMG="$DIST/Jarvis-$VERSION.dmg"
echo "==> Writing $DMG"
if [[ -e "$DMG" ]]; then echo "Version $VERSION already packaged. Bump VERSION first." >&2; exit 1; fi
hdiutil create -volname "Jarvis" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null
rm -rf "$STAGE"
file "$DIST/Jarvis.app/Contents/MacOS/Jarvis"
ls -lh "$DMG" "$DIST/Jarvis.app/Contents/MacOS/Jarvis"
echo "done"
