"""Tests for speak-reply.py: what each Claude Voice button does to playback.

Run: python3 hook/test_speak_reply.py
Players are real processes (a Python sleep stands in for afplay, say and their Windows and
Linux equivalents, so the suite runs on all three) so Stop is tested against something actually running. ElevenLabs is stubbed; no credits are spent.
"""
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("hook", os.path.join(HERE, "speak-reply.py"))
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

REAL_AUDIO = hook.elevenlabs_audio  # the real fetch, before Base stubs it, for the no-request test
REAL_PLAYER, REAL_SAY, REAL_LOUDNESS = hook.player_cmd, hook.say_cmd, hook.loudness  # for OnLinux
REAL_DESKTOP_DIRS = hook.desktop_session_dirs
LONG = "4"  # seconds a fake reply "plays"; Stop must end it long before this


def silent_wav(path, seconds):
    """A WAV of silence: real audio for the real players, and nothing to hear."""
    import wave
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"\0\0" * int(22050 * seconds))
    return path


def sleeper(seconds):
    """A stand-in player: reads stdin to the end (like `say -f -`), then 'plays' for a while."""
    return [sys.executable, "-c", f"import sys, time; sys.stdin.read() if not sys.stdin.isatty() else 0; time.sleep({seconds})"]


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        d = self.dir
        for name, path in dict(MUTE="tts-off", LOCK="tts.lock", ORIGIN="tts-origin.json",
                               LAST_DIR="cache", VOICE_FILE="tts-voice", VOLUME_FILE="tts-volume", STOPPED="tts-stopped-at",
                               PLAYERS="players", USER_VOICES="my-voices.json",
                               DEFAULT_VOICES="default-voices.json").items():
            setattr(hook, name, os.path.join(d, path))
        hook.player_cmd = lambda path: [sys.executable, "-c", f"import time; time.sleep({LONG})"]
        hook.say_cmd = lambda: sleeper(LONG)
        hook.loudness = lambda path: [0.5]
        self.fetches = []

        def fake_audio(text):
            self.fetches.append((hook.voice_id(), text))
            return b"audio"
        hook.elevenlabs_audio = fake_audio

        self.played = []
        real_run = hook.run_player.__wrapped__ if hasattr(hook.run_player, "__wrapped__") else hook.run_player

        def recording_run(cmd, text_input=None):
            self.played.append(text_input)
            return real_run(cmd, text_input)
        recording_run.__wrapped__ = real_run
        hook.run_player = recording_run

    def write_volume(self, text):
        with open(hook.VOLUME_FILE, "w") as f:
            f.write(text)

    def start(self, fn, *args):
        t = threading.Thread(target=fn, args=args, daemon=True)
        t.start()
        return t

    def wait_until(self, cond, timeout=3):
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.02)
        return False

    def playing(self):
        return os.path.isdir(hook.PLAYERS) and bool(os.listdir(hook.PLAYERS))

    def speaking_flag(self):
        try:
            return json.load(open(hook.ORIGIN))["speaking"]
        except (OSError, ValueError):
            return None


class StopButton(Base):
    def test_stop_ends_the_reply_that_is_playing(self):
        t = self.start(hook.speak, "hello", "/p")
        self.assertTrue(self.wait_until(self.playing))
        hook.stop()
        t.join(1)
        self.assertFalse(t.is_alive(), "reply kept playing after one Stop")
        self.assertFalse(self.speaking_flag(), "app would still show Speaking")

    def test_stop_ends_the_mac_voice_too(self):
        hook.elevenlabs_audio = lambda text: None  # falls back to `say`
        t = self.start(hook.speak, "hello", "/p")
        self.assertTrue(self.wait_until(self.playing))
        hook.stop()
        t.join(1)
        self.assertFalse(t.is_alive())

    def test_stop_cancels_replies_queued_behind_the_playing_one(self):
        first = self.start(hook.speak, "first", "/p")
        self.assertTrue(self.wait_until(self.playing))
        second = self.start(hook.speak, "second", "/p")  # waits on the lock
        time.sleep(0.2)
        hook.stop()
        first.join(1)
        second.join(1)
        self.assertFalse(first.is_alive() or second.is_alive(), "a queued reply started after Stop")
        self.assertEqual(len(self.played), 1)

    def test_stop_while_audio_is_still_downloading_cancels_it(self):
        def slow_audio(text):
            time.sleep(0.5)
            return b"audio"
        hook.elevenlabs_audio = slow_audio
        t = self.start(hook.speak, "hello", "/p")
        time.sleep(0.1)
        hook.stop()
        t.join(2)
        self.assertEqual(self.played, [], "reply played although Stop came during the download")

    def test_a_reply_that_starts_after_stop_still_plays(self):
        hook.stop()
        time.sleep(0.01)
        t = self.start(hook.speak, "new", "/p")
        self.assertTrue(self.wait_until(self.playing))
        hook.stop()
        t.join(1)

    def test_stop_with_nothing_playing_is_harmless(self):
        hook.stop()
        hook.stop()


