"""fonts.py pure parts: what families.json asks for, weight choice, @font-face output, manifest lookups."""
import importlib.util
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE))
import fonts  # noqa: E402


class Pure(unittest.TestCase):
    def test_plan_sorts_and_refuses_bad_weights(self):
        self.assertEqual(fonts.plan({"Inter": [700, 400, 700], "Anton": [400]}), {"Anton": [400], "Inter": [400, 700]})
        for bad in ([], [0], ["400"]):
            with self.assertRaises(SystemExit):
                fonts.plan({"Inter": bad})

    def test_reserved_font_name_is_found(self):
        tail = "\n\nThis Font Software is licensed under the SIL Open Font License, Version 1.1.\n\"Reserved Font Name\" refers to"
        self.assertEqual(fonts.reserved_name('Copyright 2017 IBM Corp. with Reserved Font Name "Plex"' + tail), "Plex")
        self.assertEqual(fonts.reserved_name("Copyright 2020 The Inter Project Authors" + tail), "")

    def test_dir_and_slug(self):
        self.assertEqual(fonts.family_dir("IBM Plex Sans"), "ibmplexsans")
        self.assertEqual(fonts.family_dir("Source Serif 4"), "sourceserif4")
        self.assertEqual(fonts.slug("Press Start 2P"), "PressStart2P")

    def test_nearest_weight(self):
        self.assertEqual(fonts.nearest([400], 700), 400)
        self.assertEqual(fonts.nearest([300, 400, 700], 600), 700)
        self.assertEqual(fonts.nearest([500, 700], 600), 700)  # tie → heavier
        with self.assertRaises(ValueError):
            fonts.nearest([], 400)

    def test_css_is_sorted_and_stable(self):
        e = [{"family": "Inter", "weight": 600, "file": "Inter-600.woff2"}, {"family": "Anton", "weight": 400, "file": "Anton-400.woff2"}]
        css = fonts.font_face_css(e)
        self.assertLess(css.index("Anton"), css.index("Inter"))
        self.assertIn("font-display:block;src:url('fonts/Inter-600.woff2') format('woff2')", css)
        self.assertEqual(css, fonts.font_face_css(list(reversed(e))))

    def test_unknown_family_suggests(self):
        m = {"files": [{"family": "Inter", "weight": 400, "file": "Inter-400.woff2"}]}
        with self.assertRaises(SystemExit) as cm:
            fonts.entries_for(m, ["Intre"])
        self.assertIn("did you mean Inter", str(cm.exception))


@unittest.skipUnless((fonts.LIB / "manifest.json").exists(), "fonts not fetched")
class Vendored(unittest.TestCase):
    def test_manifest_matches_files_and_families(self):
        self.assertEqual(fonts.check(), [])

    @unittest.skipUnless(importlib.util.find_spec("fontTools") and importlib.util.find_spec("brotli"), "needs the fonts extra")
    def test_instancing_is_deterministic(self):
        src = (ENGINE / "kit" / "fonts" / "ttf" / "IBMPlexSans-SemiBold.ttf").read_bytes()
        a, wa = fonts.build_weight(src, 700)
        b, wb = fonts.build_weight(src, 700)
        self.assertEqual((a, wa), (b, wb))
        self.assertEqual(wa, 600)  # a static cut keeps its own weight


if __name__ == "__main__":
    unittest.main()
