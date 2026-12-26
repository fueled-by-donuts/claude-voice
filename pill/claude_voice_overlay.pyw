"""Claude Voice for Windows and Linux: a small island at the top of the screen showing what speak-reply.py says.

Standard library only (Python 3.8+ with tkinter: the python.org installer includes it; on Linux it is
a separate package, python3-tk or tk). On Linux it is an X11 window, so under Wayland it runs through
XWayland, with square corners (X11 Tk has no transparent colour key).
Like the Mac app it talks to the hook only through files in ~/.claude (override with CLAUDE_DIR):
  tts-off              exists = muted
  tts-voice            ElevenLabs voice id, or "say" for the Windows voice
  tts-volume           volume in percent, 5 to 100 (absent = 100)
  tts-voices.json      your voice list; if absent, hooks/tts-voices.json
  tts-cache/last.json  the last reply, which Replay plays again
  tts-cache/history/   the last 20 replies, one <id>.json each
  tts-history-view     "projects" = the history shows one project at a time; absent = all replies
  tts-origin.json      written by the hook: link, project, speaking, kind, title, part, parts, levels, mutedAttempt
Behaviour: hidden while idle; open (source, voice, bars, Stop, Replay, history, volume, Mute) while something plays;
a small badge for five minutes after it ends; click it to open the controls; a reply that arrives
while muted shows a red "Muted" and shakes once. Right-click for Quit.
"""
import ctypes
import hashlib
import json
import math
import os
import signal
import socket
import subprocess
import sys
import time
import tkinter as tk
import tkinter.font as tkfont

WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")
SYSTEM_VOICE = "Windows voice" if WINDOWS else "System voice"
HOME = os.environ.get("CLAUDE_DIR") or os.path.expanduser("~/.claude")
MUTE = os.path.join(HOME, "tts-off")
VOICE_FILE = os.path.join(HOME, "tts-voice")
VOLUME_FILE = os.path.join(HOME, "tts-volume")  # Claude Voice's own volume, 5 to 100 (percent)
ORIGIN = os.path.join(HOME, "tts-origin.json")
LAST = os.path.join(HOME, "tts-cache", "last.json")
HISTORY = os.path.join(HOME, "tts-cache", "history")
HISTORY_VIEW = os.path.join(HOME, "tts-history-view")
STOPPED = os.path.join(HOME, "tts-stopped-at")  # time of the last Stop
PLAYERS = os.path.join(HOME, "tts-players")     # one file per playing player process, named by its pid
HOOK = os.path.join(HOME, "hooks", "speak-reply.py")
VOICES = [os.path.join(HOME, "tts-voices.json"), os.path.join(HOME, "hooks", "tts-voices.json")]

HISTORY_ROWS = 5        # replies the open history shows at once; the wheel moves through the rest
VOLUME_SECONDS = 2      # the volume slider gives the title its place back when left alone this long
PEEK_SECONDS = 300      # how long the small badge stays after something finished
FPS = 30
KEY = "#010203"         # painted transparent on Windows, so the island's corners are round
BG, FG, DIM, ACCENT, RED, BTN = "#1c1c1e", "#f2f2f7", "#8e8e93", "#0a84ff", "#ff453a", "#2c2c2e"
BADGES = ["#5e5ce6", "#bf5af2", "#ff375f", "#ff9f0a", "#30b0c7", "#34c759", "#0a84ff"]
WEIGHTS = [0.55, 0.8, 1.0, 0.8, 0.55]
FONT = "Segoe UI" if WINDOWS else "Sans" if LINUX else "Helvetica"


def python_exe():
    """python.exe, not pythonw.exe: children of a windowless Python get invalid standard handles."""
    exe = sys.executable
    if os.path.basename(exe).lower() == "pythonw.exe":
        sibling = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.exists(sibling):
            return sibling
    return exe


