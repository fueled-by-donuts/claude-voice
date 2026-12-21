#!/bin/zsh
# Builds dist/Claude-Voice.dmg: the app for Apple silicon and Intel, with the hook inside.
#   app/build-dmg.sh [VERSION]
# Signed ad hoc, not notarized: macOS asks the user to allow it in System Settings the first time.
set -euo pipefail
here=${0:A:h}
root=${here:h}
version=${1:-0.0.0}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
app=$work/dmg/"Claude Voice.app"
res=$app/Contents/Resources

mkdir -p "$app/Contents/MacOS" "$res/hook" "$root/dist"
for arch in arm64 x86_64; do
  swiftc -O -target $arch-apple-macos14.0 "$here/main.swift" "$here/setup.swift" -o "$work/$arch"
done
lipo -create "$work/arm64" "$work/x86_64" -output "$app/Contents/MacOS/claude-voice"

swift "$here/icon.swift" "$work/icon.iconset"
iconutil -c icns "$work/icon.iconset" -o "$res/icon.icns"
cp "$here/setup.sh" "$root/LICENSE" "$res/"
cp "$root/hook/"{speak-reply.py,register_hook.py,tts-voices.json} "$res/hook/"
cp -R "$root/skill/read-aloud" "$res/read-aloud"

cat > "$app/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>com.fueledbydonuts.claude-voice</string>
  <key>CFBundleName</key><string>Claude Voice</string>
  <key>CFBundleExecutable</key><string>claude-voice</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$version</string>
  <key>CFBundleVersion</key><string>$version</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>LSUIElement</key><true/>
</dict></plist>
EOF
codesign --force --sign - "$app"
codesign --verify --strict "$app"

ln -s /Applications "$work/dmg/Applications"
hdiutil create -quiet -ov -volname "Claude Voice" -srcfolder "$work/dmg" -format UDZO "$root/dist/Claude-Voice.dmg"
echo "Built $root/dist/Claude-Voice.dmg ($version)"
