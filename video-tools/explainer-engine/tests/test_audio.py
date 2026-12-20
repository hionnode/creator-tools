"""Tests for the audio tools: sfxscreen.hit_times and mix.py (solve / apply / audibility).

Run (from the engine folder): python3 -m unittest discover -s tests
Pure functions are tested on synthetic numbers; one smoke test runs the whole pipeline on generated WAVs and is
skipped when ffmpeg is missing.
"""
import json
import math
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the engine root
import mix  # noqa: E402
import sfxscreen  # noqa: E402

SR = 48000


class HitTimes(unittest.TestCase):
    def test_peak_after_lead_in(self):
        y = [0.0] * 4800 + [0.001] * 480 + [0.5] * 240 + [0.0] * 2400   # 100 ms silence, 10 ms faint, 5 ms hit
        r = sfxscreen.hit_times(y, SR)
        self.assertAlmostEqual(r["peak_ms"], 112.5, delta=1.0)          # centre of the loudest 5 ms window
        self.assertAlmostEqual(r["onset_ms"], 106.0, delta=1.5)         # −30 dB crossing is the hit, not the faint bit

    def test_silence(self):
        self.assertEqual(sfxscreen.hit_times([0.0] * 100, SR), {"peak_ms": 0.0, "onset_ms": 0.0})


class Bands(unittest.TestCase):
    def test_flat_spectrum_edges(self):
        freqs = [float(f) for f in range(0, 10001, 10)]
        power = [1.0 if 1000 <= f <= 6000 else 0.0 for f in freqs]      # flat 1–6 kHz
        lo, hi = mix.band_edges(freqs, power)
        self.assertAlmostEqual(lo, 2000, delta=15)
        self.assertAlmostEqual(hi, 5000, delta=15)

    def test_narrow_band_widened_to_an_octave(self):
        freqs = [float(f) for f in range(0, 5001, 10)]
        power = [1.0 if f == 1000 else 0.0 for f in freqs]
        lo, hi = mix.band_edges(freqs, power)
        self.assertAlmostEqual(hi / lo, 2.0, delta=0.02)
        self.assertLess(lo, 1000)
        self.assertGreater(hi, 1000)

    def test_ignores_below_20_hz(self):
        freqs = [0.0, 10.0, 100.0, 200.0, 400.0]
        lo, _ = mix.band_edges(freqs, [1e9, 1e9, 1.0, 1.0, 1.0])
        self.assertGreaterEqual(lo, 20)

    def test_fft_spectrum_finds_a_tone(self):
        y = [math.sin(2 * math.pi * 3000 * i / SR) for i in range(8192)]
        freqs, pw = mix.spectrum(y, SR)
        self.assertAlmostEqual(freqs[pw.index(max(pw))], 3000, delta=SR / 2048)


