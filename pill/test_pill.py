"""Smoke test for the pill on a real display: it opens while a reply plays, and a click on the
session's name hands its link to the system. Run: python3 pill/test_pill.py
On Linux without a desktop, under Xvfb: xvfb-run -a python3 pill/test_pill.py
Skipped where tkinter can't open a window. On Windows the link goes to os.startfile, which is
stubbed here; on Linux it goes to a fake xdg-open on PATH, so the real command line is checked.
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CLAUDE = tempfile.mkdtemp()
os.environ["CLAUDE_DIR"] = CLAUDE
loader = importlib.machinery.SourceFileLoader("pill", os.path.join(HERE, "claude_voice_overlay.pyw"))
spec = importlib.util.spec_from_loader("pill", loader)
pill = importlib.util.module_from_spec(spec)
loader.exec_module(pill)

LINK = "t3code://threads/env-1/thread-1"


def can_open_window():
    try:
        import tkinter
        tkinter.Tk().destroy()
        return True
    except Exception:
        return False


@unittest.skipUnless(can_open_window(), "no display for tkinter")
class Pill(unittest.TestCase):
    def setUp(self):
        self.origin({"speaking": True, "project": "acme-shop", "link": LINK, "kind": "reply"})
        self.opened = os.path.join(CLAUDE, "opened")
        if pill.WINDOWS:
            self._startfile = os.startfile
            os.startfile = lambda link: open(self.opened, "w").write(link)
            self.addCleanup(setattr, os, "startfile", self._startfile)
        else:
            bin_dir = os.path.join(CLAUDE, "bin")
            os.makedirs(bin_dir, exist_ok=True)
            for name in ("xdg-open", "open"):
                path = os.path.join(bin_dir, name)
                with open(path, "w") as f:
                    f.write(f'#!/bin/sh\nprintf %s "$*" > "{self.opened}"\n')
                os.chmod(path, 0o755)
            self._path = os.environ["PATH"]
            os.environ["PATH"] = bin_dir + os.pathsep + self._path
            self.addCleanup(os.environ.__setitem__, "PATH", self._path)
        self.island = pill.Island()
        self.addCleanup(self.close)

    def close(self):
        root = self.island.root
        for job in root.tk.splitlist(root.tk.call("after", "info")):
            root.after_cancel(job)
        root.destroy()

    def origin(self, info):
        with open(os.path.join(CLAUDE, "tts-origin.json"), "w", encoding="utf-8") as f:
            json.dump(info, f)

    def frames(self, n=5):
        for _ in range(n):
            self.island.tick()
            self.island.root.update()
            time.sleep(0.02)

    def text_item(self, text):
        c = self.island.canvas
        return next(i for i in c.find_all() if c.type(i) == "text" and c.itemcget(i, "text") == text)

    def test_it_opens_while_a_reply_plays_and_shows_the_session(self):
        self.frames()
        self.assertTrue(self.island.root.winfo_viewable())
        self.assertEqual(self.island.size[0], self.island.S(490))
        self.text_item("acme-shop")

    def test_a_click_on_the_session_name_opens_its_link(self):
        self.frames()
        x0, y0, x1, y1 = self.island.canvas.bbox(self.text_item("acme-shop"))
        self.island.click(types.SimpleNamespace(x=(x0 + x1) / 2, y=(y0 + y1) / 2))
        for _ in range(100):
            if os.path.exists(self.opened) and os.path.getsize(self.opened):
                break
            time.sleep(0.05)
        self.assertEqual(open(self.opened).read(), LINK)

    def test_it_folds_to_the_badge_when_the_reply_ends(self):
        self.frames()
        self.origin({"speaking": False, "project": "acme-shop", "link": LINK, "kind": "reply"})
        self.frames(6)
        self.assertTrue(self.island.root.winfo_viewable())
        self.assertEqual(self.island.size[0], self.island.S(112))

    def test_a_reply_while_muted_shows_muted(self):
        open(os.path.join(CLAUDE, "tts-off"), "w").close()
        self.addCleanup(os.remove, os.path.join(CLAUDE, "tts-off"))
        self.origin({"speaking": False, "project": "acme-shop", "mutedAttempt": time.time() + 1})
        self.island.seen_attempt = 0
        self.frames()
        self.text_item("Muted")

    def test_the_history_lists_replies_newest_first_and_plays_the_one_picked(self):
        os.makedirs(pill.HISTORY, exist_ok=True)
        for name, project, text in (("001-1", "blog", "older " + "word " * 40), ("002-1", "acme-shop", "newer")):
            path = os.path.join(pill.HISTORY, name + ".json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"text": text, "project": project, "at": time.time()}, f)
            self.addCleanup(os.remove, path)
        ran = []
        self.addCleanup(setattr, pill, "run_hook", pill.run_hook)
        pill.run_hook = lambda *flags: ran.append(flags)
        self.frames()
        self.press(-3)  # the clock, left of the volume
        self.assertGreater(self.island.size[1], self.island.S(300))
        self.text_item("newer")
        c = self.island.canvas
        older = next(i for i in c.find_all() if c.type(i) == "text" and c.itemcget(i, "text").startswith("older"))
        self.assertTrue(c.itemcget(older, "text").endswith("…"))
        self.assertEqual(c.itemcget(older, "text").count("\n"), 1, "two lines")
        self.assertGreater(c.bbox(older)[1], c.bbox(self.text_item("newer"))[1])
        self.click_on(older)
        self.assertEqual(ran, [("--replay", "001-1")])

        self.click_on(self.text_item("By project"))
        self.click_on(self.text_item("blog"))
        with self.assertRaises(StopIteration):
            self.text_item("newer")
        self.click_on(self.text_item("All"))
        self.text_item("newer")
        self.press(-3)
        self.assertEqual(self.island.size[1], self.island.S(60))

    def click_on(self, item):
        x0, y0, x1, y1 = self.island.canvas.bbox(item)
        self.island.click(types.SimpleNamespace(x=(x0 + x1) / 2, y=(y0 + y1) / 2))
        self.frames(2)

    def volume_file(self):
        try:
            with open(os.path.join(CLAUDE, "tts-volume")) as f:
                return f.read()
        except OSError:
            return None

    def at(self, frac):
        x0, x1, y0, y1 = self.island.track
        return types.SimpleNamespace(x=x0 + (x1 - x0) * frac, y=(y0 + y1) / 2)

    def press(self, action_index):
        """Click a round button: -2 is the volume, -1 is Mute (the last two drawn)."""
        x0, y0, x1, y1, _ = self.island.hits[action_index]
        self.island.click(types.SimpleNamespace(x=(x0 + x1) / 2, y=(y0 + y1) / 2))
        self.frames(2)

    def test_the_volume_button_swaps_the_title_for_the_slider_and_back(self):
        self.frames()
        self.assertIsNone(self.island.track)
        self.press(-2)
        self.assertIsNotNone(self.island.track)
        self.text_item("100%")
        self.assertRaises(StopIteration, self.text_item, "acme-shop")
        self.press(-2)
        self.text_item("acme-shop")
        self.press(-2)
        self.island.volume_used -= pill.VOLUME_SECONDS + 1  # left alone
        self.frames(2)
        self.text_item("acme-shop")

    def test_the_slider_stays_while_it_is_dragged_or_pointed_at(self):
        self.addCleanup(lambda: os.path.exists(pill.VOLUME_FILE) and os.remove(pill.VOLUME_FILE))
        self.frames()
        self.press(-2)
        self.island.click(self.at(0.5))
        self.island.volume_used = 0
        self.frames(2)
        self.assertTrue(self.island.volume_open, "dragging")
        self.island.dragging = False
        at = self.at(0.5)
        self.island.hover, self.island.pointer, self.island.volume_used = True, (at.x, at.y), 0
        self.frames(2)
        self.assertTrue(self.island.volume_open, "pointer on it")

    def test_the_mute_button_mutes_and_unmutes(self):
        self.origin({"speaking": False, "project": "acme-shop", "link": LINK, "kind": "reply"})
        self.addCleanup(lambda: os.path.exists(pill.MUTE) and os.remove(pill.MUTE))
        self.island.user_open = self.island.hover = True
        self.frames()
        self.press(-1)
        self.assertTrue(os.path.exists(pill.MUTE))
        self.press(-1)
        self.assertFalse(os.path.exists(pill.MUTE))

    def test_dragging_the_slider_sets_the_volume_and_says_a_line_when_released(self):
        self.addCleanup(lambda: os.path.exists(os.path.join(CLAUDE, "tts-volume")) and os.remove(os.path.join(CLAUDE, "tts-volume")))
        hooks = []
        old = pill.run_hook
        pill.run_hook = lambda *flags: hooks.append(flags)
        self.addCleanup(setattr, pill, "run_hook", old)
        self.origin({"speaking": False, "project": "acme-shop", "link": LINK, "kind": "reply"})
        self.island.user_open = True
        self.frames()
        self.press(-2)
        self.island.click(self.at(1.0))
        self.island.drag(self.at(0.0))
        self.assertEqual(self.volume_file(), "5")
        self.island.drag(self.at(0.5))
        self.assertEqual(self.volume_file(), "52")
        self.assertEqual(hooks, [], "no line while dragging")
        self.island.release(self.at(0.5))
        self.assertEqual(hooks, [("--preview",)])
        with open(os.path.join(CLAUDE, "tts-stopped-at")) as f:
            self.assertLess(time.time() - float(f.read()), 5, "whatever was playing is stopped first")

    def canvas_calls(self, frames):
        """Canvas changes over some frames."""
        c, calls = self.island.canvas, []
        for name in ("create_polygon", "create_text", "create_oval", "coords", "delete"):
            real = getattr(c, name)
            setattr(c, name, lambda *a, _real=real, _name=name, **k: calls.append(_name) or _real(*a, **k))
        self.frames(frames)
        return calls

    def test_a_still_pill_is_not_redrawn(self):
        self.origin({"speaking": False, "project": "acme-shop", "link": LINK, "kind": "reply"})
        self.island.user_open = self.island.hover = True
        self.frames()
        self.assertEqual(self.canvas_calls(10), [])

    def test_while_speaking_only_the_bars_move(self):
        self.frames()
        self.assertEqual(set(self.canvas_calls(20)), {"coords"})

    def test_stop_ends_the_player_and_cancels_what_is_queued(self):
        player = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(player.kill)
        os.makedirs(pill.PLAYERS, exist_ok=True)
        for name in (str(player.pid), "not-a-pid"):
            open(os.path.join(pill.PLAYERS, name), "w").close()
        before = time.time()
        pill.stop_playing()
        player.wait(5)
        self.assertEqual(os.listdir(pill.PLAYERS), [])
        with open(pill.STOPPED) as f:
            self.assertGreaterEqual(float(f.read()), before)

    def test_the_wheel_over_the_slider_moves_it_in_steps_of_5(self):
        self.addCleanup(lambda: os.path.exists(os.path.join(CLAUDE, "tts-volume")) and os.remove(os.path.join(CLAUDE, "tts-volume")))
        self.frames()
        self.press(-2)
        self.island.wheel(self.at(0.5), -1)
        self.assertEqual(self.volume_file(), "95")
        self.island.wheel(types.SimpleNamespace(x=0, y=0), -1)  # elsewhere on the island: ignored
        self.assertEqual(self.volume_file(), "95")

    def test_the_offline_voice_has_this_systems_name(self):
        label = pill.voice_label({"id": "say", "name": "Mac voice", "kind": "Offline"})
        expected = "Mac voice" if sys.platform == "darwin" else pill.SYSTEM_VOICE
        self.assertEqual(label, expected + " · Offline")


if __name__ == "__main__":
    unittest.main(verbosity=2)
