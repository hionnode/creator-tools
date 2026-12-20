"""Everything here is made by ffmpeg when the tests run: coloured pictures, and beeps where words would be."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cut  # noqa: E402


def ff(*a):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, a)], check=True)


def words(*said):
    """("Hello there.", start) -> words of 0.25 s, one every 0.3 s."""
    out = []
    for text, at in said:
        for i, w in enumerate(text.split()):
            out.append({"w": w, "start": round(at + i * .3, 3), "end": round(at + i * .3 + .25, 3)})
    return out


def beeps(ws):
    on = "+".join(f"between(t,{w['start']},{w['end']})" for w in ws)
    return f"aevalsrc='0.3*sin(2*PI*440*t)*({on})':s=48000"


TAKE1 = words(("Most tips fail at home.", .6), ("Most tips fail in your own home.", 3.0), ("Here is what works.", 6.5))
TAKE2 = words(("Face the window first.", .5), ("Then press record.", 3.2))        # a 1.5 s pause between


class Cut(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = cls.dir = Path(cls.tmp.name)
        os.environ["CUT_WORDS"] = str(d / "words")
        (d / "words").mkdir()
        for n, ws in (("take1", TAKE1), ("take2", TAKE2)):
            (d / "words" / f"{n}.words.json").write_text(json.dumps({"words": ws}))
        # a phone clip: stored sideways with a note to turn it, red at the top and blue at the bottom once upright
        ff("-f", "lavfi", "-i", "color=red:s=360x320:r=30:d=9", "-f", "lavfi", "-i", "color=blue:s=360x320:r=30:d=9", "-f", "lavfi", "-i", beeps(TAKE1),
           "-filter_complex", "[0][1]vstack,transpose=1[v]", "-map", "[v]", "-map", "2", "-t", 9, "-c:v", "libx264", "-pix_fmt", "yuv420p", d / "side.mp4")
        ff("-display_rotation", 90, "-i", d / "side.mp4", "-c", "copy", d / "take1.mp4")
        # HDR, 25 frames a second, wide, with uneven frame times and quieter sound
        ff("-f", "lavfi", "-i", "color=green:s=640x360:r=25:d=6", "-f", "lavfi", "-i", beeps(TAKE2), "-af", "volume=-15dB", "-vf",
           "setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc,select='not(eq(mod(n,7),3))'", "-fps_mode", "vfr", "-t", 6,
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc", d / "take2.mp4")
        ff("-f", "lavfi", "-i", "color=white:s=320x240:r=24:d=4", "-pix_fmt", "yuv420p", d / "hands.mp4")     # no sound at all
        ff("-f", "lavfi", "-i", "color=yellow:s=300x200", "-frames:v", 1, d / "photo.png")
        ff("-f", "lavfi", "-i", "sine=200:d=2", d / "music.wav")
        (d / "script.txt").write_text("Most tips fail in your own home.\nA line nobody filmed yet, sadly.\n")
        cut.DATA = d / "data"
        with contextlib.redirect_stderr(io.StringIO()):
            cls.p = cut.new("r", [str(d / f) for f in ("take1.mp4", "take2.mp4")], [str(d / f) for f in ("hands.mp4", "photo.png")],
                            str(d / "music.wav"), str(d / "script.txt"), None)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        os.environ.pop("CUT_WORDS")

    PLAN = {"lines": [{"from": "t1.2", "why": "clearer"}, {"from": "t2.1", "to": "t2.2"}],
            "cutaways": [{"src": "c1", "over": "t2.1", "in": .5, "seconds": 1, "why": "shows the window"}]}

    def plan(self, **kw):
        return cut.build(self.p, {**json.loads(json.dumps(self.PLAN)), **kw})

    def refuse(self, text, **kw):
        with self.assertRaises(cut.Bad) as c:
            self.plan(**kw)
        self.assertIn(text, str(c.exception))

    def cli(self, *a):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cut.main(list(a))
        return code, out.getvalue(), err.getvalue()

    def test_reading(self):
        s = self.p["sources"]
        self.assertEqual(list(s), ["t1", "t2", "c1", "c2"])
        self.assertEqual((s["t1"]["width"], s["t1"]["height"]), (360, 640))
        self.assertTrue(s["t2"]["hdr"])
        self.assertFalse(s["c1"]["audio"])
        self.assertEqual([x["text"] for x in s["t1"]["lines"]], ["Most tips fail at home.", "Most tips fail in your own home.", "Here is what works."])
        self.assertEqual(cut.takes(self.p), [["t1.1", "t1.2"]])
        text = cut.pack(self.p)
        self.assertIn("Most tips fail in your own home. -> t1.2", text)
        self.assertIn("sadly. -> not found", text)
        for k in s:
            self.assertTrue((cut.folder("r") / f"{k}.png").exists())

    def test_cuts_fall_in_quiet_and_keep_whole_words(self):
        e = self.plan()
        for c in e["clips"]:
            ws, end = self.p["sources"][c["src"]]["words"], c["a"] + c["n"] / 30
            self.assertLess(c["a"], ws[c["words"][0]]["start"])
            self.assertGreater(end, ws[c["words"][1] - 1]["end"])
            for w in ws:
                for edge in (c["a"], end):
                    self.assertFalse(w["start"] + .02 < edge < w["end"] - .02, (w, edge))

    def test_long_pause_is_shortened_not_removed(self):
        e = self.plan()
        a, b = e["clips"][1:]
        ws = self.p["sources"]["t2"]["words"]
        gap = (b["at"] / 30 + ws[4]["start"] - b["a"]) - (a["at"] / 30 + ws[3]["end"] - a["a"])
        self.assertAlmostEqual(gap, cut.KEPT_PAUSE, delta=.05)
        self.assertEqual(len(e["removed"]), 1)

    def test_nothing_extra_unless_asked(self):
        e = self.plan()
        self.assertFalse(e["music"] or e["clean_sound"] or e["match_light"])
        self.refuse("unknown setting 'zoom'", zoom=True)

    def test_refusals(self):
        self.refuse("not a line", lines=[{"from": "t1.9"}])
        self.refuse("go forward", lines=[{"from": "t1.2", "to": "t1.1"}])
        self.refuse("already uses", lines=[{"from": "t1.2"}, {"from": "t1.2"}])
        self.refuse("first_word", lines=[{"from": "t1.2", "first_word": 50}])
        ok = self.PLAN["cutaways"][0]
        self.refuse("no reason", cutaways=[{**ok, "why": " "}])
        self.refuse("overlap", cutaways=[ok, {**ok, "delay": .5}])
        self.refuse("only 4.0 s", cutaways=[{**ok, "in": 3.5}])
        self.refuse("outside the reel", cutaways=[{**ok, "over": "t2.2", "seconds": 4, "in": 0}])
        self.refuse("has no sound", cutaways=[{**ok, "sound": True}])
        self.refuse("not a line in this edit", cutaways=[{**ok, "over": "t1.1"}])
        self.refuse("nobody says", fix={"banana": "mango"})

    def test_words_can_be_trimmed(self):
        e = self.plan(lines=[{"from": "t1.2", "first_word": 2, "last_word": 5}], cutaways=[])
        self.assertEqual(" ".join(c[2] for c in e["cues"]), "Tips fail in your")
        self.assertIn("t1.2 Most own home.", cut.describe(self.p, e, {"lines": [{"from": "t1.2"}]}))

    def test_captions(self):
        e = self.plan(fix={"window": "Window"})
        self.assertIn("Face the Window first.", [c[2] for c in e["cues"]])
        for a, b in zip(e["cues"], e["cues"][1:]):
            self.assertLessEqual(a[1], b[0])
        self.assertTrue(all(len(c[2].split()) <= 6 for c in e["cues"]))

    def test_notes(self):
        away = [{"src": "c2", "over": "t1.2", "delay": i * .9, "seconds": .5, "why": "x"} for i in range(4)]
        e = self.plan(cutaways=away)
        text = " ".join(cut.notes(self.p, e))
        self.assertIn("like a clock", text)
        self.assertIn("Jump cut", text)

    def test_pieces_cover_every_frame(self):
        e = self.plan()
        at = 0
        for q in cut.pieces(e):
            self.assertEqual(q["at"], at)
            at += q["n"]
        self.assertEqual(at, e["frames"])

    def test_a_line_split_in_the_wrong_place_still_matches(self):
        self.assertGreaterEqual(cut.alike("Most filming tips fail because most", "filming tips fail because they assume you own a studio."), cut.SAME_LINE)
        self.assertGreaterEqual(cut.alike("Lock the exposure.", "Um, so, then lock the exposure, and record for ten seconds."), cut.SAME_LINE)
        self.assertLess(cut.alike("Face the window first.", "Then press record."), cut.SAME_LINE)

    def test_shots_without_pyscenedetect(self):
        ff("-f", "lavfi", "-i", "color=red:s=320x240:d=1.5", "-f", "lavfi", "-i", "color=blue:s=320x240:d=1.5", "-filter_complex", "concat=n=2", self.dir / "two.mp4")
        got = cut.find_shots(self.dir / "two.mp4", self.dir / "x.json", 3.0)
        self.assertEqual([round(s["start"], 1) for s in got], [0, 1.5])

    def test_whole_run(self):
        f = self.dir / "plan.json"
        away = self.PLAN["cutaways"] + [{"src": "c2", "over": "t2.2", "seconds": .5, "why": "the result", "fit": "whole"}]
        f.write_text(json.dumps({**self.PLAN, "cutaways": away, "music": True, "clean_sound": True, "match_light": True}))
        code, out, err = self.cli("plan", "r", "--file", str(f))
        self.assertEqual(code, 0, err)
        self.assertIn("Most tips fail at home.", out.split("Left out:")[1])
        code, _, err = self.cli("render", "r")
        self.assertEqual(code, 1)
        self.assertIn("isn't approved", err)
        self.assertEqual(self.cli("approve", "r")[0], 0)
        code, out, err = self.cli("render", "r")
        self.assertEqual(code, 0, err)
        got = json.loads(out)
        self.assertEqual(got["size"], "1080x1920")
        self.assertAlmostEqual(got["loudness_lufs"], -14, delta=1.5)

        e = cut.current("r")[2]
        video = cut.folder("r") / "r.mp4"

        def colour(frame, x, y):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-vf", f"select=eq(n\\,{frame}),crop=8:8:{x}:{y},scale=1:1,format=rgb24",
                                  "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
            return "".join("1" if v > 90 else "0" for v in raw)
        ps = cut.pieces(e)
        self.assertEqual((colour(10, 500, 200), colour(10, 500, 1800)), ("100", "001"))      # upright, top is red
        talk2 = next(q for q in ps if q["src"] == "t2")
        self.assertEqual(colour(talk2["at"] + 2, 500, 200), "010")
        for k, want in (("c1", "111"), ("c2", "110")):
            q = next(q for q in ps if q["src"] == k)
            self.assertEqual(colour(q["at"], 500, 960), want)                                 # first and last frame of each cutaway
            self.assertEqual(colour(q["at"] + q["n"] - 1, 500, 960), want)
            self.assertNotEqual(colour(q["at"] + q["n"], 500, 960), want)

        # the sound: every word's beep is where the edit says, under cutaways too
        ff("-i", video, "-ac", 1, "-ar", 16000, self.dir / "out.wav")
        with wave.open(str(self.dir / "out.wav")) as w:
            x = memoryview(w.readframes(w.getnframes())).cast("h")

        def level(t):
            i = int(t * 16000)
            return sum(abs(v) for v in x[i:i + 800]) / 800
        for c in e["clips"]:
            for w in self.p["sources"][c["src"]]["words"][slice(*c["words"])]:
                t = c["at"] / 30 + w["start"] - c["a"]
                self.assertGreater(level(t + .1), 1500, w)
                self.assertLess(level(t - .05 if w["start"] > c["a"] + .06 else t + .26), level(t + .1) * .5, w)

        f.write_text(json.dumps(self.PLAN))                                                   # any change needs a new yes
        self.cli("plan", "r", "--file", str(f))
        self.assertEqual(self.cli("render", "r")[0], 1)
        code, out, err = self.cli("render", "r", "--draft")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["size"], "540x960")

        code, out, err = self.cli("export", "r")
        self.assertEqual(code, 0, err)
        t = cut.folder("r") / "timeline"
        self.assertTrue(all((t / n).stat().st_size for n in ("timeline.fcpxml", "timeline.xml", "captions.srt")))

    def test_files_are_never_overwritten(self):
        code, _, err = self.cli("new", "r", str(self.dir / "take1.mp4"))
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)
        self.assertEqual(self.cli("pack", "../x")[0], 1)

    def test_a_plain_homebrew_ffmpeg_is_replaced_or_explained(self):
        from reel import workspace as W
        plain, full, path = self.dir / "plain", self.dir / "full", os.environ["PATH"]
        real = Path(shutil.which("ffmpeg")).resolve().parent
        for d in (plain, full):
            d.mkdir()
        (plain / "ffmpeg").write_text("#!/bin/sh\necho ' .. scale V->V'\n")
        (plain / "ffprobe").write_text("#!/bin/sh\n")
        for n in ("ffmpeg", "ffprobe"):
            (plain / n).chmod(0o755)
            (full / n).symlink_to(real / n)
        try:
            os.environ["PATH"] = f"{plain}:{path}"
            with mock.patch.object(W, "FULL_FFMPEG", ()):
                code, _, err = self.cli("new", "never", str(self.dir / "take1.mp4"))
                self.assertEqual(code, 1)
                self.assertIn("brew install ffmpeg-full", err)
                self.assertFalse(cut.folder("never").exists())
            with mock.patch.object(W, "FULL_FFMPEG", (full,)):
                self.assertEqual(W.use_full_ffmpeg(), [])
                self.assertEqual(shutil.which("ffmpeg"), str(full / "ffmpeg"))
        finally:
            os.environ["PATH"] = path

    def test_no_speech(self):
        code, _, err = self.cli("new", "quiet", str(self.dir / "hands.mp4"))
        self.assertEqual(code, 1)
        self.assertIn("no speech", err)
        self.assertFalse(cut.folder("quiet").exists())


if __name__ == "__main__":
    unittest.main()
