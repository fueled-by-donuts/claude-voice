#!/usr/bin/env python3
"""Stop hook: speak Claude's final reply with ElevenLabs, falling back to the system voice.

Runs on macOS (afplay, say), Windows (Media Control Interface, SAPI through PowerShell) and
Linux (mpv, ffplay or mpg123 for MP3; espeak-ng or espeak for the offline voice).
API key:
  macOS:   Keychain, service "elevenlabs" (security add-generic-password -s elevenlabs -a "$USER" -w)
  Windows: env var ELEVENLABS_API_KEY, else Credential Manager, target "elevenlabs"
           (cmdkey /generic:elevenlabs /user:elevenlabs /pass:KEY)
  Linux:   env var ELEVENLABS_API_KEY, else the Secret Service (secret-tool store --label=ElevenLabs
           service elevenlabs), else the file ~/.claude/elevenlabs-key (chmod 600)
Mute:   touch ~/.claude/tts-off     Unmute: rm ~/.claude/tts-off   (or the Claude Voice app)
Local voice: a voice id starting with "local:" (e.g. local:myvoice) is spoken by a model running on this
        Mac instead of ElevenLabs. ~/.claude/tts-local.json says which Python runs local-voice-server.py
        and where the model is; the server starts on the first reply and exits when idle.
Volume: echo 60 > ~/.claude/tts-volume   (percent, 5 to 100; absent = 100). ElevenLabs audio follows a
        change while it plays (on Linux with mpv); the offline voices take it at their next sentence.
Stop the current reply and cancel queued ones: speak-reply.py --stop
Print the spoken text without speaking: speak-reply.py --print < payload.json
Play the last reply again: speak-reply.py --replay     Preview the chosen voice: speak-reply.py --preview
Play an older one: speak-reply.py --replay ID   (ID: a file name in ~/.claude/tts-cache/history, without .json)
Read any text in full (a story, a doc), shown as requested by this session:
    speak-reply.py --say "Title" < text.md     (returns at once; Stop ends it)
"""
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
# Modules only the worker needs (urllib.request above all) are imported where they are used:
# loading them here doubled the CPU of the hook and of --stop.

WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")
if WINDOWS:
    import msvcrt
else:
    import fcntl

VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"  # ElevenLabs "George"; ~/.claude/tts-voice overrides it ("say" = macOS voice)
MODEL_ID = "eleven_flash_v2_5"     # lowest latency, half the per-character price
MAX_CHARS = 600
HOME = os.path.expanduser("~/.claude")
MUTE = os.path.join(HOME, "tts-off")
LOCK = os.path.join(HOME, "tts.lock")
ORIGIN = os.path.join(HOME, "tts-origin.json")  # read by the Claude Voice menu bar app
LAST_DIR = os.path.join(HOME, "tts-cache")       # last.json + last.mp3: the reply Replay plays again
HISTORY = 20                                     # replies kept in LAST_DIR/history, as <id>.json + <id>.mp3
VOICE_FILE = os.path.join(HOME, "tts-voice")    # written by the Claude Voice menu bar app
VOLUME_FILE = os.path.join(HOME, "tts-volume")  # percent, 5 to 100, written by the app's volume slider
LOCAL_CONFIG = os.path.join(HOME, "tts-local.json")  # local voices: the Python and port of the voice server
LOCAL_SERVER = os.path.join(os.path.dirname(os.path.realpath(__file__)), "local-voice-server.py")
MAX_WAIT = 60  # seconds a reply may wait for its turn; after that it is only kept in the history
LOCAL_PART_CHARS = 300  # a local voice speaks a long reply in parts this size, the next made while one plays


def muted():
    return os.path.exists(MUTE)


def volume():
    """Claude Voice's own volume in percent (5 to 100), on top of the system volume."""
    try:
        with open(VOLUME_FILE, encoding="utf-8") as f:
            return max(5, min(100, int(round(float(f.read())))))
    except (OSError, ValueError):
        return 100


def replace_file(tmp, dst):
    """os.replace, retried briefly: on Windows it fails while the app has the target open."""
    for attempt in range(40):
        try:
            return os.replace(tmp, dst)
        except PermissionError:
            if not WINDOWS or attempt == 39:
                raise
            time.sleep(0.025)


def lock_exclusive(f):
    """Block until this process holds the lock on the open file; the OS drops it when the file closes."""
    if not WINDOWS:
        return fcntl.flock(f, fcntl.LOCK_EX)
    while True:
        try:
            f.seek(0)
            return msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            time.sleep(0.1)


