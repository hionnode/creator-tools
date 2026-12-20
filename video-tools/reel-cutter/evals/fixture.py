"""Build the eval fixture: one invented talk on an invented channel, plus golden files derived from the same words.

    python3 evals/fixture.py            # (re)writes evals/fixtures/, which git ignores

Everything here is made up: the speaker, the story, the comments, the numbers and the ids. Nothing comes from a real
video. The goldens take their timestamps from the generated words, so changing the talk does not break them.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
VID = "evalvideo00"                     # 11 characters like a real id, and not one
CHANNEL = "UCevalevalevalevalevaleva"[:24]
TITLE = "The notebook that stopped my chairs from breaking"

# One line = one breath. A blank string is a longer pause; "# x" starts a chapter.
TALK = """# The chair that fell apart
the first chair I ever sold fell apart at a birthday party
the man sitting on it was the one who had paid for it
he stood up very slowly with a piece of cake in one hand
and he said I think this is yours
and he gave me the leg

I drove home with that leg on the seat next to me
and I did what most people do when something breaks
I told myself it was bad luck
the wood was damp and the floor was uneven and he leaned back
every part of that story was true and none of it was useful

three weeks later the second chair broke
same leg same corner same clean snap right at the joint
and this time I could not blame the floor
because the second chair was in my own kitchen

# The notebook
so I bought a notebook for two dollars
and I wrote one line at the top of the first page
what broke and what did I believe just before it broke
that second half is the part that matters
anybody can write down what broke
the leg broke that is not a lesson that is a photograph
what I believed was that glue gets stronger if you wait longer before you clamp it
and that is exactly backwards
the glue I was using starts to skin over in about five minutes
I was answering my phone for ten

so here is the rule I have used ever since
write down the belief and not the accident
an accident happens once
a belief will happen to you every single day until you catch it

by the end of that year I had forty one lines in the notebook
and I sorted them on the kitchen table with a pair of scissors
I was sure the biggest pile would be bad wood
bad wood was three lines out of forty one
twenty six of them were the same mistake wearing different clothes
I had started the next step before I had checked the last one
twenty six out of forty one
I did not have forty one problems I had one problem and a very good disguise

# Checking before gluing
so let me show you what I changed because it is almost embarrassing
before I open the glue I put the whole chair together dry
no glue no clamps just the parts pushed together by hand
and then I sit on it
it takes four minutes
and if it creaks I have learned something for free

the first month I did that I caught nine bad joints
nine chairs that would have gone to nine kitchens
and I want to be honest about this
it did not make me a better woodworker
I cut just as many bad joints as I did before
I only stopped gluing them shut

people ask me if this slows me down
and of course it does it costs me four minutes a chair
a chair that comes back costs me a day and it costs me the customer
I have done that sum on the back of a receipt and it is not close

# Outside the workshop
my sister runs a small bakery and she thought this was very funny
she said you have invented tasting the soup
and then she went quiet and she bought a notebook
her first line was the oven says two hundred so it is two hundred
it was one hundred and seventy
she had been adjusting her recipes for six years to fit a broken dial

that is what a wrong belief does
it does not sit there being wrong
it makes you build other things around it
and after a while the crooked thing looks straight
because everything next to it is crooked too

I am not telling you that writing things down is magic
some weeks I forget and some weeks I write something that turns out to be wrong as well
that is allowed the notebook is in pencil
the point is that a wrong line on paper can be argued with
and a wrong idea in your head just sounds like you

# Your first line
so here is what I would like you to do tonight
think of the last thing that went wrong that you called bad luck
and write one sentence about what you believed five minutes before
do not write what you will do better
do not write that you are sorry
just the belief

