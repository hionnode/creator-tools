import contextlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import shoot


def make(path, color="gray", size="1080x1920", audio="sine=f=300:r=48000,volume=0.3", secs=3, vf=None):
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color={color}:s={size}:r=30:d={secs}"]
    cmd += ["-f", "lavfi", "-i", f"{audio}" ] if audio else []
    cmd += (["-vf", vf] if vf else []) + ["-t", str(secs), "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True)
    return path


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class Measure(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        shoot.DATA = self.d / "data"

    def topics(self, f):
        return {x["topic"] for x in shoot.measure(f)["look_at"]}

    def test_a_dark_wide_small_clip_is_flagged(self):
        m = shoot.measure(make(self.d / "a.mp4", "0x101010", "640x360"))
        self.assertEqual((m["shape"], m["fps"], m["sound"]), ("wide", 30.0, True))
        self.assertLess(m["light"]["average"], 10)
        self.assertLessEqual({"phone-settings", "window-light"}, {x["topic"] for x in m["look_at"]})

    def test_a_fine_silent_cutaway_only_mentions_sound(self):
        self.assertEqual(self.topics(make(self.d / "b.mp4", audio=None)), {"clean-audio"})

    def test_sideways_phone_video_counts_as_upright(self):
        src, out = make(self.d / "s.mp4", size="1920x1080"), self.d / "r.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", str(src), "-c", "copy", str(out)], check=True)
        m = shoot.measure(out)
        self.assertEqual((m["width"], m["height"], m["shape"]), (1080, 1920, "upright"))

    def test_brightness_jump_and_clipping(self):
        f = make(self.d / "c.mp4", "black", vf="geq=lum='if(lt(T,1.5),60,190)':cb=128:cr=128", audio="sine=f=300:r=48000,volume=20dB,volume=20dB")
        self.assertLessEqual({"exposure-lock", "audio-levels"}, self.topics(f))

    def test_hdr_brightness_is_not_read(self):
        f = self.d / "h.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=1080x1920:r=30:d=1", "-vf",
                        "setparams=color_trc=arib-std-b67:color_primaries=bt2020:colorspace=bt2020nc", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f)], check=True)
        m = shoot.measure(f)
        self.assertEqual((m.get("hdr"), m["light"]), (True, {}))

    def test_photo_and_not_a_video(self):
        p = self.d / "p.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=1080x1350", "-frames:v", "1", str(p)], check=True)
        m = shoot.measure(p)
        self.assertNotIn("seconds", m)
        self.assertEqual(m["look_at"], [])
        (self.d / "x.mp4").write_text("no")
        for f in (self.d / "x.mp4", self.d / "missing.mp4"):
            with self.assertRaises(shoot.Bad):
                shoot.measure(f)

    def test_check_note_log(self):
        def go(*a):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                shoot.run(list(a))
            return out.getvalue()
        f = str(make(self.d / "d.mp4"))
        with self.assertRaises(shoot.Bad):
            go("check", f, "--spot", "desk")
        self.assertIn("Still to find out", go("spot", "Desk", "--light", "window on the left"))
        go("spot", "desk", "--noise", "fan")
        self.assertEqual(json.loads((shoot.DATA / "spots.json").read_text()), [{"name": "Desk", "light": "window on the left", "noise": "fan"}])
        for i in (1, 2):
            got = json.loads(go("check", f, "--spot", "desk"))
            self.assertEqual(got["review"], i)
            self.assertTrue(Path(got["look"]).stat().st_size)
            with self.assertRaises(shoot.Bad):
                go("note", str(i), "--keep", "steady", "--fix", "closer", "--topic", "nope")
            go("note", str(i), "--keep", "steady", "--fix", "come closer", "--topic", "shot-sizes")
        self.assertIn("Comes up most: shot-sizes (2 times)", go("log"))


class Content(unittest.TestCase):
    def test_every_topic_named_by_the_tool_exists(self):
        T = shoot.topics()
        used = {d["topic"] for d in json.loads((shoot.ROOT / "drill.json").read_text())}
        used |= set(__import__("re").findall(r'add\("([a-z-]+)"', Path(shoot.__file__).read_text()))
        self.assertLessEqual(used, set(T))
        for k, t in T.items():
            self.assertTrue(all(t[x] for x in ("name", "means", "look_for", "fix")), k)
            self.assertIn(t["stage"], ("filming", "writing", "editing"))
            for v in t["videos"]:
                self.assertRegex(v["id"], r"^[\w-]{11}$")


if __name__ == "__main__":
    unittest.main()