@contextlib.contextmanager
def temp_audio(audio):
    """The audio bytes in a file another process can open by name (NamedTemporaryFile can't do that on Windows)."""
    fd, path = tempfile.mkstemp(suffix=".mp3")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(audio)
        yield path
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def spawn_detached(args):
    """Start a background worker that outlives this process, with a stdin pipe for its text."""
    pipes = dict(stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not WINDOWS:
        return subprocess.Popen(args, start_new_session=True, **pipes)
    DETACHED_PROCESS, NEW_PROCESS_GROUP, BREAKAWAY_FROM_JOB = 0x8, 0x200, 0x01000000
    flags = DETACHED_PROCESS | NEW_PROCESS_GROUP
    try:  # leave the job object Claude Code runs hooks in, so the worker isn't killed with the hook
        return subprocess.Popen(args, creationflags=flags | BREAKAWAY_FROM_JOB, **pipes)
    except OSError:  # the job forbids breakaway
        return subprocess.Popen(args, creationflags=flags, **pipes)


def voice_id():
    try:
        return open(VOICE_FILE, encoding="utf-8").read().strip() or VOICE_ID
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
    text = re.sub(r"(?:[A-Za-z]:|(?<!\\))(?:\\+[\w.@-]+){2,}\\?",
                  lambda m: m.group().rstrip("\\").rsplit("\\", 1)[-1], text)  # Windows paths
    text = re.sub(r"^[^\S\n]*(#{1,6}|[-*+]|>)\s+", "", text, flags=re.M)
    text = re.sub(r"[`*]", "", text)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    text = " ".join(l if l[-1] in ".!?:;," else l + "." for l in lines)
    if limit and len(text) > limit:
        head = text[:limit]
        ends = [m.end() for m in re.finditer(r"[.!?](?=\s)", head)]
        cut = ends[-1] if ends else head.rfind(" ")
        text = head[:cut if cut > 0 else limit] + " Reply continues on screen."
    return text


def windows_credential(target):
    """The password of a generic Windows Credential Manager entry, or "" (cmdkey /generic:... stores UTF-16)."""
    import ctypes
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
                    ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
                    ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                    ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
                    ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                 ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
    advapi.CredReadW.restype = wintypes.BOOL
    advapi.CredFree.argtypes = [ctypes.c_void_p]
    found = ctypes.POINTER(CREDENTIAL)()
    if not advapi.CredReadW(target, 1, 0, ctypes.byref(found)):  # 1 = CRED_TYPE_GENERIC
        return ""
    try:
        cred = found.contents
        return bytes(cred.CredentialBlob[:cred.CredentialBlobSize]).decode("utf-16-le").strip()
    finally:
        advapi.CredFree(found)


KEY_FILE = os.path.join(HOME, "elevenlabs-key")  # Linux, when there is no Secret Service


def linux_key():
    """ELEVENLABS_API_KEY, else the Secret Service entry service=elevenlabs, else ~/.claude/elevenlabs-key.
    The environment comes first so a terminal can override; a hook launched by a desktop app
    usually doesn't see shell variables, hence the keyring and the file."""
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if key:
        return key
    if shutil.which("secret-tool"):
        try:
            key = subprocess.run(["secret-tool", "lookup", "service", "elevenlabs"],
                                 capture_output=True, text=True, timeout=5).stdout.strip()
        except Exception:
            key = ""
        if key:
            return key
    try:
        with open(KEY_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def elevenlabs_key():
    if LINUX:
        return linux_key()
    if WINDOWS:  # macOS keeps the Keychain only, so a stray env var can't start spending credits there
        key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
        if key:
            return key
        try:
            return windows_credential("elevenlabs")
        except Exception:
            return ""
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
    if voice == "say" or player_cmd("probe.mp3") is None:  # no MP3 player: don't pay for audio we can't play
        return None
    key = elevenlabs_key()
    if not key:
        return None
    import urllib.request
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128",
        data=json.dumps({"text": text, "model_id": MODEL_ID}).encode(),
        headers={"xi-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read()
    except Exception:
        return None


def is_local(voice):
    return voice.startswith("local:")


def local_config():
    try:
        with open(LOCAL_CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def local_url(cfg, path):
    return f"http://127.0.0.1:{int(cfg.get('port', 47621))}{path}"


LOCAL_LABEL = "com.fueledbydonuts.claude-voice.local-voice"


def launchd_start(cmd, log_path):
    """Run cmd as an interactive launchd job, or return False where that can't be done. A process
    started from a hook shares the CPU equally with every build on the Mac: at load 500 the same
    sentence took 14 to 29 s that way and 4 to 8 s as an interactive job. The plist is not in
    LaunchAgents, so nothing starts at login."""
    if sys.platform != "darwin":
        return False
    import plistlib
    plist, domain = os.path.join(HOME, "tts-local.plist"), f"gui/{os.getuid()}"
    job = plistlib.dumps({"Label": LOCAL_LABEL, "ProgramArguments": cmd, "ProcessType": "Interactive",
                          "StandardOutPath": log_path, "StandardErrorPath": log_path})

    def launchctl(*args):
        return subprocess.run(["/bin/launchctl", *args], capture_output=True, timeout=30).returncode == 0
    try:
        try:
            with open(plist, "rb") as f:
                same = f.read() == job
        except OSError:
            same = False
        if not same:  # the Python or the config moved: forget the job launchd has loaded
            launchctl("bootout", f"{domain}/{LOCAL_LABEL}")
            with open(plist, "wb") as f:
                f.write(job)
        launchctl("bootstrap", domain, plist)  # fails if it is loaded already, which is fine
        return launchctl("kickstart", f"{domain}/{LOCAL_LABEL}")  # leaves a running one alone
    except (OSError, subprocess.SubprocessError):
        return False


def start_local_server(cfg, wait=90):
    """Start the voice server if it isn't answering, and wait until it is (loading takes seconds).
    True once it answers. Two hooks starting it at once is harmless: the second can't take the port."""
    import urllib.request

    def up():
        try:
            with urllib.request.urlopen(local_url(cfg, "/health"), timeout=wait) as r:
                return r.status == 200
        except Exception:
            return False
    if up():
        return True
    python = os.path.expanduser(cfg.get("python", ""))
    if not os.path.exists(python):
        return False
    cmd, log_path = [python, LOCAL_SERVER, LOCAL_CONFIG], os.path.join(HOME, "tts-local.log")
    if not launchd_start(cmd, log_path):
        with open(log_path, "ab") as log:
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    end = time.time() + wait
    while time.time() < end:
        time.sleep(0.5)
        if up():
            return True
    return False


def local_audio(text, voice):
    """MP3 bytes from the local voice server, or None (not set up, failed) so `say` takes over."""
    cfg = local_config()
    if not cfg:
        return None
    import urllib.error
    import urllib.request
    req = urllib.request.Request(local_url(cfg, "/speak"), headers={"Content-Type": "application/json"},
                                 data=json.dumps({"voice": voice, "text": text}).encode())
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read()
        except urllib.error.URLError as e:
            if attempt or isinstance(e, urllib.error.HTTPError) or not start_local_server(cfg):
                return None
        except Exception:
            return None
    return None


def voice_audio(text):
    """MP3 bytes of the text in the chosen voice, or None so the system voice takes over.
    Every caller goes through here; muted means nothing is generated or sent."""
    if muted():
        return None
    voice = voice_id()
    if is_local(voice):
        return local_audio(text, voice) if player_cmd("probe.mp3") is not None else None
    return elevenlabs_audio(text)


def part_chars():
    return LOCAL_PART_CHARS if is_local(voice_id()) else PART_CHARS


def desktop_session_dirs():
    """Folders where the Claude desktop app keeps one record per Code session."""
    if WINDOWS:
        roots = [os.path.join(os.environ.get("APPDATA", ""), "Claude")]
        import glob
        # the Microsoft Store package keeps %APPDATA% inside its own folder
        roots += glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Packages", "Claude_*",
                                        "LocalCache", "Roaming", "Claude"))
    elif LINUX:  # no official Linux build; community builds keep the Electron default folder
        roots = [os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "Claude")]
    else:
        roots = [os.path.expanduser("~/Library/Application Support/Claude")]
    return [os.path.join(r, "claude-code-sessions") for r in roots]


def desktop_session_records():
    """Paths of every session record, last written first: the session that just replied is near the top."""
    found = []
    for root in desktop_session_dirs():
        folders = [root]
        for _ in range(2):  # <root>/<account>/<workspace>/local_*.json
            below = []
            for folder in folders:
                try:
                    with os.scandir(folder) as entries:
                        below += [e.path for e in entries if e.is_dir()]
                except OSError:
                    pass
            folders = below
        for folder in folders:
            try:
                with os.scandir(folder) as entries:
                    found += [(e.stat().st_mtime, e.path) for e in entries
                              if e.name.startswith("local_") and e.name.endswith(".json")]
            except OSError:
                pass
    return [path for _, path in sorted(found, reverse=True)]


def desktop_session_link(session_id):
    """claude:// link that opens this Claude Code session in the Claude desktop app, or None.
    The hook knows the CLI's session id; the app names the same session `local_<uuid>` in its
    own record, which says which CLI session it wraps. A record runs to hundreds of KB and there
    is one per session ever opened, but the ids come first: only a record whose first 4 KB
    don't rule it out is read whole."""
    if not session_id:
        return None
    for path in desktop_session_records():
        try:
            with open(path, "rb", buffering=0) as f:
                head = f.read(4096)
                named = re.search(rb'"cliSessionId"\s*:\s*"([^"\\]*)"', head)
                if named and named.group(1) != session_id.encode():
                    continue
                record = json.loads((head + f.read()).decode("utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and record.get("cliSessionId") == session_id:
            app_id = record.get("sessionId") or os.path.basename(path)[:-5]
            return f"claude://code/continue?session={app_id}"
    return None


def origin_link(session_id=None):
    """Link to the session this reply came from, so the island can jump back to it: the T3 Code
    thread, or the Claude desktop app's session. None for a terminal session, which has no link."""
    thread = os.environ.get("T3CODE_THREAD_ID")
    if thread:
        try:
            env = open(os.path.expanduser("~/.t3/userdata/environment-id"), encoding="utf-8").read().strip()
        except OSError:
            return None
        return f"t3code://threads/{env}/{thread}" if env else None
    return desktop_session_link(session_id or os.environ.get("CLAUDE_CODE_SESSION_ID"))


LEVEL_HZ = 30  # loudness samples per second, for the menu bar app's level bars


def decode_cmd(mp3_path, wav):
    """Command that decodes the MP3 to 8 kHz mono 16-bit WAV, or None (Windows has no stdlib MP3
    decoder, nor Linux without ffmpeg; the app then animates without levels)."""
    if LINUX:
        ffmpeg = shutil.which("ffmpeg")
        return ffmpeg and [ffmpeg, "-v", "quiet", "-y", "-i", mp3_path, "-ac", "1", "-ar", "8000",
                           "-acodec", "pcm_s16le", wav]
    if WINDOWS:
        return None
    return ["/usr/bin/afconvert", "-f", "WAVE", "-d", "LEI16@8000", "-c", "1", mp3_path, wav]


def loudness(mp3_path):
    """Loudness of the clip, LEVEL_HZ values a second, each 0..1. Empty if it can't be decoded."""
    wav = mp3_path + ".wav"
    cmd = decode_cmd(mp3_path, wav)
    if not cmd:
        return []
    import wave
    from array import array
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=20)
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
    cwd = cwd.rstrip("/\\")
    if os.path.dirname(cwd) == SCRATCH:
        return thread_title() or "Scratch"
    return os.path.basename(cwd) or cwd


def mark_origin(cwd, speaking, levels=None, link=None, extra=None, started=None):
    """Record which session is speaking, so the menu bar app can jump to it and draw its levels.
    `link`: None looks it up; "" says it was looked up and there is none. `started`: when the levels begin.
    `extra` marks a read-aloud request: {"kind": "request", "title", "part", "parts"}."""
    info = {"link": (origin_link() if link is None else link) or None, "project": project_label(cwd),
            "speaking": speaking, "kind": "reply", **(extra or {})}
    if speaking and levels:
        info.update(levels=levels, levelHz=LEVEL_HZ, started=started or time.time())
    tmp = ORIGIN + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(info, f)
    replace_file(tmp, ORIGIN)


def save_entry(base, entry, audio):
    """Write <base>.mp3 and <base>.json: a reply, and the voice that spoke it, so it can play again
    without another ElevenLabs call while the voice is unchanged."""
    os.makedirs(os.path.dirname(base), exist_ok=True)
    mp3 = base + ".mp3"
    if audio:
        with open(mp3, "wb") as f:
            f.write(audio)
    elif os.path.exists(mp3):
        os.remove(mp3)
    tmp = f"{base}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({**entry, "voice": voice_id()}, f)
    replace_file(tmp, base + ".json")


def save_last(text, cwd, audio, link=None, started=None):
    """Keep the reply as the last one, for Replay, and in the history. `started` names it there, so
    saving the same reply again (once its audio is whole) doesn't list it twice."""
    started = started or time.time()
    entry = {"text": text, "cwd": cwd, "link": (origin_link() if link is None else link) or None}
    save_entry(os.path.join(LAST_DIR, "last"), entry, audio)
    # Sorts by age. The pid keeps apart two sessions that finish together.
    name = f"{int(started * 1e6):017d}-{os.getpid()}"
    save_entry(history_base(name), {**entry, "project": project_label(cwd), "at": started}, audio)
    trim_history()


def history_base(name):
    return os.path.join(LAST_DIR, "history", os.path.basename(name))


def trim_history():
    """Drop all but the newest HISTORY replies. One file per reply, not one list, so sessions
    that finish together can't overwrite each other's."""
    folder = os.path.join(LAST_DIR, "history")
    names = sorted(n[:-5] for n in os.listdir(folder) if n.endswith(".json"))
    for name in names[:-HISTORY]:
        for ext in (".json", ".mp3"):
            try:
                os.remove(os.path.join(folder, name + ext))
            except OSError:  # no audio, another session got there first, or it is playing (Windows)
                pass


STOPPED = os.path.join(HOME, "tts-stopped-at")  # time of the last Stop; anything started before it is cancelled
PLAYERS = os.path.join(HOME, "tts-players")     # one file per playing player process, named by its pid


SAPI_SCRIPT = (  # reads UTF-8 text from stdin and speaks it with the system's default voice, at VOLUME percent
    "$r = New-Object IO.StreamReader([Console]::OpenStandardInput(), [Text.Encoding]::UTF8);"
    "Add-Type -AssemblyName System.Speech;"
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Volume = VOLUME;"
    "$s.Speak($r.ReadToEnd())")

# macOS player: AVAudioPlayer through JavaScript for Automation, both part of macOS. Unlike afplay
# it can change volume while it plays, so it rereads the volume file ten times a second.
MAC_PLAYER = """
ObjC.import('AVFoundation');
function volume(path) {
  const s = $.NSString.stringWithContentsOfFileEncodingError(path, 4, null);
  const n = s.isNil() ? NaN : parseFloat(s.js);
  return isNaN(n) ? 1 : Math.max(5, Math.min(100, n)) / 100;
}
function run(argv) {
  const p = $.AVAudioPlayer.alloc.initWithContentsOfURLError($.NSURL.fileURLWithPath(argv[0]), null);
  if (p.isNil()) throw new Error('cannot open ' + argv[0]);
  p.volume = volume(argv[1]);
  if (!p.play) throw new Error('cannot play ' + argv[0]);
  while (p.playing) {
    $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(0.1));
    const v = volume(argv[1]);
    if (Math.abs(v - p.volume) > 0.001) p.volume = v;
  }
}
"""


LINUX_PLAYERS = [  # MP3 players, first found wins; each plays the file and exits, and dies on SIGTERM
    # mpv reads the user's mpv.conf (keeping their audio device); these override the settings
    # that would leave it paused at the end instead of exiting, holding the lock forever.
    ("mpv", ["--no-video", "--no-terminal", "--really-quiet", "--keep-open=no", "--idle=no", "--loop-file=no"]),
    ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet"]),
    ("mpg123", ["-q"]),
]
LINUX_VOICES = [  # offline voices that read UTF-8 from stdin and speak it themselves, so a kill stops them.
    ("espeak-ng", ["-b", "1", "--stdin"]),  # Not spd-say: it hands the text to a daemon, which Stop can't kill.
    ("espeak", ["-b", "1", "--stdin"]),
]
LINUX_VOLUME = {  # each player's own volume option, from a percent (mpg123 scales samples, 32768 = 100%)
    "mpv": lambda v: [f"--volume={v}"],
    "ffplay": lambda v: ["-volume", str(v)],
    "mpg123": lambda v: ["-f", str(round(32768 * v / 100))],
}


def first_found(choices, *extra):
    for name, args in choices:
        path = shutil.which(name)
        if path:
            return [path, *args, *extra]
    return None


def player_cmd(audio_path):
    """Command that plays the MP3 to the end, or None if this machine has no player for it."""
    if WINDOWS:
        return [sys.executable, os.path.abspath(__file__), "--play-file", audio_path]
    if LINUX:
        cmd = first_found(LINUX_PLAYERS)
        if not cmd:
            return None
        name = os.path.basename(cmd[0])
        if name == "mpv":  # a control socket, so the slider changes the volume while it plays
            cmd.append(f"--input-ipc-server={mpv_socket()}")
        return cmd + LINUX_VOLUME[name](volume()) + [audio_path]
    return ["/usr/bin/osascript", "-l", "JavaScript", "-e", MAC_PLAYER, audio_path, VOLUME_FILE]


def mpv_socket():
    return os.path.join(tempfile.gettempdir(), f"claude-voice-mpv-{os.getpid()}.sock")


def set_mpv_volume(sock, percent):
    import socket
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(0.5)
        s.connect(sock)
        s.sendall(json.dumps({"command": ["set_property", "volume", percent]}).encode() + b"\n")


def follow_volume(process, apply):
    """While the player runs, pass each change of the volume file on to it."""
    last = volume()
    while process.poll() is None:
        time.sleep(0.1)
        now = volume()
        if now != last:
            try:
                apply(now)
                last = now
            except OSError:  # the player has not opened its socket yet, or just exited
                pass


def sapi_cmd(script=SAPI_SCRIPT):
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script]


def say_cmd():
    """Command that speaks UTF-8 text from stdin with the offline voice, or None (Linux without espeak)."""
    if WINDOWS:
        return sapi_cmd(SAPI_SCRIPT.replace("VOLUME", str(volume())))
    if LINUX:
        return first_found(LINUX_VOICES, "-a", str(volume()))  # espeak's amplitude: 100 is its default
    return ["/usr/bin/say", "-f", "-"]  # has no volume option: run_player puts it in the text


def play_file(path):
    """Play an MP3 to the end through the Windows Media Control Interface. Runs as its own
    process (--play-file), so Stop can end it by pid like afplay."""
    import ctypes
    mci = ctypes.windll.winmm.mciSendStringW

    def set_volume(percent):  # MCI's scale is 0 to 1000
        mci(f"setaudio claudevoice volume to {percent * 10}", None, 0, 0)

    code = mci(f'open "{path}" type mpegvideo alias claudevoice', None, 0, 0)
    if code:
        sys.exit(f"MCI error {code} on open")
    try:
        set_volume(volume())
        code = mci("play claudevoice", None, 0, 0)
        if code:
            sys.exit(f"MCI error {code} on play")
        mode = ctypes.create_unicode_buffer(32)
        last = volume()
        while not mci("status claudevoice mode", mode, 32, 0) and mode.value == "playing":
            time.sleep(0.1)
            now = volume()
            if now != last:
                set_volume(now)
                last = now
    finally:
        mci("close claudevoice", None, 0, 0)


def stopped_since(started):
    """True if Stop was pressed after this reply or replay began, so it must not play."""
    try:
        with open(STOPPED, encoding="utf-8") as f:
            return float(f.read()) >= started
    except (OSError, ValueError):
        return False


def run_player(cmd, text_input=None):
    """Run a player and register its pid, so stop() can end exactly this process.
    No command (no voice installed on Linux) plays nothing."""
    if not cmd:
        return
    os.makedirs(PLAYERS, exist_ok=True)
    if text_input is not None and cmd[0] == "/usr/bin/say":
        text_input = f"[[volm {volume() / 100:.2f}]] {text_input}"  # say's own volume command
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE if text_input is not None else None,
                         creationflags=0x08000000 if WINDOWS else 0)  # CREATE_NO_WINDOW
    marker = os.path.join(PLAYERS, str(p.pid))
    open(marker, "w").close()
    sock = next((a.split("=", 1)[1] for a in cmd if a.startswith("--input-ipc-server=")), None)
    if sock:
        import threading
        threading.Thread(target=follow_volume, args=(p, lambda v: set_mpv_volume(sock, v)), daemon=True).start()
    try:
        p.communicate(text_input.encode() if text_input is not None else None)
    finally:
        if os.path.exists(marker):
            os.remove(marker)
        if sock and os.path.exists(sock):
            os.remove(sock)