class Solve(unittest.TestCase):
    P = dict(mix.P)

    def test_target_over_bed(self):
        # effect −20 in-band at unity, bed −30 → gain −6.5 puts it at −26.5 = bed + 3.5
        r = mix.solve_gain(-20, -30, -60, -30, -10, -3, 0.0, p=self.P)
        self.assertAlmostEqual(r["gain_db"], -6.5, places=6)
        self.assertEqual(r["flags"], [])

    def test_bed_floor_absolute(self):
        r = mix.solve_gain(-20, -90, -60, -90, -10, -90, 0.0, p=self.P)
        self.assertIn("bed_floor", r["flags"])
        # floor −50 + 3.5 = −46.5, but the audibility floor lifts it to −42 → gain −22
        self.assertIn("abs_floor", r["flags"])

    def test_voice_floors(self):
        f = mix.floors_for({"band": -20.0, "b28": -25.0, "pk": -3.0}, self.P, "voice")
        self.assertEqual(f, {"band": -26.0, "b28": -31.0, "pk": -9.0})
        f = mix.floors_for({"band": -80.0, "b28": -80.0, "pk": -80.0}, self.P, "voice")   # never below absolute
        self.assertEqual(f, {"band": -50.0, "b28": -50.0, "pk": -30.0})
        self.assertEqual(mix.floors_for(None, self.P, "voice")["band"], -50.0)

    def test_offset_only_moves_absolute_rules(self):
        a = mix.solve_gain(-20, -30, -60, -30, -10, -3, 0.0, p=self.P)
        b = mix.solve_gain(-20, -30, -60, -30, -10, -3, 5.0, p=self.P)
        self.assertAlmostEqual(a["gain_db"], b["gain_db"], places=6)   # relative target: offset cancels

    def test_cap_2_8k(self):
        # effect bright: its 2–8k peak −10 at unity vs bed 2–8k −40 → cap at −40 + 4 − (−10) = −26
        r = mix.solve_gain(-20, -30, -10, -40, -30, -3, 0.0, p=self.P)
        self.assertAlmostEqual(r["gain_db"], -26, places=6)
        self.assertIn("cap_2_8k", r["flags"])

    def test_cap_peak_and_signature(self):
        p = dict(self.P, ceiling_db=100)
        # sample peak 0 at unity, bed local peak −20 → cap −14 (6 dB), signature −12 (8 dB)
        r = mix.solve_gain(-30, -10, -60, -10, 0, -20, 0.0, p=p)
        self.assertAlmostEqual(r["gain_db"], -14, places=6)
        self.assertIn("cap_peak", r["flags"])
        r = mix.solve_gain(-30, -10, -60, -10, 0, -20, 0.0, signature=True, p=p)
        self.assertAlmostEqual(r["gain_db"], -12, places=6)

    def test_ceiling_and_volume_cap(self):
        r = mix.solve_gain(-40, -10, -90, -10, -3, 0, 0.0, p=self.P)   # wants +33.5 dB
        self.assertLessEqual(r["gain_db"], min(-3 - (-3), mix.db(self.P["max_volume"])) + 1e-9)
        self.assertIn("cap_ceiling", r["flags"])

    def test_caps_beat_the_floor(self):
        r = mix.solve_gain(-50, -90, -10, -90, -10, -90, 0.0, p=self.P)
        self.assertIn("abs_floor", r["flags"])
        self.assertLessEqual(r["gain_db"], r["upper"] + 1e-9)


class RepeatsAndSoftening(unittest.TestCase):
    def cue(self, name, g, flags=(), lower=-99.0, upper=99.0):
        return {"name": name, "gain_db": g, "lower": lower, "upper": upper, "flags": list(flags)}

    def test_median_per_name(self):
        out = mix.unify_repeats([self.cue("tick", -10), self.cue("tick", -4), self.cue("tick", -6), self.cue("pop", 2)])
        self.assertEqual([c["gain_db"] for c in out], [-6, -6, -6, 2])

    def test_user_flagged_keep_their_own(self):
        out = mix.unify_repeats([self.cue("tick", -10), self.cue("tick", -4, ["signature"]), self.cue("tick", -6)])
        self.assertEqual([c["gain_db"] for c in out], [-8, -4, -8])

    def test_floored_cues_do_not_vote(self):
        out = mix.unify_repeats([self.cue("w", -10), self.cue("w", -12), self.cue("w", -30, ["bed_floor"]),
                                 self.cue("w", -30, ["bed_floor"]), self.cue("w", -30, ["bed_floor"])])
        self.assertTrue(all(c["gain_db"] == -11 for c in out))
        only_floored = mix.unify_repeats([self.cue("w", -30, ["bed_floor"]), self.cue("w", -20, ["bed_floor"])])
        self.assertEqual([c["gain_db"] for c in only_floored], [-25, -25])

    def test_median_clamped_into_caps(self):
        out = mix.unify_repeats([self.cue("t", 0), self.cue("t", 0), self.cue("t", -20, upper=-8)])
        self.assertEqual(out[2]["gain_db"], -8)
        self.assertIn("off_median", out[2]["flags"])

    def test_soften_later_of_close_pair(self):
        self.assertEqual(mix.soften_indices([1.0, 1.1, 2.0, 1.3]), {1})
        self.assertEqual(mix.soften_indices([1.0, 1.08, 1.16]), {1, 2})
        self.assertEqual(mix.soften_indices([1.0, 1.0]), {1})

    def test_shift(self):
        self.assertEqual(mix.shift_start(5.0, 241.0), 4.759)
        self.assertEqual(mix.shift_start(0.1, 241.0), 0.0)


