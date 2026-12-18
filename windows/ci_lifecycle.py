"""Run the hook the way Claude Code does, from the entry install.ps1 wrote, and check it finished.

    python windows/ci_lifecycle.py        (HOME / USERPROFILE decides which ~/.claude is used)

Pipes a Stop payload into the command and args read back from settings.json, waits for the
hook process to exit (the detached worker must outlive it), then waits for the worker to
write the last reply and mark itself done. Plays sound if the machine has an audio device;
on a CI runner the voice may fail, and that must not stop the hook from finishing cleanly.
"""
import json
import os
import subprocess
import sys
import time

claude = os.path.expanduser("~/.claude")
with open(os.path.join(claude, "settings.json"), encoding="utf-8") as f:
    entry = json.load(f)["hooks"]["Stop"][0]["hooks"][0]
payload = {"last_assistant_message": "Hello from the lifecycle test. This is a short reply.",
           "cwd": os.path.join(os.path.expanduser("~"), "proj", "acme-shop")}
started = time.time()
done = subprocess.run([entry["command"], *entry["args"]], input=json.dumps(payload).encode("utf-8"),
                      capture_output=True, timeout=30)
print(f"hook exited {done.returncode} after {time.time() - started:.1f}s; stderr: {done.stderr.decode(errors='replace')!r}")
assert done.returncode == 0, "the hook failed"

origin, last = os.path.join(claude, "tts-origin.json"), os.path.join(claude, "tts-cache", "last.json")
for _ in range(240):
    try:
        info = json.load(open(origin, encoding="utf-8"))
        if os.path.exists(last) and info.get("speaking") is False:
            break
    except (OSError, ValueError):
        pass
    time.sleep(0.5)
else:
    sys.exit("the worker never finished: it was killed with the hook, or it hung")
assert info["project"] == "acme-shop", info
assert json.load(open(last, encoding="utf-8"))["text"].startswith("Hello from the lifecycle test"), "wrong text saved"
print("worker finished:", info)