def stop():
    """Stop the reply that is playing and cancel every one already started or queued behind it.
    Replies that begin after this still play."""
    with open(STOPPED + ".tmp", "w", encoding="utf-8") as f:
        f.write(repr(time.time()))
    replace_file(STOPPED + ".tmp", STOPPED)
    try:
        pids = os.listdir(PLAYERS)
    except OSError:
        pids = []
    for pid in pids:
        try:
            os.kill(int(pid), signal.SIGTERM)
        except (ValueError, OSError):  # not a pid, already gone, or not ours
            pass
        try:
            os.remove(os.path.join(PLAYERS, pid))
        except OSError:
            pass


def play_clip(path, cwd, link=None, extra=None):
    """Play the MP3 at once and add its levels as soon as they are computed: decoding a long clip
    takes a while, and the voice shouldn't wait for the bars."""
    import threading
    mark_origin(cwd, True, link=link, extra=extra)
    started = time.time()

    def add_levels():
        levels = loudness(path)
        if levels:
            mark_origin(cwd, True, levels, link, extra, started)

    drawing = threading.Thread(target=add_levels, daemon=True)
    drawing.start()
    try:
        run_player(player_cmd(path))
    finally:
        drawing.join()  # so "speaking" can't be written after the caller says it ended


def play(text, cwd, audio_path, started, link=None):
    """Play a replay under the lock, so it takes turns with replies.
    Skipped if muted, or if Stop was pressed after `started` (while it was fetched or queued)."""
    with open(LOCK, "a") as lock:
        lock_exclusive(lock)
        if os.path.exists(MUTE) or stopped_since(started):
            return
        try:
            if audio_path:
                play_clip(audio_path, cwd, link)
            else:
                mark_origin(cwd, True, link=link)
                run_player(say_cmd(), text)
        finally:
            mark_origin(cwd, False, link=link)