class Grading(unittest.TestCase):
    def test_thresholds(self):
        P = mix.P
        self.assertEqual(mix.grade(-30, 3.0, P), "UNMASKED")
        self.assertEqual(mix.grade(-30, 0.0, P), "AUDIBLE")
        self.assertEqual(mix.grade(-30, -3.0, P), "AUDIBLE")
        self.assertEqual(mix.grade(-30, -3.1, P), "MASKED")
        self.assertEqual(mix.grade(-46, 30.0, P), "MASKED")    # absolute floor beats any relative margin

    def test_frame_margin_uses_active_frames(self):
        cue = [-80, -30, -35, -80]
        bed = [-100, -28, -40, -100]
        self.assertEqual(mix.frame_margin(cue, bed), 5)       # frame 2; the −80 tails are ignored

    def test_pauses(self):
        lv = [-60, -20, -20, -60, -60, -60, -20, -60, -20, -60]
        self.assertEqual(mix.pauses(lv, 0.1, -50, 0.3), [(0.3, 0.6)])   # the 0.1 s gap and the edges don't count


HTML = """<div id="root">
<audio id="sfx-s01-a-0" src="kit/sfx/tick.wav" data-start="1.1" data-duration="0.05" data-track-index="6" data-volume="0.3"></audio>
<audio id="sfx-s01-a-1" src="kit/sfx/whoosh.wav" data-start="5.018" data-duration="0.5" data-track-index="6" data-volume="0.4"></audio>
<audio id="vo-s01-a" src="vo/s01.wav" data-start="1.0" data-duration="11.52" data-track-index="5" data-volume="1"></audio>
</div>"""
CUES = [{"scene": "s01-a", "sfx": "tick", "t": 1.1, "volume": 0.3}, {"scene": "s01-a", "sfx": "whoosh", "t": 5.018, "volume": 0.4}]


