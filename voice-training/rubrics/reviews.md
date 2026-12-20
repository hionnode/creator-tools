# Practice reviews (review_take, review_doc)

Both kinds of review **point and explain. They never rewrite.** The user is practising, so the fix has to come from
them. The validator rejects rewrite fields, and notes that quote new wording of more than 8 words.

## review_take: one practice recording

Envelope:
```json
{"summary": "one line",
 "notes": [
   {"t": 14.2, "kind": "fix",  "quote": "exact words from the transcript", "note": "what happened, with the measured number, and what to try"},
   {"t": 27.0, "kind": "fix",  "quote": "…", "note": "…"},
   {"t": 2.1,  "kind": "keep", "quote": "…", "note": "what worked, so they keep doing it"}],
 "drills": [{"text": "one drill for tomorrow", "minutes": 2}]}
```

- Exactly 3 notes, and at least one must be `keep`. `t` is the start of the run where the moment happens, taken
  from the pack.
- Tie each note to a measurement: a pace spike, a filler cluster, a flat pitch, a mid-clause pause, or a trailing
  ending.
- Compare with the user's earlier takes (the trend in the pack), never with other people. Accent is never a note.
- If they were reading a script, notice where they left it, but don't mark a paraphrase as an error. Spoken
  wording can loosen.
- 1–3 drills of 1–5 minutes each.

## review_doc: a draft in the writing helper

Modes:
- **technical**: Google's technical writing and developer style guidance. Examples: define acronyms on first use;
  active voice; put the condition before the instruction; one idea per sentence; code font for code; present
  tense; second person for instructions; state what the reader needs before they need it; lists for steps; don't
  bury the lede.
- **correctness**: grammar and usage slips the deterministic checks missed. Indian English is a `note` about the
  audience, not a `violation`.
- **clarity**: sentences a reader has to reread, ambiguous "it"/"this", buried points, and paragraphs doing two
  jobs.

Envelope:
```json
{"summary": "one line: the most important thing about this draft",
 "flags": [{"quote": "exact span from the text", "rule": "Define acronyms on first use", "severity": "violation", "note": "why it matters to a reader, and a question that leads them to the fix"}]}
```

- At most 12 flags. `quote` must appear verbatim, character for character. Keep it short: the smallest span that
  shows the problem.
- `severity`: `violation` is a clear break, `nit` is style, `note` is about the audience.
- Don't repeat what the pack lists as already flagged.
- `note`: at most 60 words, and no replacement text. Describe the fix and don't write it: "split where you'd
  pause", not a rewritten sentence.
