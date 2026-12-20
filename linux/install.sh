#!/usr/bin/env bash
# Sets Claude Voice up on Linux. Safe to run again.
#   linux/install.sh [--no-app]
#   1. links the hook, its voice list and the read-aloud skill into ~/.claude (edits to the clone are live)
#   2. registers the Stop hook in ~/.claude/settings.json (backup kept next to it)
#   3. links the pill app, starts it at login (XDG autostart) and now (skip with --no-app)
#   4. says which player, voice and ElevenLabs key it found, and what to install if one is missing
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
claude=${CLAUDE_DIR:-$HOME/.claude}
autostart=${XDG_CONFIG_HOME:-$HOME/.config}/autostart
app=1
[[ "${1:-}" == "--no-app" ]] && app=0

[[ "$(uname)" == Linux ]] || { echo "This installer is for Linux. On macOS run ./install.sh; on Windows windows\\install.ps1."; exit 1; }
# The system Python first: a pyenv or mise shim on PATH would make the hook's interpreter
# depend on the project it runs in, and may lack tkinter. The hook needs only the standard library.
python=/usr/bin/python3
[[ -x "$python" ]] || python=$(command -v python3 || true)
[[ -n "$python" ]] || { echo "python3 not found. Install it with your package manager, then run this again."; exit 1; }

# What to tell the user to install, in their package manager's words.
if command -v pacman >/dev/null; then pkgs=(sudo pacman -S --needed tk mpv espeak-ng ffmpeg xorg-xwayland)
elif command -v apt-get >/dev/null; then pkgs=(sudo apt install python3-tk mpv espeak-ng ffmpeg)
elif command -v dnf >/dev/null; then pkgs=(sudo dnf install python3-tkinter mpv espeak-ng ffmpeg-free)
elif command -v zypper >/dev/null; then pkgs=(sudo zypper install python3-tk mpv espeak-ng ffmpeg)
else pkgs=(your package manager: tkinter for Python 3, mpv, espeak-ng, ffmpeg)
fi
missing=0

mkdir -p "$claude/hooks" "$claude/skills"
for f in speak-reply.py test_speak_reply.py tts-voices.json; do
  ln -sf "$here/hook/$f" "$claude/hooks/$f"
done
ln -sfn "$here/skill/read-aloud" "$claude/skills/read-aloud"
echo "✓ hook and read-aloud skill linked into $claude"

"$python" "$here/hook/register_hook.py" install "$claude/settings.json" "$python" "$claude/hooks/speak-reply.py"

player=$(command -v mpv || command -v ffplay || command -v mpg123 || true)
voice=$(command -v espeak-ng || command -v espeak || true)
if [[ -n "$player" ]]; then echo "✓ MP3 player: $player"
else echo "• No MP3 player (mpv, ffplay or mpg123): ElevenLabs voices can't play, so none are fetched."; missing=1
fi
if [[ -n "$voice" ]]; then echo "✓ offline voice: $voice"
else echo "• No offline voice (espeak-ng or espeak): without ElevenLabs, nothing is spoken."; missing=1
fi
command -v ffmpeg >/dev/null || echo "• No ffmpeg: the pill's bars move on their own instead of with the voice."

if (( app )); then
  if ! "$python" -c "import tkinter" 2>/dev/null; then
    echo "• tkinter is missing, so there is no pill. Replies are still read aloud."; missing=1
  else
    mkdir -p "$claude/claude-voice" "$autostart"
    ln -sf "$here/pill/claude_voice_overlay.pyw" "$claude/claude-voice/claude_voice_overlay.pyw"
    cat > "$autostart/claude-voice.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Claude Voice
Comment=Shows what Claude Code is saying
Exec="$python" "$claude/claude-voice/claude_voice_overlay.pyw"
NoDisplay=true
X-GNOME-Autostart-enabled=true
EOF
    pkill -f 'python[0-9.]* .*claude_voice_overlay[.]pyw' 2>/dev/null || true
    if [[ -n "${DISPLAY:-}" ]]; then
      setsid "$python" "$claude/claude-voice/claude_voice_overlay.pyw" </dev/null >/dev/null 2>&1 &
      echo "✓ pill started, and set to start at login ($autostart/claude-voice.desktop)"
    else
      echo "• No X display (\$DISPLAY is empty): the pill needs X11 or XWayland (on Arch: xorg-xwayland). It is set to start at login."
    fi
    if [[ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]]; then
      echo "  Hyprland: if your session doesn't run XDG autostart entries, add to hyprland.conf:"
      echo "    exec-once = $python $claude/claude-voice/claude_voice_overlay.pyw"
    fi
  fi
fi

for scheme in t3code claude; do
  handler=$(xdg-mime query default "x-scheme-handler/$scheme" 2>/dev/null || true)
  if [[ -n "$handler" ]]; then echo "✓ $scheme:// links open with $handler"
  else echo "• Nothing opens $scheme:// links, so clicking a session from that app does nothing."
  fi
done

if [[ -n "${ELEVENLABS_API_KEY:-}" ]] || [[ -s "$claude/elevenlabs-key" ]] ||
   { command -v secret-tool >/dev/null && [[ -n "$(secret-tool lookup service elevenlabs 2>/dev/null)" ]]; }; then
  echo "✓ ElevenLabs key found"
else
  echo "• No ElevenLabs key: replies use the offline voice. For ElevenLabs voices, run one of:"
  echo "    secret-tool store --label=ElevenLabs service elevenlabs"
  echo "    (umask 077; printf %s YOUR_KEY > $claude/elevenlabs-key)"
fi

if (( missing )); then
  echo "To install what's missing: ${pkgs[*]}"
fi
echo "Done. Your next Claude Code reply will be read out loud."