class Queue(Base):
    """Replies from parallel sessions take turns. One that waited too long is not read out late."""

    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, hook, "MAX_WAIT", hook.MAX_WAIT)

    def queue_behind_a_playing_reply(self):
        first = self.start(hook.speak, "first", "/p")
        self.assertTrue(self.wait_until(self.playing))
        second = self.start(hook.speak, "second", "/p")
        time.sleep(0.3)
        return first, second

    def end_playing_reply(self):
        for pid in os.listdir(hook.PLAYERS):
            os.kill(int(pid), 15)

    def test_a_reply_that_waited_too_long_is_skipped_but_kept_in_the_history(self):
        hook.MAX_WAIT = 0.1
        first, second = self.queue_behind_a_playing_reply()
        self.end_playing_reply()
        first.join(2)
        second.join(2)
        self.assertFalse(second.is_alive())
        self.assertEqual(len(self.played), 1, "a stale reply was read out")
        self.assertEqual([t for _, t in self.fetches], ["first"], "made audio nobody hears")
        folder = os.path.join(hook.LAST_DIR, "history")
        texts = [json.load(open(os.path.join(folder, n)))["text"] for n in os.listdir(folder) if n.endswith(".json")]
        self.assertEqual(sorted(texts), ["first", "second"])

    def test_a_reply_that_waited_a_little_still_plays(self):
        first, second = self.queue_behind_a_playing_reply()
        self.end_playing_reply()
        self.assertTrue(self.wait_until(lambda: len(self.played) == 2))
        hook.stop()
        first.join(1)
        second.join(1)

    def test_a_queued_reply_makes_no_audio_and_none_after_stop(self):
        first, second = self.queue_behind_a_playing_reply()
        self.assertEqual([t for _, t in self.fetches], ["first"])
        hook.stop()
        first.join(1)
        second.join(1)
        self.assertEqual([t for _, t in self.fetches], ["first"])

    def test_a_read_aloud_waits_as_long_as_it_takes(self):
        hook.MAX_WAIT = 0.1
        first = self.start(hook.speak, "first", "/p")
        self.assertTrue(self.wait_until(self.playing))
        story = self.start(hook.read_aloud, "Once upon a time.", "/p", "Story")
        time.sleep(0.3)
        self.end_playing_reply()
        self.assertTrue(self.wait_until(lambda: len(self.played) == 2), "a story you asked for was skipped")
        hook.stop()
        first.join(1)
        story.join(1)


class MuteButton(Base):
    def test_muted_replies_do_not_play(self):
        open(hook.MUTE, "w").close()
        hook.speak("hello", "/p")
        self.assertEqual(self.played, [])


class ReplayButton(Base):
    def test_replay_plays_the_saved_audio_without_fetching_again(self):
        open(hook.VOICE_FILE, "w").write("v1")
        hook.save_last("hello", "/p", b"audio")
        self.fetches.clear()
        t = self.start(hook.replay)
        self.assertTrue(self.wait_until(self.playing))
        self.assertEqual(self.fetches, [])
        hook.stop()
        t.join(1)

    def test_replay_after_a_voice_change_uses_the_new_voice(self):
        open(hook.VOICE_FILE, "w").write("v1")
        hook.save_last("hello", "/p", b"audio")
        open(hook.VOICE_FILE, "w").write("v2")
        t = self.start(hook.replay)
        self.assertTrue(self.wait_until(self.playing))
        self.assertEqual(self.fetches, [("v2", "hello")])
        hook.stop()
        t.join(1)
        self.fetches.clear()
        t = self.start(hook.replay)  # second replay: v2 audio is saved now
        self.assertTrue(self.wait_until(self.playing))
        self.assertEqual(self.fetches, [])
        hook.stop()
        t.join(1)

    def test_stop_ends_a_replay(self):
        hook.save_last("hello", "/p", b"audio")
        t = self.start(hook.replay)
        self.assertTrue(self.wait_until(self.playing))
        hook.stop()
        t.join(1)
        self.assertFalse(t.is_alive())

    def test_replay_with_nothing_saved_does_nothing(self):
        hook.replay()
        hook.replay("no-such-reply")
        self.assertEqual(self.played, [])


class History(Base):
    def setUp(self):
        super().setUp()
        hook.player_cmd = lambda path: [sys.executable, "-c", ""]
        hook.elevenlabs_audio = lambda text: self.fetches.append(text) or text.encode()

    def names(self):
        folder = os.path.join(hook.LAST_DIR, "history")
        return sorted(n[:-5] for n in os.listdir(folder) if n.endswith(".json"))

    def entry(self, name):
        with open(hook.history_base(name) + ".json", encoding="utf-8") as f:
            return json.load(f)

    def test_the_last_20_replies_are_kept_with_their_audio(self):
        for i in range(23):
            hook.save_last(f"reply {i}", "/p/acme-shop", b"audio", "", 1000 + i)  # Windows clocks repeat within 16 ms
        names = self.names()
        self.assertEqual([self.entry(n)["text"] for n in names], [f"reply {i}" for i in range(3, 23)])
        self.assertEqual(self.entry(names[0])["project"], "acme-shop")
        self.assertEqual(sorted(os.listdir(os.path.join(hook.LAST_DIR, "history"))),
                         sorted(n + ext for n in names for ext in (".json", ".mp3")))

    def test_an_older_reply_plays_again_without_fetching_and_stays_in_its_place(self):
        now = time.time()
        hook.speak("first", "/p", now - 1)
        hook.speak("second", "/p", now)
        self.fetches.clear()
        opened = []
        hook.player_cmd = lambda path: opened.append(open(path, "rb").read()) or [sys.executable, "-c", ""]
        before = self.names()
        hook.replay(before[0])
        self.assertEqual(opened, [b"first"])
        self.assertEqual(self.fetches, [])
        self.assertEqual(self.names(), before)
        with open(os.path.join(hook.LAST_DIR, "last.json")) as f:
            self.assertEqual(json.load(f)["text"], "second", "Replay should still play the last reply")

    def test_a_reply_without_audio_is_made_when_it_is_picked(self):
        hook.save_last("stopped early", "/p", None, "")
        name = self.names()[0]
        hook.replay(name)
        hook.replay(name)
        self.assertEqual(self.fetches, ["stopped early"], "made once, then kept")

    def test_muted_replies_are_not_kept(self):
        open(hook.MUTE, "w").close()
        hook.speak("hello", "/p")
        self.assertFalse(os.path.exists(os.path.join(hook.LAST_DIR, "history")))