def speak(text, cwd, started=None, link=None):
    """Runs detached."""
    started = started or time.time()
    if muted():  # muted between the reply and now: spend nothing, keep the last reply as it was
        return
    if link is None:
        link = origin_link() or ""  # once here, not in each of the writes below
    save_last(text, cwd, None, link, started)  # before the wait, so a skipped reply is in the history too
    parts = split_parts(text, LOCAL_PART_CHARS) if is_local(voice_id()) else [text]
    play_parts(parts, cwd, link, started, wait=MAX_WAIT,
               whole=lambda audio: save_last(text, cwd, audio, link, started))


FINAL_WAIT = 10  # seconds to wait for Claude Code to record how the stop ended; other hooks may take that long


def is_final(transcript, offset):
    """False when another Stop hook sent Claude back to work: a newer reply follows and is spoken instead.
    When all Stop hooks are done, Claude Code adds a stop_hook_summary line to the transcript, usually within
    a second. This waits for the first one after `offset`, the file's size while this hook ran. If none comes,
    the reply counts as final."""
    end, rest = time.time() + FINAL_WAIT, b""
    try:
        with open(transcript, "rb") as f:
            f.seek(offset)
            while time.time() < end:
                *lines, rest = (rest + f.read()).split(b"\n")
                for line in lines:
                    if b'"stop_hook_summary"' not in line:
                        continue
                    try:
                        stop = json.loads(line)
                    except ValueError:
                        continue
                    if stop.get("subtype") != "stop_hook_summary":  # text that only mentions it
                        continue
                    # hookErrors holds blocks and hooks that crashed; failedHookErrorIndexes says which crashed
                    failed = stop.get("failedHookErrorIndexes")
                    blocked = failed is not None and len(stop.get("hookErrors") or []) > len(failed)
                    sent_back = blocked or bool(stop.get("hookAdditionalContext"))
                    return bool(stop.get("preventedContinuation")) or not sent_back
                time.sleep(0.05)
    except OSError:
        pass
    return True


