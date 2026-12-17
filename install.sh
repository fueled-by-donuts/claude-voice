#!/bin/zsh
# Links the hook into ~/.claude/hooks (so edits here are live) and builds the app.
# Registering the Stop hook in ~/.claude/settings.json is left to you: see README.
set -euo pipefail
here=${0:A:h}
mkdir -p ~/.claude/hooks
for f in speak-reply.py test_speak_reply.py tts-voices.json; do
  ln -sf "$here/hook/$f" ~/.claude/hooks/$f
done
"$here/app/build.sh"