class Muted(Base):
    """Muted means: don't play and don't spend credits, but still show what would have played."""

    def test_muted_sends_no_request_at_all(self):
        import urllib.request
        sent = []
        old = urllib.request.urlopen, hook.elevenlabs_key
        urllib.request.urlopen = lambda *a, **k: sent.append(a) or (_ for _ in ()).throw(OSError("stub"))
        hook.elevenlabs_key = lambda: "sk-test"
        try:
            open(hook.VOICE_FILE, "w").write("abc")
            open(hook.MUTE, "w").close()
            self.assertIsNone(REAL_AUDIO("hello"))
            self.assertEqual(sent, [], "called ElevenLabs while muted")
            os.remove(hook.MUTE)
            REAL_AUDIO("hello")
            self.assertEqual(len(sent), 1, "the stub should see a request when not muted")
        finally:
            urllib.request.urlopen, hook.elevenlabs_key = old

    def test_muted_after_the_reply_arrives_fetches_nothing(self):
        open(hook.MUTE, "w").close()
        hook.speak("Hello there.", "/p/acme-shop")
        hook.replay()
        hook.preview()
        self.assertEqual(self.fetches, [], "spent credits while muted")

    def test_muting_mid_read_aloud_fetches_no_more_parts(self):
        self.addCleanup(setattr, hook, "PART_CHARS", hook.PART_CHARS)
        hook.PART_CHARS = 40
        text = " ".join(f"Sentence number {i} is here." for i in range(8))
        t = threading.Thread(target=hook.read_aloud, args=(text, "/p/acme-shop", "Story"))
        t.start()
        time.sleep(0.3)
        open(hook.MUTE, "w").close()
        n = len(self.fetches)
        hook.stop()
        t.join(10)
        self.assertLessEqual(len(self.fetches), n, "fetched another part after mute")

    def run_main(self, argv, stdin):
        import io
        old = sys.argv, sys.stdin
        sys.argv, sys.stdin = ["speak-reply.py"] + argv, io.StringIO(stdin)
        try:
            hook.main()
        except SystemExit:
            pass
        finally:
            sys.argv, sys.stdin = old

    def test_a_muted_reply_shows_on_the_island_without_fetching(self):
        open(hook.MUTE, "w").close()
        before = time.time()
        self.run_main([], json.dumps({"last_assistant_message": "Hello there.", "cwd": "/p/acme-shop"}))
        info = json.load(open(hook.ORIGIN))
        self.assertEqual(self.fetches, [], "spent credits while muted")
        self.assertFalse(info["speaking"])
        self.assertGreaterEqual(info["mutedAttempt"], before)
        self.assertEqual(info["project"], "acme-shop")
        self.assertEqual(info["kind"], "reply")

    def test_a_muted_read_aloud_shows_its_title_without_fetching(self):
        open(hook.MUTE, "w").close()
        self.run_main(["--say", "Bedtime story"], "Once upon a time.")
        info = json.load(open(hook.ORIGIN))
        self.assertEqual(self.fetches, [])
        self.assertEqual(info["kind"], "request")
        self.assertEqual(info["title"], "Bedtime story")
        self.assertIn("mutedAttempt", info)


class VoiceList(Base):
    def write(self, path, voices):
        with open(path, "w") as f:
            json.dump(voices, f)

    def test_your_own_voice_list_replaces_the_default(self):
        self.write(hook.DEFAULT_VOICES, [{"id": "a", "name": "Default"}])
        self.write(hook.USER_VOICES, [{"id": "a", "name": "Mine"}])
        self.assertEqual(hook.voice_info("a")["name"], "Mine")

    def test_without_your_own_list_the_default_is_used(self):
        self.write(hook.DEFAULT_VOICES, [{"id": "a", "name": "Default"}])
        self.assertEqual(hook.voice_info("a")["name"], "Default")


class ProjectLabel(Base):
    def test_a_scratch_chat_is_named_by_its_thread_title_not_its_folder(self):
        hook.thread_title = lambda: "Weekend plans"
        hook.mark_origin(os.path.expanduser("~/.t3/scratch/2026-12-16-c061a758"), False)
        self.assertEqual(json.load(open(hook.ORIGIN))["project"], "Weekend plans")

    def test_a_scratch_chat_without_a_title_says_scratch(self):
        hook.thread_title = lambda: None
        hook.mark_origin(os.path.expanduser("~/.t3/scratch/2026-12-16-c061a758"), False)
        self.assertEqual(json.load(open(hook.ORIGIN))["project"], "Scratch")

    def test_a_project_folder_keeps_its_name(self):
        hook.thread_title = lambda: "some title"
        hook.mark_origin("/Users/x/.t3/projects/acme-shop", False)
        self.assertEqual(json.load(open(hook.ORIGIN))["project"], "acme-shop")


