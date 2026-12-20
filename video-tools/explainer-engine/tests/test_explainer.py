"""Tests for the explainer-video tools (the engine): the pure functions that parse, compare, lint and time things.

Run (from the engine folder): python3 -m unittest discover -s tests   (no network, no browser, no Sarvam key needed)
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the engine root
import assemble  # noqa: E402
import finish  # noqa: E402
import partial  # noqa: E402
import qc  # noqa: E402
import sfxscreen  # noqa: E402
import timeline  # noqa: E402
import vo  # noqa: E402
import xv  # noqa: E402

PROMPTS = '''
## Prompt 00 · Overview: "From seed to supper" (≈4:30)

```
VIDEO: 00-overview · 4:15–4:45 · the whole garden in one sitting.
STORY THREAD: one seed travels through every screen.
```

**Scene 01 · 0:00–0:20 · Cold open · `Main.html`**
- VO: "Every bed starts as a sketch."
- Motion: a highlighter stroke draws.

**Scene 02 · 4:02–4:14 · `Checklist.html` → `Calendar.html`**
- VO: "A checklist, and a calendar."
- Motion: checklist ticks, then a whip.

### Prompt 07 · Watering plan (≈2:45)

```
VIDEO: 07-watering-plan · 2:30–3:00 · screens s07-1 … s07-2
KEY MESSAGE: Your garden, your rhythm.
HARD RULE: never show a made-up weather forecast.
```

1. **`s07-1.html` · 0:00–0:25**
   - VO: "The gardener walks the beds."
   - Motion: the beds appear.
2. **`s07-2.html` · 0:25–0:58**
   - VO: "Then you plan, with the weather beside the page."
   - Motion: the weather column slides in. End card: "Next: Pests & early frost".

### Prompt 08 · Pests & early frost (≈2:30)

```
VIDEO: 08-pests-frost · 2:30
```

1. **`s08-1.html` · 0:00–0:20**
   - VO: "Checks run."
   - Motion: rows tick.
'''


class PromptParsing(unittest.TestCase):
    def test_section_prompt(self):
        p = xv.parse_prompt(PROMPTS, "07")
        self.assertEqual(p["id"], "07-watering-plan")
        self.assertEqual(p["title"], "Watering plan")
        self.assertEqual(p["message"], "Your garden, your rhythm.")
        self.assertEqual(p["rules"], ["never show a made-up weather forecast."])
        self.assertEqual([s["screens"] for s in p["scenes"]], [["s07-1"], ["s07-2"]])
        self.assertEqual(p["scenes"][1]["vo"], "Then you plan, with the weather beside the page.")
        self.assertEqual(p["next"], "Pests & early frost")

    def test_overview_prompt_and_multi_screen_scene(self):
        p = xv.parse_prompt(PROMPTS, "00")
        self.assertEqual(p["scenes"][0]["label"], "Cold open")
        self.assertEqual(p["scenes"][1]["screens"], ["Checklist", "Calendar"])
        self.assertEqual(p["message"], "one seed travels through every screen.")

    def test_last_prompt_next_defaults_to_overview(self):
        self.assertEqual(xv.parse_prompt(PROMPTS, "08")["next"], "back to the overview")

    def test_scene_slug(self):
        self.assertEqual(xv.scene_slug({"vo": "With packets picked, the shed…", "screens": ["s12-1"]}),
                         "packets-picked")
        self.assertEqual(xv.scene_slug({"vo": "", "screens": ["s12-1"]}), "s12-1")


class VerifyNormalisation(unittest.TestCase):
    def test_harmless_differences_are_clean(self):
        cases = [("Don't worry, it's fine.", "Do not worry, it is fine."),
                 ("NPK, PVC and five trays", "N P K, P V C and 5 trays"),
                 ("the assistant's steps, labelled", "the assistant steps, labeled"),
                 ("Neighbours are sceptical", "neighbors are skeptical")]
        for script, heard in cases:
            real, known, _ = vo.compare(script, heard)
            self.assertEqual(real, [], (script, heard))

    def test_known_stt_pairs_are_not_errors(self):
        real, known, _ = vo.compare("old scripts, notes, cart PDFs", "old scripts, notes, card PDF")
        self.assertEqual(real, [])
        self.assertEqual(known, [("cart pdfs", "card pdf")])

    def test_real_difference_is_reported(self):
        real, _, _ = vo.compare("a frost risk sheet", "a frost desk sheet")
        self.assertEqual(real, [("risk", "desk")])


class ScriptFile(unittest.TestCase):
    TEXT = """# SCRIPT

