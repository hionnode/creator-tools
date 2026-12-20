# Writing test forms (bank_fill)

A **form** is one version of a test, for example one passage or one prompt. Every test has several forms of equal
difficulty, so a retake gets a new one and nothing is repeated from memory. The user is a software engineer in India.
They write about developer tools, infrastructure, AI and building in public, and they speak English at work.

## Rules for every form

- **Parallel difficulty.** A new form should be about as hard as the ones already in the bank: similar length, reading
  level and number of ideas. Vary the topic, not the difficulty.
- **Accurate.** Every technical claim must be correct, except the planted errors in W1, which must be clearly wrong
  to an engineer who reads carefully.
- **Neutral and self-contained.** No trick questions, no current events that will date quickly, no company or person
  names from real life.
- **Varied topics.** Networking, databases, caching, queues, auth, CI, observability, LLM tooling, mobile, frontend,
  data pipelines, on-call. Don't repeat a topic already in the bank.
- **Plain JSON.** Straight quotes are fine. Don't put markdown inside fields.

## Schema by test

**W1 · Tighten and fix**: a padded technical paragraph with exactly 4 planted errors.
```json
{"passage": "120–200 words: wordy (\"in order to\", \"due to the fact that\", hedges, repetition) but factual",
 "errors": [
   {"kind": "grammar", "wrong": "its important", "right": "it's important", "why": "its/it's"},
   {"kind": "grammar", "wrong": "The logs shows", "right": "The logs show", "why": "subject–verb agreement"},
   {"kind": "technical", "wrong": "an O(n) lookup", "right": "an O(1) lookup", "why": "hash-map lookups are O(1) on average"},
   {"kind": "technical", "wrong": "from 200 s to", "right": "from 200 ms to", "why": "a p95 of 200 s is implausible; units"}],
 "facts": ["4–8 short facts the cut version must keep, e.g. 'TTL is 60 seconds'"]}
```
Each `wrong` must appear exactly once in `passage`, character for character. `right` is the smallest fix. Neither
may contain the other.

**W2 · Explain to a beginner**
```json
{"concept": "backpressure", "reader": "a new product manager",
 "key_points": ["4–6 points a complete, correct explanation covers"],
 "terms": ["2–8 jargon words a beginner would need explained, e.g. 'queue', 'consumer'"]}
```

**W3 · Order and TL;DR**: a short engineering post split into 6 paragraphs, **given in the true order**. The page
shuffles them.
```json
{"title": "…", "paragraphs": ["6 paragraphs, each 25–100 words, in order: context → problem → cause → fix → result → lesson (or similar)"],
 "tldr_points": ["2–4 points a good 40-word TL;DR covers"]}
```
The order must be something a careful reader can work out. Use connectives and references back ("That fix…", "By
Tuesday…"), not arbitrary cues.

**W4 · Decision message**
```json
{"scenario": "50–170 words: a work situation with a deadline or constraint and two options, each option named in the text",
 "options": [{"name": "Postgres", "summary": "…"}, {"name": "DynamoDB", "summary": "…"}],
 "considerations": ["3–6 trade-offs or risks a strong answer names"]}
```
Both options must be reasonable choices, with no obvious right answer.

**W5 · Three hooks for X**
```json
{"topic": "why our deploys got slower after moving to monorepo", "fact": "one concrete, specific fact to build on"}
```

**S2 · Read aloud**: a technical paragraph to read aloud (it follows the fixed Rainbow Passage).
```json
{"paragraph": "80–120 words, readability grade 8–14, includes 3–5 multi-syllable technical terms (idempotent, Kubernetes, asynchronous)"}
```

**S3 · Stress the word**
```json
{"sentence": "I didn't say the build failed yesterday", "targets": [0, 5, 6]}
```
6–14 words. `targets` is 3 word indices (0-based, counted by splitting on spaces). Stressing each one should change
the meaning.

**S4 · Impromptu**
```json
{"prompt": "Tabs or spaces — and what does your answer say about how you work?"}
```
An opinion or a story prompt that anyone can answer for 60 seconds with no preparation.

**S5 · Explain a diagram**: a system diagram drawn from coordinates.
```json
{"title": "Cache-aside", "nodes": [{"id": "app", "label": "App", "sub": "GET /profile/42", "x": 10, "y": 40},
  {"id": "cache", "label": "Cache", "sub": "fast · small", "x": 45, "y": 20}, {"id": "db", "label": "Database", "sub": "slow · complete", "x": 80, "y": 60}],
 "edges": [{"from": "app", "to": "cache", "label": "1 · look here first"}, {"from": "app", "to": "db", "label": "2 · miss: ask the DB"}],
 "key_points": ["5–7 hidden points a complete explanation covers, including a failure case"]}
```
3–7 nodes. `x` and `y` are 0–100 and place the box centre. Keep boxes at least 25 apart horizontally, or 25
vertically, so they don't overlap.

**S6 · Reel pitch**
```json
{"prompt": "One thing every developer should know about DNS — hook us in 3 seconds"}
```

**S7 · Meeting update**
```json
{"scenario": "Your manager asks in stand-up: 'Why did the release slip to Thursday?' (Context: a flaky integration test blocked the pipeline for two days; you've quarantined it and the fix is in review.)"}
```