class Html(unittest.TestCase):
    def test_parse_and_match(self):
        tags = mix.parse_audio(HTML)
        self.assertEqual([t["id"] for t in tags], ["sfx-s01-a-0", "sfx-s01-a-1", "vo-s01-a"])
        m = mix.match_cues(tags, CUES)
        self.assertEqual([(c["id"], c["name"], c["t"]) for c in m], [("sfx-s01-a-0", "tick", 1.1), ("sfx-s01-a-1", "whoosh", 5.018)])

    def test_match_fails_loudly(self):
        with self.assertRaises(mix.MixError):
            mix.match_cues(mix.parse_audio(HTML), CUES[:1])
        with self.assertRaises(mix.MixError):
            mix.match_cues(mix.parse_audio(HTML), [dict(CUES[0], sfx="pop"), CUES[1]])

    def test_rewrite_idempotent_and_vo_untouched(self):
        up = {"sfx-s01-a-1": {"start": 4.777, "volume": 0.12}}
        once = mix.rewrite_html(HTML, up)
        self.assertIn('data-start="4.777"', once)
        self.assertIn('data-volume="0.12"', once)
        self.assertEqual(mix.rewrite_html(once, up), once)
        self.assertEqual(once.splitlines()[3], HTML.splitlines()[3])     # the vo line
        with self.assertRaises(mix.MixError):
            mix.rewrite_html(HTML, {"vo-s01-a": {"start": 0, "volume": 0}})

    def test_lane_overlap(self):
        items = [{"id": "a", "start": 1.0, "duration": 0.05, "track": "6"},
                 {"id": "b", "start": 1.02, "duration": 0.5, "track": "6"},
                 {"id": "c", "start": 1.02, "duration": 0.5, "track": "7"}]
        self.assertEqual(mix.lane_overlaps(items), ["b"])

    def test_apply_idempotent_on_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            proj = Path(d)
            (proj / "review").mkdir()
            (proj / "index.html").write_text(HTML)
            (proj / "cues.json").write_text(json.dumps(CUES))
            cues = [{"id": "sfx-s01-a-0", "start": 1.098, "new_volume": 0.5},
                    {"id": "sfx-s01-a-1", "start": 4.777, "new_volume": 0.12}]
            (proj / "review" / "mix.json").write_text(json.dumps(
                {"schema_version": 1, "cues_sha": mix.sha(proj / "cues.json"),
                 "inputs_sha": mix.inputs_sha(proj, mix.parse_audio(HTML)), "cues": cues}))
            self.assertEqual(mix.apply(proj), ["sfx-s01-a-0", "sfx-s01-a-1"])
            first = (proj / "index.html").read_text()
            self.assertEqual(mix.apply(proj), [])
            self.assertEqual((proj / "index.html").read_text(), first)
            (proj / "vo").mkdir()
            (proj / "vo" / "s01.wav").write_bytes(b"a new take")          # a new voice take → stale solve
            with self.assertRaises(mix.MixError):
                mix.apply(proj)
            (proj / "vo" / "s01.wav").unlink()
            self.assertEqual(mix.apply(proj), [])
            (proj / "cues.json").write_text(json.dumps(CUES) + " ")         # a rebuild → stale solve
            with self.assertRaises(mix.MixError):
                mix.apply(proj)


def write_wav(path: Path, y: list[float], sr: int = SR) -> None:
    import array
    a = array.array("h", [max(-32767, min(32767, int(v * 32767))) for v in y])
    if sys.byteorder == "big":
        a.byteswap()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(a.tobytes())


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
class Smoke(unittest.TestCase):
    """solve → apply → apply → audibility on a 3 s project: a 'voice' of band noise with a gap, a tick and a whoosh."""

    def test_pipeline(self):
        import random
        rnd = random.Random(7)
        with tempfile.TemporaryDirectory() as d:
            proj = Path(d)
            for sub in ("vo", "kit/sfx", "review"):
                (proj / sub).mkdir(parents=True)
            voice = [0.0] * (3 * SR)
            for i in range(3 * SR):
                if not 1.2 * SR <= i < 1.9 * SR:                   # a 0.7 s pause
                    voice[i] = 0.3 * math.sin(2 * math.pi * 220 * i / SR) * (0.6 + 0.4 * math.sin(2 * math.pi * 4 * i / SR)) \
                        + 0.05 * (rnd.random() - 0.5)
            write_wav(proj / "vo" / "s01.wav", voice)
            write_wav(proj / "kit" / "sfx" / "tick.wav",
                      [0.7 * math.sin(2 * math.pi * 3000 * i / SR) * math.exp(-i / 200) for i in range(2400)])
            write_wav(proj / "kit" / "sfx" / "whoosh.wav",
                      [(rnd.random() - 0.5) * math.sin(math.pi * i / 9600) for i in range(9600)])
            html = HTML.replace('data-start="5.018"', 'data-start="1.5"').replace('data-duration="0.5"', 'data-duration="0.2"') \
                .replace('data-start="1.0" data-duration="11.52"', 'data-start="0" data-duration="3.0"').replace('data-duration="0.05"', 'data-duration="0.05"')
            (proj / "index.html").write_text(html)
            cues = [dict(CUES[0], t=1.1), dict(CUES[1], t=1.5)]
            (proj / "cues.json").write_text(json.dumps(cues))
            (proj / "timeline.json").write_text(json.dumps({"total": 3.0}))
            self.assertEqual(mix.main(["solve", str(proj)]), 0)
            m = json.loads((proj / "review" / "mix.json").read_text())
            self.assertEqual(m["schema_version"], 1)
            self.assertEqual({c["id"] for c in m["cues"]}, {"sfx-s01-a-0", "sfx-s01-a-1"})
            w = next(c for c in m["cues"] if c["name"] == "whoosh")
            self.assertGreater(w["shift_ms"], 50)                    # the whoosh peaks mid-file
            self.assertEqual(mix.main(["apply", str(proj)]), 0)
            once = (proj / "index.html").read_text()
            self.assertEqual(mix.main(["apply", str(proj)]), 0)
            self.assertEqual((proj / "index.html").read_text(), once)
            self.assertIn('id="vo-s01-a" src="vo/s01.wav" data-start="0" data-duration="3.0"', once)
            self.assertEqual(mix.main(["solve", str(proj)]), 0)      # re-solving after apply is stable
            self.assertEqual(json.loads((proj / "review" / "mix.json").read_text())["cues"], m["cues"])
            rc = mix.main(["audibility", str(proj)])
            r = json.loads((proj / "review" / "audibility.json").read_text())
            self.assertEqual(rc, 1 if r["fail"] else 0)
            self.assertEqual(len(r["pauses"]), 1)
            self.assertTrue(all(c["grade"] in ("UNMASKED", "AUDIBLE", "MASKED") for c in r["cues"]))


