# Selecting exchanges from a conversation

A podcast reel works when the viewer hears **two people** — a question that is itself interesting, an answer that
pays it off, and often the host's reaction as the button. A slice of one person's monologue from a podcast reads as a
lecture and wastes the format. Everything in `reel-cutter/references/selection.md` still holds (hook in 1–3 s,
standalone, payoff, fidelity, variety); this adds what is specific to a conversation.

## The shapes that work

| shape | turns | example |
|---|---|---|
| **Q → A** | host asks (≤ 8 s after trimming), guest answers to a resolved point | "Can you save over-proofed dough?" → "yes and no… you save the bread, not the loaf you planned." |
| **Q → A → reaction** | as above, ending on the host's one-line reaction or follow-up | "…so the starter in my fridge could be older than me?" → "Yes, mine is. My grandmother started it." |
| **claim → challenge → answer** | guest claims, host pushes back or asks "is that true?", guest lands it | "People say home ovens can't do this, is that true?" → "a home oven can, a cold tray can't" |
| **host's observation → guest's twist** | host states a common belief, guest explains why it is so | "professionals never seem to burn one" → "we burn plenty, we just don't put it on the counter" |
| **cold open → context** | guest's strongest line first, then the host's question that set it up | only when the answer line is a hook on its own |

## Rules

- **At least two speakers** in the kept ranges. A clip that is one voice throughout belongs to reel-cutter.
- **Trim the host, not the guest.** Hosts ramble into their questions ("so I was reading somewhere… I mean… correct me
  if I'm wrong…"). Start at the last sentence that *is* the question, or use a cut to keep its first clause and its
  question mark. Never cut inside the guest's reasoning in a way that changes what he said.
- **Start on a question or a claim, never on a backchannel** ("Yeah.", "Okay.", "Hmm.") or a restart ("So, so…").
- **End on a payoff line or a reaction**, not on the next question. A host's "Exactly." / "Oh God." / "Definitely." right
  after the payoff is a good last line; the next question is not.
- **Cuts do the tightening.** One cut to trim the question, one to jump from the claim to the punchline inside a long
  answer. The result must still read as a real exchange — each kept range starts and ends on line edges.
- **Length 30–75 s.** Conversations need more room than a narrated clip; 90 s only for an exchange with three strong
  turns. Under 20 s only for a perfect one-liner exchange.
- **Fidelity.** A guest's hedge ("some flours will work, some won't… and plenty of cheap ones are
  fine") stays in if cutting it would make the claim harsher than he made it. A host's leading question does
  not become the guest's opinion.
- **Variety.** Different questions, not five answers to the same one; mix one or two short exchanges with longer ones.

## Signals to cite

`exchange`, `question`, `reaction`, `pushback`, plus the usual `hook`, `payoff`, `contrarian`, `number`, `story`,
`teaser` (the creator reused the line in the video's own cold open — the strongest signal a podcast has when there
is no heatmap), `heatmap_peak`, `comments:<n>`.

## Titles and post text

- `title` is the question, in the viewer's words: "Can you save over-proofed dough?", "Why does day-old bread toast better?".
- `hook` is the verbatim first line *with who says it*: "Host: Can you save over-proofed dough?".
- `post_caption` names both people once ("@host asks baker X …") and ends on the answer's claim.
