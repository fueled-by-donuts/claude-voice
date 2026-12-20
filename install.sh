#!/bin/zsh
# Sets Claude Voice up end to end. Safe to run again.
#   1. links the hook, its voice list and the read-aloud skill into ~/.claude
#   2. registers the Stop hook in ~/.claude/settings.json (backup kept next to it)
#   3. builds ~/Applications/Claude Voice.app and starts it at login (skip with --no-app)
#   4. says whether an ElevenLabs key is set; without one the macOS voice is used
set -euo pipefail
here=${0:A:h}
claude=${CLAUDE_DIR:-$HOME/.claude}
build_app=1
[[ "${1:-}" == "--no-app" ]] && build_app=0

[[ "$(uname)" == Darwin ]] || { echo "This installer is for macOS. On Linux run linux/install.sh; on Windows windows\\install.ps1."; exit 1; }
command -v python3 >/dev/null || { echo "python3 not found. Install the Xcode command line tools: xcode-select --install"; exit 1; }
if (( build_app )); then
  command -v swiftc >/dev/null || { echo "swiftc not found. Install the Xcode command line tools: xcode-select --install"; exit 1; }
fi

mkdir -p "$claude/hooks" "$claude/skills"
for f in speak-reply.py test_speak_reply.py tts-voices.json; do
  ln -sf "$here/hook/$f" "$claude/hooks/$f"
done
ln -sfn "$here/skill/read-aloud" "$claude/skills/read-aloud"
echo "✓ hook and read-aloud skill linked into $claude"

python3 - "$claude/settings.json" <<'PY'
import json, os, shutil, sys
path = sys.argv[1]
settings = {}
if os.path.exists(path):
    with open(path) as f:
        settings = json.load(f)
    shutil.copy(path, path + ".bak-claude-voice")
stop = settings.setdefault("hooks", {}).setdefault("Stop", [])
already = any("speak-reply.py" in h.get("command", "")
              for group in stop for h in group.get("hooks", []))
if already:
    print("✓ Stop hook already registered")
else:
    stop.append({"hooks": [{"type": "command",
                            "command": "python3 ~/.claude/hooks/speak-reply.py", "timeout": 10}]})
    with open(path + ".tmp", "w") as f:
        json.dump(settings, f, indent=2)
        f.write("\n")
    os.replace(path + ".tmp", path)
    print("✓ Stop hook registered in " + path)
PY

if (( build_app )); then
  "$here/app/build.sh"
  echo "✓ app built and running"
fi

if /usr/bin/security find-generic-password -s elevenlabs -w >/dev/null 2>&1; then
  echo "✓ ElevenLabs key found"
else
  echo "• No ElevenLabs key: replies use the macOS voice. For ElevenLabs voices, run:"
  echo "    security add-generic-password -s elevenlabs -a \"\$USER\" -w"
fi
echo "Done. Your next Claude Code reply will be read out loud."
