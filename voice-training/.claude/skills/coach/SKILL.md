---
name: coach
description: Run the personal speaking and writing coach — open the coach page, and do the judgement jobs it queues (write test forms, judge a writing or speaking assessment, review a practice take or a draft). Use when the user says "open the coach", "start the coach", "help me practise speaking", "judge my assessment", "review my take/draft", "fill the test bank", or when `./coach ui` prints a jobs line.
---

# Coach: the speaking and writing coach

The server (`./coach serve`, started by `./coach ui`) keeps everything in `data/studio.db`, serves the page at
http://127.0.0.1:8777/ and does the mechanical work: Sarvam transcription and the audio and text measurements.
**You do the judgement.** The CLI packs the inputs, and `save` validates what you write. Nothing is stored unless
`save` accepts it.

```
./coach ui  ─▶ {"event":"jobs","jobs":[…]} ─▶ ./coach pack <id> ─▶ (you judge) ─▶ ./coach save <id> --file f.json ─▶ ./coach ui again
```

## Daily practice

For "help me practise", "I ramble" or "I freeze", run `./coach today`. It opens the ten-minute session, which needs no judging
and no key. Stay out of the way until they finish. Everything below is for the longer assessments and reviews.

## The loop

1. Run `./coach ui` **in the background, always**. It starts the server if needed, opens the page the first time,
   and blocks until an agent job is waiting. Then it prints one JSON line and exits.
2. For each job in the line, run `./coach pack <id>`. This claims the job and prints what you need.
3. Judge by the rubric at the end of the pack. Write the envelope to a scratch file, then run
   `./coach save <id> --file <path> --model <your model id>`.
4. `save` prints `{"ok": false, "errors": [...]}` if the envelope is rejected. Fix it and save again. Don't loosen a
   quote: find the real line. If a job truly can't be done, run `./coach jobs fail <id> --error "<why>"`.
5. Relaunch `./coach ui` in the background, and tell the user in one line what you did, e.g. "Your writing
   profile is ready: concision and audience are the focus."

## Job kinds

- **bank_fill** `{test, count}`: write `count` new forms for one test. The pack lists the topics already used and
  the schema (`rubrics/bank.md`). For several bank_fill jobs at once, give each to its own general-purpose
  subagent (at most 4 at a time), each running pack → write → save.
- **judge_writing / judge_speaking** `{attempt}`: build the whole profile and roadmap (`rubrics/writing.md`,
  `rubrics/speaking.md`).
  - **Three passes for the judgement-heavy skills.** Spawn 3 general-purpose subagents in parallel. Give each the
    pack path and this instruction: "Independently score only these skills 1–4 by the rubric: <list>. Reply with
    JSON {skill: level}." Use their three levels as `spread`, and set `level` to the median. Do the measured skills
    and the evidence yourself.
  - Pipe the pack to a file (`./coach pack <id> > /tmp/pack.md`) so the subagents can read it.
- **review_take** `{take}`: 3 notes (at least one `keep`) and 1–3 drills (`rubrics/reviews.md`).
- **review_doc** `{review}`: up to 12 flags in the requested mode. Flag and explain. Never rewrite.

## Rules

- **Never write the user's words for them.** Reviews and roadmaps point at problems and explain. The validator
  enforces this.
- **Clarity, never accent.** Hindi and code-switching are fine.
- **Quotes are exact.** Copy them from the pack, character for character.
- Keys: `SARVAM_API_KEY` lives in `.env`. Print whether it is present, never its value.
- Read the DB with `./coach db query "<sql>"` (read-only). Run `./coach doctor` as a preflight.
- Settings: `./coach config set vault_path <dir>` and `./coach config set vault_include a,b,c` choose the vault
  folders W6 draws from.
