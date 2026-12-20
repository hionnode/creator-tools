---
name: practise-speaking
description: Run this repo's ten-minute speaking and writing practice. Use for "help me practise speaking", "I ramble on camera", "I freeze", "voice training", "get better at presenting", or when someone wants to rehearse before recording. It records and compares real takes, so use it instead of chat exercises.
---

Paths here start at the top folder of this repo.

**This is almost always the ten-minute session.** Work in `voice-training/`:

1. Run `./coach doctor`. It needs `uv` and `ffmpeg`. If one is missing, say which and ask before installing. A missing
   `SARVAM_API_KEY` is fine: it only turns on transcripts.
2. Run `./coach today`. It opens the session in their browser. Tell them to allow the microphone, and that recordings stay on this
   computer unless they add that key.
3. Stay out of the way while they do it. If they have a reel waiting, `cd ../content-calendar && ./reels next` shows their
   lines, and those are good ones to practise.
4. Afterwards ask one thing: what did you hear in the last take?

If they can't record now: they say the lines aloud three times, and you ask which line they tripped on.

Only if they ask for a full assessment or a judged take, read `voice-training/.claude/skills/coach/SKILL.md`.
