#!/bin/bash
# Builds jadoo/listener/main.swift into jadoo/build/Jadoo.app (menu-bar app, ad-hoc signed).
# The Info.plist usage strings are what make macOS show the microphone and speech prompts.
set -euo pipefail
J="$(cd "$(dirname "$0")/../jadoo" && pwd)"
APP="$J/build/Jadoo.app"
rm -rf "$APP"; mkdir -p "$APP/Contents/MacOS"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>dev.hypermax.jadoo</string>
  <key>CFBundleName</key><string>Jadoo</string>
  <key>CFBundleExecutable</key><string>Jadoo</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.1</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>LSUIElement</key><true/>
  <key>NSMicrophoneUsageDescription</key><string>Jadoo listens for “Jadoo …” voice commands.</string>
  <key>NSSpeechRecognitionUsageDescription</key><string>Jadoo turns your voice commands into text on this Mac.</string>
</dict></plist>
PLIST
swiftc -O -swift-version 5 -o "$APP/Contents/MacOS/Jadoo" "$J/listener/main.swift" "$J/listener/Island.swift" \
  -framework AppKit -framework AVFoundation -framework Speech -framework SwiftUI
# Sign with this Mac's Apple Development identity when there is one: macOS then recognises
# rebuilt versions as the same app and keeps its Accessibility/Microphone permissions. Ad-hoc
# signing (-) works too, but every rebuild then needs the permissions granted again.
IDENTITY="$(security find-identity -v -p codesigning 2>/dev/null | sed -n 's/.*"\(Apple Development:[^"]*\)".*/\1/p' | head -1)"
codesign --force --sign "${IDENTITY:--}" "$APP" >/dev/null 2>&1
echo "built $APP (signed: ${IDENTITY:-ad-hoc})"