I still have that first chair leg
it hangs over the door of the workshop where I can see it when I leave
people think it is a trophy
it is the first page of the notebook
thank you"""

COMMENTS = [
    ("“Write down the belief and not the accident” is going on my wall.", 2100),
    ("Do one on how you test joints without special tools please", 940),
    ("Please do one on glue! Open times, temperatures, which one for outdoor chairs", 870),
    ("You invented tasting the soup. Your sister is the real star.", 800),
    ("A video on glue types would be great, I always guess", 410),
    ("I run a bike shop and tried this for a week. Nine lines, seven of them the same mistake.", 390),
    ("The dry fit part starts too late for me, I nearly clicked away before it", 220),
    ("What notebook do you use? Is there a template?", 210),
    ("Great video", 150),
    ("What did the customer say when you brought him a new chair?", 120),
]

# (title, seconds, upload date, views, opening quality 0-10, description)
SIBLINGS = [
    ("Why your drawers stick, and a 2-minute fix", 512, "20240314", 142000, 9, "One pencil mark tells you where it rubs."),
    ("Sharpening a chisel without buying anything", 743, "20240222", 91000, 7, "A flat tile and some patience."),
    ("A tour of my lumber rack", 654, "20240130", 13000, 3, "Every shelf, left to right."),
    ("Three joints that survive a toddler", 580, "20240111", 118000, 9, "Built, then handed to a three-year-old."),
    ("A short history of the dovetail", 902, "20231219", 9800, 2, "Where the joint came from."),
    ("What a cheap saw really costs", 490, "20231201", 26000, 6, "One saw, one year, every blade."),
    ("The 5-second test for a wobbly table", 630, "20231105", 224000, 10, "Fold a receipt, find the short leg."),
    ("Building a bench from one board", 870, "20231015", 17000, 5, "No scraps left over."),
    ("Why I stopped using screws", 640, "20230928", 39000, 6, "Mostly."),
]


def build_words() -> tuple[list[dict], list[dict]]:
    """(words, chapters). Word length sets word duration; a line break is 0.55 s of silence, a blank line 1.1 s."""
    words, chapters, t = [], [], 4.0
    for line in TALK.splitlines():
        line = line.strip()
        if line.startswith("# "):
            chapters.append({"title": line[2:], "start_time": 0.0 if not chapters else round(t, 2)})
            continue
        if not line:
            t += 0.55
            continue
        for w in line.split():
            d = 0.17 + 0.032 * len(w)
            words.append({"w": w, "start": round(t, 3), "end": round(t + d, 3), "speaker": None, "conf": None})
            t += d + 0.04
        t += 0.55
    for a, b in zip(chapters, chapters[1:] + [None]):
        a["end_time"] = b["start_time"] if b else round(t + 3, 2)
    return words, chapters


class Finder:
    """Times of phrases in the talk, so no golden holds a hand-typed number."""

    def __init__(self, words: list[dict]):
        self.words = words

    def span(self, phrase: str) -> tuple[float, float]:
        want = phrase.split()
        for i in range(len(self.words) - len(want) + 1):
            if [w["w"] for w in self.words[i:i + len(want)]] == want:
                return self.words[i]["start"], self.words[i + len(want) - 1]["end"]
        raise ValueError(f"not in the talk: {phrase!r}")

    def a(self, phrase: str) -> float:
        return self.span(phrase)[0]

    def b(self, phrase: str) -> float:
        return self.span(phrase)[1]


def goldens(f: Finder) -> dict[str, dict]:
    def cand(cid, rank, first, last, title, why, signals, t_in=None, t_out=None, cuts=None, hook=None):
        a, b = t_in if t_in is not None else f.a(first), t_out if t_out is not None else f.b(last)
        return {"id": cid, "rank": rank, "in": a, "out": b, "cuts": cuts or [], "first_words": first, "last_words": last,
                "title": title, "hook": first if hook is None else hook, "why": why, "signals": signals, "aspect": "9x16",
                "post_caption": "What did you believe five minutes before it broke?", "hashtags": ["woodworking", "habits", "repair"]}

    first, long_last = "the first chair I ever sold fell apart", "until you catch it"
    cut_a, cut_b = f.a("I drove home with that leg"), f.b("I was answering my phone for ten")
    cands = {"version": 1, "video_id": VID, "candidates": [
        cand("c01", 1, first, "and he gave me the leg", "The chair fell apart", "Cold open on a disaster; one scene; ends on a punchline.", ["heatmap_peak", "story"]),
        cand("c02", 2, "by the end of that year I had forty one lines", "and a very good disguise", "One problem, 41 times", "A count, a wrong guess, then the reveal.", ["heatmap_peak", "chapter:The notebook"]),
        cand("c03", 3, "this quote is wrong on purpose", "definitely not here", "drifted", "must be dropped: the quotes do not match the transcript", [], t_in=f.a("my sister runs"), t_out=f.b("a broken dial"), hook=""),
        cand("c04", 4, first, "I was answering my phone for ten", "too long", "over the 90 s ceiling: must be trimmed", []),
        cand("c05", 5, "embarrassing", "embarrassing", "too short", "under a second: must be extended to the 12 s floor", []),
    ]}
    cuts = {"version": 1, "video_id": VID, "candidates": [
        cand("c06", 1, first, long_last, "long span, long cut", "over 90 s from end to end, under 90 s once the cut is out", [], cuts=[[cut_a, cut_b]])]}

    promise = "so here is the rule I have used ever since"
    rule = "write down the belief and not the accident"
    hook = {
        "scores": {"time_to_promise": {"score": 2, "note": f"the rule arrives at {f.a(promise):.0f} s"},
                   "cold_open": {"score": 9, "note": "first sentence is a scene: a chair falls apart at a party"},
                   "promise_matches_title": {"score": 6, "note": "the title names the notebook; the talk reaches it after the second chair"},
                   "pattern_break": {"score": 7, "note": "'and this time I could not blame the floor' turns the story"},
                   "directness": {"score": 6, "note": "concrete nouns, but 'you' comes late"}},
        "summary": "The opening is a cold open done well: a party, a paying customer, a chair leg handed back. What it lacks is a "
                   "promise. The viewer learns that there is a notebook only after the second chair breaks, and the rule itself "
                   "lands well past the first minute. The story is the hook, and the promise is late. Nothing in the scene needs to go.",
        "evidence": [{"t": f.a(first), "quote": "the first chair I ever sold fell apart at a birthday party", "note": "first line, cold open"},
                     {"t": f.a("so I bought a notebook"), "quote": "so I bought a notebook for two dollars", "note": "the title's object appears"},
                     {"t": f.a(rule), "quote": rule, "note": "the promise, stated as a rule"}],
        "actions": [{"type": "rewrite_open", "text": "Keep the party, then add the promise right after 'he gave me the leg': 'that leg taught me one rule, and it costs two dollars'."},
                    {"type": "reorder_open", "text": f"Move 'write down the belief and not the accident' ({f.a(rule):.0f} s) to the first 30 seconds."}],
        "details": {"time_to_promise_s": round(f.a(promise)), "trim_to_s": None, "first_line": "the first chair I ever sold fell apart at a birthday party",
                    "promise_line": rule, "rewrites": ["The first chair I ever sold broke under the man who paid for it. Here is the two dollar fix.",
                                                        "I broke two chairs the same way before I wrote down why."],
                    "rewrite_sources": [f.a(first), f.a("three weeks later")]}}

    def variant(**kw):
        h = json.loads(json.dumps(hook))
        h.update(kw)
        return h

    scores = hook["scores"]
    out = {"candidates": cands, "candidates_cuts": cuts, "hook_good": hook,
           "hook_bad_quote": variant(evidence=[{"t": f.a(first), "quote": "nobody in this talk ever says these words", "note": "invented"}] + hook["evidence"][1:]),
           "hook_no_timestamp": variant(evidence=[{"source": "title", "quote": TITLE, "note": "no time given"}]),
           "hook_score_range": variant(scores={**scores, "cold_open": {"score": 14, "note": "off the scale"}}),
           "hook_too_many_actions": variant(actions=[hook["actions"][0]] * 4),
           "hook_unknown_action": variant(actions=[{"type": "buy_a_new_camera", "text": "not an action this rubric allows"}]),
           "hook_unknown_aspect": variant(scores={**scores, "vibes": {"score": 5, "note": "not in the rubric"}})}

    top, low = ["evalvid0007", "evalvid0004", "evalvid0001"], ["evalvid0003", "evalvid0005"]
    summary = ("**What the top quartile shares.** The best-performing videos (evalvid0007, evalvid0004, evalvid0001) all open cold and state the promise "
               "inside 10 seconds. Their hook scores are 9 or 10 on cold_open and time_to_promise, and the first line is a test, a claim or a scene.\n\n"
               "**What the bottom quartile shares.** evalvid0003 and evalvid0005 open with a greeting and a tour of the shop. The promise arrives after "
               "90 seconds, and both score 3 or less on cold_open. Both also carry restructure actions from the script analyst.\n\n"
               "**Confidence.** n = 6 analysed of 10 with rel-perf. The direction is the same in every pair, but the sample is small.")
    actions = [{"type": "channel", "text": "Open every video on the test, the claim or the broken thing, and say what the viewer will get before 0:30."},
               {"type": "channel", "text": "Re-edit evalvid0003 and evalvid0005 to start at their first claim, and post those openings as Shorts."}]
    data = {"findings": [
        {"claim": "Top-quartile videos state the promise within 10 s", "videos": top + low, "confidence": "medium", "n": 6},
        {"claim": "No top-quartile video opens on a greeting", "videos": top + [VID], "confidence": "medium", "n": 6},
        {"claim": "Restructure actions cluster in the bottom quartile", "videos": low, "confidence": "low", "n": 2}]}
    out["rollup_patterns_good"] = {"summary": summary, "data": data, "actions": actions}
    out["rollup_short_summary"] = {"summary": "too short", "data": data, "actions": actions}
    out["rollup_seven_actions"] = {"summary": summary, "data": data, "actions": [{"type": "channel", "text": f"action {i}"} for i in range(7)]}
    return out


def sibling_analyses() -> dict[str, dict]:
    """Planted truth for the roll-ups: what performs opens cold and promises early; what does not opens with a greeting."""
    res = {}
    for i in (1, 2, 3, 4, 5, 7):
        title, _, _, _, q, _ = SIBLINGS[i - 1]
        good = q >= 7
        late = {10: 4, 9: 8, 7: 20}.get(q, 95)
        line = "fold a receipt and I will show you the short leg" if good else "hi everyone welcome back to the shop it is so good to see you"
        res[f"evalvid{i:04d}"] = {
            "hook": {"scores": {a: {"score": q, "note": ""} for a in ("time_to_promise", "cold_open", "promise_matches_title", "pattern_break", "directness")},
                     "summary": f"{'Opens cold on the claim' if good else 'Opens with a greeting and a tour of the shop'}; the promise of “{title}” is stated at {late} s.",
                     "evidence": [{"t": 1.0, "quote": line, "note": "cold open" if good else "greeting"}, {"t": float(late), "quote": "here is what you will be able to do", "note": "promise"}],
                     "actions": [] if good else [{"type": "trim_intro", "text": f"Cut 0:00 to {late} s, the greeting and the tour, and start on the claim."}],
                     "details": {"time_to_promise_s": late}},
            "script": {"scores": {a: {"score": max(1, q - 1), "note": ""} for a in ("promise_to_payoff", "tangents", "open_loops_closed", "information_density", "ending")},
                       "summary": "One idea, shown and then tested." if good else "Two introductions before the first point; the payoff is in the last minute.",
                       "evidence": [{"t": 60.0, "quote": "now let us test it", "note": "structure"}],
                       "actions": [] if good else [{"type": "restructure", "text": "Move the first demonstration before the history, so the point arrives in the first minute."}],
                       "details": {}}}
    return res


def thumbnail(dest: Path) -> None:
    """Coloured blocks: a wall, a floor, and a chair with a leg missing."""
    boxes = [("0x20242c", "0:0:1280:720"), ("0x3a2f26", "0:560:1280:160"), ("0xc98a4b", "480:360:300:40"), ("0xc98a4b", "480:140:36:240"),
             ("0xc98a4b", "480:400:36:170"), ("0xffd400", "860:120:320:120")]
    vf = ",".join(f"drawbox=x={x}:y={y}:w={w}:h={h}:color={c}:t=fill" for c, g in boxes for x, y, w, h in [g.split(":")])
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=1280x720:d=0.1", "-vf", vf, "-frames:v", "1", str(dest)], check=True)


def video(dest: Path, duration: float) -> None:
    """A moving test pattern with a tone, so a clip can be planned, previewed and rendered without any download."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size=640x360:rate=25:duration={duration}",
                    "-f", "lavfi", "-i", f"sine=frequency=220:sample_rate=48000:duration={duration}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "35", "-pix_fmt", "yuv420p", "-g", "50", "-c:a", "aac", "-b:a", "96k", str(dest)], check=True)


