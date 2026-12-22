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
  tts-origin.json      written by the hook: link, project, speaking, kind, title, part, parts, levels, mutedAttempt
Behaviour: hidden while idle; open (source, voice, bars, Stop, Replay, Mute) while something plays;
a small badge for five minutes after it ends; click it to open the controls; a reply that arrives
while muted shows a red "Muted" and shakes once. Right-click for Quit.
"""
import ctypes
import hashlib
import json
import math
import os
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk

WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")
SYSTEM_VOICE = "Windows voice" if WINDOWS else "System voice"
HOME = os.environ.get("CLAUDE_DIR") or os.path.expanduser("~/.claude")
MUTE = os.path.join(HOME, "tts-off")
VOICE_FILE = os.path.join(HOME, "tts-voice")
VOLUME_FILE = os.path.join(HOME, "tts-volume")  # Claude Voice's own volume, 5 to 100 (percent)
ORIGIN = os.path.join(HOME, "tts-origin.json")
LAST = os.path.join(HOME, "tts-cache", "last.json")
HOOK = os.path.join(HOME, "hooks", "speak-reply.py")
VOICES = [os.path.join(HOME, "tts-voices.json"), os.path.join(HOME, "hooks", "tts-voices.json")]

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

    @property
    def voice(self):
        return next((v for v in self.voices if v["id"] == self.voice_id), self.voices[0])

    def reload(self):
        self.muted = os.path.exists(MUTE)
        try:
            with open(VOICE_FILE, encoding="utf-8") as f:
                self.voice_id = f.read().strip() or self.voices[0]["id"]
        except OSError:
            self.voice_id = self.voices[0]["id"]
        self.volume = read_volume()
        info = read_json(ORIGIN)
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
            run_hook("--stop")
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
            threading.Thread(target=self._stop_then, args=("--preview",), daemon=True).start()

    def set_volume(self, percent, preview=False):
        """Save the volume; the hook reads it for the next sound, and the player that is
        playing picks it up within a tenth of a second. After a drag, say a line at the new level."""
        self.volume = clamp_volume(percent)
        tmp = VOLUME_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(str(self.volume))
        os.replace(tmp, VOLUME_FILE)
        if preview and not self.speaking and not self.muted:
            threading.Thread(target=self._stop_then, args=("--preview",), daemon=True).start()

    def replay(self):
        threading.Thread(target=self._stop_then, args=("--replay",), daemon=True).start()

    @staticmethod
    def _stop_then(flag):
        """Stop what plays, wait for that, then start the new one (so Stop can't cancel it too)."""
        stop = run_hook("--stop")
        if stop:
            stop.wait()
        run_hook(flag)


def rounded(c, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
           x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return c.create_polygon(pts, smooth=True, **kw)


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
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<MouseWheel>", self.wheel)                            # Windows
        self.canvas.bind("<Button-4>", lambda e: self.wheel(e, 1))               # X11 wheel up
        self.canvas.bind("<Button-5>", lambda e: self.wheel(e, -1))              # X11 wheel down
        self.track = None      # (x0, x1, y0, y1) of the volume slider while the controls show
        self.dragging = False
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
        self.attempt_until = self.shake_until = 0.0
        self.store.reload()
        self.seen_attempt = self.store.muted_attempt  # don't replay a shake from before we started
        self.frame = 0

    def S(self, v):
        return int(round(v * self.scale))

    # -- state ---------------------------------------------------------------------------------
    def update_mode(self, now):
        st = self.store
        if st.speaking and not self.was_speaking:
            self.user_open, self.ended_at = False, None
        if self.was_speaking and not st.speaking:
            self.ended_at = now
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
    def click(self, event):
        for x0, y0, x1, y1, action in self.hits:
            if x0 <= event.x <= x1 and y0 <= event.y <= y1:
                return action(event)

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
            self.store.set_volume(self.store.volume, preview=True)

    def wheel(self, event, direction=0):
        """The wheel over the slider changes the volume in steps of 5."""
        if not self.track:
            return
        x0, x1, y0, y1 = self.track
        if not (x0 - self.S(24) <= event.x <= x1 + self.S(8) and y0 <= event.y <= y1):
            return
        step = direction or (1 if event.delta > 0 else -1)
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
    def bars(self, now, x, cy, active, color):
        S = self.S
        for i, w in enumerate(WEIGHTS):
            level = self.store.level_at(now, abs(i - 2)) if active else 0.0
            if active and level is None:  # no levels (the Windows voice): a calm idle motion
                level = 0.35 + 0.25 * math.sin(now * 4 + i * 0.9)
            h = S(4 + 18 * (level or 0) * w) if active else S(4)
            bx = x + i * S(6)
            rounded(self.canvas, bx, cy - h / 2, bx + S(3), cy + h / 2, S(1.5), fill=color, outline=color)

    def badge(self, cx, cy, r):
        project = self.store.project or "?"
        color = BADGES[int(hashlib.sha1(project.encode()).hexdigest(), 16) % len(BADGES)]
        if self.store.kind == "request":
            color = "#5e5ce6"
        self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline=color)
        self.canvas.create_text(cx, cy, text=project[:1].upper(), fill="white", font=(FONT, max(8, int(r / self.scale * 0.9)), "bold"))

    def speaker(self, x, cy, color):
        """A speaker with one to three waves for the volume, or crossed out when muted."""
        S, c, st = self.S, self.canvas, self.store
        c.create_polygon(x, cy - S(2.5), x + S(3), cy - S(2.5), x + S(7), cy - S(6), x + S(7), cy + S(6),
                         x + S(3), cy + S(2.5), x, cy + S(2.5), fill=color, outline=color)
        if st.muted:
            c.create_line(x + S(10), cy - S(4), x + S(17), cy + S(4), fill=RED, width=S(1.6))
            c.create_line(x + S(10), cy + S(4), x + S(17), cy - S(4), fill=RED, width=S(1.6))
            return
        waves = 1 if st.volume < 34 else 2 if st.volume < 67 else 3
        for i in range(waves):
            r = S(4 + 3.5 * i)
            c.create_arc(x + S(6) - r, cy - r, x + S(6) + r, cy + r, start=-45, extent=90,
                         style="arc", outline=color, width=S(1.5))

    def slider(self, x0, x1, cy):
        S, c, st = self.S, self.canvas, self.store
        self.speaker(x0 - S(22), cy, DIM if st.muted else FG)
        frac = (st.volume - 5) / 95
        kx = x0 + (x1 - x0) * frac
        rounded(c, x0, cy - S(2), x1, cy + S(2), S(2), fill="#48484a", outline="#48484a")
        fill = DIM if st.muted else ACCENT
        rounded(c, x0, cy - S(2), max(x0 + S(4), kx), cy + S(2), S(2), fill=fill, outline=fill)
        r = S(7 if self.dragging else 6)
        c.create_oval(kx - r, cy - r, kx + r, cy + r, fill=FG, outline="#3a3a3c")
        if self.dragging:
            c.create_text(kx, cy - S(17), text=f"{st.volume}%", fill=FG, font=(FONT, 8))
        self.track = (x0, x1, cy - S(14), cy + S(14))
        self.hits.append((x0 - S(6), cy - S(14), x1 + S(6), cy + S(14), self.start_drag))

    def button(self, x, cy, label, action, color=FG, w=54):
        S = self.S
        x1 = x + S(w)
        rounded(self.canvas, x, cy - S(13), x1, cy + S(13), S(13), fill=BTN, outline=BTN)
        self.canvas.create_text((x + x1) / 2, cy, text=label, fill=color, font=(FONT, 9))
        self.hits.append((x, cy - S(13), x1, cy + S(13), lambda e: action()))
        return x1 + S(6)

    def draw(self, now, is_open):
        S, st, c = self.S, self.store, self.canvas
        W, H = (S(540), S(60)) if is_open else (S(112), S(36))
        if (W, H) != self.size:
            self.size = (W, H)
            c.config(width=W, height=H)
            sw = self.root.winfo_screenwidth()
            self.root.geometry(f"{W}x{H}+{(sw - W) // 2}+{S(8)}")
        shake = math.sin(now * 60) * S(5) * max(0.0, (self.shake_until - now) / 0.6) if now < self.shake_until else 0
        if shake:
            self.root.geometry(f"+{int((self.root.winfo_screenwidth() - W) // 2 + shake)}+{S(8)}")
        c.delete("all")
        self.hits = []
        self.track = None
        rounded(c, 1, 1, W - 1, H - 1, H / 2 if not is_open else S(22), fill=BG, outline="#3a3a3c")
        cy = H / 2
        accent = DIM if st.muted else ACCENT
        if not is_open:
            self.badge(H / 2, cy, H * 0.32)
            if st.muted:
                c.create_text(H + S(8), cy, anchor="w", text="Muted", fill=RED, font=(FONT, 10, "bold"))
            else:
                self.bars(now, H + S(8), cy, False, accent)
            self.hits.append((0, 0, W, H, self.toggle_open))
            return
        self.badge(H / 2, cy, H * 0.3)
        left = H + S(4)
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
        self.bars(now, S(214), cy, st.speaking, accent)
        self.slider(S(278), S(352), cy)
        x = S(366)
        x = self.button(x, cy, "Stop", lambda: run_hook("--stop"), RED if st.speaking else DIM, 44)
        x = self.button(x, cy, "Replay", st.replay, FG, 56)
        self.button(x, cy, "Unmute" if st.muted else "Mute", lambda: st.set_muted(not st.muted),
                    RED if st.muted else FG, 56)

    # -- loop ----------------------------------------------------------------------------------
    def tick(self):
        now = time.time()
        if self.frame % 3 == 0 or not self.shown:  # files at 10 Hz, drawing at 30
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
        self.root.after(int(1000 / FPS) if visible else 250, self.tick)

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
