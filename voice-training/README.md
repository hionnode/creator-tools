# Voice training

Ten minutes a day to speak more clearly on recordings. It runs in a web page on your own computer.

| Time | Step |
|---|---|
| 1 min | Say one real thing, cold, with no notes |
| 2 min | Write six short lines: claim, proof, how it works, what breaks, the answer, the next step |
| 2 min | Say it twice more, seeing only one keyword per line |
| 3 min | Listen to the last take for one thing, and write down what you heard |
| 2 min | Practise one word or sentence you stumbled on |

Once a week you get a topic you haven't prepared, with no writing step. That shows whether the practice carries over.

The page never writes or suggests a word for you.

## Start

You need [uv](https://docs.astral.sh/uv/) and `ffmpeg` (`brew install ffmpeg` on a Mac). It has only been run on a Mac.

    ./coach today

The page opens at http://127.0.0.1:8777/. Allow the microphone.

Transcripts are optional. For pace and filler counts, run `cp .env.example .env` and put a
[Sarvam](https://www.sarvam.ai/) key after `SARVAM_API_KEY=`. Without a key you still get the recordings, their length
and pitch movement.

## The rules it keeps

- A take needs 15 seconds of speech to count.
- A session can't finish until you've played the last take to the end.
- A sentence you miss comes back next session. One you get right comes back after 1, 3 and 7 days, then goes away.
- Accent is never scored.
- There are no streaks and no points.

## Why these steps

The steps lean on published research, mostly on second-language speakers. Treat it as a good bet, not proof.

- Learners who told a story three times in a session, with a new story each session, paused less inside sentences. The
  gain was still there on new topics 28 days later
  ([Kakitani and Kormos, 2024](https://doi.org/10.1017/S0272263124000251)).
- Other studies disagree about whether that gain carries over to new topics. The weekly check lets you see for yourself.
- How a message is worded makes little difference to how persuasive it is
  ([O'Keefe and Hoeken, 2021](https://doi.org/10.3389/fpsyg.2021.664160)). So the six lines ask for a claim, proof and
  an answered objection, not for clever phrasing.

The exact order and minutes are a judgement. Nobody has tested this session as a whole.

If practice leaves you hoarse or sore, stop for the day. See a doctor if hoarseness lasts more than three weeks.

## The longer assessments

The same page has a speaking assessment (7 tests, about 11 minutes) and a writing one (6 tests, about 24 minutes).
These need [Claude Code](https://claude.com/claude-code) to write the tests and judge the answers, and the speaking one
needs the Sarvam key. Open Claude Code in this folder and say "open the coach". It follows
`.claude/skills/coach/SKILL.md`. It points at problems and explains them; it never rewrites your words.

Two speaking scores are always marked provisional. Fluency and vocal variety lean on estimated word times.

| command | what it does |
|---|---|
| `./coach today` | open the daily session |
| `./coach ui` | open the page and wait for a judging job (Claude Code runs this) |
| `./coach doctor` | check ffmpeg, the key, Python packages and the server |
| `./coach config get`, `./coach config set KEY VALUE` | settings: `vault_path`, `vault_include a,b,c`, `speech_language` (default `en-IN`) |
| `./coach db query "<sql>"` | read the database, read-only |

Writing test 6 turns one of your own markdown notes into a post. Set `COACH_VAULT=/path/to/notes` in `.env` first.

## What leaves your computer

- **Sarvam**, if you set a key: the audio of your takes and speaking tests.
- **Claude Code**, if you use the assessments or the separate practice recorder: your answers, transcripts and
  measurements.
- **Google Fonts**: the page loads its fonts from there.

Recordings, scores and settings stay in `data/`, which git ignores. Delete that folder to start over. The server listens
on 127.0.0.1 and refuses requests from other websites.

## Tests

    uv run python -m unittest discover -s tests -t .
