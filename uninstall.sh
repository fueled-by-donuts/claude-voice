#!/bin/zsh
# Removes what install.sh added. Leaves your voice list (~/.claude/tts-voices.json) and the Keychain key.
set -uo pipefail
claude=${CLAUDE_DIR:-$HOME/.claude}
bundle=${BUNDLE_ID:-com.fueledbydonuts.claude-voice}
launchctl bootout gui/$(id -u)/$bundle 2>/dev/null
launchctl bootout gui/$(id -u)/com.fueledbydonuts.claude-voice.local-voice 2>/dev/null
rm -f "$claude/tts-local.plist"
rm -f ~/Library/LaunchAgents/$bundle.plist
rm -rf ~/Applications/"Claude Voice.app"
for f in speak-reply.py test_speak_reply.py tts-voices.json; do
  [[ -L "$claude/hooks/$f" ]] && rm "$claude/hooks/$f"
done
[[ -L "$claude/skills/read-aloud" ]] && rm "$claude/skills/read-aloud"
python3 - "$claude/settings.json" <<'PY'
import json, os, sys
path = sys.argv[1]
if not os.path.exists(path):
    sys.exit()
s = json.load(open(path))
stop = s.get("hooks", {}).get("Stop", [])
for group in stop:
    group["hooks"] = [h for h in group.get("hooks", []) if "speak-reply.py" not in h.get("command", "")]
s.get("hooks", {})["Stop"] = [g for g in stop if g["hooks"]]
json.dump(s, open(path, "w"), indent=2)
PY
echo "Claude Voice removed."
