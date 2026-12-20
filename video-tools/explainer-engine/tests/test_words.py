"""Tests for words.py (script ↔ STT word alignment, SAY phrase times) and beatlint.py, with hand-made STT word lists.

Run (from the engine folder): python3 -m unittest discover -s tests   (no model, no audio)
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the engine root
import beatlint  # noqa: E402
import words  # noqa: E402


def stt(*items):
    """('word', start, end) triples → the transcribe_local.py word schema."""
    return [{"w": w, "start": s, "end": e, "speaker": None, "conf": 0.9} for w, s, e in items]


def even(text, t0=0.0, step=0.4):
    """Every token of `text` heard back to back, `step` seconds each."""
    return stt(*[(w, round(t0 + i * step, 3), round(t0 + (i + 1) * step - 0.05, 3))
                 for i, w in enumerate(text.split())])


LINE = "Compost feed the beds. NPK, PVC, the Potting Bench, Strawberry."


class Align(unittest.TestCase):
    def check_script_is_truth(self, text, res):
        self.assertEqual([w["w"] for w in res["words"]], text.split())
        self.assertEqual(" ".join(w["w"] for w in res["words"]), text)
        starts = [w["start"] for w in res["words"]]
        self.assertEqual(starts, sorted(starts))

    def test_perfect_match(self):
        heard = even(LINE)
        res = words.align(LINE, heard)
        self.check_script_is_truth(LINE, res)
        self.assertEqual(res["match"], 1.0)
        self.assertEqual(res["diff"], [])
        self.assertTrue(all(w["source"] == "stt" for w in res["words"]))
        self.assertEqual([(w["start"], w["end"]) for w in res["words"]], [(h["start"], h["end"]) for h in heard])

    def test_deterministic(self):
        heard = even(LINE)
        self.assertEqual(json.dumps(words.align(LINE, heard)), json.dumps(words.align(LINE, heard)))

    def test_dropped_word_is_interpolated_between_neighbours(self):
        heard = [w for w in even(LINE) if w["w"] != "PVC,"]
        res = words.align(LINE, heard)
        self.check_script_is_truth(LINE, res)
        pvc = res["words"][5]
        self.assertEqual((pvc["w"], pvc["source"]), ("PVC,", "interp"))
        self.assertGreaterEqual(pvc["start"], res["words"][4]["end"])
        self.assertLessEqual(pvc["end"], res["words"][6]["start"])
        self.assertAlmostEqual(res["match"], 9 / 10)
        self.assertEqual(res["diff"], [["PVC,", ""]])

    def test_inserted_filler_is_ignored(self):
        heard = even("Compost feed um the beds. NPK, PVC, uh the Potting Bench, Strawberry.")
        res = words.align(LINE, heard)
        self.check_script_is_truth(LINE, res)
        self.assertEqual(res["match"], 1.0)
        self.assertEqual(res["words"][2]["start"], heard[3]["start"])  # "the" after the filler

    def test_misheard_word_keeps_script_text(self):
        text = "and saves the original to the second brain, not just a link."
        heard = even(text.replace("brain,", "grain,"))
        res = words.align(text, heard)
        self.check_script_is_truth(text, res)
        brain = res["words"][7]
        self.assertEqual((brain["w"], brain["source"]), ("brain,", "interp"))
        self.assertEqual(res["diff"], [["brain,", "grain,"]])
        self.assertAlmostEqual(res["match"], 11 / 12, places=3)

    def test_known_accent_mishear_anchors(self):
        text = "old scripts, notes, cart PDFs. Every answer"
        res = words.align(text, even("old scripts, notes, card pdf, Every answer"))
        self.assertEqual(res["match"], 1.0)
        self.assertEqual([w["source"] for w in res["words"][3:5]], ["stt", "stt"])

    def test_digits_vs_spoken_numbers(self):
        text = "In 2024 the shed checked 12 trays every two hours."
        heard = even("In twenty twenty-four the shed checked twelve trays every 2 hours.")
        res = words.align(text, heard)
        self.check_script_is_truth(text, res)
        self.assertEqual(res["match"], 1.0)
        year = res["words"][1]
        self.assertEqual(year["source"], "stt")
        self.assertEqual((year["start"], year["end"]), (heard[1]["start"], heard[2]["end"]))
        # the other way round, and a cardinal reading of the year
        res = words.align("By twenty twenty-four it was done.", even("By 2024 it was done."))
        self.assertEqual(res["match"], 1.0)
        res = words.align("In 2024 it began.", even("In two thousand and twenty four it began."))
        self.assertEqual(res["match"], 1.0)
        self.assertEqual(words.number_values(["20", "20", "4"]), {2024})
        self.assertEqual(words.number_values(["1", "hundred", "5"]), {105})
        self.assertEqual(words.number_values(["the"]), set())

    def test_spacing_and_contractions(self):
        res = words.align("Compost: NPK and it's done.", even("Compost N P K and it is done."))
        self.assertEqual(res["match"], 1.0)
        self.check_script_is_truth("Compost: NPK and it's done.", res)

    def test_outlier_anchor_is_downgraded(self):
        text = "one two three four five six seven"
        heard = even(text)
        heard[3] = {**heard[3], "start": 5.0, "end": 5.3}  # "four" heard far too late (> 0.8 s off)
        res = words.align(text, heard)
        four = res["words"][3]
        self.assertEqual(four["source"], "interp")
        self.assertLess(abs(four["start"] - 1.2), 0.3)  # back where its neighbours put it
        self.assertAlmostEqual(res["match"], 6 / 7, places=3)
        # a small wobble (< 0.8 s) is kept
        heard[3] = {**heard[3], "start": 1.5, "end": 1.6}
        self.assertEqual(words.align(text, heard)["words"][3]["source"], "stt")

    def test_dash_token_has_no_anchor_and_no_vote(self):
        text = "The shed — then the board."
        res = words.align(text, even("The shed then the board."))
        self.check_script_is_truth(text, res)
        self.assertEqual(res["match"], 1.0)
        self.assertEqual(res["words"][2]["source"], "interp")

    def test_duration_clamps_the_tail(self):
        text = "one two three four"
        res = words.align(text, even("one two"), duration=0.9)
        self.assertTrue(all(w["end"] <= 0.9 for w in res["words"]))

    def test_loud_failures(self):
        with self.assertRaises(words.WordsError):
            words.align("some words", [])
        with self.assertRaises(words.WordsError):
            words.align("", even("hello"))


class PhraseTime(unittest.TestCase):
    def setUp(self):
        self.line = {"id": "s02", **words.align(LINE, even(LINE))}

    def test_found(self):
        self.assertEqual(words.phrase_time(self.line, "the Potting Bench"), (2.4, 3.55))
        self.assertEqual(words.phrase_time(self.line, "npk"), (1.6, 1.95))  # case and punctuation don't matter
        self.assertEqual(words.phrase_time(self.line["words"], "the"), (0.8, 1.15))  # first occurrence

    def test_missing_with_did_you_mean(self):
        with self.assertRaises(words.PhraseNotFound) as e:
            words.phrase_time(self.line, "the Potting Benchs")
        self.assertIn('Did you mean "the Potting Bench,"', str(e.exception))
        self.assertIn("s02", str(e.exception))
        with self.assertRaises(words.PhraseNotFound):
            words.phrase_time(self.line, "Sour")  # whole words only

    def test_quoted_and_possessive(self):
        text = "'Matched' means the other side's case."
        line = words.align(text, even("Matched means the other side's case."))
        self.assertEqual(words.phrase_time(line, "'Matched' means")[0], 0.0)
        self.assertEqual(words.phrase_time(line, "the other side's case")[0], 0.8)


class WordsFile(unittest.TestCase):
    def test_load_words_validates(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            with self.assertRaisesRegex(words.WordsError, "missing. Fix"):
                words.load_words(p)
            (p / "vo").mkdir()
            (p / "vo" / "words.json").write_text(json.dumps({"schema_version": 2, "lines": []}))
            with self.assertRaisesRegex(words.WordsError, "schema_version"):
                words.load_words(p)
            line = {"id": "s01", "text": LINE, "match": 1.0, "ok": True, **words.align(LINE, even(LINE))}
            (p / "vo" / "words.json").write_text(json.dumps({"schema_version": 1, "lines": [line]}))
            doc = words.load_words(p, check_wavs=False)
            self.assertEqual(words.line_words(doc, "s01", LINE)["id"], "s01")
            with self.assertRaisesRegex(words.WordsError, "did you mean s01"):
                words.line_words(doc, "s1")
            with self.assertRaisesRegex(words.WordsError, "reworded"):
                words.line_words(doc, "s01", LINE + " More.")

    def test_load_words_catches_a_new_take(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "vo").mkdir()
            wav = p / "vo" / "s01.wav"
            wav.write_bytes(b"take one")
            line = {"id": "s01", "text": LINE, "wav_sha256": words.sha256(wav), **words.align(LINE, even(LINE))}
            line.update(match=1.0, ok=True)
            (p / "vo" / "words.json").write_text(json.dumps({"schema_version": 1, "lines": [line]}))
            self.assertEqual(len(words.load_words(p)["lines"]), 1)
            wav.write_bytes(b"take two")
            with self.assertRaisesRegex(words.WordsError, "changed since its words were timed.*--only s01"):
                words.load_words(p)
            self.assertEqual(len(words.load_words(p, check_wavs=False)["lines"]), 1)


class BeatLint(unittest.TestCase):
    def setUp(self):
        self.line = {"id": "s02", **words.align(LINE, even(LINE))}  # speech runs 0.0–3.95 s

    def codes(self, found):
        return [(f["code"], f["phrase"]) for f in found]

    def test_clean(self):
        self.assertEqual(beatlint.lint_beats("s02-seeds", ["NPK", "PVC"], self.line, 0.4, 6.0), [])

    def test_say_missing(self):
        found = beatlint.lint_beats("s02-seeds", ["the Long Bench"], self.line, 0.4, 6.0)
        self.assertEqual(self.codes(found), [("say_missing", "the Long Bench")])
        self.assertEqual(found[0]["level"], "error")
        self.assertIn("Did you mean", found[0]["message"])

    def test_say_weak(self):
        heard = [w for w in even(LINE) if w["w"] != "PVC,"]
        line = {"id": "s02", **words.align(LINE, heard)}
        found = beatlint.lint_beats("s02-seeds", ["NPK", "PVC"], line, 0.4, 6.0)
        self.assertEqual(self.codes(found), [("say_weak", "PVC")])
        self.assertEqual(found[0]["level"], "warn")

    def test_say_in_tail_is_scene_local(self):
        # "Strawberry." starts 3.6 s into the clip; the voice starts 0.4 s into a 4.3 s scene → 4.0 s ≥ 4.3 − 0.5
        found = beatlint.lint_beats("s02-seeds", ["Strawberry", "NPK"], self.line, 0.4, 4.3)
        self.assertEqual(self.codes(found), [("say_in_tail", "Strawberry")])
        self.assertEqual(found[0]["t"], 4.0)
        self.assertEqual(beatlint.lint_beats("s02-seeds", ["Strawberry"], self.line, 0.4, 4.6), [])

    def test_repeats_checked_once_in_order(self):
        found = beatlint.lint_beats("x", ["zz", "NPK", "zz", "yy"], self.line, 0.0, 9.0)
        self.assertEqual(self.codes(found), [("say_missing", "zz"), ("say_missing", "yy")])

    def test_says_extracts_like_xv(self):
        self.assertEqual(beatlint.says('tl.to(a, {}, SAY("NPK")); tl.to(b, {}, SAY("\'Matched\' means")); SAY("NPK")'),
                         ["NPK", "'Matched' means"])


if __name__ == "__main__":
    unittest.main()