def note_muted(cwd, extra=None, link=None):
    """Muted: nothing is fetched or played, but the island still shows what would have played,
    shaking once, so the user sees that Claude Voice is running and only muted."""
    mark_origin(cwd, False, link=link, extra={"mutedAttempt": time.time(), **(extra or {})})


PART_CHARS = 2500  # per ElevenLabs request: the first part starts fast, and Stop lands between parts


def split_parts(text, size=PART_CHARS):
    """Cut text into parts of at most `size` characters, at sentence ends where possible."""
    parts = []
    while len(text) > size:
        head = text[:size]
        ends = [m.end() for m in re.finditer(r"[.!?](?=\s)", head)]
        cut = ends[-1] if ends else head.rfind(" ")
        cut = cut if cut > 0 else size
        parts.append(head[:cut].strip())
        text = text[cut:].strip()
    return parts + ([text] if text else [])


def play_parts(parts, cwd, link, started, extra=None, wait=None, whole=None):
    """Play parts in order under the lock (other sessions' replies wait), making the next part
    while the current one plays. Stop cancels the rest. `extra(i)` marks a read-aloud request.
    Nothing is made before the lock is held: a queued reply may be stopped or skipped, and making
    it anyway spends credits and keeps the local voice from the reply whose turn it is.
    `wait`: skip it all if its turn comes more than this many seconds after `started`.
    `whole(audio)` gets all the audio joined, once every part has some, before the last one plays."""
    import threading
    fetched, made = {}, []

    def fetch(i):
        fetched[i] = None if muted() else voice_audio(parts[i])

    def cancelled():
        return muted() or stopped_since(started)

    with open(LOCK, "a") as lock:
        lock_exclusive(lock)
        if cancelled() or (wait is not None and time.time() - started > wait):
            return
        try:
            nxt = threading.Thread(target=fetch, args=(0,), daemon=True)
            nxt.start()
            for i, part in enumerate(parts):
                nxt.join()
                audio = fetched.pop(i)
                made.append(audio)
                if whole and len(made) == len(parts) and all(made):
                    whole(b"".join(made))  # even if stopped by now: Replay needn't make it again
                if cancelled():
                    return
                if i + 1 < len(parts):
                    nxt = threading.Thread(target=fetch, args=(i + 1,), daemon=True)
                    nxt.start()
                more = extra(i) if extra else None
                if not audio:
                    mark_origin(cwd, True, link=link, extra=more)
                    run_player(say_cmd(), part)
                else:
                    with temp_audio(audio) as path:
                        play_clip(path, cwd, link, more)
                # Checked here too, so a Stop doesn't wait for the next part to be made.
                if stopped_since(started):
                    return
        finally:
            mark_origin(cwd, False, link=link)


