#!/bin/zsh
# Builds Claude Voice.app into ~/Applications and starts it at login.
set -euo pipefail
here=${0:A:h}
bundle=${BUNDLE_ID:-com.fueledbydonuts.claude-voice}
app=~/Applications/"Claude Voice.app"
agent=~/Library/LaunchAgents/$bundle.plist

mkdir -p "$app/Contents/MacOS"
swiftc -O "$here/main.swift" "$here/setup.swift" -o "$app/Contents/MacOS/claude-voice"
cat > "$app/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>$bundle</string>
  <key>CFBundleName</key><string>Claude Voice</string>
  <key>CFBundleExecutable</key><string>claude-voice</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSUIElement</key><true/>
</dict></plist>
EOF
codesign --force --sign - "$app"

cat > "$agent" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$bundle</string>
  <key>ProgramArguments</key><array><string>$app/Contents/MacOS/claude-voice</string></array>
  <key>RunAtLoad</key><true/>
  <!-- Without this launchd throttles the app like a daemon, and clicks lag when the Mac is busy. -->
  <key>ProcessType</key><string>Interactive</string>
</dict></plist>
EOF
launchctl bootout gui/$(id -u)/$bundle 2>/dev/null || true
# bootout returns before the old app has exited; retry until launchd accepts the new one.
for i in {1..10}; do launchctl bootstrap gui/$(id -u) "$agent" 2>/dev/null && break; sleep 0.5; done
echo "Installed $app; it starts at login."
