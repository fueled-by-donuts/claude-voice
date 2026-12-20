#!/usr/bin/env bash
# Removes what linux/install.sh added. Leaves your voice list (~/.claude/tts-voices.json) and the stored ElevenLabs key.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
claude=${CLAUDE_DIR:-$HOME/.claude}

pkill -f 'python[0-9.]* .*claude_voice_overlay[.]pyw' 2>/dev/null
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/claude-voice.desktop"
rm -rf "$claude/claude-voice"
rm -f "$claude/skills/read-aloud"
for f in speak-reply.py test_speak_reply.py tts-voices.json; do
  rm -f "$claude/hooks/$f"
done
if ! python3 "$here/hook/register_hook.py" uninstall "$claude/settings.json"; then
  echo "Could not edit $claude/settings.json; remove the speak-reply.py hook by hand."
  exit 1
fi
echo "Claude Voice removed."