class DesktopLink(Base):
    """Replies from the Claude desktop app link back to that app's session, not a T3 Code thread."""

    def setUp(self):
        super().setUp()
        self.sessions = os.path.join(self.dir, "claude-code-sessions")
        hook.desktop_session_dirs = lambda: [self.sessions]
        self._env = dict(os.environ)
        self._spawn = hook.spawn_detached
        for k in ("T3CODE_THREAD_ID", "CLAUDE_CODE_SESSION_ID"):
            os.environ.pop(k, None)

    def tearDown(self):
        hook.spawn_detached = self._spawn
        os.environ.clear()
        os.environ.update(self._env)

    def record(self, app_id, cli_id):
        folder = os.path.join(self.sessions, "account", "org")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, f"{app_id}.json"), "w") as f:
            json.dump({"sessionId": app_id, "cliSessionId": cli_id}, f)

    def test_a_desktop_session_opens_through_its_app_session_id(self):
        self.record("local_aaa-111", "cli-1")
        self.record("local_bbb-222", "cli-2")
        self.assertEqual(hook.origin_link("cli-2"), "claude://code/continue?session=local_bbb-222")

    def test_a_terminal_session_has_no_link(self):
        self.record("local_aaa-111", "cli-1")
        self.assertIsNone(hook.origin_link("not-in-the-app"))
        self.assertIsNone(hook.origin_link(None))

    def test_no_desktop_app_means_no_link_and_no_error(self):
        self.assertIsNone(hook.origin_link("cli-1"))

    def test_a_broken_record_is_skipped(self):
        folder = os.path.join(self.sessions, "a", "b")
        os.makedirs(folder)
        open(os.path.join(folder, "local_bad.json"), "w").write("{nope")
        self.record("local_ok-1", "cli-1")
        self.assertEqual(hook.origin_link("cli-1"), "claude://code/continue?session=local_ok-1")

    def test_other_sessions_records_are_not_read_whole(self):
        """A record is hundreds of KB and there is one per session ever opened."""
        for i in range(20):
            self.record(f"local_{i}", f"cli-{i}")
        folder = os.path.join(self.sessions, "account", "org")
        for name in os.listdir(folder):
            with open(os.path.join(folder, name)) as f:
                record = json.load(f)
            with open(os.path.join(folder, name), "w") as f:
                json.dump({**record, "config": "x" * 50000}, f)
        parsed, real = [], json.loads
        json.loads = lambda s, *a, **k: parsed.append(len(s)) or real(s, *a, **k)
        self.addCleanup(setattr, json, "loads", real)
        self.assertEqual(hook.origin_link("cli-7"), "claude://code/continue?session=local_7")
        self.assertEqual(len(parsed), 1)
        self.assertIsNone(hook.origin_link("a-terminal-session"))
        self.assertEqual(len(parsed), 1)

    def test_a_record_whose_id_comes_late_is_still_found(self):
        folder = os.path.join(self.sessions, "a", "b")
        os.makedirs(folder)
        with open(os.path.join(folder, "local_late.json"), "w") as f:
            json.dump({"config": "x" * 9000, "sessionId": "local_late", "cliSessionId": "cli-1"}, f)
        self.assertEqual(hook.origin_link("cli-1"), "claude://code/continue?session=local_late")

    def test_a_terminal_session_is_looked_up_once_per_reply(self):
        looked = []
        hook.desktop_session_records = lambda real=hook.desktop_session_records: looked.append(1) or real()
        self.addCleanup(setattr, hook, "desktop_session_records", hook.desktop_session_records.__defaults__[0])
        os.environ["CLAUDE_CODE_SESSION_ID"] = "cli-terminal"
        hook.player_cmd = lambda path: [sys.executable, "-c", "import time; time.sleep(0.05)"]
        hook.speak("Hi.", self.dir)
        self.assertEqual(len(looked), 1)
        self.assertIsNone(json.load(open(hook.ORIGIN))["link"])

    def test_read_aloud_finds_its_session_from_the_environment(self):
        self.record("local_ccc-333", "cli-3")
        os.environ["CLAUDE_CODE_SESSION_ID"] = "cli-3"
        self.assertEqual(hook.origin_link(), "claude://code/continue?session=local_ccc-333")

    def test_a_t3_code_thread_wins_over_the_desktop_lookup(self):
        self.record("local_aaa-111", "cli-1")
        os.environ["T3CODE_THREAD_ID"] = "thread-1"
        link = hook.origin_link("cli-1")
        self.assertTrue(link is None or link.startswith("t3code://"))

    def test_the_island_gets_the_link_in_the_origin_file(self):
        hook.mark_origin("/Users/x/proj", False, link="claude://code/continue?session=local_aaa-111")
        self.assertEqual(json.load(open(hook.ORIGIN))["link"], "claude://code/continue?session=local_aaa-111")

    def test_a_muted_reply_still_carries_the_link(self):
        hook.note_muted("/Users/x/proj", link="claude://code/continue?session=local_aaa-111")
        self.assertEqual(json.load(open(hook.ORIGIN))["link"], "claude://code/continue?session=local_aaa-111")

    def test_the_hook_hands_the_link_to_its_worker(self):
        self.record("local_ddd-444", "cli-4")
        spawned = []

        class Worker:
            class stdin:
                write = staticmethod(lambda b: None)
                close = staticmethod(lambda: None)
        hook.spawn_detached = lambda args: spawned.append(args) or Worker
        payload = json.dumps({"last_assistant_message": "Hello there.", "cwd": "/Users/x/proj", "session_id": "cli-4"})
        old_stdin, old_argv = sys.stdin, sys.argv
        try:
            sys.stdin = io.StringIO(payload)
            sys.argv = ["speak-reply.py"]
            hook.main()
        finally:
            sys.stdin, sys.argv = old_stdin, old_argv
        self.assertEqual(spawned[0][-1], "claude://code/continue?session=local_ddd-444")


class FinalReplyOnly(Base):
    """A Stop hook can send Claude back to work. The reply before that is not the final one, so it is not spoken."""

    def setUp(self):
        super().setUp()
        hook.player_cmd = lambda path: [sys.executable, "-c", "pass"]
        for name in ("FINAL_WAIT", "spawn_detached"):
            self.addCleanup(setattr, hook, name, getattr(hook, name))
        self.transcript = os.path.join(self.dir, "session.jsonl")
        self.record(self.stop(hookErrors=["Run the tests."]))  # an earlier stop in the session, sent back

    def stop(self, **fields):
        """The line Claude Code writes when all Stop hooks are done."""
        return {"type": "system", "subtype": "stop_hook_summary", "hookErrors": [], "failedHookErrorIndexes": [],
                "hookAdditionalContext": [], "preventedContinuation": False, **fields}

    def record(self, *entries):
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(e) + "\n" for e in entries))

    def run_main(self, argv, stdin):
        old_stdin, old_argv = sys.stdin, sys.argv
        try:
            sys.stdin, sys.argv = io.StringIO(stdin), ["speak-reply.py", *argv]
            hook.main()
        finally:
            sys.stdin, sys.argv = old_stdin, old_argv

    def spoken(self, *entries):
        """What is spoken when Claude Code adds these entries after the hook ran."""
        size = os.path.getsize(self.transcript)
        self.record(*entries)
        self.fetches.clear()
        self.run_main(["--worker", "/p", "", self.transcript, str(size)], "The page is live.")
        return [text for _, text in self.fetches]

    def test_a_reply_that_is_sent_back_is_not_spoken(self):
        for fields in ({"hookErrors": ["Run the tests."]}, {"hookAdditionalContext": ["Run the tests."]},
                       {"hookErrors": ["sh: lint: command not found", "Run the tests."], "failedHookErrorIndexes": [0]}):
            with self.subTest(fields):
                self.assertEqual(self.spoken(self.stop(**fields)), [])

    def test_the_final_reply_is_spoken(self):
        for fields in ({},
                       {"hookErrors": ["sh: lint: command not found"], "failedHookErrorIndexes": [0]},  # a hook crashed
                       {"hookErrors": ["Run the tests."], "preventedContinuation": True}):  # another hook ended the turn
            with self.subTest(fields):
                self.assertEqual(self.spoken({"type": "assistant", "text": "stop_hook_summary"}, self.stop(**fields)),
                                 ["The page is live."])

    def test_it_is_spoken_as_soon_as_the_stop_is_recorded(self):
        hook.FINAL_WAIT, started = 30, time.time()
        line = json.dumps(self.stop()) + "\n"

        def write_in_two_halves():
            for half in (line[:40], line[40:]):
                time.sleep(0.2)
                with open(self.transcript, "a", encoding="utf-8") as f:
                    f.write(half)
        threading.Thread(target=write_in_two_halves).start()
        self.assertEqual(self.spoken(), ["The page is live."])
        self.assertLess(time.time() - started, 10)

    def test_without_a_record_it_is_spoken_after_the_wait(self):
        hook.FINAL_WAIT = 0.2
        self.assertEqual(self.spoken(), ["The page is live."])

    def test_the_hook_tells_its_worker_where_to_look(self):
        spawned = []

        class Worker:
            class stdin:
                write = staticmethod(lambda b: None)
                close = staticmethod(lambda: None)
        hook.spawn_detached = lambda args: spawned.append(args) or Worker
        size = os.path.getsize(self.transcript)
        self.run_main([], json.dumps({"last_assistant_message": "Hi.", "cwd": "/p", "transcript_path": self.transcript}))
        self.assertEqual(spawned[0][-2:], [self.transcript, str(size)])


