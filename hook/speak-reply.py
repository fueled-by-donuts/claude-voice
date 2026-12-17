#!/usr/bin/env python3
"""Stop hook: speak Claude's final reply with ElevenLabs, falling back to macOS `say`.

API key: macOS Keychain, service "elevenlabs" (security add-generic-password -s elevenlabs -a "$USER" -w).
Mute:   touch ~/.claude/tts-off     Unmute: rm ~/.claude/tts-off   (or the Claude Voice menu bar app)
Stop the current reply and cancel queued ones: speak-reply.py --stop
Print the spoken text without speaking: speak-reply.py --print < payload.json
Play the last reply again: speak-reply.py --replay     Preview the chosen voice: speak-reply.py --preview
Read any text in full (a story, a doc), shown as requested by this session:
    speak-reply.py --say "Title" < text.md     (returns at once; Stop ends it)
"""
import fcntl
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from array import array

VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"  # ElevenLabs "George"; ~/.claude/tts-voice overrides it ("say" = macOS voice)
MODEL_ID = "eleven_flash_v2_5"     # lowest latency, half the per-character price
MAX_CHARS = 600
HOME = os.path.expanduser("~/.claude")
MUTE = os.path.join(HOME, "tts-off")
LOCK = os.path.join(HOME, "tts.lock")
ORIGIN = os.path.join(HOME, "tts-origin.json")  # read by the Claude Voice menu bar app
LAST_DIR = os.path.join(HOME, "tts-cache")       # last.json + last.mp3: the reply Replay plays again
VOICE_FILE = os.path.join(HOME, "tts-voice")    # written by the Claude Voice menu bar app


def muted():
    return os.path.exists(MUTE)


def voice_id():
    try:
        return open(VOICE_FILE).read().strip() or VOICE_ID
    except OSError:
        return VOICE_ID


def clean(text, limit=MAX_CHARS):
    text = re.sub(r"^[ \t]*(`{3,}|~{3,}).*?(^[ \t]*\1[ \t]*$|\Z)", "", text, flags=re.S | re.M)
    text = re.sub(r"^[ \t]*\|.*$", "", text, flags=re.M)  # tables
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # links
    text = re.sub(r"https?://\S+", "link", text)
    text = re.sub(r"\[\[.*?\]\]", "", text)  # `say` embedded commands
    text = re.sub(r"(?:~|\.{1,2})?(?:/[\w.@-]+){2,}/?",
                  lambda m: m.group().rstrip("/").rsplit("/", 1)[-1], text)  # paths
    text = re.sub(r"^\s*(#{1,6}|[-*+]|>)\s+", "", text, flags=re.M)
    text = re.sub(r"[`*]", "", text)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    text = " ".join(l if l[-1] in ".!?:;," else l + "." for l in lines)
    if limit and len(text) > limit:
        head = text[:limit]
        ends = [m.end() for m in re.finditer(r"[.!?](?=\s)", head)]
        cut = ends[-1] if ends else head.rfind(" ")
        text = head[:cut if cut > 0 else limit] + " Reply continues on screen."
    return text