def read_aloud(text, cwd, title, link=None):
    """Read a whole text, part by part. Stop cancels the rest."""
    parts = split_parts(text, part_chars())
    play_parts(parts, cwd, origin_link() or "" if link is None else link, time.time(),
               lambda i: {"kind": "request", "title": title, "part": i + 1, "parts": len(parts)})


def replay(name=None):
    """Play the last reply again (the app's Replay button), or the one of that name in the history,
    in the voice chosen now."""
    started = time.time()
    if muted():
        return
    base = history_base(name) if name else os.path.join(LAST_DIR, "last")
    mp3 = base + ".mp3"
    try:
        with open(base + ".json", encoding="utf-8") as f:
            last = json.load(f)
    except (OSError, ValueError):
        return
    if last.get("voice") != voice_id() or not os.path.exists(mp3):
        # The voice changed since, or it was stopped before its audio was whole: make it, and keep that.
        save_entry(base, last, voice_audio(last["text"]))
    play(last["text"], last["cwd"], mp3 if os.path.exists(mp3) else None, started, last.get("link"))


DEFAULT_VOICES = os.path.join(HOME, "hooks", "tts-voices.json")  # the voice list shipped with the repo
USER_VOICES = os.path.join(HOME, "tts-voices.json")             # your own list, if present, replaces it


