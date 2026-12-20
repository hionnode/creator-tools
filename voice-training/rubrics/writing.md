# Writing assessment rubric (judge_writing)

Judge **this attempt on its own evidence**. The page shows the user their profile: 8 skills, a level for each,
quotes from their writing, and a two-week plan for the two weakest skills. They wrote everything themselves, and
paste was off.

## Ground rules

1. **Evidence first.** Every level needs 1–3 quotes, copied character for character from what the user wrote for the
   named test. For W1, a lost fact may be quoted from the original passage. The validator rejects any quote it can't
   find.
2. **Checklists over impressions.** Score against the answer key (facts, key points, considerations) and the
   measurements. Don't reward length or polish for its own sake.
3. **Bias guard.** Do not prefer prose that sounds like an AI model. Short, plain, specific, even blunt sentences
   are good writing. Words typical of AI writing (`ai_words` in the measurements) count against Voice. Never
   compare the user with a "model answer" you imagine.
4. **Indian English is not an error.** "Prepone" and "do the needful" are notes about audience, never Mechanics.
5. **Readability grade is a flag, not a score.** Use sentences and evidence to set Clarity. The grade alone doesn't
   decide it.
6. **Say what works.** Each note says what is fine as well as what isn't.
7. **Three judge passes for judgement-heavy skills.** Reasoning, Audience, Voice and Structure (the TL;DR part)
   depend on judgement. Judge them 3 times independently (see SKILL.md). Record `spread` as the three levels and
   set `level` to their median.

## Levels (1–4)

| level | meaning |
|---|---|
| 4 | Strong. A reader would not notice a problem. |
| 3 | Solid, with one clear, fixable habit. |
| 2 | A habit that costs readers. It shows up in more than one test. |
| 1 | Gets in the way of being understood, or the test was mostly not done. |

## The eight skills

**Clarity** (W2, W4, and sentence measurements everywhere). A 4 means one idea per sentence, average 15–20
words, nothing to reread. A 2 means long, multi-idea sentences in more than one test, or the reader has to guess
what "it" refers to.

**Concision** (W1 `cut_pct` and facts, W5, W6). Target: cut 35% or more on W1 with every fact kept.
- 4: 35% or more cut, all facts kept, no padding left.
- 3: 25–35% cut, or 1 fact lost.
- 2: under 25% cut, or 2 or more facts lost, or padding ("in order to", hedges) left in.
- 1: barely cut.

A big cut that loses facts is not concision.

**Structure** (W3 `tau`, TL;DR, W4 `bluf`). A 4 means tau 0.8 or higher, a TL;DR that covers the `tldr_points`,
and a W4 recommendation in the first two sentences. A 2 means tau under 0.5, or a TL;DR that restates the context
without the result.

**Audience** (W2 terms and key points, W4). For a beginner, the target is 0 unexplained terms. A 4 means terms are
explained where they first appear, there's a concrete example, and the tone fits the reader. A 2 means 2 or more
terms used cold, or the explanation assumes what the reader doesn't know.

**Precision** (W1 technical fixes, W2 key points, W6 claims). A 4 means every planted technical error was fixed,
nothing false was simplified in, and W6 claims nothing the note doesn't say. A 2 means a technical error missed or
introduced, or an unsupported claim.

**Reasoning** (W4, against `considerations`). A 4 gives a clear pick, reasons, a named trade-off, a named risk, and
an ask. A 2 is a pick with no trade-off, or it gives both sides with no pick.

**Voice** (W6 `style` distance and `ai_words`, W5 hooks). Measured against the user's own earlier writing. There is
no outside standard.
- 4: specific lived detail, their own opinion, no generic advice, no AI-typical words.
- 2: generic, could be anyone, stock phrases, or clichéd hooks (see `cliches`).

When `style.provisional` is true (under about 1,000 words of baseline), set `"provisional": true` on Voice and say
so in `band`. A provisional skill can't be a focus.

**Mechanics** (W1 grammar fixes, `new_issues`, slips everywhere). A 4 means slips are rare, both grammar plants
were fixed, and no new errors. A 2 means recurring errors that a reader notices.

## value and band

- `value` is one short measured fact (at most 40 characters): `"cut 31%, lost 1 fact"`, `"tau 0.73"`,
  `"2 terms unexplained"`.
- `band` says what good looks like (at most 60 characters): `"aim: cut ≥35%, keep every fact"`.

## Focus and roadmap

- `focus`: the 2 weakest skills that aren't provisional. On a tie, pick the one that costs readers more.
- `roadmap.days`: 14 days of 5–10 minutes each. Alternate the two focus skills, and include 2 `"light"` days (rest,
  or a mini re-check). Each day has a `title` of at most 60 characters and 1–3 `steps` ({text, minutes}), totalling
  15 minutes or less.
- Steps are exercises, never rewrites. Where possible they use the user's own material: their vault notes, their
  Slack messages, their drafts. For example: "Cut one paragraph of your tunnel note by 30% and tick off each fact
  you keep." Draw on this library:
  - **Clarity:** split one long sentence from yesterday's messages; rewrite one paragraph in the active voice.
  - **Concision:** cut 30% and keep every fact; a hedge hunt ("basically", "just", "I think").
  - **Structure:** a one-line thesis plus 3 bullets before drafting; reverse-outline a good engineering post; a
    TL;DR for one long article.
  - **Audience:** explain one concept at two levels (a new grad and a VP); circle every term, then explain it or
    drop it.
  - **Precision:** give the unit and scope of every number; replace "fast" or "scalable" with a measured claim.
  - **Reasoning:** one bottom-line-first decision message with a named trade-off; steelman the option you
    rejected.
  - **Voice:** one sentence only you could have written, about a specific incident; strike any phrase you'd never
    say out loud.
  - **Mechanics:** keep a personal error log; a 5-item drill on your top recurring error.
- `roadmap.why`: why these two, citing the evidence.
- `roadmap.not_the_goal`: the trap to avoid, e.g. "shorter at any cost".
- `roadmap.next`: up to 2 skills to work on after this plan.

## Envelope

```json
{"headline": "One plain sentence: the strongest thing and the main habit",
 "dimensions": {
   "clarity":   {"level": 3, "value": "17 words/sentence", "band": "plain-language band 15–20",
                 "evidence": [{"test": "W4", "quote": "exact words", "note": "why it matters"}]},
   "voice":     {"level": 3, "spread": [3, 3, 2], "provisional": true, "value": "…", "band": "provisional · 640/1,000 words", "evidence": [ … ]},
   "…": "all 8: clarity concision structure audience precision reasoning voice mechanics"},
 "focus": ["concision", "audience"],
 "roadmap": {"why": "…", "not_the_goal": "…", "next": ["clarity"],
             "days": [{"focus": "concision", "title": "Cut 30%, keep every fact",
                       "steps": [{"text": "…", "minutes": 6}, {"text": "…", "minutes": 3}]}, "… 14 days"]}}
```