class ReadAloud(Base):
    """speak-reply.py --say: an agent sends any text (a story, a doc) to be read in full."""

    def story(self, sentences):
        return " ".join(f"Sentence number {i} of the story goes on for a little while." for i in range(sentences))

    def test_long_text_is_read_in_full_in_parts(self):
        hook.player_cmd = lambda path: [sys.executable, "-c", "import time; time.sleep(0.05)"]
        text = self.story(400)  # ~25k characters, far past the 600 a reply is cut to
        hook.read_aloud(text, "/p", "Bedtime story")
        spoken = "".join(t for _, t in self.fetches)
        self.assertGreater(len(self.fetches), 1, "sent as one huge request")
        self.assertTrue(all(len(t) <= hook.PART_CHARS for _, t in self.fetches))
        self.assertEqual(spoken.replace(" ", ""), text.replace(" ", ""), "text was lost or cut")
        self.assertNotIn("continues on screen", spoken)

    def test_origin_says_it_was_requested_and_names_it(self):
        t = self.start(hook.read_aloud, self.story(5), "/p/acme-shop", "Bedtime story")
        self.assertTrue(self.wait_until(self.playing))
        info = json.load(open(hook.ORIGIN))
        self.assertEqual(info["kind"], "request")
        self.assertEqual(info["title"], "Bedtime story")
        self.assertEqual(info["project"], "acme-shop")
        self.assertTrue(info["speaking"])
        hook.stop()
        t.join(1)

    def test_stop_cancels_the_parts_not_yet_played(self):
        t = self.start(hook.read_aloud, self.story(400), "/p", "Long")
        self.assertTrue(self.wait_until(self.playing))
        hook.stop()
        t.join(1.5)
        self.assertFalse(t.is_alive(), "kept reading the next part after Stop")
        self.assertEqual(len(self.played), 1)
        self.assertFalse(self.speaking_flag())

    def test_stop_does_not_wait_for_the_next_part_to_download(self):
        fetch = hook.elevenlabs_audio
        def slow(text):
            if self.fetches:  # every part after the first takes long to fetch
                time.sleep(3)
            return fetch(text)
        hook.elevenlabs_audio = slow
        t = self.start(hook.read_aloud, self.story(400), "/p", "Long")
        self.assertTrue(self.wait_until(self.playing))
        hook.stop()
        t.join(1)
        self.assertFalse(t.is_alive(), "Stop waited for the next part's download")
        self.assertFalse(self.speaking_flag())

    def test_a_reply_does_not_replace_the_last_reply_for_replay(self):
        hook.player_cmd = lambda path: [sys.executable, "-c", "import time; time.sleep(0.05)"]
        hook.speak("the reply", "/p")
        hook.read_aloud(self.story(3), "/p", "Story")
        self.assertEqual(json.load(open(os.path.join(hook.LAST_DIR, "last.json")))["text"], "the reply")


