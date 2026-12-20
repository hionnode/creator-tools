# Speaking assessment rubric (judge_speaking)

Judge **this attempt on its own evidence**. The user recorded 7 tests with no live feedback. Each transcript comes
from Sarvam in verbatim mode, so fillers are kept. Word times are *estimated* by spreading each chunk's words over
the speech runs found in the audio. Runs, pauses, pitch and loudness are *measured*.

## Ground rules

1. **Clarity, never accent.** Never score how Indian, or how native, the user sounds. Speech-recognition errors on
   an Indian accent are not the user's fault. Use `wer` only against the user's own earlier attempts. On a first
   attempt it is a baseline, capped at level 3 unless it is very low (under 5%).
2. **Hindi is fine.** Hindi words are never a clarity problem. `matlab`, `na` and `toh` are counted separately
   (`hindi_fillers_per_100`). Mention them, but don't let them drag Filler control down alone.
3. **Evidence.** Every level needs 1–3 quotes, copied exactly from that test's transcript. A quote shows where it
   happened: the note carries the measured number.
4. **Noise.** A single recording is noisy. Name numbers as ranges ("about 165 wpm"), and say "baseline" on a first
   attempt. Compare a test only with the same test in an earlier attempt.
5. **Say what works.** At least one skill should be recognised as a strength, if the evidence supports it.
6. **Three judge passes** for Structure and Explaining (see SKILL.md): record `spread` and use the median.

## Levels (1–4)

| level | meaning |
|---|---|
| 4 | Strong. A viewer would not notice a problem. |
| 3 | Solid, with one clear habit. |
| 2 | A habit a viewer notices, in more than one test. |
| 1 | Gets in the way of being understood, or the test was mostly not done. |

## The eight skills and their bands

**Pace** (`wpm` on S4, S5, S7; the `pace_timeline` spikes). Bands: explainers 130–160 wpm, reels 150–180, meetings
140–170. NCVS recommends 125–150 for comprehension, and narration runs 150–160.
- 4: in band, and slows on key lines.
- 3: 10–15% outside the band, or spikes on technical terms.
- 2: consistently rushed (over 185) or dragging (under 115).

**Fluency** (`mean_run_words`, `long_pauses`, and restarts you can see in the transcript). Always `provisional: true`:
where a pause falls in a sentence can't be read from estimated word times, so don't claim it. There's no population
norm for run length, so track it against the user's own baseline.
- 4: few restarts and few long pauses.
- 2: frequent restarts or long pauses.

**Filler control** (`fillers_per_100` on S4, S5, S6, S7). Spontaneous speech runs about 2–6 fillers per 100 words.
Aim for 2 or fewer on camera. Zero is not the goal.
- 4: 2 or fewer.
- 3: 2–4.
- 2: 4–7.
- 1: over 7.

**Vocal variety** (`f0_sd_st`, `pvq`, `range_used` against the S1 range). Always `provisional: true`. Whether S3's
stressed word landed needs a listener; don't score it.
- 4: lively pitch movement.
- 2: narrow range (`range_used` about 0.3 or less).

Pitch values are measured against the user's own S1 range, not against anyone else.

**Projection** (`db_vs_s1`, `end_drop_db`: how much quieter the last 0.3 s of a run is than the run).
- 4: steady, with endings that hold.
- 2: trailing off (`end_drop_db` 6 or more) in more than one test.

**Clarity** (S2 `wer`: part 0 is the Rainbow Passage, part 1 is the technical paragraph; also mis-heard technical
terms). This is a baseline on a first attempt. Name the specific words that were mis-heard, and never the accent.

**Structure** (S4, S7, and S5's order).
- 4: a clear point up front (point, reason, example, point on S4; bottom line first on S7).
- 2: the point arrives late or never.

**Explaining on camera** (S5 against the form's `key_points`, S6's hook).
- 4: covers 6 or more of 7 key points, including the failure case, with an analogy or example that lands, and a
  hook in the first 3 seconds on S6.
- 2: misses 3 or more key points, or uses jargon without explaining it.

Gaze is not measured in this version. Don't claim anything about eye contact.

## value and band

- `value` is one short measured fact (at most 40 characters): `"168 wpm explaining"`, `"4.2 per 100 words"`,
  `"2.7 st pitch movement"`.
- `band` is the target (at most 60 characters): `"explainers 130–160 wpm"`, `"on camera ≤2 per 100"`.

## Focus and roadmap

- `focus`: the 2 weakest skills that aren't provisional.
- `roadmap` has **no `days`** for speaking. Practice is the daily session (`session.py`): speak cold, write six lines,
  speak twice from keywords, listen back, practise one word or sentence.
- `roadmap.why`, `roadmap.not_the_goal` (e.g. "zero fillers" or "faster is better"), and `roadmap.next`.

## Envelope

Same shape as the writing envelope (see `writing.md`), with these 8 dimensions: `pace fluency fillers variety
projection clarity structure explaining`.