## Line 1 — Cold open (Frame 2)

**File:** vo/s01.wav
**Delivery:** —

    First line of the voice.

## Line 2 — Board (Frame 3)

**File:** vo/s02.wav
**Pace:** 0.85

    Second line.
"""

    def test_parse_and_set_pace(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "SCRIPT.md"
            p.write_text(self.TEXT)
            lines = vo.parse_script(p)
            self.assertEqual([(l["id"], l["frame"], l.get("pace")) for l in lines], [("s01", 2, None), ("s02", 3, 0.85)])
            vo.set_pace(p, "s01", 0.85)
            vo.set_pace(p, "s02", 0.8)  # replaces, never duplicates
            lines = vo.parse_script(p)
            self.assertEqual([l.get("pace") for l in lines], [0.85, 0.8])
            self.assertEqual(p.read_text().count("**Pace:**"), 2)


class FragmentLint(unittest.TestCase):
    def lint(self, script: str, text: str = "Then you write the script.") -> list:
        with tempfile.TemporaryDirectory() as d:
            proj = Path(d)
            (proj / "scenes").mkdir()
            (proj / "scenes" / "s01.html").write_text(f"<!-- screens: X -->\n<script>\n{script}\n</script>\n")
            return xv.lint_scene(proj, "s01", text)

    def test_clean(self):
        self.assertEqual(self.lint('D.init(tl, el, { opacity: 0 });\nD.hl(tl, SAY("you write"), "Writing");'), [])

    def test_dead_say_phrase(self):
        out = self.lint('D.hl(tl, SAY("the writer writes"), "X");')
        self.assertEqual(out[0][0], "error")
        self.assertIn("the writer writes", out[0][1])

    def test_set_at_zero_and_random(self):
        levels = [l for l, _ in self.lint("tl.set(el, { opacity: 0 }, 0);\nconst r = Math.random();")]
        self.assertEqual(levels, ["error", "error"])

    def test_spinner_may_rotate_but_ui_may_not(self):
        self.assertEqual(self.lint("tl.fromTo(spinner, { rotation: 0 }, { rotation: 720, duration: 2 }, 0);"), [])
        self.assertEqual(self.lint("tl.fromTo(card, { rotation: 0 }, { rotation: 2, duration: 1 }, 0);")[0][0], "warn")

    def test_motion_the_render_cannot_seek(self):
        cases = [("<style>.a{transition: opacity .3s}</style><script></script>", "error", "CSS transition"),
                 ("<style>@keyframes spin{}</style><script></script>", "error", "keyframe animation"),
                 ("<script>setTimeout(f, 10)</script>", "error", "page clock"),
                 ("<script>requestAnimationFrame(f)</script>", "error", "page clock"),
                 ("<style>.a{will-change: transform}</style><script></script>", "warn", "will-change")]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d); (p / "scenes").mkdir()
            for i, (src, level, words) in enumerate(cases):
                (p / "scenes" / f"x{i}.html").write_text(src)
                out = xv.lint_scene(p, f"x{i}", "")
                self.assertTrue(any(lv == level and words in m for lv, m in out), (src, out))
            (p / "scenes" / "ok.html").write_text("<style>.a{--dk-transition-x: 1; transition-delay: 0}</style><script></script>")
            self.assertEqual(xv.lint_scene(p, "ok", ""), [])


class Captions(unittest.TestCase):
    def test_chunks_cover_the_text_and_fit(self):
        text = ("For every bed, you pick from three kinds: the plants you know, a new variety, or a packet from "
                "a friend. It all fits on one page and goes to the shed wall as one sheet.")
        cs = finish.chunks(text)
        self.assertTrue(all(len(c) <= finish.MAX_CHARS for _, c in cs))
        self.assertEqual(" ".join(c for _, c in cs), text)
        self.assertTrue(cs[0][1].endswith(":"))  # breaks at the colon when one is near the middle


class Assembly(unittest.TestCase):
    def test_fragment_parsing(self):
        f = assemble.parse_fragment('<!-- screens: Board, BedCard -->\n<!-- overlay: 0.5 -->\n<style>#x{}</style>\n'
                                    '<!-- stage --><div>a</div><!-- /stage -->\n<script>D.ambient(tl, DUR);</script>')
        self.assertEqual(f["screens"], ["Board", "BedCard"])
        self.assertEqual(f["overlay"], 0.5)
        self.assertEqual(f["stage"], "<div>a</div>")
        self.assertIn("D.ambient", f["script"])

    def test_phrase_times_follow_speech(self):
        at = assemble.phrase_times("one two three four", [(0.0, 1.0), (2.0, 3.0)])
        times = [at[k] for k in sorted(at)]
        self.assertEqual(times, sorted(times))
        self.assertGreaterEqual(times[-1], 2.0)  # the last word lands after the pause


class Timeline(unittest.TestCase):
    def test_durations_follow_the_audio(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "vo").mkdir()
            (p / "scenes.json").write_text(json.dumps([{"id": "card", "fixed": 1.8},
                                                       {"id": "s01", "vo": "s01", "hold": 0.8}]))
            (p / "vo" / "timings.json").write_text(json.dumps({"lines": [{"id": "s01", "audio": 5.0, "text": "x"}]}))
            (p / "STORYBOARD.md").write_text("---\nduration: 1:00\n---\n## Frame 1 — S\n\n- src: compositions/s01.html\n"
                                             "- duration: ?\n")
            timeline.main(str(p))
            tl = json.loads((p / "timeline.json").read_text())
            self.assertEqual([s["duration"] for s in tl["scenes"]], [1.8, 7.1])  # lead 0.4 + 5.0 + hold 0.8 + tail 0.9
            self.assertAlmostEqual(tl["scenes"][1]["vo_start"], 2.2)
            self.assertIn("- duration: 7.10s (starts 0:01.80)", (p / "STORYBOARD.md").read_text())

    def test_scene_starts_sit_on_the_frame_grid(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "vo").mkdir()
            (p / "scenes.json").write_text(json.dumps([{"id": "a", "vo": "a"}, {"id": "b", "vo": "b"}, {"id": "c", "fixed": 1.234}]))
            (p / "vo" / "timings.json").write_text(json.dumps({"lines": [{"id": "a", "audio": 3.217, "text": "x"},
                                                                          {"id": "b", "audio": 2.0001, "text": "y"}]}))
            timeline.main(str(p))
            tl = json.loads((p / "timeline.json").read_text())
            self.assertEqual((tl["schema_version"], tl["fps"]), (1, 30))
            for s in tl["scenes"]:
                self.assertEqual(s["start_frame"], round(s["start"] * 30))   # integer frames are the truth
                self.assertAlmostEqual(s["start"] * 30, s["start_frame"], places=4)
            a = tl["scenes"][0]
            self.assertGreaterEqual(a["duration"], 0.4 + 3.217 + 0.9)          # rounded UP: the voice is never cut
            self.assertEqual(tl["frames"], sum(s["frames"] for s in tl["scenes"]))


class QC(unittest.TestCase):
    def test_storyboard_undeclared_transitions(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "STORYBOARD.md").write_text("# V\n\n## F1 · Open\n- transition_in: cut\n\n## F2 · Board\n- transition_in: —\n\n### notes\ntext\n")
            r = qc.storyboard(Path(d))
        self.assertEqual(r["frames"], 2)
        self.assertEqual(r["undeclared"], ["F2 · Board"])

    def test_verdicts_use_the_genre_preset(self):
        m = {"longest_hold": 2.0, "frozen_share": 0.1, "pops": []}
        r = {"motion": m, "loudness": {"lufs": -14.0, "true_peak": -0.9, "lra": 5.0}}
        doc = {x["check"]: x["ok"] for x in qc.verdicts(r, {**qc.COMMON, **qc.PRESETS["documentary"]})}
        shorts = {x["check"]: x["ok"] for x in qc.verdicts(r, {**qc.COMMON, **qc.PRESETS["shorts"]})}
        self.assertTrue(doc["longest hold"])
        self.assertFalse(shorts["longest hold"])
        self.assertFalse(doc["true peak"])  # -0.9 dBTP is over the -1 dBTP ceiling

    @unittest.skipUnless(__import__("shutil").which("ffmpeg"), "needs ffmpeg")
    def test_one_frame_glitch_is_a_pop_and_a_still_is_a_hold(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            v = Path(d) / "g.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x303030:s=320x180:r=30:d=3", "-f", "lavfi",
                            "-i", "color=c=white:s=320x180:r=30:d=3", "-filter_complex", "[0][1]overlay=enable='eq(n\\,45)'[v]",
                            "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(v)], check=True)
            m = qc.motion(v, {**qc.COMMON, **qc.PRESETS["explainer"]})
        self.assertEqual([p["frame"] for p in m["pops"]], [45])
        self.assertGreater(m["longest_hold"], 1.0)


ENGINE = Path(__file__).resolve().parent.parent
FOLD = [[0, 0], [.08, 20], [.15, 58], [.23, 82], [.31, 98], [.39, 116], [.49, 140], [.59, 159], [.69, 172], [.80, 180]]


@unittest.skipUnless(shutil.which("node"), "node not installed")
class MeasuredCurve(unittest.TestCase):
    """desk.js keys(): the monotone cubic for measured motion."""
    def curve(self, script: str) -> dict:
        js = ("global.window = {}; require(%s); const K = %s; const f = window.Desk.keys(K), e = window.Desk.keysEase(K);"
              % (json.dumps(str(ENGINE / "kit" / "desk.js")), json.dumps(FOLD))) + script
        return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)

    def test_passes_through_keys_monotone_no_overshoot(self):
        r = self.curve("const g = [...Array(1001).keys()].map(i => f(i / 1000 * 0.9 - 0.05));"
                       "console.log(JSON.stringify({keys: K.map(([t]) => f(t)), g, ease: [e(0), e(1)]}));")
        for (_, v), got in zip(FOLD, r["keys"]):
            self.assertAlmostEqual(got, v, places=9)
        self.assertTrue(all(b >= a - 1e-9 for a, b in zip(r["g"], r["g"][1:])))
        self.assertEqual((min(r["g"]), max(r["g"])), (0, 180))
        self.assertEqual(r["ease"], [0, 1])

    def test_zero_end_slopes_and_one_fast_part(self):
        r = self.curve("console.log(JSON.stringify([...Array(48).keys()].map(i => f((i + 1) / 60) - f(i / 60))));")
        self.assertLess(r[0], 1.5)                 # eases out of rest
        self.assertLess(r[-1], 0.5)                # lands softly
        fast = max(range(len(r)), key=r.__getitem__)
        self.assertLess(fast / 60, 0.2)            # fastest early (30–60°), as measured
        self.assertGreater(max(r) / min(r[12:40]), 2.5)  # then a clear dwell, not a constant rate


@unittest.skipUnless(shutil.which("node"), "node not installed")
class SplitTextOrder(unittest.TestCase):
    """desk.js textOrder(): the delay slot of each part for D.textIn."""
    def order(self, n, how, seed=1):
        js = ("global.window = {}; require(%s); console.log(JSON.stringify(window.Desk.textOrder(%d, %s, %d)));"
              % (json.dumps(str(ENGINE / "kit" / "desk.js")), n, json.dumps(how), seed))
        return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)

    def test_directions(self):
        self.assertEqual(self.order(5, "forward"), [0, 1, 2, 3, 4])
        self.assertEqual(self.order(5, "backward"), [4, 3, 2, 1, 0])
        self.assertEqual(self.order(7, "center"), [3, 2, 1, 0, 1, 2, 3])   # middle first, pairs together
        self.assertEqual(self.order(6, "center"), [2, 1, 0, 0, 1, 2])
        self.assertEqual(self.order(7, "edges"), [0, 1, 2, 3, 2, 1, 0])    # outside in

    def test_random_is_a_seeded_permutation(self):
        a, b, c = self.order(12, "random", 3), self.order(12, "random", 3), self.order(12, "random", 4)
        self.assertEqual(sorted(a), list(range(12)))
        self.assertEqual(a, b)          # same seed, same render
        self.assertNotEqual(a, c)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ShapesBurstsPaths(unittest.TestCase):
    """desk.js shapePath / burstRays / pathFromPoints: the geometry behind D.shape, D.burst, D.alongPath."""
    def js(self, expr):
        js = "global.window = {}; require(%s); const D = window.Desk; console.log(JSON.stringify(%s));" % (
            json.dumps(str(ENGINE / "kit" / "desk.js")), expr)
        return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)

    def test_burst_rays_even_or_seeded(self):
        even = self.js("D.burstRays(4)")
        self.assertEqual([r["angle"] for r in even], [0, 90, 180, 270])
        self.assertEqual([r["angle"] for r in self.js("D.burstRays(3, {degree: 90})")], [0, 45, 90])  # a fan includes both ends
        a, b = self.js("D.burstRays(8, {jitter: 0.5, seed: 7})"), self.js("D.burstRays(8, {jitter: 0.5, seed: 7})")
        self.assertEqual(a, b)                                                        # same seed, same render
        self.assertNotEqual(a, self.js("D.burstRays(8, {jitter: 0.5, seed: 8})"))

    def test_path_through_points(self):
        d = self.js("D.pathFromPoints([[0, 0], [100, 50], [200, 0]])")
        self.assertTrue(d.startswith("M0 0") and d.endswith("200 0"))
        self.assertIn("100 50C", d)                                                   # passes through the middle point
        self.assertEqual(self.js("D.pathFromPoints([[0, 0], [10, 10], [20, 0]], false)"), "M0 0L10 10L20 0")


class PartialRender(unittest.TestCase):
    """partial.py: which scenes a --scene/--range keeps, and the rewritten page."""
    SC = [{"id": "s01", "start": 0.0, "duration": 5.0}, {"id": "s02", "start": 5.0, "duration": 4.0},
          {"id": "card", "start": 9.0, "duration": 2.0}]
    HTML = ('<div id="root" data-composition-id="main" data-start="0" data-duration="11" data-width="1920">\n'
            '<div id="s01-slot" data-composition-id="s01" data-composition-src="compositions/s01.html" data-start="0" data-duration="5" data-track-index="1"></div>\n'
            '<div id="s02-slot" data-composition-id="s02" data-composition-src="compositions/s02.html" data-start="5.0" data-duration="4.0" data-track-index="1"></div>\n'
            '<audio id="sfx-s01-0" src="kit/sfx/tick.wav" data-start="1.1" data-duration="0.05"></audio>\n'
            '<audio id="sfx-s02-3" src="kit/sfx/pop.wav" data-start="6.5" data-duration="0.1"></audio>\n'
            '<audio id="vo-s02" src="vo/s02.wav" data-start="5.4" data-duration="3.0"></audio>\n</div>')

    def test_select_by_id_range_and_typos(self):
        self.assertEqual(partial.select(self.SC, ids=["card", "s01"]), ["s01", "card"])      # timeline order
        self.assertEqual(partial.select(self.SC, span=(4.9, 5.1)), ["s01", "s02"])           # whole scenes it touches
        self.assertEqual(partial.select(self.SC, span=(5.0, 9.0)), ["s02"])                  # [start, end) edges
        with self.assertRaisesRegex(partial.PartialError, "did you mean s02"):
            partial.select(self.SC, ids=["s2"])
        with self.assertRaises(partial.PartialError):
            partial.select(self.SC, span=(20, 30))
        with self.assertRaises(partial.PartialError):
            partial.parse_range("5 to 9")

    def test_rewrite_keeps_and_shifts_only_the_chosen_scene(self):
        html, t0, t1 = partial.rewrite(self.HTML, ["s02"])
        self.assertEqual((t0, t1), (5.0, 9.0))
        self.assertIn('data-duration="4.0"', html.split("\n")[0])
        self.assertNotIn("s01-slot", html)
        self.assertNotIn("sfx-s01-0", html)
        self.assertIn('id="s02-slot" data-composition-id="s02" data-composition-src="compositions/s02.html" data-start="0.0"', html)
        self.assertIn('id="sfx-s02-3" src="kit/sfx/pop.wav" data-start="1.5"', html)
        self.assertIn('id="vo-s02" src="vo/s02.wav" data-start="0.4"', html)
        self.assertEqual(partial.rewrite(self.HTML, ["s02"]), (html, t0, t1))                # deterministic

    def test_rules_depend_on_role(self):
        low = {"low_share": 0.8, "high_share": 0.0, "seconds": 0.3, "rise_ms": 10}
        self.assertTrue(sfxscreen.judge("ui", low))
        self.assertTrue(sfxscreen.judge("transition", low))
        self.assertFalse(sfxscreen.judge("impact", low))      # a knock is meant to be low
        hiss = {"low_share": 0.0, "high_share": 0.6, "seconds": 0.3, "rise_ms": 100}
        self.assertTrue(sfxscreen.judge("ui", hiss))
        self.assertFalse(sfxscreen.judge("transition", hiss))  # air passes are allowed some top
        long_ = {"low_share": 0.1, "high_share": 0.1, "seconds": 1.2, "rise_ms": 100}
        self.assertTrue(sfxscreen.judge("transition", long_))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
    def test_a_low_tone_reads_as_boomy(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "hum.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=60:d=0.4", str(f)], check=True)
            r = sfxscreen.screen(f, "ui")
        self.assertGreater(r["low_share"], 0.9)
        self.assertEqual(r["verdict"], "REJECT")
        self.assertAlmostEqual(r["seconds"], 0.4, delta=0.05)


if __name__ == "__main__":
    unittest.main()


class CaptionsNeverOverlap(unittest.TestCase):  # finish.py's 0.8 s minimum used to run over the next caption
    def test_minimum_only_when_there_is_room(self):
        import finish
        out = finish.caption_times([(0.0, 0.3, "a"), (0.5, 2.0, "b"), (5.0, 5.2, "c")])
        self.assertEqual([(round(x, 3), round(y, 3)) for x, y, _ in out], [(0.0, 0.45), (0.5, 2.0), (5.0, 5.8)])

    def test_sorted_and_never_zero_length(self):
        import finish
        out = finish.caption_times([(1.0, 1.5, "b"), (0.0, 1.0, "a"), (1.02, 2.0, "c")])
        self.assertEqual([c for *_, c in out], ["a", "b", "c"])
        self.assertTrue(all(b > a for a, b, _ in out))
        self.assertTrue(all(out[i][1] <= out[i + 1][0] for i in range(len(out) - 1)))

    def test_qc_finds_overlaps_in_an_ass_file(self):
        import qc
        ass = ("Dialogue: 0,0:00:01.00,0:00:02.20,Cap,,0,0,0,,one, two\n"
               "Dialogue: 0,0:00:02.00,0:00:03.00,Cap,,0,0,0,,three\n"
               "Dialogue: 0,0:00:03.05,0:00:04.00,Cap,,0,0,0,,four\n")
        self.assertEqual(qc.caption_overlaps(ass), [{"t": 2.0, "overlap": 0.2}])


class DurationDrift(unittest.TestCase):  # advisory when the build is >10 % off the brief's target
    def test_target_forms(self):
        import xv
        self.assertEqual(xv.target_seconds("length: follows the voice-over (prompt ≈2:15)"), 135)
        self.assertEqual(xv.target_seconds("length: ~0:46 (follows the voice-over)"), 46)
        self.assertEqual(xv.target_seconds("length: ≈2 min"), 120)
        self.assertIsNone(xv.target_seconds("length: see motion-prompts.md Prompt 07"))

    def test_advisory_only_outside_tolerance(self):
        import xv
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "BRIEF.md").write_text("---\nlength: ≈2:00\n---\n")
            (p / "timeline.json").write_text(json.dumps({"total": 130}))
            self.assertEqual(xv.duration_drift(p), "")
            (p / "timeline.json").write_text(json.dumps({"total": 140}))
            self.assertIn("17% over", xv.duration_drift(p))


class CaptionFade(unittest.TestCase):  # per-project caption fade-in (finish.json), off by default
    def test_off_by_default_and_read_from_finish_json(self):
        import finish
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            self.assertEqual(finish.caption_fade_ms(p), 0)
            (p / "finish.json").write_text('{"schema_version": 1, "caption_fade_ms": 80}')
            self.assertEqual(finish.caption_fade_ms(p), 80)

    def test_bad_value_fails_with_a_hint(self):
        import finish
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "finish.json").write_text('{"caption_fade_ms": 2.5}')
            with self.assertRaises(SystemExit) as e:
                finish.caption_fade_ms(Path(d))
            self.assertIn("e.g. 80", str(e.exception))


class QcJudgesTheNewestRender(unittest.TestCase):  # qc after a draft measured the stale final
    def test_newer_preview_wins_over_an_old_final(self):
        import os
        import qc
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "final.mp4").write_bytes(b"old")
            (p / "preview.mp4").write_bytes(b"new")
            os.utime(p / "final.mp4", (1000, 1000))
            os.utime(p / "preview.mp4", (2000, 2000))
            self.assertEqual(qc.newest_render(p).name, "preview.mp4")
            os.utime(p / "final.mp4", (3000, 3000))
            self.assertEqual(qc.newest_render(p).name, "final.mp4")
            self.assertIsNone(qc.newest_render(p / "nothing-here"))


class ChunksKeepNumbers(unittest.TestCase):  # a caption was once split "87," / "000"
    def test_thousands_comma_is_not_a_clause(self):
        import finish
        text = ("The north allotment produced thousands of seedlings and planted over 87,000 broad beans in the time "
                "between opening in 2005 and moving house in 2012.")
        self.assertFalse(any(c.endswith("87,") or c.startswith("000") for _, c in finish.chunks(text)))


class StageMode(unittest.TestCase):  # full-bleed stage for full-frame styles; the card stays the default
    def test_default_card_and_bleed_from_stage_json(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            self.assertEqual((assemble.stage_mode(p), assemble.stage_tag(p)), ("card", ""))
            (p / "stage.json").write_text('{"schema_version": 1, "stage": "bleed"}')
            self.assertEqual(assemble.stage_mode(p), "bleed")
            self.assertIn('dkStage = "bleed"', assemble.stage_tag(p))

    def test_unknown_stage_fails_with_choices(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "stage.json").write_text('{"stage": "fullscreen"}')
            with self.assertRaises(SystemExit) as e:
                assemble.stage_mode(Path(d))
            self.assertIn("card, bleed", str(e.exception))
