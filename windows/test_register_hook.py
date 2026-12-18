"""Tests for register_hook.py. Run: python windows/test_register_hook.py"""
import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("reg", os.path.join(HERE, "register_hook.py"))
reg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reg)

PY, HOOK = r"C:\Python312\python.exe", r"C:\Users\jp\.claude\hooks\speak-reply.py"


class Register(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "settings.json")

    def load(self):
        return json.load(open(self.path, encoding="utf-8"))

    def test_creates_the_file_with_an_exec_form_hook_using_forward_slashes(self):
        reg.install(self.path, PY, HOOK)
        hook = self.load()["hooks"]["Stop"][0]["hooks"][0]
        self.assertEqual(hook["command"], "C:/Python312/python.exe")
        self.assertEqual(hook["args"], ["C:/Users/jp/.claude/hooks/speak-reply.py"])

    def test_running_twice_leaves_one_entry(self):
        reg.install(self.path, PY, HOOK)
        reg.install(self.path, PY, HOOK)
        self.assertEqual(len(self.load()["hooks"]["Stop"]), 1)

    def test_a_moved_python_updates_the_entry_instead_of_adding_one(self):
        reg.install(self.path, PY, HOOK)
        reg.install(self.path, r"D:\py\python.exe", HOOK)
        stop = self.load()["hooks"]["Stop"]
        self.assertEqual(len(stop), 1)
        self.assertEqual(stop[0]["hooks"][0]["command"], "D:/py/python.exe")

    def test_other_hooks_and_settings_survive_install_and_uninstall(self):
        other = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "notify.sh"}]}],
                           "PreToolUse": [{"hooks": []}]}, "model": "opus"}
        json.dump(other, open(self.path, "w", encoding="utf-8"))
        reg.install(self.path, PY, HOOK)
        self.assertTrue(os.path.exists(self.path + ".bak-claude-voice"))
        reg.uninstall(self.path)
        self.assertEqual(self.load(), {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "notify.sh"}]}],
                                                 "PreToolUse": [{"hooks": []}]}, "model": "opus"})

    def test_it_also_removes_the_mac_style_shell_entry(self):
        json.dump({"hooks": {"Stop": [{"hooks": [{"type": "command",
                   "command": "python3 ~/.claude/hooks/speak-reply.py"}]}]}}, open(self.path, "w"))
        reg.uninstall(self.path)
        self.assertEqual(self.load()["hooks"]["Stop"], [])

    def test_uninstall_without_a_file_does_nothing(self):
        reg.uninstall(self.path)
        self.assertFalse(os.path.exists(self.path))


if __name__ == "__main__":
    unittest.main(verbosity=2)