def elevenlabs_key():
    try:
        return subprocess.run(
            ["/usr/bin/security", "find-generic-password", "-s", "elevenlabs", "-w"],
            capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        return ""


def elevenlabs_audio(text):
    """MP3 bytes from ElevenLabs, or None (no key, offline, quota, muted) so `say` takes over.
    Muted means no request at all: checked here, at the one place every caller goes through."""
    if muted():
        return None
    voice = voice_id()
    key = elevenlabs_key()
    if voice == "say" or not key:
        return None
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128",
        data=json.dumps({"text": text, "model_id": MODEL_ID}).encode(),
        headers={"xi-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read()
    except Exception:
        return None


def origin_link():
    """t3code:// link to the T3 Code thread this reply came from, or None outside T3 Code."""
    thread = os.environ.get("T3CODE_THREAD_ID")
    try:
        env = open(os.path.expanduser("~/.t3/userdata/environment-id")).read().strip()
    except OSError:
        return None
    return f"t3code://threads/{env}/{thread}" if thread and env else None


LEVEL_HZ = 30  # loudness samples per second, for the menu bar app's level bars


def loudness(mp3_path):
    """Loudness of the clip, LEVEL_HZ values a second, each 0..1. Empty if it can't be decoded."""
    wav = mp3_path + ".wav"
    try:
        subprocess.run(["/usr/bin/afconvert", "-f", "WAVE", "-d", "LEI16@8000", "-c", "1", mp3_path, wav],
                       check=True, capture_output=True, timeout=20)
        with wave.open(wav) as w:
            samples = array("h", w.readframes(w.getnframes()))
            step = max(1, w.getframerate() // LEVEL_HZ)
    except Exception:
        return []
    finally:
        if os.path.exists(wav):
            os.remove(wav)
    rms = [(sum(x * x for x in samples[i:i + step]) / step) ** 0.5 for i in range(0, len(samples), step)]
    peak = sorted(rms)[int(len(rms) * 0.95)] if rms else 0
    if not peak:
        return []
    # Meter ballistics: rise fast (~50 ms) but fall slowly (~150 ms), the way a VU meter
    # and the ear treat a pause, instead of snapping to zero between words. The 0.8 power
    # lifts quiet syllables, since perceived loudness grows slower than RMS.
    out, level = [], 0.0
    for r in rms:
        target = min(1.0, r / peak) ** 0.8
        level += (target - level) * (0.6 if target > level else 0.2)
        out.append(round(level, 2))
    return out


SCRATCH = os.path.expanduser("~/.t3/scratch")  # T3 Code's no-project chats: one dated folder each


def thread_title():
    """Title of the T3 Code thread this runs in, read from T3's state database (read-only), or None."""
    thread = os.environ.get("T3CODE_THREAD_ID")
    if not thread:
        return None
    try:
        import sqlite3
        db = os.path.expanduser("~/.t3/userdata/statev2.sqlite")
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1) as c:
            row = c.execute("select title from orchestration_v2_projection_threads where thread_id = ?",
                            (thread,)).fetchone()
        return row[0] if row and row[0] else None
    except Exception:
        return None


def project_label(cwd):
    """What the island calls the source: the project folder's name, or for a scratch chat
    (whose folder is a date and an id) the thread's title."""
    cwd = cwd.rstrip("/")
    if os.path.dirname(cwd) == SCRATCH:
        return thread_title() or "Scratch"
    return os.path.basename(cwd) or cwd


def mark_origin(cwd, speaking, levels=None, link=None, extra=None):
    """Record which session is speaking, so the menu bar app can jump to it and draw its levels.
    `extra` marks a read-aloud request: {"kind": "request", "title", "part", "parts"}."""
    info = {"link": link or origin_link(), "project": project_label(cwd),
            "speaking": speaking, "kind": "reply", **(extra or {})}
    if speaking and levels:
        info.update(levels=levels, levelHz=LEVEL_HZ, started=time.time())
    tmp = ORIGIN + ".tmp"
    with open(tmp, "w") as f:
        json.dump(info, f)
    os.replace(tmp, ORIGIN)


def save_last(text, cwd, audio, link=None):
    """Keep the reply, and the voice that spoke it, so Replay can play it again
    without another ElevenLabs call while the voice is unchanged."""
    os.makedirs(LAST_DIR, exist_ok=True)
    mp3 = os.path.join(LAST_DIR, "last.mp3")
    if audio:
        with open(mp3, "wb") as f:
            f.write(audio)
    elif os.path.exists(mp3):
        os.remove(mp3)
    with open(os.path.join(LAST_DIR, "last.json"), "w") as f:
        json.dump({"text": text, "cwd": cwd, "link": link or origin_link(), "voice": voice_id()}, f)


STOPPED = os.path.join(HOME, "tts-stopped-at")  # time of the last Stop; anything started before it is cancelled
PLAYERS = os.path.join(HOME, "tts-players")     # one file per playing player process, named by its pid


def player_cmd(audio_path):
    return ["/usr/bin/afplay", audio_path]


def say_cmd():
    return ["/usr/bin/say", "-f", "-"]


def stopped_since(started):
    """True if Stop was pressed after this reply or replay began, so it must not play."""
    try:
        with open(STOPPED) as f:
            return float(f.read()) >= started
    except (OSError, ValueError):
        return False


def run_player(cmd, text_input=None):
    """Run a player and register its pid, so stop() can end exactly this process."""
    os.makedirs(PLAYERS, exist_ok=True)
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE if text_input is not None else None)
    marker = os.path.join(PLAYERS, str(p.pid))
    open(marker, "w").close()
    try:
        p.communicate(text_input.encode() if text_input is not None else None)
    finally:
        if os.path.exists(marker):
            os.remove(marker)


def stop():
    """Stop the reply that is playing and cancel every one already started or queued behind it.
    Replies that begin after this still play."""
    with open(STOPPED + ".tmp", "w") as f:
        f.write(repr(time.time()))
    os.replace(STOPPED + ".tmp", STOPPED)
    try:
        pids = os.listdir(PLAYERS)
    except OSError:
        pids = []
    for pid in pids:
        try:
            os.kill(int(pid), signal.SIGTERM)
        except (ValueError, ProcessLookupError, PermissionError):
            pass
        try:
            os.remove(os.path.join(PLAYERS, pid))
        except OSError:
            pass


def play(text, cwd, audio_path, started, link=None):
    """Play one reply under the lock, so parallel sessions take turns.
    Skipped if muted, or if Stop was pressed after `started` (while it was fetched or queued)."""
    with open(LOCK, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.path.exists(MUTE) or stopped_since(started):
            return
        try:
            if audio_path:
                mark_origin(cwd, True, loudness(audio_path), link)
                run_player(player_cmd(audio_path))
            else:
                mark_origin(cwd, True, link=link)
                run_player(say_cmd(), text)
        finally:
            mark_origin(cwd, False, link=link)


def speak(text, cwd, started=None):
    """Runs detached."""
    started = started or time.time()
    if muted():  # muted between the reply and now: spend nothing, keep the last reply as it was
        return
    audio = elevenlabs_audio(text)  # fetched before the lock, so it overlaps another reply playing
    save_last(text, cwd, audio)
    if not audio:
        return play(text, cwd, None, started)
    with tempfile.NamedTemporaryFile(suffix=".mp3") as f:
        f.write(audio)
        f.flush()
        play(text, cwd, f.name, started)


def note_muted(cwd, extra=None):
    """Muted: nothing is fetched or played, but the island still shows what would have played,
    shaking once, so the user sees that Claude Voice is running and only muted."""
    mark_origin(cwd, False, extra={"mutedAttempt": time.time(), **(extra or {})})


PART_CHARS = 2500  # per ElevenLabs request: the first part starts fast, and Stop lands between parts


def split_parts(text):
    """Cut text into parts of at most PART_CHARS, at sentence ends where possible."""
    parts = []
    while len(text) > PART_CHARS:
        head = text[:PART_CHARS]
        ends = [m.end() for m in re.finditer(r"[.!?](?=\s)", head)]
        cut = ends[-1] if ends else head.rfind(" ")
        cut = cut if cut > 0 else PART_CHARS
        parts.append(head[:cut].strip())
        text = text[cut:].strip()
    return parts + ([text] if text else [])


def read_aloud(text, cwd, title, link=None):
    """Read a whole text, part by part, under the lock (replies from other sessions wait).
    The next part is fetched while the current one plays. Stop cancels the rest."""
    import threading
    started = time.time()
    link = link or origin_link()
    parts = split_parts(text)
    fetched = {}

    def fetch(i):
        fetched[i] = None if muted() else elevenlabs_audio(parts[i])

    with open(LOCK, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            nxt = threading.Thread(target=fetch, args=(0,), daemon=True)
            nxt.start()
            for i, part in enumerate(parts):
                nxt.join()
                if os.path.exists(MUTE) or stopped_since(started):
                    return
                if i + 1 < len(parts):
                    nxt = threading.Thread(target=fetch, args=(i + 1,), daemon=True)
                    nxt.start()
                extra = {"kind": "request", "title": title, "part": i + 1, "parts": len(parts)}
                audio = fetched.pop(i)
                if not audio:
                    mark_origin(cwd, True, link=link, extra=extra)
                    run_player(say_cmd(), part)
                else:
                    with tempfile.NamedTemporaryFile(suffix=".mp3") as f:
                        f.write(audio)
                        f.flush()
                        mark_origin(cwd, True, loudness(f.name), link, extra)
                        run_player(player_cmd(f.name))
                # Checked here too, so a Stop doesn't wait for the next part's download.
                if stopped_since(started):
                    return
        finally:
            mark_origin(cwd, False, link=link)


def replay():
    """Play the last reply again (the app's Replay button), in the voice chosen now."""
    started = time.time()
    if muted():
        return
    try:
        last = json.load(open(os.path.join(LAST_DIR, "last.json")))
    except (OSError, ValueError):
        return
    if last.get("voice") != voice_id():
        # The voice changed since: speak it again in the new voice, and keep that as the last reply.
        save_last(last["text"], last["cwd"], elevenlabs_audio(last["text"]), last.get("link"))
    mp3 = os.path.join(LAST_DIR, "last.mp3")
    play(last["text"], last["cwd"], mp3 if os.path.exists(mp3) else None, started, last.get("link"))


DEFAULT_VOICES = os.path.join(HOME, "hooks", "tts-voices.json")  # the voice list shipped with the repo
USER_VOICES = os.path.join(HOME, "tts-voices.json")             # your own list, if present, replaces it


def voices_file():
    """The voice list the hook and the app share: yours if you made one, else the default."""
    return USER_VOICES if os.path.exists(USER_VOICES) else DEFAULT_VOICES


def voice_info(voice):
    """The voice's entry in tts-voices.json: name, kind, and an optional greeting in its own language."""
    try:
        return next((v for v in json.load(open(voices_file())) if v["id"] == voice), {})
    except (OSError, ValueError):
        return {}


def preview_line(voice):
    if voice == "say":
        return ("Hi, this is how your replies will sound. I'm the voice built into your Mac. "
                "I'm not as natural as ElevenLabs, but I work offline and I cost nothing.")
    info = voice_info(voice)
    name = info.get("name", "a custom voice")
    greeting = info.get("greeting", "") + " " if info.get("greeting") else ""
    return (f"{greeting}Hi, this is how your replies will sound. I'm {name}, an ElevenLabs voice. "
            "I run on their Flash model, the fastest one they make, "
            "at half the price per character of their standard voices.")


def preview():
    """Play a short sample of the chosen voice (the menu bar app runs this when the voice changes).
    Each sample is cached by its text, so switching back and forth costs no credits."""
    started = time.time()
    if muted():
        return
    voice = voice_id()
    line = preview_line(voice)
    if voice == "say":
        return run_player(say_cmd(), line)
    digest = hashlib.sha1(line.encode()).hexdigest()[:8]
    cache = os.path.join(HOME, "tts-cache", f"preview-{voice}-{digest}.mp3")
    if not os.path.exists(cache):
        audio = elevenlabs_audio(line)
        if not audio:
            return run_player(say_cmd(), "Couldn't reach ElevenLabs.")
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache, "wb") as f:
            f.write(audio)
    if not stopped_since(started):
        run_player(player_cmd(cache))


def main():
    if sys.argv[1:] == ["--preview"]:
        return preview()
    if sys.argv[1:] == ["--replay"]:
        return replay()
    if sys.argv[1:] == ["--stop"]:
        return stop()
    if sys.argv[1:2] == ["--say-worker"]:
        return read_aloud(sys.stdin.read(), sys.argv[3], sys.argv[2], sys.argv[4] or None)
    if sys.argv[1:2] == ["--say"]:
        title = sys.argv[2] if len(sys.argv) > 2 else "Read aloud"
        text = clean(sys.stdin.read(), limit=0)
        if not text:
            return
        if os.path.exists(MUTE):
            note_muted(os.getcwd(), {"kind": "request", "title": title})
            sys.exit("Claude Voice is muted; nothing will play. Unmute first (rm ~/.claude/tts-off).")
        worker = subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), "--say-worker", title, os.getcwd(), origin_link() or ""],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True)
        worker.stdin.write(text.encode())
        worker.stdin.close()
        return
    if sys.argv[1:2] == ["--worker"]:
        return speak(sys.stdin.read(), sys.argv[2] if len(sys.argv) > 2 else "")
    payload = json.load(sys.stdin)
    text = clean(payload.get("last_assistant_message") or "")
    if sys.argv[1:] == ["--print"]:
        return print(text)
    if not text:
        return
    if os.path.exists(MUTE):
        return note_muted(payload.get("cwd") or os.getcwd())
    worker = subprocess.Popen(
        [sys.executable, os.path.abspath(__file__), "--worker", payload.get("cwd") or os.getcwd()],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, start_new_session=True)
    worker.stdin.write(text.encode())
    worker.stdin.close()


if __name__ == "__main__":
    main()