def voices_file():
    """The voice list the hook and the app share: yours if you made one, else the default."""
    return USER_VOICES if os.path.exists(USER_VOICES) else DEFAULT_VOICES


def voice_info(voice):
    """The voice's entry in tts-voices.json: name, kind, and an optional greeting in its own language."""
    try:
        return next((v for v in json.load(open(voices_file(), encoding="utf-8")) if v["id"] == voice), {})
    except (OSError, ValueError):
        return {}


def preview_line(voice):
    if voice == "say":
        machine = "PC" if WINDOWS else "computer" if LINUX else "Mac"
        return (f"Hi, this is how your replies will sound. I'm the offline voice on your {machine}. "
                "I'm not as natural as ElevenLabs, but I work offline and I cost nothing.")
    info = voice_info(voice)
    name = info.get("name", "a custom voice")
    greeting = info.get("greeting", "") + " " if info.get("greeting") else ""
    if is_local(voice):
        return (f"{greeting}Hi, this is how your replies will sound. I'm {name}, a voice that runs "
                "right here on your Mac. I work offline, and I cost nothing.")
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
    import hashlib
    digest = hashlib.sha1(line.encode()).hexdigest()[:8]
    cache = os.path.join(HOME, "tts-cache", f"preview-{voice}-{digest}.mp3")
    if not os.path.exists(cache):
        audio = voice_audio(line)
        if not audio:
            return run_player(say_cmd(), "Couldn't start the local voice." if is_local(voice)
                              else "Couldn't reach ElevenLabs.")
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache, "wb") as f:
            f.write(audio)
    if not stopped_since(started):
        run_player(player_cmd(cache))


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):  # Windows defaults to the ANSI code page
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    if sys.argv[1:2] == ["--play-file"]:
        return play_file(sys.argv[2])
    if sys.argv[1:] == ["--preview"]:
        return preview()
    if sys.argv[1:2] == ["--replay"]:
        return replay(*sys.argv[2:3])
    if sys.argv[1:] == ["--stop"]:
        return stop()
    if sys.argv[1:2] == ["--say-worker"]:
        return read_aloud(sys.stdin.read(), sys.argv[3], sys.argv[2], sys.argv[4])
    if sys.argv[1:2] == ["--say"]:
        title = sys.argv[2] if len(sys.argv) > 2 else "Read aloud"
        text = clean(sys.stdin.read(), limit=0)
        if not text:
            return
        if os.path.exists(MUTE):
            note_muted(os.getcwd(), {"kind": "request", "title": title})
            sys.exit("Claude Voice is muted; nothing will play. Unmute first (delete ~/.claude/tts-off).")
        worker = spawn_detached(
            [sys.executable, os.path.abspath(__file__), "--say-worker", title, os.getcwd(), origin_link() or ""])
        worker.stdin.write(text.encode())
        worker.stdin.close()
        return
    if sys.argv[1:2] == ["--worker"]:
        text, started = sys.stdin.read(), time.time()
        if len(sys.argv) > 5 and not is_final(sys.argv[4], int(sys.argv[5])):
            return
        return speak(text, sys.argv[2] if len(sys.argv) > 2 else "", started,
                     link=sys.argv[3] if len(sys.argv) > 3 else None)
    payload = json.load(sys.stdin)
    text = clean(payload.get("last_assistant_message") or "")
    if sys.argv[1:] == ["--print"]:
        return print(text)
    if not text:
        return
    link = origin_link(payload.get("session_id")) or ""
    if os.path.exists(MUTE):
        return note_muted(payload.get("cwd") or os.getcwd(), link=link)
    args = [sys.executable, os.path.abspath(__file__), "--worker", payload.get("cwd") or os.getcwd(), link]
    transcript = payload.get("transcript_path")
    if transcript and os.path.exists(transcript):
        args += [transcript, str(os.path.getsize(transcript))]
    worker = spawn_detached(args)
    worker.stdin.write(text.encode())
    worker.stdin.close()


if __name__ == "__main__":
    main()
