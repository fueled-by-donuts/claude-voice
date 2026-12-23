#!/usr/bin/env python3
"""Local voice server for Claude Voice: keeps a text-to-speech model loaded and answers the hook.

The hook starts it on demand (speak-reply.py, voice ids starting with "local:") and it exits after
IDLE_S seconds without a request, so the model's memory is given back. It listens on 127.0.0.1 only.

    POST /speak  {"voice": "local:myvoice", "text": "..."}  ->  audio/mpeg
    GET  /health                                        ->  {"ok": true, "voices": [...]}

Config: ~/.claude/tts-local.json (path given as the only argument), for example
    {"python": "~/.local/share/claude-voice/venv/bin/python", "port": 47621, "idle_s": 1800,
     "voices": {"local:myvoice": {"model": "~/.local/share/claude-voice/models/myvoice",
                               "speaker": "myvoice", "language": "auto"}}}
A voice with "speaker" uses a fine-tuned (custom voice) model; one with "ref_audio" and "ref_text"
clones from that clip with a base model. Needs mlx-audio and lameenc in that Python (Apple Silicon).
"""
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

CONFIG = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/.claude/tts-local.json")
cfg = json.load(open(CONFIG, encoding="utf-8"))
PORT = int(cfg.get("port", 47621))
IDLE_S = float(cfg.get("idle_s", 1800))
VOICES = cfg.get("voices", {})
models = {}
last_used = time.time()


def model(voice):
    if voice not in models:
        from mlx_audio.tts.utils import load_model
        models[voice] = load_model(os.path.expanduser(VOICES[voice]["model"]))
    return models[voice]


def synth(voice, text):
    """MP3 bytes of the text in this voice."""
    import lameenc
    import numpy as np
    v, m = VOICES[voice], model(voice)
    cap = 120 + 2 * len(text)  # 12 frames a second: generous for the text, but a model that never ends stops
    if "speaker" in v:
        results = m.generate_custom_voice(text=text, speaker=v["speaker"],
                                          language=v.get("language", "auto"), max_tokens=cap)
    else:
        results = m.generate(text=text, ref_audio=os.path.expanduser(v["ref_audio"]),
                             ref_text=v["ref_text"], max_tokens=cap)
    results = list(results)
    audio = np.concatenate([np.array(r.audio, dtype=np.float32) for r in results])
    enc = lameenc.Encoder()
    enc.set_bit_rate(96)
    enc.set_in_sample_rate(results[0].sample_rate)
    enc.set_channels(1)
    enc.set_quality(2)
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    return bytes(enc.encode(pcm) + enc.flush())


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body, kind):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/health":
            return self.reply(404, b"{}", "application/json")
        self.reply(200, json.dumps({"ok": True, "voices": list(VOICES)}).encode(), "application/json")

    def do_POST(self):
        global last_used
        if self.path != "/speak":
            return self.reply(404, b"{}", "application/json")
        try:
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            voice, text = req["voice"], req["text"].strip()
            if voice not in VOICES or not text:
                return self.reply(400, b'{"error": "unknown voice or empty text"}', "application/json")
            audio = synth(voice, text)
        except Exception as e:  # report it to the hook, which falls back to the system voice
            return self.reply(500, json.dumps({"error": repr(e)}).encode(), "application/json")
        finally:
            last_used = time.time()
        self.reply(200, audio, "audio/mpeg")

    def log_message(self, *args):
        pass


def exit_when_idle():
    while True:
        time.sleep(30)
        if time.time() - last_used > IDLE_S:
            os._exit(0)


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", PORT), Handler)  # one request at a time: one model, one GPU
    for voice in VOICES:  # load and warm up before answering, so the first reply isn't the slow one
        synth(voice, "Hi.")
    threading.Thread(target=exit_when_idle, daemon=True).start()
    server.serve_forever()
