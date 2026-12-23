#!/bin/zsh
# Shipped inside the packaged Claude Voice.app and run by it (app/setup.swift), not by hand.
#   setup.sh install VERSION EXECUTABLE     copies the hook and skill, registers the hook, starts the app at login
#   setup.sh uninstall                      removes all of that; keeps the voice list and the Keychain key
set -euo pipefail
here=${0:A:h}
claude=$HOME/.claude
bundle=com.fueledbydonuts.claude-voice
agent=$HOME/Library/LaunchAgents/$bundle.plist
py=/usr/bin/python3

if [[ $1 == install ]]; then
  mkdir -p "$claude/hooks" "$claude/skills" "${agent:h}"
  # Remove first: a source install left links here, and copying through one would edit the clone.
  for f in speak-reply.py tts-voices.json; do
    rm -f "$claude/hooks/$f"
    cp "$here/hook/$f" "$claude/hooks/$f"
  done
  rm -rf "$claude/skills/read-aloud"
  cp -R "$here/read-aloud" "$claude/skills/read-aloud"
  $py "$here/hook/register_hook.py" install "$claude/settings.json" $py "$claude/hooks/speak-reply.py"
  # plutil writes the path, so a folder name with & or < in it stays valid XML.
  rm -f "$agent"
  plutil -create xml1 "$agent"
  plutil -insert Label -string $bundle "$agent"
  plutil -insert ProgramArguments -array "$agent"
  plutil -insert ProgramArguments.0 -string "$3" "$agent"
  plutil -insert RunAtLoad -bool true "$agent"
  # Without this launchd throttles the app like a daemon, and clicks lag when the Mac is busy.
  plutil -insert ProcessType -string Interactive "$agent"
  print -r -- "$2" > "$claude/claude-voice-app-version"
else
  $py "$here/hook/register_hook.py" uninstall "$claude/settings.json"
  # No launchctl bootout: the app may be that job, and it still has to move itself to the Trash.
  rm -f "$agent" "$claude/hooks/speak-reply.py" "$claude/hooks/tts-voices.json" "$claude/claude-voice-app-version"
  rm -rf "$claude/skills/read-aloud"
fi
