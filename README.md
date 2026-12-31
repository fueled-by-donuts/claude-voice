# Claude Voice

Hear Claude Code's replies out loud, and see which session is talking. macOS, Windows and Linux.

![The notch island: a reply from a project called acme-shop opens it with voice bars; the volume button opens a slider, dragged down and back up; the clock button opens the earlier replies, first in one list, then by project; the voice menu lists the voices with Kate checked; right-clicking the badge shows the Voice animation menu with Bars checked and Swirl as the other choice; a read-aloud titled "Bedtime story" plays, marked "Requested by acme-shop"; the mute button stops it and turns red; a reply that arrives while muted shows a red muted icon and shakes.](docs/demo.avif)

- **Spoken replies:** each final reply is read aloud with ElevenLabs, or the system's offline voice without a key. Code blocks and tables are skipped, links and paths shortened, and long replies are cut at 600 characters.
- **Island or pill:** on a MacBook the island grows out of the notch. Elsewhere a small pill sits at the top of the screen. Both have Stop, Replay, a history of the last 20 replies, a voice picker, and buttons for volume and Mute.
- **Jump to the session:** click the session's name to open it in T3 Code or the Claude desktop app.
- **Read-aloud:** ask Claude to "read me that doc" or "tell me a story", and it is read in full.

## Install

Download it for [macOS](https://github.com/fueled-by-donuts/claude-voice/releases/latest/download/Claude-Voice.dmg) or [Windows](https://github.com/fueled-by-donuts/claude-voice/releases/latest/download/Claude-Voice-Setup.exe). Neither is signed with a paid certificate, so each system asks once before opening it:

- **macOS 14+:** drag the app onto Applications and open it. When macOS blocks it, go to System Settings → Privacy & Security and click Open Anyway. It needs Apple's command line tools, and offers to install them. Uninstall from its menu bar icon.
- **Windows 10+:** run the installer. If "Windows protected your PC" appears, click More info, then Run anyway. Python is included. Uninstall in Settings → Apps.

### From source

Paste this into Claude Code, with your system's installer from below:

```
Set up https://github.com/fueled-by-donuts/claude-voice for me: clone it to ~/claude-voice and run <installer>
```

Or run the commands yourself. Each installer is safe to run again; run it again after `git pull` to update.

#### macOS

Needs macOS 14+, Python 3 and the Xcode command line tools.

```sh
git clone --depth 1 https://github.com/fueled-by-donuts/claude-voice ~/claude-voice
~/claude-voice/install.sh
```

#### Windows

Needs Python 3.8+ (`winget install Python.Python.3.12`).

```powershell
git clone --depth 1 https://github.com/fueled-by-donuts/claude-voice $HOME\claude-voice
powershell -ExecutionPolicy Bypass -File $HOME\claude-voice\windows\install.ps1
```

#### Linux

Install the packages first. Arch or Omarchy: `sudo pacman -S --needed git python tk mpv espeak-ng ffmpeg xorg-xwayland`. Debian or Ubuntu: `sudo apt install git python3-tk mpv espeak-ng ffmpeg`.

```sh
git clone --depth 1 https://github.com/fueled-by-donuts/claude-voice ~/claude-voice
~/claude-voice/linux/install.sh
```

On Hyprland, if the pill doesn't start at login, add `exec-once = python3 ~/.claude/claude-voice/claude_voice_overlay.pyw` to `hyprland.conf`.

To uninstall a source install, run `uninstall.sh`, `windows\uninstall.ps1` or `linux/uninstall.sh`.

## ElevenLabs key

Optional. Without one, the offline voice is used. The key needs only the Text to Speech permission.

| | |
|---|---|
| macOS | `security add-generic-password -s elevenlabs -a "$USER" -w` |
| Windows | `cmdkey /generic:elevenlabs /user:elevenlabs /pass:YOUR_KEY` |
| Linux | `secret-tool store --label=ElevenLabs service elevenlabs` |

## Local voice (Apple Silicon, experimental)

A voice whose id starts with `local:` is made by a text-to-speech model running on your Mac: no key, no credits, no network. The hook starts `hook/local-voice-server.py` on the first reply, keeps the model loaded, and the server exits after 30 idle minutes. Long replies are spoken in parts of about 300 characters, the next made while one plays.

1. Make a Python with the model runtime: `uv venv -p python3.12 ~/.local/share/claude-voice/venv && VIRTUAL_ENV=~/.local/share/claude-voice/venv uv pip install mlx-audio lameenc`. Use an arm64 Python; MLX has no Intel build.
2. Put a [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) model in MLX format somewhere, for example `~/.local/share/claude-voice/models/myvoice`, and describe it in `~/.claude/tts-local.json`:

   ```json
   {"python": "~/.local/share/claude-voice/venv/bin/python", "port": 47621, "idle_s": 1800,
    "voices": {"local:myvoice": {"model": "~/.local/share/claude-voice/models/myvoice", "speaker": "myvoice", "language": "auto"}}}
   ```

   A fine-tuned (custom voice) model takes `speaker`. A base model clones from a clip instead: give `ref_audio` (a 10 to 15 second WAV) and `ref_text` (its exact words).
3. Add `{"id": "local:myvoice", "name": "My voice (on this Mac)", "kind": "Offline"}` to your `~/.claude/tts-voices.json` and pick it in the voice menu.

On an M2 Max a 1.7B model makes speech in about 0.4 times its length. If the server can't start or fails, the reply falls back to the offline voice; its log is `~/.claude/tts-local.log`.

## Use

| | |
|---|---|
| Mute / unmute | Mute button, or `touch ~/.claude/tts-off` / `rm ~/.claude/tts-off` |
| Volume (Claude Voice only, 5 to 100) | Volume button, or `echo 60 > ~/.claude/tts-volume` |
| Stop (and cancel queued replies) | Stop button, or `speak-reply.py --stop` |
| Play the last reply again | Replay button, or `speak-reply.py --replay` |
| Play an earlier reply, or open its session | Clock button: the last 20 replies, all together or by project, kept in `~/.claude/tts-cache/history` |
| Hear the chosen voice | Pick it in the voice menu, or `speak-reply.py --preview` |

To change the voice list, copy `hook/tts-voices.json` to `~/.claude/tts-voices.json`, edit it, and run the installer again.

When several sessions finish at once, their replies take turns. One that has waited over a minute is not read out; it is in the earlier replies, behind the clock button.

Replies play where Claude Code runs. Mute it while you work from another device.

## Known limits

- Windows has been tested only in CI, not yet on a real PC.
- Linux has been tested on Omarchy (Hyprland). On Linux the pill has square corners and centres across all monitors.
- Terminal sessions have no window to jump back to.

## Development

```sh
python3 hook/test_speak_reply.py && python3 hook/test_register_hook.py
xvfb-run -a python3 pill/test_pill.py   # Linux
```

CI runs these on macOS, Windows and Linux, and installs, runs and uninstalls both downloads. Build them with `app/build-dmg.sh` and `windows\installer\build.ps1`. To release both, push a tag: `git tag v1.1.0 && git push origin v1.1.0`.

## License

MIT
