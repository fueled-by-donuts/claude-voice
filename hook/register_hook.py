"""Add or remove Claude Voice's Stop hook in a Claude Code settings.json.

    python register_hook.py install   SETTINGS PYTHON HOOK
    python register_hook.py uninstall SETTINGS

The hook is written in exec form (command + args, no shell), so the same entry works whether
Claude Code runs hooks through Git Bash or PowerShell, and paths need no quoting.
install keeps a backup next to the file and any hooks that are already there; both are safe to repeat.
"""
import json
import os
import shutil
import sys


def ours(hook):
    return "speak-reply.py" in hook.get("command", "") or any("speak-reply.py" in a for a in hook.get("args", []))


def install(path, python, hook):
    settings = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            settings = json.load(f)
        shutil.copy(path, path + ".bak-claude-voice")
    stop = settings.setdefault("hooks", {}).setdefault("Stop", [])
    entry = {"type": "command", "command": python.replace("\\", "/"),
             "args": [hook.replace("\\", "/")], "timeout": 10}
    for group in stop:  # replace our entry in place, so a moved Python or hook is repaired
        for i, h in enumerate(group.get("hooks", [])):
            if ours(h):
                group["hooks"][i] = entry
                break
        else:
            continue
        break
    else:
        stop.append({"hooks": [entry]})
    write(path, settings)
    print("Stop hook registered in " + path)


def uninstall(path):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        settings = json.load(f)
    stop = settings.get("hooks", {}).get("Stop", [])
    for group in stop:
        group["hooks"] = [h for h in group.get("hooks", []) if not ours(h)]
    if "Stop" in settings.get("hooks", {}):
        settings["hooks"]["Stop"] = [g for g in stop if g["hooks"]]
    write(path, settings)


def write(path, settings):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)
        f.write("\n")
    os.replace(path + ".tmp", path)


if __name__ == "__main__":
    mode, args = sys.argv[1], sys.argv[2:]
    if mode == "install" and len(args) == 3:
        install(*args)
    elif mode == "uninstall" and len(args) == 1:
        uninstall(*args)
    else:
        sys.exit(__doc__)
