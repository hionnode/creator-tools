# Story step: find the message before any frame

This step runs before the plan, for any video that **explains** something: an article, a report, a topic, a section of the product. Ideas seen in HyperFrames faceless-explainer and hyperframes-creative @7880d41 (story design, story spine); restated in our words.

**The writer writes.** This step organises the owner's material and the source. It never drafts voice-over.
- When the owner supplies the words (a script, or quotes they chose), the story step arranges them.
- When the source is quoted verbatim (the owner decides), every spoken line is an exact substring of the source, checked by script.
- A thesis line written by the assistant is shown on screen at most. It is marked as the assistant's, and the owner may change or drop it.

## 1. Six answers, in `research/<id>.md` or the plan
- **Audience:** who watches, and what they already know.
- **Gap:** what they get wrong or don't know.
- **Thesis:** one sentence the video proves. It lands by the **second beat**.
- **Spine:** 3–6 ideas in order, each one needed for the thesis. The delete test: drop an idea, and if the thesis still stands, it goes.
- **Evidence:** each spine idea's source line or claim, by ledger id.
- **Landing:** what the viewer should do or remember at the end.

The most common failure is **retelling the source in its own order**. Choose the order the thesis needs.

## 2. One named structure (never mixed)
| structure | shape | use for |
|---|---|---|
| story-explainer | setup → tension → turn → resolution → lesson | a case, an incident, an investigation |
| concept | what it is → why it matters → how it works → where it breaks | an idea or mechanism |
| how-to | goal → steps (one per frame) → result | a procedure, a product flow |
| listicle | promise → items in rising order → the one to remember | parallel examples |

## 3. The proposal table (the plan the owner approves)
Open with one line: **"This video tells <audience> that <thesis>."** Then one row per frame:

| frame | beat | on screen | why (which spine idea) | source line / claim |
|---|---|---|---|---|

- A frame whose *why* doesn't trace to the thesis is cut.
- **Every visual names its source.** A quote's paragraph, a ledger row (C1…), or "owner: …".
- An on-screen fact without a ledger row is a P0 at the critic.
- Reconstructions of real pages (a web page, a document) are labelled "illustrative reconstruction" and carry no real logos.

## 4. Pacing defaults (to argue with, not obey)
- **One idea per frame.** Reveal each piece when the voice mentions it, not all at once in the first quarter.
- **Text on screen is not the narration repeated.** The exception is a quoted source shown as evidence: show the document, sweep the highlighter over the spoken words, and set `"captions": false` on that scene so nothing double-prints.
- **Length:** what the spine needs. For a quoted-article test, 1:30–2:30.

## 5. Gates
Stop and get the owner's approval after each of these:
- research and claims;
- story and proposal table;
- screens;
- voice;
- build;
- draft + qc;
- critic;
- final.

Nothing moves past a gate until the owner approves it. Rendering is always gated.
