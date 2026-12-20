# Selecting candidates

You are reading `transcript/packed.md`. Candidates can come from speech, from
the signals at the top of the file, or both.

## Signals (top of packed.md)

- **Chapters** — the author's own section breaks. A chapter start is often a
  clean clip start; a chapter is rarely a whole clip.
- **Most-replayed peaks** — YouTube's heatmap. Viewers rewatched these. A peak
  inside a candidate is strong evidence; a peak with nothing said around it is
  usually a visual moment, still worth a clip if the preview frames carry it.
- **Comment timestamps** — moments viewers bothered to link. Read the example
  comment: it often names *why* the moment landed ("2:43 when you finally get
  the joke").

Cite what you used in `signals`: `heatmap_peak`, `comments:<n>`, `chapter:<title>`, `hook`, `payoff`, `contrarian`, `number`, `story`.

## Criteria — every candidate meets all of these

- **Hook in 1–3 s.** A claim, a question, a number, a contrarian take, a cold
  open mid-thought, a direct "you". No warm-up, no "so, yeah", no "as I said".
  If the first line is preamble, move `in` past it.
- **Standalone.** Makes sense with zero context. No unresolved "he" / "that" /
  "this one" pointing at something outside the window.
- **Payoff.** Ends on a resolved thought, a punchline, a result. Not mid-argument.
- **Length.** 20–60 s target. Up to 90 s only for an unusually strong segment.
- **Tightening.** Use `cuts` to remove a false start or an aside if the meaning
  survives. Never more than two per clip; never cut a sentence's own setup.
- **Fidelity.** Out of context the clip must still represent the speaker
  fairly. A hedge cut off, a hypothetical that reads as a belief, an opponent's
  view that reads as the speaker's own — do not propose it, however watchable.
- **Variety.** Across the set, no two clips making the same point.

## Ranking

Hook strength first, then standalone-ness, then external signals (heatmap,
comments), then relevance to the user's `context`.

## Titles and post text

- `title`: on-screen, ≤ ~6 words, may paraphrase. It is burned in for the first
  2.6 s at the top of the frame.
- `hook`: the actual first spoken line, verbatim, so the user can judge the
  opening in the list.
- `post_caption`: 1–2 lines for the post. `hashtags`: 3–5, no `#`.

## Transcript caveats

YouTube auto-captions have no punctuation and mishear names. Sentence edges are
the pauses (`·0.6s·` gaps inside a line are shown in the review page; in
`packed.md` a line break is a pause ≥ 0.5 s). When the user gave names in
`context`, spell them correctly in `title` and `post_caption`; the captions
themselves are burned from the transcript as-is unless the user fixes a
word in the review page.