def build() -> Path:
    sys.path.insert(0, str(HERE.parent))
    from reel import ingest as I
    from reel import transcript as T
    words, chapters = build_words()
    duration = round(words[-1]["end"] + 3, 2)
    if FIX.exists():
        shutil.rmtree(FIX)
    vdir, gold = FIX / VID, FIX / "golden"
    vdir.mkdir(parents=True)
    gold.mkdir()
    f = Finder(words)
    tick = duration / 100                # the replay heatmap: flat, with peaks on three lines
    peaks = {f.a("and he gave me the leg"): 1.0, f.a("I did not have forty one problems"): 0.8, f.a("you have invented tasting the soup"): 0.6}
    heat = [{"start_time": round(i * tick, 2), "end_time": round((i + 1) * tick, 2),
             "value": max([v for t, v in peaks.items() if i * tick <= t < (i + 1) * tick] or [0.12])} for i in range(100)]
    info = {"id": VID, "title": TITLE, "description": "Two chairs, the same broken leg, and a two dollar notebook. (Eval fixture: invented.)",
            "duration": duration, "channel": "Example Workshop", "uploader": "Example Workshop", "channel_id": CHANNEL, "uploader_id": "@example-workshop",
            "webpage_url": f"https://www.youtube.com/watch?v={VID}", "upload_date": "20240402", "view_count": 88000, "like_count": 4100,
            "comment_count": len(COMMENTS), "tags": ["woodworking"], "chapters": chapters, "heatmap": heat, "language": "en", "width": 640, "height": 360, "fps": 25.0}
    late = f.a("write down the belief and not the accident")
    stamped = [(f"{int(late // 60)}:{int(late % 60):02d} is the whole video in one sentence", 650), (f"{int(late // 60)}:{int(late % 60):02d} wow", 90)]
    comments = [{"text": t, "likes": n} for t, n in COMMENTS + stamped]
    sig = I.signals_data(info, comments)
    (vdir / "words.json").write_text(json.dumps(T.word_json("youtube", "en", words)))
    (vdir / "packed.md").write_text(T.pack_markdown(info, words, "youtube", sig))
    (vdir / "comments.json").write_text(json.dumps(comments, ensure_ascii=False, indent=1))
    (vdir / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1))
    thumbnail(vdir / "thumb.jpg")
    (FIX / "channel.json").write_text(json.dumps({
        "channel": {"id": CHANNEL, "handle": "@example-workshop", "title": "Example Workshop (eval fixture)", "subscriber_count": 52000,
                    "profile_md": "A one-person woodworking channel: 8 to 15 minutes, filmed in a small garage. Viewers: beginners with few tools, mostly on phones. "
                                  "Goal: more first-week views on repair videos. Voice: warm, plain, one idea per video, no jargon without showing it. "
                                  "Videos should open cold, on a broken thing or a claim, and say what the viewer will get inside the first 30 seconds."},
        "fixture_video": VID,
        "siblings": [{"id": f"evalvid{i + 1:04d}", "title": t, "duration_s": d, "upload_date": f"{u[:4]}-{u[4:6]}-{u[6:]}", "view_count": v,
                      "like_count": v // 40, "comment_count": v // 900, "description": desc, "chapters": []} for i, (t, d, u, v, _, desc) in enumerate(SIBLINGS)],
        "sibling_analyses": sibling_analyses(),
        "sibling_requests": [{"video": "evalvid0004", "text": "Do one on glue types and open times: viewers asked for it in 40+ comments."},
                             {"video": "evalvid0007", "text": "A follow-up on levelling chairs, the most-liked request under the wobbly table video."}]}, ensure_ascii=False, indent=1))
    for name, d in goldens(f).items():
        (gold / f"{name}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
    return FIX


if __name__ == "__main__":
    print(build())