def open_link(link):
    """Hand a claude:// or t3code:// link to the app registered for it. False if nothing could open it."""
    if not (link and link.startswith(("claude://", "t3code://"))):
        return False
    try:
        if WINDOWS:
            os.startfile(link)
        else:
            subprocess.Popen(["xdg-open" if LINUX else "open", link], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def run_hook(*flags):
    """Start speak-reply.py with a mode flag and return the process (None if it can't start)."""
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if WINDOWS:
        kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    try:
        return subprocess.Popen([python_exe(), HOOK, *flags], **kw)
    except OSError:
        return None


def stop_playing():
    """Stop the reply that is playing and cancel the queued ones: what speak-reply.py --stop does
    (keep the two in step), without the wait for another Python to start."""
    with open(STOPPED + ".tmp", "w", encoding="utf-8") as f:
        f.write(repr(time.time()))
    for _ in range(40):
        try:
            os.replace(STOPPED + ".tmp", STOPPED)
            break
        except PermissionError:  # Windows: a worker has it open for a moment
            time.sleep(0.025)
    try:
        pids = os.listdir(PLAYERS)
    except OSError:  # nothing has played yet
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


def file_stamp(path):
    """Identity of the file's current content, or None when it is absent."""
    try:
        s = os.stat(path)
    except OSError:
        return None
    return s.st_mtime_ns, s.st_size, s.st_ino


def load_voices():
    for path in VOICES:
        try:
            with open(path, encoding="utf-8") as f:
                voices = json.load(f)
            if voices:
                return voices
        except (OSError, ValueError):
            continue
    return [{"id": "say", "name": SYSTEM_VOICE, "kind": "Offline"}]


def voice_label(voice):
    name = SYSTEM_VOICE if voice["name"] == "Mac voice" and sys.platform != "darwin" else voice["name"]
    return f"{name} · {voice.get('kind', '')}".rstrip(" ·")


def clamp_volume(percent):
    return max(5, min(100, int(round(percent))))


def read_volume():
    try:
        with open(VOLUME_FILE, encoding="utf-8") as f:
            return clamp_volume(float(f.read()))
    except (OSError, ValueError):
        return 100


def load_history():
    """The replies the hook kept, newest first."""
    try:
        names = sorted((n for n in os.listdir(HISTORY) if n.endswith(".json")), reverse=True)
    except OSError:  # nothing has been spoken yet
        return []
    found = []
    for name in names:
        info = read_json(os.path.join(HISTORY, name))
        if info.get("text") and info.get("at"):
            at = time.localtime(info["at"])
            when = time.strftime("%H:%M" if at[:3] == time.localtime()[:3] else "%b %d, %H:%M", at)
            found.append({"id": name[:-5], "when": when, "project": info.get("project") or "?",
                          "text": " ".join(info["text"].split()), "link": info.get("link")})
    return found


def read_json(path):
    for _ in range(3):  # the hook replaces the file while we may be reading it
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            time.sleep(0.01)
    return {}


class Store:
    def __init__(self):
        self.voices = load_voices()
        self.muted = False
        self.voice_id = self.voices[0]["id"]
        self.project = None
        self.link = None
        self.kind = "reply"
        self.title = None
        self.part = self.parts = 0
        self.speaking = False
        self.levels, self.level_hz, self.started = [], 30.0, 0.0
        self.muted_attempt = 0.0
        self.volume = 100
        self.stamps = None
        self.info = {}

    @property
    def voice(self):
        return next((v for v in self.voices if v["id"] == self.voice_id), self.voices[0])

    def reload(self):
        """Read the files again, only if one changed: the origin file holds up to 160 s of levels."""
        stamps = [file_stamp(p) for p in (MUTE, VOICE_FILE, VOLUME_FILE, ORIGIN)]
        if stamps == self.stamps:
            return
        if self.stamps is None or stamps[3] != self.stamps[3]:
            self.info = read_json(ORIGIN)
            if not self.info:
                stamps[3] = ()  # perhaps caught mid-write: read it again next time
        self.stamps = stamps
        self.muted = os.path.exists(MUTE)
        try:
            with open(VOICE_FILE, encoding="utf-8") as f:
                self.voice_id = f.read().strip() or self.voices[0]["id"]
        except OSError:
            self.voice_id = self.voices[0]["id"]
        self.volume = read_volume()
        info = self.info
        self.project = info.get("project")
        self.link = info.get("link")
        self.kind = info.get("kind", "reply")
        self.title = info.get("title")
        self.part, self.parts = info.get("part", 0), info.get("parts", 0)
        self.levels = info.get("levels") or []
        self.level_hz = info.get("levelHz", 30.0)
        self.started = info.get("started", 0.0)
        self.muted_attempt = info.get("mutedAttempt", 0.0)
        self.speaking = bool(info.get("speaking")) and not self.muted

    def level_at(self, now, lag=0.0):
        """Loudness 0..1 of the playing reply, or None when the hook sent no levels."""
        if not self.levels:
            return None
        x = (now - self.started) * self.level_hz - lag
        if x < 0:
            return 0.0
        i = int(x)
        if i + 1 >= len(self.levels):
            return self.levels[i] if i < len(self.levels) else 0.0
        f = x - i
        return self.levels[i] * (1 - f) + self.levels[i + 1] * f

    def set_muted(self, on):
        if on:
            open(MUTE, "w").close()
            stop_playing()
        else:
            try:
                os.remove(MUTE)
            except OSError:
                pass
        self.reload()

    def set_voice(self, voice):
        with open(VOICE_FILE, "w", encoding="utf-8") as f:
            f.write(voice["id"])
        self.reload()
        if not self.speaking and not self.muted:
            self._stop_then("--preview")

    def set_volume(self, percent, preview=False):
        """Save the volume; the hook reads it for the next sound, and the player that is
        playing picks it up within a tenth of a second. After a drag, say a line at the new level."""
        self.volume = clamp_volume(percent)
        tmp = VOLUME_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(str(self.volume))
        os.replace(tmp, VOLUME_FILE)
        if preview and not self.speaking and not self.muted:
            self._stop_then("--preview")

    def replay(self, *name):
        """The last reply, or the one of that name in the history."""
        self._stop_then("--replay", *name)

    @staticmethod
    def _stop_then(*flags):
        """Stop what plays, then start the new one (which began after the Stop, so isn't cancelled by it)."""
        stop_playing()
        run_hook(*flags)


def rounded_points(x0, y0, x1, y1, r):
    return [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
            x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]


def rounded(c, x0, y0, x1, y1, r, **kw):
    return c.create_polygon(rounded_points(x0, y0, x1, y1, r), smooth=True, **kw)


class Island:
    def __init__(self):
        if WINDOWS:  # crisp text on scaled displays
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except (AttributeError, OSError):
                pass
        self.store = Store()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.transparent = False
        try:
            self.root.attributes("-transparentcolor", KEY)
            self.transparent = True
        except tk.TclError:  # not Windows: keep a square window
            pass
        self.scale = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        self.canvas = tk.Canvas(self.root, bg=KEY if self.transparent else BG, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", lambda e: self.input(self.click, e))
        self.canvas.bind("<B1-Motion>", lambda e: self.input(self.drag, e))
        self.canvas.bind("<ButtonRelease-1>", lambda e: self.input(self.release, e))
        self.canvas.bind("<MouseWheel>", lambda e: self.input(self.wheel, e))     # Windows
        self.canvas.bind("<Button-4>", lambda e: self.input(self.wheel, e, 1))   # X11 wheel up
        self.canvas.bind("<Button-5>", lambda e: self.input(self.wheel, e, -1))  # X11 wheel down
        self.track = None      # (x0, x1, y0, y1) of the volume slider while the controls show
        self.dragging = False
        self.volume_open = False
        self.volume_used = 0.0  # when the slider was last touched
        self.pointer = (-1, -1)
        self.canvas.bind("<Motion>", lambda e: setattr(self, "pointer", (e.x, e.y)))
        self.canvas.bind("<Button-3>", self.menu)
        self.canvas.bind("<Button-2>", self.menu)
        self.hover = False
        self.canvas.bind("<Enter>", lambda e: setattr(self, "hover", True))
        self.canvas.bind("<Leave>", lambda e: setattr(self, "hover", False))
        self.hits = []
        self.shown = False
        self.size = (0, 0)
        self.was_speaking = False
        self.ended_at = None
        self.user_open = False
        self.left_at = None
        self.history_open = False
        self.past, self.past_stamp = [], None   # the replies, and the folder they were read from
        self.by_project = os.path.exists(HISTORY_VIEW)
        self.picked = None                      # the project shown, when by_project
        self.scroll = 0                         # the first reply shown
        self.fonts = {}
        self.attempt_until = self.shake_until = 0.0
        self.store.reload()
        self.seen_attempt = self.store.muted_attempt  # don't replay a shake from before we started
        self.frame = 0
        self.job = None                       # the scheduled tick
        self.drawn = self.drawn_bars = None   # what the canvas shows now
        self.bar_ids, self.bars_at = [], (0, 0)

    def S(self, v):
        return int(round(v * self.scale))

    # -- state ---------------------------------------------------------------------------------
    def update_mode(self, now):
        st = self.store
        if st.speaking and not self.was_speaking:
            self.user_open, self.ended_at = False, None
        if self.was_speaking and not st.speaking:
            self.ended_at = now
            self.user_open = self.user_open or self.history_open  # still being read: wait for the pointer to leave
        self.was_speaking = st.speaking
        if st.muted_attempt and st.muted_attempt != self.seen_attempt:
            self.seen_attempt = st.muted_attempt
            if time.time() - st.muted_attempt < 5:
                self.attempt_until, self.shake_until = now + 4, now + 0.6
        # A pointer that stays away folds the controls the user opened.
        if self.user_open and not st.speaking:
            if self.pointer_inside():
                self.left_at = None
            else:
                self.left_at = self.left_at or now
                if now - self.left_at > 2.5:
                    self.user_open, self.left_at = False, None
        if self.volume_open:
            if self.dragging or (self.hover and self.on_slider(*self.pointer)):
                self.volume_used = now
            if now - self.volume_used > VOLUME_SECONDS or not (st.speaking or self.user_open):
                self.volume_open = False
        if not (st.speaking or self.user_open):
            self.history_open = False
        peek = self.ended_at is not None and now - self.ended_at < PEEK_SECONDS
        visible = st.speaking or peek or now < self.attempt_until or self.user_open
        return visible, st.speaking or self.user_open

    def pointer_inside(self):
        if not WINDOWS:  # XWayland stops reporting the pointer once it is over a Wayland window
            return self.hover
        px, py = self.root.winfo_pointerxy()
        x, y = self.root.winfo_rootx(), self.root.winfo_rooty()
        return x <= px < x + self.root.winfo_width() and y <= py < y + self.root.winfo_height()

    # -- input ---------------------------------------------------------------------------------
    def input(self, handler, *args):
        """Show the result of a click or drag at once; the next tick may be a tenth of a second away."""
        handler(*args)
        if self.job:
            self.root.after_cancel(self.job)
        self.tick()

    def click(self, event):
        for x0, y0, x1, y1, action in self.hits:
            if x0 <= event.x <= x1 and y0 <= event.y <= y1:
                return action(event)

    def toggle_volume(self):
        self.volume_open, self.volume_used = not self.volume_open, time.time()

    def on_slider(self, x, y):
        if not self.track:
            return False
        x0, x1, y0, y1 = self.track
        return x0 - self.S(8) <= x <= x1 + self.S(8) and y0 <= y <= y1

    def volume_from_x(self, x):
        x0, x1 = self.track[0], self.track[1]
        return 5 + 95 * min(1.0, max(0.0, (x - x0) / (x1 - x0)))

    def start_drag(self, event):
        self.dragging = True
        self.store.set_volume(self.volume_from_x(event.x))

    def drag(self, event):
        if self.dragging:
            self.store.set_volume(self.volume_from_x(event.x))

    def release(self, _event):
        if self.dragging:
            self.dragging = False
            self.volume_used = time.time()
            self.store.set_volume(self.store.volume, preview=True)

    def wheel(self, event, direction=0):
        """The wheel over the slider changes the volume in steps of 5; over the history it scrolls."""
        step = direction or (1 if event.delta > 0 else -1)
        if self.history_open and event.y > self.S(60):
            self.scroll -= step  # draw() keeps it in range
            return
        if not self.on_slider(event.x, event.y):
            return
        self.volume_used = time.time()
        self.store.set_volume(self.store.volume + 5 * step)

    def go_to_origin(self, _event):
        open_link(self.store.link)

    def menu(self, event):
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="Quit Claude Voice", command=self.root.destroy)
        self.popup(m, event)

    def pick_voice(self, event):
        m = tk.Menu(self.root, tearoff=0)
        for v in self.store.voices:
            mark = "✓ " if v["id"] == self.store.voice_id else "   "
            m.add_command(label=mark + voice_label(v), command=lambda v=v: self.store.set_voice(v))
        self.popup(m, event)

    def toggle_history(self):
        self.history_open, self.scroll = not self.history_open, 0

    def show_by_project(self, on):
        self.by_project, self.scroll = on, 0
        try:
            if on:
                with open(HISTORY_VIEW, "w", encoding="utf-8") as f:
                    f.write("projects")
            else:
                os.remove(HISTORY_VIEW)
        except OSError:
            pass

    def pick_project(self, name):
        self.picked, self.scroll = name, 0

    def play_past(self, past):
        if not self.store.muted:
            self.store.replay(past["id"])

    def read_history(self):
        """The replies to list, read again only when the hook has added or dropped one."""
        stamp = file_stamp(HISTORY)
        if stamp != self.past_stamp:
            self.past, self.past_stamp = load_history(), stamp
        projects = {}  # each once, the one that spoke last first
        for p in self.past:
            projects[p["project"]] = projects.get(p["project"], 0) + 1
        if self.picked not in projects:
            self.picked = next(iter(projects), None)
        shown = [p for p in self.past if p["project"] == self.picked] if self.by_project else self.past
        self.scroll = max(0, min(self.scroll, len(shown) - HISTORY_ROWS))
        return projects, shown

    @staticmethod
    def popup(menu, event):
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()  # otherwise a click elsewhere doesn't close the menu on Windows

    def toggle_open(self, _event):
        self.user_open = not self.user_open
        self.left_at = None

    # -- drawing -------------------------------------------------------------------------------
    def bar_heights(self, now, active):
        if not active:
            return [self.S(4)] * len(WEIGHTS)
        heights = []
        for i, w in enumerate(WEIGHTS):
            level = self.store.level_at(now, abs(i - 2))
            if level is None:  # no levels (the Windows voice): a calm idle motion
                level = 0.35 + 0.25 * math.sin(now * 4 + i * 0.9)
            heights.append(self.S(4 + 18 * level * w))
        return heights

    def bar_box(self, i, h):
        x, cy = self.bars_at
        bx = x + i * self.S(6)
        return bx, cy - h / 2, bx + self.S(3), cy + h / 2, self.S(1.5)

    def bars(self, heights, x, cy, color):
        self.bars_at = (x, cy)
        self.bar_ids = [rounded(self.canvas, *self.bar_box(i, h), fill=color, outline=color)
                        for i, h in enumerate(heights)]

    def move_bars(self, heights):
        for i, h in enumerate(heights):
            if h != self.drawn_bars[i]:
                self.canvas.coords(self.bar_ids[i], *rounded_points(*self.bar_box(i, h)))
        self.drawn_bars = heights

    def badge(self, cx, cy, r, project=None):
        """What is playing, or the given project."""
        color = "#5e5ce6" if project is None and self.store.kind == "request" else None
        project = project or self.store.project or "?"
        color = color or BADGES[int(hashlib.sha1(project.encode()).hexdigest(), 16) % len(BADGES)]
        self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline=color)
        self.canvas.create_text(cx, cy, text=project[:1].upper(), fill="white", font=(FONT, max(8, int(r / self.scale * 0.9)), "bold"))

    def speaker(self, cx, cy, color, crossed=False):
        """A speaker with one to three waves for the volume, or crossed out for Mute."""
        S, c = self.S, self.canvas
        x = cx - S(8)
        c.create_polygon(x, cy - S(2.5), x + S(3), cy - S(2.5), x + S(7), cy - S(6), x + S(7), cy + S(6),
                         x + S(3), cy + S(2.5), x, cy + S(2.5), fill=color, outline=color)
        if crossed:
            c.create_line(x + S(10), cy - S(3), x + S(16), cy + S(3), fill=color, width=S(1.6))
            c.create_line(x + S(10), cy + S(3), x + S(16), cy - S(3), fill=color, width=S(1.6))
            return
        waves = 1 if self.store.volume < 34 else 2 if self.store.volume < 67 else 3
        for i in range(waves):
            r = S(4 + 3.5 * i)
            c.create_arc(x + S(6) - r, cy - r, x + S(6) + r, cy + r, start=-45, extent=90,
                         style="arc", outline=color, width=S(1.5))

    def slider(self, x0, x1, cy):
        """The volume, in the title's place."""
        S, c, st = self.S, self.canvas, self.store
        kx = x0 + (x1 - x0) * (st.volume - 5) / 95
        c.create_line(x0, cy, x1, cy, width=S(6), capstyle="round", fill="#48484a")
        c.create_line(x0, cy, kx, cy, width=S(6), capstyle="round", fill=DIM if st.muted else ACCENT)
        r = S(8)
        c.create_oval(kx - r, cy - r, kx + r, cy + r, fill="white", outline="#3a3a3c")
        c.create_text(x1 + S(46), cy, anchor="e", text=f"{st.volume}%", fill=DIM, font=(FONT, 9))
        self.track = (x0, x1, cy - S(14), cy + S(14))
        self.hits.append((x0 - S(8), cy - S(14), x1 + S(8), cy + S(14), self.start_drag))

    def icon_button(self, x, cy, action, color, fill, crossed=False):
        """A round speaker button: the volume, or Mute."""
        S = self.S
        x1 = x + S(30)
        self.canvas.create_oval(x, cy - S(15), x1, cy + S(15), fill=fill, outline=fill)
        self.speaker((x + x1) / 2, cy, color, crossed)
        self.hits.append((x, cy - S(15), x1, cy + S(15), lambda e: action()))
        return x1 + S(6)

    def history_button(self, x, cy):
        """A clock: opens the replies before this one, under the controls."""
        S, c = self.S, self.canvas
        x1, mx, r = x + S(30), x + S(15), S(7)
        color = FG
        fill = "#48484a" if self.history_open else BTN
        c.create_oval(x, cy - S(15), x1, cy + S(15), fill=fill, outline=fill)
        c.create_oval(mx - r, cy - r, mx + r, cy + r, outline=color, width=S(1.6))
        c.create_line(mx, cy - S(4), mx, cy, mx + S(3), cy + S(2), fill=color, width=S(1.6))
        self.hits.append((x, cy - S(15), x1, cy + S(15), lambda e: self.toggle_history()))
        return x1 + S(6)

    def view_button(self, x, y, by_project):
        """One of the two ways to see the replies: lines for all of them, a split box for one project at a time."""
        S, c = self.S, self.canvas
        x1, y1, mx, my = x + S(30), y + S(26), x + S(15), y + S(13)
        on = by_project == self.by_project
        tag, color = "view-projects" if by_project else "view-all", FG if on else DIM
        if on:
            rounded(c, x, y, x1, y1, S(7), fill="#48484a", outline="#48484a")
        if by_project:
            c.create_rectangle(mx - S(7), my - S(6), mx + S(7), my + S(6), outline=color, width=S(1.6), tags=tag)
            c.create_line(mx - S(2), my - S(6), mx - S(2), my + S(6), fill=color, width=S(1.6), tags=tag)
        else:
            for dy in (-S(5), 0, S(5)):
                c.create_line(mx - S(6), my + dy, mx + S(6), my + dy, fill=color, width=S(1.6), tags=tag)
        self.hits.append((x, y, x1, y1, lambda e: self.show_by_project(by_project)))

    def fit(self, text, width, size, lines=1, weight="normal"):
        """The text wrapped to `width` in at most `lines` lines, with … where it was cut."""
        font = self.fonts.setdefault((size, weight), tkfont.Font(root=self.root, family=FONT, size=size, weight=weight))
        out, rest = [], text
        while rest and len(out) < lines:
            n = len(rest)
            if font.measure(rest) > width:
                low, n = 1, len(rest)  # the longest start that fits
                while low < n:
                    mid = (low + n + 1) // 2
                    low, n = (mid, n) if font.measure(rest[:mid]) <= width else (low, mid - 1)
                if len(out) + 1 < lines:
                    n = rest.rfind(" ", 0, n + 1) if " " in rest[:n + 1] else n
                    n = n or 1
                else:
                    while n > 1 and font.measure(rest[:n].rstrip() + "…") > width:
                        n -= 1
                    out.append(rest[:n].rstrip() + "…")
                    break
            out.append(rest[:n].rstrip())
            rest = rest[n:].lstrip()
        return "\n".join(out)

    def history(self, W, projects, shown):
        """The earlier replies under the controls: all of them, or one project at a time."""
        S, c, top = self.S, self.canvas, self.S(60)
        px, py = self.pointer if self.hover else (-1, -1)
        c.create_line(S(1), top, W - S(1), top, fill="#3a3a3c")
        c.create_text(S(16), top + S(19), anchor="w", text="Earlier replies", fill=FG, font=(FONT, 9, "bold"))
        self.view_button(W - S(74), top + S(6), False)
        self.view_button(W - S(42), top + S(6), True)
        y0, left = top + S(38), S(8)
        if not shown:
            c.create_text(W / 2, y0 + S(60), text="No replies yet", fill=DIM, font=(FONT, 10))
        if self.by_project and shown:
            left = S(160)
            c.create_line(left - S(4), y0, left - S(4), y0 + S(56) * HISTORY_ROWS - S(8), fill="#3a3a3c")
            for i, (name, count) in enumerate(list(projects.items())[:8]):
                y = y0 + S(34) * i
                if name == self.picked:
                    rounded(c, S(8), y, left - S(10), y + S(32), S(9), fill="#3a3a3c", outline="#3a3a3c")
                self.badge(S(26), y + S(16), S(10), name)
                c.create_text(S(42), y + S(16), anchor="w", text=self.fit(name, S(84), 9), fill=FG, font=(FONT, 9))
                c.create_text(left - S(16), y + S(16), anchor="e", text=str(count), fill=DIM, font=(FONT, 9))
                self.hits.append((S(8), y, left - S(10), y + S(32), lambda e, name=name: self.pick_project(name)))
        for i, past in enumerate(shown[self.scroll:self.scroll + HISTORY_ROWS]):
            y, x1 = y0 + S(56) * i, W - S(12)
            over = left <= px <= x1 and y <= py < y + S(56)
            tx, room = left + S(8), x1 - left - S(16)
            if over:
                rounded(c, left, y, x1, y + S(54), S(10), fill=BTN, outline=BTN)
            if not self.by_project:
                self.badge(left + S(21), y + S(20), S(13), past["project"])
                tx, room = tx + S(34), room - S(34)
            if over:  # the text makes room for the buttons
                bx = x1 - S(8)
                actions = [] if self.store.muted else [("▶", ACCENT, lambda e, p=past: self.play_past(p))]
                if past["link"]:
                    actions.append(("↗", "#48484a", lambda e, p=past: open_link(p["link"])))
                for label, fill, action in actions:
                    c.create_oval(bx - S(28), y + S(13), bx, y + S(41), fill=fill, outline=fill)
                    c.create_text(bx - S(14), y + S(27), text=label, fill="white", font=(FONT, 10))
                    self.hits.append((bx - S(28), y + S(13), bx, y + S(41), action))
                    bx, room = bx - S(34), room - S(34)
            wx = tx
            if not self.by_project:
                name = c.create_text(tx, y + S(11), anchor="w", text=self.fit(past["project"], S(200), 9, weight="bold"),
                                     fill=FG, font=(FONT, 9, "bold"))
                wx = c.bbox(name)[2] + S(6)
            c.create_text(wx, y + S(11), anchor="w", text=past["when"], fill=DIM, font=(FONT, 8))
            c.create_text(tx, y + S(20), anchor="nw", text=self.fit(past["text"], room, 9, 2), fill="#c7c7cc", font=(FONT, 9))
            self.hits.append((left, y, x1, y + S(55), lambda e, p=past: self.play_past(p)))
        if len(shown) > HISTORY_ROWS:
            track = S(56) * HISTORY_ROWS - S(8)
            ty, th = y0 + track * self.scroll / len(shown), track * HISTORY_ROWS / len(shown)
            c.create_line(W - S(6), ty, W - S(6), ty + th, fill="#636366", width=S(3), capstyle="round")

    def over_row(self):
        """The history row the pointer is on: pointing at another one redraws."""
        if not (self.history_open and self.hover):
            return None
        x, y = self.pointer
        return x < self.S(156) and self.by_project, (y - self.S(98)) // self.S(56)

    def button(self, x, cy, label, action, color=FG, w=54):
        S = self.S
        x1 = x + S(w)
        rounded(self.canvas, x, cy - S(13), x1, cy + S(13), S(13), fill=BTN, outline=BTN)
        self.canvas.create_text((x + x1) / 2, cy, text=label, fill=color, font=(FONT, 9))
        self.hits.append((x, cy - S(13), x1, cy + S(13), lambda e: action()))
        return x1 + S(6)

    def draw(self, now, is_open):
        """Bring the canvas up to date. Everything drawn below must be in `state`: while that is the
        same only the bars move, and with nothing playing nothing is touched."""
        S, st, c = self.S, self.store, self.canvas
        heights = self.bar_heights(now, is_open and st.speaking and not self.volume_open)
        state = (is_open, st.project, st.kind, st.title, st.link, st.part, st.parts, st.muted, st.volume,
                 st.voice_id, st.speaking, self.volume_open, self.history_open)
        W, H = (S(490), S(60)) if is_open else (S(112), S(36))
        if is_open and self.history_open:
            H += S(38 + 56 * HISTORY_ROWS)
            projects, shown = self.read_history()
            state += (self.by_project, self.picked, self.scroll, self.past_stamp, self.over_row())
        if (W, H) != self.size:
            self.size = (W, H)
            c.config(width=W, height=H)
            sw = self.root.winfo_screenwidth()
            self.root.geometry(f"{W}x{H}+{(sw - W) // 2}+{S(8)}")
        shake = math.sin(now * 60) * S(5) * max(0.0, (self.shake_until - now) / 0.6) if now < self.shake_until else 0
        if shake:
            self.root.geometry(f"+{int((self.root.winfo_screenwidth() - W) // 2 + shake)}+{S(8)}")
        if state == self.drawn:
            return self.move_bars(heights) if heights != self.drawn_bars else None
        self.drawn, self.drawn_bars, self.bar_ids = state, heights, []
        c.delete("all")
        self.hits = []
        self.track = None
        rounded(c, 1, 1, W - 1, H - 1, H / 2 if not is_open else S(22), fill=BG, outline="#3a3a3c")
        if is_open and self.history_open:
            self.history(W, projects, shown)
            H = S(60)  # the controls stay in the top row
        cy = H / 2
        accent = DIM if st.muted else ACCENT
        if not is_open:
            self.badge(H / 2, cy, H * 0.32)
            if st.muted:
                c.create_text(H + S(8), cy, anchor="w", text="Muted", fill=RED, font=(FONT, 10, "bold"))
            else:
                self.bars(heights, H + S(8), cy, accent)
            self.hits.append((0, 0, W, H, self.toggle_open))
            return
        self.badge(H / 2, cy, H * 0.3)
        if self.volume_open:
            self.slider(H + S(10), S(196), cy)
        else:
            self.titles(H + S(4), cy)
            self.bars(heights, S(214), cy, accent)
        x = S(258)
        x = self.button(x, cy, "Stop", stop_playing, RED if st.speaking else DIM, 44)
        x = self.button(x, cy, "Replay", st.replay, FG, 56)
        x = self.history_button(x, cy)
        x = self.icon_button(x, cy, self.toggle_volume, DIM if st.muted else FG, "#48484a" if self.volume_open else BTN)
        self.icon_button(x, cy, lambda: st.set_muted(not st.muted), "white" if st.muted else FG,
                         RED if st.muted else BTN, crossed=True)

    def titles(self, left, cy):
        """What is talking (a click opens its session) and the voice (a click lists them)."""
        S, st, c = self.S, self.store, self.canvas
        first = st.title if st.kind == "request" and st.title else (st.project or "Claude")
        name = c.create_text(left, cy - S(10), anchor="w", text=first[:26], fill=FG, font=(FONT, 10, "bold"))
        if st.link:  # a click on the name opens the session it came from
            nx0, ny0, nx1, ny1 = c.bbox(name)
            self.hits.append((nx0, ny0, nx1, ny1, self.go_to_origin))
        second = voice_label(st.voice) + "  ▾"
        if st.kind == "request" and st.parts > 1:
            second = f"Part {st.part} of {st.parts} · " + second
        t = c.create_text(left, cy + S(10), anchor="w", text=second, fill=DIM, font=(FONT, 9))
        bx0, by0, bx1, by1 = c.bbox(t)
        self.hits.append((bx0, by0, bx1, by1, self.pick_voice))

    # -- loop ----------------------------------------------------------------------------------
    def moving(self, now):
        """Whether the picture changes by itself: a shake, or bars whose levels haven't run out."""
        st = self.store
        return now < self.shake_until or (st.speaking and (
            not st.levels or (now - st.started) * st.level_hz - 2 < len(st.levels)))

    def tick(self):
        now = time.time()
        if self.frame % 3 == 0 or not self.moving(now):  # files at 10 Hz, drawing at 30
            self.store.reload()
        self.frame += 1
        visible, is_open = self.update_mode(now)
        if visible:
            self.draw(now, is_open)
            if not self.shown:
                self.root.deiconify()
                self.root.attributes("-topmost", True)
                self.root.lift()
                self.shown = True
        elif self.shown:
            self.root.withdraw()
            self.shown = False
        delay = int(1000 / FPS) if self.moving(now) else 100 if visible else 250
        self.job = self.root.after(delay, self.tick)

    def run(self):
        self.tick()
        self.root.mainloop()


def single_instance():
    """Hold a local port for as long as we run; a second copy finds it taken and exits."""
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", 47821))
    except OSError:
        return None
    return s


if __name__ == "__main__":
    lock = single_instance()
    if lock:
        Island().run()
