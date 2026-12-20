# Claude Voice

Hear Claude Code's replies out loud, see what's playing, and jump back to the session that said it. For macOS, Windows and Linux.

| | Mac | Windows 10/11 | Linux |
|---|---|---|---|
| Spoken replies | ElevenLabs, or the macOS voice | ElevenLabs, or the Windows voice | ElevenLabs (through mpv, ffplay or mpg123), or espeak-ng |
| Display | Notch island, or a floating pill | Floating pill at the top centre | Floating pill at the top centre (X11, or XWayland under Wayland) |
| Jump to the session | Yes | Yes | Yes, where the app registers its link type |
| Works with | T3 Code, Claude desktop app | T3 Code, Claude desktop app | T3 Code (not yet checked on Linux) |

The Windows version has been tested by its unit tests and on GitHub's Windows runners, not yet on a Windows machine. The Linux version has been tested in Ubuntu (arm64) and Arch containers with a virtual display, and by one user on Omarchy (Hyprland, arm64).

**Jump back to the session.** Several sessions can be running at once, and a voice alone doesn't say which one is talking. The island shows the session's name, and clicking the name opens that session: its thread in T3 Code, or its session in the Claude desktop app. Sessions started from a plain terminal have no window to open, so the name is not clickable there.

**Two designs.** On a MacBook the island grows out of the notch like the Dynamic Island. On any Mac or PC the floating pill does the same job in a small rounded bar, with the same controls. Both show the session, the voice, Stop, Replay and Mute.

![The notch island: a reply from a project called acme-shop opens it with voice bars; a click opens the controls; the voice menu lists the voices with Kate checked; right-clicking the badge shows the Voice animation menu with Bars checked and Swirl as the other choice; a read-aloud titled "Bedtime story" plays, marked "Requested by acme-shop"; a reply that arrives while muted shows a red muted icon and shakes.](docs/demo.gif)

- **A Stop hook** (`hook/speak-reply.py`) reads each final reply aloud with ElevenLabs, or the system's offline voice if there's no key or no network. Code blocks, tables, links and paths are stripped first; replies are cut at 600 characters.
- **An app** shows what's playing: on the Mac (`app/`) a Dynamic Island-style panel around the MacBook notch, plus an optional floating pill and a menu bar item; on Windows and Linux (`pill/`) the floating pill.
  - While something plays, the island is open: source, voice, level bars that move with the voice (or a swirl; right-click the island to switch), Stop, Replay, Mute, voice picker, and a link back to the session it came from: its T3 Code thread, or its session in the Claude desktop app.
  - When it ends, the island folds to a small badge for five minutes, then hides.
  - While muted, nothing is fetched or played, but the island still shows what tried to play and shakes once.
- **Read-aloud**: an agent can have any text read in full, not cut to a reply's length, shown as "Requested by" its session:

  ```sh
  ~/.claude/hooks/speak-reply.py --say "Bedtime story" < story.md
  ```

## Requirements

- **macOS:** macOS 14 or later, Xcode command line tools (`swiftc`), Python 3.
- **Windows:** Windows 10 or 11, Python 3.8+.
- **Linux:** Python 3.8+ with tkinter, an MP3 player (mpv, ffplay or mpg123), espeak-ng, and optionally ffmpeg for bars that follow the voice. The pill needs X11 or XWayland.

An ElevenLabs API key is optional everywhere.

## Install

