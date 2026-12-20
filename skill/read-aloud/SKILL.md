---
name: read-aloud
description: Read any text out loud to the user through Claude Voice, in full, shown in the island or pill as requested by this session. Use when the user asks to be read to or talked to ("read me this", "tell me a story", "say it out loud", "talk me through it"), or asks to hear a document, an answer or a story instead of reading it. Replies are already spoken after each turn; this is for longer or extra text.
---

# read-aloud

Leaves the text playing on the user's computer (Mac, Windows or Linux), read to the end, with a title they can see.

Run, with the exact text to speak on stdin and a short title:

```sh
python3 ~/.claude/hooks/speak-reply.py --say "Bedtime story" <<'TEXT'
Once upon a time...
TEXT
```

- On Windows (PowerShell) pipe the text in instead:

  ```powershell
  @'
  Once upon a time...
  '@ | python "$env:USERPROFILE\.claude\hooks\speak-reply.py" --say "Bedtime story"
  ```

- It returns at once and plays in the background. Don't wait on it.
- Write for the ear: plain sentences, no Markdown, tables, code or URLs (they are stripped or read badly).
- Any length works. Long text is read in parts; the user's Stop button ends it.
- Exit code 1 with "muted" means nothing will play: tell the user Claude Voice is muted and how to unmute (the mute button on the island, or delete `~/.claude/tts-off`). Don't unmute it yourself.
- Your normal reply after this is spoken too, after the reading. Keep it to one short line, or the user hears two things.