if __name__ == "__main__":
    unittest.main()


class Pronounce(unittest.TestCase):  # verbatim script, spoken form for TTS ("Bed_12" was read "underscore")
    def test_header_lexicon_sets_say_and_keeps_text(self):
        import tempfile
        import vo
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "SCRIPT.md"
            f.write_text("# S\n\n**Pronounce:** Bed_12 = Bed twelve\n**Pronounce:** Bed = X\n\n"
                         "## Line 1 — a (Frame 2)\n\n**File:** vo/s01.wav\n\n    Have you dug “Bed_12”? Bed.\n")
            ln = vo.parse_script(f)[0]
            self.assertEqual(ln["text"], "Have you dug “Bed_12”? Bed.")
            self.assertEqual(ln["say"], "Have you dug “Bed twelve”? X.")  # longest entry first

    def test_no_lexicon_says_the_text(self):
        import vo
        self.assertEqual(vo.spoken("as written", {}), "as written")


class NumberWords(unittest.TestCase):  # "eighty-five" was normalised to "eighty 5" and never matched "85"
    def test_tens_and_compounds(self):
        import vo
        self.assertEqual(vo.words("Row eighty-five, ninety and twenty one"), ["row", "85", "90", "and", "21"])
        self.assertEqual(vo.compare("Row eighty-five", "row 85")[0], [])

    def test_tens_then_zero_stays_apart(self):
        import vo
        self.assertEqual(vo.words("eighty zero"), ["80", "0"])


class VerbatimContractions(unittest.TestCase):  # Sarvam read the quote's "didn't" as "did not"; verify said ok
    def test_default_forgives_and_verbatim_flags(self):
        import vo
        self.assertEqual(vo.compare("it just didn’t say", "it just did not say")[0], [])
        self.assertTrue(vo.compare("it just didn’t say", "it just did not say", verbatim=True)[0])
        self.assertEqual(vo.compare("it just didn’t say", "it just didn't say", verbatim=True)[0], [])

    def test_header_turns_it_on(self):
        import tempfile
        import vo
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "SCRIPT.md"
            f.write_text("**Verbatim:** yes\n\n## Line 1 — a (Frame 2)\n\n**File:** vo/s01.wav\n\n    x\n")
            self.assertTrue(vo.parse_script(f)[0]["verbatim"])