Everything is on the `main` branch: the Mac app in `app/`, Windows in `windows/`, Linux in `linux/`, the shared hook in `hook/` and the Windows and Linux pill in `pill/`. Each version is also published on the [Releases](https://github.com/fueled-by-donuts/claude-voice/releases) page as a zip. To update, run `git pull` in the clone (or download the new zip), then run the installer again.

### macOS

Paste this into Claude Code:

```
Set up https://github.com/fueled-by-donuts/claude-voice for me: clone it to ~/claude-voice and run ./install.sh
```

Or run it yourself:

```sh
git clone https://github.com/fueled-by-donuts/claude-voice ~/claude-voice
~/claude-voice/install.sh
```

`install.sh` does the whole setup and is safe to run again:

1. Links the hook, the voice list and a `read-aloud` skill into `~/.claude`. Edits to the clone are live.
2. Registers the Stop hook in `~/.claude/settings.json`, keeping a backup and any hooks you already have.
3. Builds `~/Applications/Claude Voice.app` and starts it at login. Set `BUNDLE_ID` to use your own bundle id.
4. Tells you whether an ElevenLabs key is set.

Your next reply is read out loud. To remove everything: `~/claude-voice/uninstall.sh`.

### Windows

Needs Python 3.8+ from python.org or `winget install Python.Python.3.12` (with "tcl/tk and IDLE", the default, for the island) and Claude Code. Windows has no notch, so the island is a pill at the top centre of the main screen. It is a tkinter app with no packages to install.

In Claude Code, or in the Code tab of the Claude desktop app, paste:

```
Set up https://github.com/fueled-by-donuts/claude-voice for me: clone it to ~/claude-voice and run windows\install.ps1
```

Or run it yourself, with git:

```powershell
git clone https://github.com/fueled-by-donuts/claude-voice $HOME\claude-voice
powershell -ExecutionPolicy Bypass -File $HOME\claude-voice\windows\install.ps1
```

Or without git: download the zip of the [latest release](https://github.com/fueled-by-donuts/claude-voice/releases/latest), unzip it, and run `powershell -ExecutionPolicy Bypass -File <unzipped folder>\windows\install.ps1`.

`install.ps1` copies the hook and the `read-aloud` skill into `~\.claude` (run it again after updating the clone), registers the Stop hook in `~\.claude\settings.json` in exec form (Python path plus script, no shell involved), and starts the island at login. Remove everything with `windows\uninstall.ps1`.

- **Voice:** without an ElevenLabs key, replies use the Windows voice (SAPI). Store a key with `cmdkey /generic:elevenlabs /user:elevenlabs /pass:YOUR_KEY`, or set `ELEVENLABS_API_KEY`.
- **Mute:** the Mute button, or create and delete `~\.claude\tts-off`.
- **Differences from the Mac app:** no loudness-driven bars (they move on their own while it speaks), and no swirl or haptics. Clicking the name in the open pill jumps to the session it came from, as on the Mac. GitHub Actions installs it on Windows, runs the hook from the settings entry and uninstalls it. Nobody has yet heard it play on a Windows PC or seen the island there.

### Linux

Install the packages first. On Arch and Omarchy:

```sh
sudo pacman -S --needed git python tk mpv espeak-ng ffmpeg xorg-xwayland
```

On Debian or Ubuntu: `sudo apt install git python3-tk mpv espeak-ng ffmpeg`. On Fedora: `sudo dnf install git python3-tkinter mpv espeak-ng ffmpeg-free`.

Paste this into Claude Code:

```
Set up https://github.com/fueled-by-donuts/claude-voice for me: clone it to ~/claude-voice and run linux/install.sh
```

Or run it yourself:

```sh
git clone https://github.com/fueled-by-donuts/claude-voice ~/claude-voice
~/claude-voice/linux/install.sh
```

It is pure Python, so the same steps work on x86-64 and arm64, with nothing to build.

`linux/install.sh` uses `/usr/bin/python3` when it exists, so a pyenv or mise shim doesn't decide which Python runs the hook. It links the hook and the `read-aloud` skill into `~/.claude` (edits to the clone are live), registers the Stop hook in `~/.claude/settings.json` in exec form, starts the pill, and adds `~/.config/autostart/claude-voice.desktop` so it starts at login. It then lists which player, voice and ElevenLabs key it found, and the command that installs anything missing. Remove everything with `linux/uninstall.sh`.

- **Voice:** without an ElevenLabs key, replies use espeak-ng. Store a key in the Secret Service with `secret-tool store --label=ElevenLabs service elevenlabs`, or in a file: `(umask 077; printf %s YOUR_KEY > ~/.claude/elevenlabs-key)`. `ELEVENLABS_API_KEY` works too, but a hook launched from a desktop app usually doesn't see your shell's variables.
- **Wayland:** the pill is a tkinter window, so on Wayland it runs through XWayland, which GNOME and KDE include; on Arch and Hyprland it is the `xorg-xwayland` package. It has square corners and appears at the top centre of the whole X screen, which spans every monitor.
- **Hyprland:** if your session doesn't run XDG autostart entries, add `exec-once = python3 ~/.claude/claude-voice/claude_voice_overlay.pyw` to `hyprland.conf`.
- **Jump to the session:** clicking the session's name runs `xdg-open` on its `t3code://` or `claude://` link, which works only if an installed app has registered that link type. The installer says whether one has. There is no official Claude desktop app for Linux; community builds that keep their data in `~/.config/Claude` are looked up the same way as on Mac and Windows.
- **Checked so far on one desktop only** (Omarchy, Hyprland on arm64). Not yet checked elsewhere: where the pill lands and whether it stays on top under other Wayland compositors, sharpness on HiDPI screens, autostart on each desktop, and playback through PipeWire or PulseAudio. Reports welcome.

## Claude desktop app

Sessions started in the Claude desktop app (Mac or Windows) work the same way: the hook finds the app's own record of the session and writes a `claude://code/continue?session=local_…` link, so clicking the island's title opens that session. Terminal sessions have no link, and the title does nothing.

## Ask Claude to talk to you

The `read-aloud` skill lets Claude read anything to you in full: "read me that doc", "tell me a bedtime story", "say the summary out loud". It plays in the island, marked as requested by that session.

### ElevenLabs

On macOS, store the key in the Keychain under the service `elevenlabs`:

```sh
security add-generic-password -s elevenlabs -a "$USER" -w
```

On Windows and Linux, see their install sections. The key only needs the Text to Speech permission. Replies use the `eleven_flash_v2_5` model. Without a key, the system's offline voice is used.

## Use

| | |
|---|---|
| Mute / unmute | Island or pill button, or `touch ~/.claude/tts-off` / `rm ~/.claude/tts-off` |
| Stop (and cancel queued replies) | Stop button, or `speak-reply.py --stop` |
| Play the last reply again | Replay button, or `speak-reply.py --replay` |
| Hear the chosen voice | Pick it in the voice menu, or `speak-reply.py --preview` |
| See what would be spoken | `speak-reply.py --print < payload.json` |

The default voices are ElevenLabs' stock voices, listed in `hook/tts-voices.json`. To use your own, copy that file to `~/.claude/tts-voices.json` and edit it there; it replaces the default and stays out of the repo. Each entry is `{"id", "name", "kind"}`, plus an optional `"greeting"` the voice says first in its preview. Restart the app after editing. On macOS:

```sh
launchctl kickstart -k gui/$(id -u)/com.fueledbydonuts.claude-voice
```

On Windows and Linux, run the installer again.

Right-click the island or the pill to switch the voice animation (bars or swirl) and the island's haptic pattern (felt on a Force Touch trackpad).

## Working from an iPad or another device

The hook runs where Claude Code runs, so replies are spoken on that computer's speakers even when you read them on an iPad or phone connected to it. Mute the computer while you work elsewhere (`touch ~/.claude/tts-off`), or you'll hear each reply in two places.

The island and the pill exist only on the computer. On an iPad, use the read-aloud and dictation settings of the app you reach Claude Code through. Those settings are usually stored separately on each device, so set them again on the iPad. If that app can use an ElevenLabs key saved on the Mac, the iPad needs no key of its own. Library and custom voices need a paid ElevenLabs plan.

## How it fits together

The hook and the app share only files in `~/.claude`. `speak-reply.py`'s docstring and `app/main.swift`'s header list each one.

## Tests

```sh
python3 hook/test_speak_reply.py
python3 hook/test_register_hook.py
xvfb-run -a python3 pill/test_pill.py   # Linux; drop xvfb-run on a desktop
```

The tests use real processes as players and a stubbed ElevenLabs, so they spend no credits. Platform-specific tests run only on their platform. GitHub Actions runs them on macOS, Windows and Linux (x86-64 and arm64), and on Windows and Linux also installs, runs the hook from the settings entry and uninstalls. The Mac app has no tests of its own: its buttons call the hook, which is tested.

## Releasing

Releases come from `main`. Tag the commit and push the tag; the `release` workflow publishes the GitHub release with notes:

```sh
git tag v1.1.0 && git push origin v1.1.0
```

## License

MIT