class Portable(Base):
    """The parts that differ between macOS and Windows, run on whichever OS this is."""

    def test_windows_paths_are_read_as_their_last_name(self):
        text = hook.clean("Edit C:\\Users\\jp\\proj\\app.py and \\\\server\\share\\notes.txt next.")
        self.assertEqual(text, "Edit app.py and notes.txt next.")

    def test_a_windows_project_folder_keeps_its_name(self):
        hook.mark_origin("C:\\Users\\jp\\proj\\acme-shop\\", False)
        label = json.load(open(hook.ORIGIN))["project"]
        # On Windows os.path splits backslashes; elsewhere the whole string is one name.
        self.assertEqual(label, "acme-shop" if hook.WINDOWS else "C:\\Users\\jp\\proj\\acme-shop")

    def test_temp_audio_can_be_opened_by_name_while_it_exists_and_is_removed_after(self):
        with hook.temp_audio(b"abc") as path:
            self.assertEqual(open(path, "rb").read(), b"abc")
        self.assertFalse(os.path.exists(path))

    def test_replace_file_overwrites_an_existing_file(self):
        a, b = os.path.join(self.dir, "a"), os.path.join(self.dir, "b")
        open(a, "w").write("new")
        open(b, "w").write("old")
        hook.replace_file(a, b)
        self.assertEqual(open(b).read(), "new")

    def test_the_lock_makes_a_second_holder_wait(self):
        order = []
        with open(hook.LOCK, "w") as first:
            hook.lock_exclusive(first)

            def second():
                with open(hook.LOCK, "w") as f:
                    hook.lock_exclusive(f)
                    order.append("second")
            t = self.start(second)
            time.sleep(0.3)
            order.append("first released")
        t.join(3)
        self.assertEqual(order, ["first released", "second"])

    def test_the_environment_key_is_ignored_on_macOS(self):
        os.environ["ELEVENLABS_API_KEY"] = "sk-from-env"
        self.addCleanup(os.environ.pop, "ELEVENLABS_API_KEY", None)
        if sys.platform == "darwin":
            self.assertNotEqual(hook.elevenlabs_key(), "sk-from-env")

    def test_non_ascii_text_survives_the_trip_to_the_worker(self):
        import subprocess
        out = subprocess.run([sys.executable, "-c",
                              "import sys; sys.stdin.reconfigure(encoding='utf-8'); print(len(sys.stdin.read()))"],
                             input="Привет, мир".encode("utf-8"), capture_output=True)
        self.assertEqual(out.stdout.strip(), b"11")

    def test_worker_is_started_detached_with_a_stdin_pipe(self):
        w = hook.spawn_detached([sys.executable, "-c", "import sys; sys.exit(0 if sys.stdin.read() == 'hi' else 1)"])
        w.stdin.write(b"hi")
        w.stdin.close()
        self.assertEqual(w.wait(5), 0)


class Volume(Base):
    def test_no_volume_file_is_full_volume(self):
        self.assertEqual(hook.volume(), 100)

    def test_the_volume_is_a_percent_kept_between_5_and_100(self):
        for text, want in [("60", 60), ("72.6\n", 73), ("0", 5), ("250", 100), ("loud", 100)]:
            self.write_volume(text)
            self.assertEqual(hook.volume(), want, text)

    def test_a_change_while_playing_reaches_the_player(self):
        import subprocess
        self.write_volume("80")
        applied = []
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.8)"])
        t = self.start(hook.follow_volume, p, applied.append)
        time.sleep(0.3)
        self.write_volume("30")
        t.join(3)
        self.assertEqual(applied, [30])

    def test_a_player_not_ready_yet_gets_the_change_on_the_next_try(self):
        import subprocess
        self.write_volume("80")
        tries = []

        def apply(v):
            tries.append(v)
            if len(tries) == 1:
                raise OSError("socket not open yet")
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.8)"])
        t = self.start(hook.follow_volume, p, apply)
        time.sleep(0.2)
        self.write_volume("40")
        t.join(3)
        self.assertEqual(tries[:2], [40, 40])


@unittest.skipUnless(sys.platform == "darwin", "macOS only")
class OnMac(Base):
    def test_audio_plays_through_the_player_that_follows_the_volume_file(self):
        cmd = REAL_PLAYER("/t/a.mp3")
        self.assertEqual(cmd[:4], ["/usr/bin/osascript", "-l", "JavaScript", "-e"])
        self.assertEqual(cmd[-2:], ["/t/a.mp3", hook.VOLUME_FILE])

    def test_the_player_plays_to_the_end_and_exits(self):
        import subprocess
        self.write_volume("5")
        wav = silent_wav(os.path.join(self.dir, "quiet.wav"), 0.4)
        started = time.time()
        done = subprocess.run(REAL_PLAYER(wav), capture_output=True, text=True, timeout=20)
        if "cannot play" in done.stderr:
            self.skipTest("no audio output on this machine")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertGreater(time.time() - started, 0.35)

    def test_the_mac_voice_speaks_at_the_volume(self):
        import wave
        from array import array
        peaks = {}
        for percent in ("10", "100"):
            self.write_volume(percent)
            out = os.path.join(self.dir, f"say-{percent}.wav")
            hook.run_player.__wrapped__(["/usr/bin/say", "-o", out, "--data-format=LEI16@22050", "-f", "-"], "hello there")
            with wave.open(out) as w:
                peaks[percent] = max(abs(x) for x in array("h", w.readframes(w.getnframes())))
        self.assertLess(peaks["10"], peaks["100"] / 4)


@unittest.skipUnless(hook.WINDOWS, "Windows only")
class OnWindows(Base):
    """Checked on a Windows machine or the Windows CI job, never on macOS."""

    def test_the_key_is_read_from_credential_manager(self):
        import subprocess
        subprocess.run(["cmdkey", "/generic:claude-voice-test", "/user:claude-voice", "/pass:s3cret-Key"],
                       check=True, capture_output=True)
        self.addCleanup(subprocess.run, ["cmdkey", "/delete:claude-voice-test"], capture_output=True)
        self.assertEqual(hook.windows_credential("claude-voice-test"), "s3cret-Key")

    def test_the_key_can_come_from_the_environment(self):
        os.environ["ELEVENLABS_API_KEY"] = " sk-from-env "
        self.addCleanup(os.environ.pop, "ELEVENLABS_API_KEY", None)
        self.assertEqual(hook.elevenlabs_key(), "sk-from-env")

    def test_a_missing_credential_is_an_empty_key(self):
        self.assertEqual(hook.windows_credential("claude-voice-no-such-entry"), "")

    def test_the_windows_voice_reads_utf8_from_stdin(self):
        import subprocess
        quiet = hook.SAPI_SCRIPT.replace("$s.Speak(", "$s.SetOutputToNull(); $s.Speak(").replace("VOLUME", "50")
        done = subprocess.run(hook.sapi_cmd(quiet), input="Привет, мир. Bonjour, où êtes-vous?".encode("utf-8"),
                              capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode(errors="replace"))

    def test_the_windows_voice_gets_the_volume(self):
        self.write_volume("35")
        self.assertIn("$s.Volume = 35;", REAL_SAY()[-1])

    def test_an_audio_file_plays_to_the_end_and_exits(self):
        import subprocess
        self.write_volume("5")
        wav = silent_wav(os.path.join(self.dir, "quiet.wav"), 0.4)
        done = subprocess.run([sys.executable, hook.__file__, "--play-file", wav], capture_output=True,
                              text=True, timeout=20, env={**os.environ, "USERPROFILE": self.dir})
        if "on open" in done.stderr:
            self.skipTest("no audio device on this machine: " + done.stderr.strip())
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_player_started_with_the_detached_flags_still_gets_its_stdin(self):
        w = hook.spawn_detached([sys.executable, "-c", "import sys; sys.exit(0 if sys.stdin.read() == 'hi' else 1)"])
        w.stdin.write(b"hi")
        w.stdin.close()
        self.assertEqual(w.wait(10), 0)


