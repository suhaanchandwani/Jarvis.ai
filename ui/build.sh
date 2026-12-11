#!/bin/bash
# Builds the overlay into ui/build/Jarvis.app with the system Swift toolchain (no Xcode project).
set -euo pipefail
cd "$(dirname "$0")"
APP="${1:-build/Jarvis.app}"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
xcrun swiftc -O -swift-version 5 -parse-as-library \
  -target arm64-apple-macos14.0 \
  -framework AppKit -framework SwiftUI -framework Carbon -framework Network -framework AVFoundation -framework Vision \
  Sources/*.swift -o "$APP/Contents/MacOS/Jarvis"
cp Info.plist "$APP/Contents/Info.plist"
cp AppIcon.icns "$APP/Contents/Resources/AppIcon.icns"
FONT_SRC="$HOME/Library/Fonts"
FONT_DST="$APP/Contents/Resources/Fonts"
mkdir -p "$FONT_DST"
for f in \
  SF-Pro.ttf \
  SF-Pro-Display-Regular.otf SF-Pro-Display-Medium.otf SF-Pro-Display-Semibold.otf \
  SF-Pro-Text-Regular.otf SF-Pro-Text-Medium.otf SF-Pro-Text-Semibold.otf \
  SF-Pro-Rounded-Regular.otf SF-Pro-Rounded-Medium.otf SF-Pro-Rounded-Semibold.otf
do
  if [ -f "$FONT_SRC/$f" ]; then cp "$FONT_SRC/$f" "$FONT_DST/"; fi
done
codesign --force --sign - "$APP" >/dev/null 2>&1 || true
echo "built $APP"