@unittest.skipUnless(hook.LINUX, "Linux only")
class OnLinux(Base):
    """The Linux player, voice, key and levels, found the way the hook finds them: on PATH.
    Checked in a Linux container or the Linux CI job, never on macOS."""

    def setUp(self):
        super().setUp()
        hook.player_cmd, hook.say_cmd = REAL_PLAYER, REAL_SAY
        self.bin = os.path.join(self.dir, "bin")
        os.makedirs(self.bin)
        self._path = os.environ["PATH"]
        os.environ["PATH"] = self.bin
        self.addCleanup(os.environ.__setitem__, "PATH", self._path)
        for k in ("ELEVENLABS_API_KEY", "XDG_CONFIG_HOME"):
            if k in os.environ:
                self.addCleanup(os.environ.__setitem__, k, os.environ.pop(k))
        hook.KEY_FILE = os.path.join(self.dir, "elevenlabs-key")

    def fake(self, name, script="exit 0"):
        path = os.path.join(self.bin, name)
        with open(path, "w") as f:
            f.write("#!/bin/sh\n" + script + "\n")
        os.chmod(path, 0o755)
        return path

    def test_mpv_is_preferred_and_plays_without_video_or_terminal(self):
        self.fake("mpg123")
        mpv = self.fake("mpv")
        self.write_volume("40")
        self.assertEqual(hook.player_cmd("/t/a.mp3"), [mpv, "--no-video", "--no-terminal", "--really-quiet",
                                                       "--keep-open=no", "--idle=no", "--loop-file=no",
                                                       f"--input-ipc-server={hook.mpv_socket()}", "--volume=40",
                                                       "/t/a.mp3"])

    def test_without_mpv_ffplay_plays_and_exits_at_the_end(self):
        self.fake("mpg123")
        ffplay = self.fake("ffplay")
        self.assertEqual(hook.player_cmd("/t/a.mp3"), [ffplay, "-nodisp", "-autoexit", "-loglevel", "quiet",
                                                       "-volume", "100", "/t/a.mp3"])

    def test_mpg123_scales_its_samples_by_the_volume(self):
        mpg123 = self.fake("mpg123")
        self.write_volume("50")
        self.assertEqual(hook.player_cmd("/t/a.mp3"), [mpg123, "-q", "-f", "16384", "/t/a.mp3"])

    def test_no_player_means_no_elevenlabs_request(self):
        import urllib.request
        sent = []
        old = urllib.request.urlopen
        urllib.request.urlopen = lambda *a, **k: sent.append(a) or (_ for _ in ()).throw(OSError("stub"))
        self.addCleanup(setattr, urllib.request, "urlopen", old)
        os.environ["ELEVENLABS_API_KEY"] = "sk-test"
        self.assertIsNone(REAL_AUDIO("hello"))
        self.assertEqual(sent, [], "fetched audio nothing can play")
        self.fake("mpg123")
        REAL_AUDIO("hello")
        self.assertEqual(len(sent), 1, "with a player the request should go out")

    def test_espeak_ng_reads_utf8_from_stdin(self):
        espeak = self.fake("espeak-ng")
        self.fake("espeak")
        self.write_volume("70")
        self.assertEqual(hook.say_cmd(), [espeak, "-b", "1", "--stdin", "-a", "70"])

    def test_no_voice_installed_plays_nothing_and_still_finishes(self):
        hook.elevenlabs_audio = lambda text: None
        hook.speak("hello", "/p/acme-shop")
        self.assertEqual(self.played, ["hello"])
        self.assertFalse(self.speaking_flag())
        self.assertFalse(self.playing())

    def test_the_key_comes_from_the_environment_first(self):
        os.environ["ELEVENLABS_API_KEY"] = " sk-env "
        self.fake("secret-tool", "echo sk-keyring")
        self.assertEqual(hook.elevenlabs_key(), "sk-env")

    def test_then_from_the_secret_service(self):
        self.fake("secret-tool", '[ "$*" = "lookup service elevenlabs" ] && echo sk-keyring')
        open(hook.KEY_FILE, "w").write("sk-file")
        self.assertEqual(hook.elevenlabs_key(), "sk-keyring")

    def test_then_from_the_key_file(self):
        self.fake("secret-tool", "exit 1")
        open(hook.KEY_FILE, "w").write("sk-file\n")
        self.assertEqual(hook.elevenlabs_key(), "sk-file")

    def test_no_key_anywhere_is_an_empty_key(self):
        self.assertEqual(hook.elevenlabs_key(), "")

    def test_desktop_sessions_are_looked_up_under_xdg_config_home(self):
        os.environ["XDG_CONFIG_HOME"] = "/x/config"
        self.assertEqual(REAL_DESKTOP_DIRS(), ["/x/config/Claude/claude-code-sessions"])


@unittest.skipUnless(hook.LINUX and REAL_SAY(), "needs Linux with espeak-ng or espeak")
class LinuxVoice(Base):
    def test_the_offline_voice_reads_utf8_from_stdin(self):
        import subprocess
        done = subprocess.run(REAL_SAY() + ["--stdout"], input="Привет, мир. Bonjour, où êtes-vous?".encode("utf-8"),
                              capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode(errors="replace"))
        self.assertEqual(done.stdout[:4], b"RIFF")


@unittest.skipUnless(hook.LINUX and hook.shutil.which("ffmpeg"), "needs Linux with ffmpeg")
class LinuxLevels(Base):
    def test_ffmpeg_turns_an_mp3_into_levels(self):
        import subprocess
        mp3 = os.path.join(self.dir, "tone.mp3")
        subprocess.run(["ffmpeg", "-v", "quiet", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", mp3], check=True)
        levels = REAL_LOUDNESS(mp3)
        self.assertGreater(len(levels), 20)
        self.assertGreater(max(levels), 0.5)
        self.assertFalse(os.path.exists(mp3 + ".wav"))

    def tone(self, seconds=1):
        import subprocess
        mp3 = os.path.join(self.dir, "tone.mp3")
        subprocess.run(["ffmpeg", "-v", "quiet", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", mp3],
                       check=True)
        return mp3

    def play_to_the_end(self, name, extra_args=(), env=None):
        """The real player with the hook's flags plays a one-second clip and exits on its own,
        even with a user config that would keep it open, which would hold the lock forever."""
        import subprocess
        cmd = [hook.shutil.which(name), *extra_args, *dict(hook.LINUX_PLAYERS)[name], self.tone()]
        started = time.time()
        done = subprocess.run(cmd, capture_output=True, timeout=20,
                              env={**os.environ, **(env or {})})
        self.assertEqual(done.returncode, 0, done.stderr.decode(errors="replace"))
        self.assertLess(time.time() - started, 15)

    @unittest.skipUnless(hook.shutil.which("mpv"), "needs mpv")
    def test_mpv_exits_at_the_end_despite_keep_open_in_the_users_config(self):
        conf = os.path.join(self.dir, "mpv")
        os.makedirs(conf)
        open(os.path.join(conf, "mpv.conf"), "w").write("keep-open=yes\nidle=yes\n")
        self.play_to_the_end("mpv", ["--ao=null"], {"MPV_HOME": conf})

    @unittest.skipUnless(hook.shutil.which("mpv"), "needs mpv")
    def test_mpv_changes_volume_while_it_plays(self):
        import socket
        self.write_volume("80")
        cmd = REAL_PLAYER(self.tone(seconds=4))
        cmd.insert(1, "--ao=null")
        sock = next(a.split("=", 1)[1] for a in cmd if a.startswith("--input-ipc-server="))
        t = self.start(hook.run_player.__wrapped__, cmd)

        def volume_now():
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(1)
                s.connect(sock)
                s.sendall(b'{"command": ["get_property", "volume"], "request_id": 1}\n')
                with s.makefile("rb") as lines:  # mpv's own events can arrive before the reply
                    return json.loads(next(l for l in lines if b"request_id" in l))["data"]
        self.assertTrue(self.wait_until(lambda: os.path.exists(sock)), "mpv opened no control socket")
        self.assertEqual(volume_now(), 80)
        self.write_volume("25")
        self.assertTrue(self.wait_until(lambda: volume_now() == 25), "the change did not reach mpv")
        hook.stop()
        t.join(5)
        self.assertFalse(os.path.exists(sock))

    @unittest.skipUnless(hook.shutil.which("ffplay"), "needs ffplay")
    def test_ffplay_exits_at_the_end(self):
        self.play_to_the_end("ffplay", env={"SDL_AUDIODRIVER": "dummy"})


class LocalVoice(Base):
    """A voice id starting with "local:" is spoken by the voice server on this machine.
    A fake server on a real local port stands in for the model."""

    def setUp(self):
        super().setUp()
        from http.server import BaseHTTPRequestHandler, HTTPServer
        test, self.requests = self, []

        class Fake(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.requests.append(body)
                self.send_response(200); self.end_headers(); self.wfile.write(b"mp3:" + body["text"].encode())

            def log_message(self, *a):
                pass
        self.server = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        hook.LOCAL_CONFIG = os.path.join(self.dir, "tts-local.json")
        with open(hook.LOCAL_CONFIG, "w") as f:
            json.dump({"port": self.server.server_address[1], "python": "/nonexistent/python"}, f)
        open(hook.VOICE_FILE, "w").write("local:myvoice")
        hook.player_cmd = lambda path: [sys.executable, "-c", "import time; time.sleep(0.05)"]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_a_short_reply_is_made_by_the_server_not_elevenlabs(self):
        hook.speak("Done. Tests pass.", "/p")
        self.assertEqual(self.requests, [{"voice": "local:myvoice", "text": "Done. Tests pass."}])
        self.assertEqual(self.fetches, [], "asked ElevenLabs for a local voice")
        self.assertEqual(self.played, [None], "fell back to the system voice")

    def test_a_long_reply_is_spoken_in_parts_and_kept_whole_for_replay(self):
        text = " ".join(f"Sentence {i} explains one more thing about the change." for i in range(30))
        hook.speak(text, "/p")
        parts = [r["text"] for r in self.requests]
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(t) <= hook.LOCAL_PART_CHARS for t in parts))
        self.assertEqual(" ".join(parts), text)
        self.assertEqual(len([n for n in os.listdir(os.path.join(hook.LAST_DIR, "history")) if n.endswith(".json")]), 1,
                         "listed twice in the history")
        self.assertEqual(open(os.path.join(hook.LAST_DIR, "last.mp3"), "rb").read(),
                         b"".join(b"mp3:" + t.encode() for t in parts))

    def test_muted_makes_no_request(self):
        open(hook.MUTE, "w").close()
        self.assertIsNone(hook.voice_audio("hello"))
        self.assertEqual(self.requests, [])

    def test_no_server_and_no_python_falls_back_to_the_system_voice(self):
        self.server.shutdown()
        self.server.server_close()
        hook.speak("hello", "/p")
        self.assertEqual(self.played, ["hello"])

    def test_not_set_up_falls_back_to_the_system_voice(self):
        os.remove(hook.LOCAL_CONFIG)
        hook.speak("hello", "/p")
        self.assertEqual(self.played, ["hello"])
        self.assertEqual(self.requests, [])

    def test_preview_says_it_runs_on_this_machine(self):
        self.assertIn("runs right here", hook.preview_line("local:myvoice"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
