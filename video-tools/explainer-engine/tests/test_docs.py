"""Docs and licence tooling: generated doc sections (docgen.py), third-party notices and licence allowlists
(libs.py, fonts.py), the font pin_reason and the folder overview READMEs.
Pure: no network, no browser.
"""
import json
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE))
import docgen  # noqa: E402
import fonts  # noqa: E402
import libs  # noqa: E402

DESK = """
    /* ---------- marks ---------- */
    // Highlighter sweep, left to right. It sits behind the words.
    // `sub` highlights one phrase.
    D.hl = (tl, t) => t;
    const x = 1;
    D.cam = (tl, t) => t;

    // Not attached: a blank line follows.

    D.pipe = (tl, t) => t;
    // A | in the text must not break the table.
    D.bar = (tl, t) => t;
  window.Desk = { keys, rng, version: "9" };
"""


class Docgen(unittest.TestCase):
    def test_comment_block_directly_above_a_helper(self):
        c = docgen.helper_comments(DESK)
        self.assertEqual(c["hl"], "Highlighter sweep, left to right. It sits behind the words. `sub` highlights one phrase.")
        self.assertEqual(c["cam"], "")  # code line above
        self.assertEqual(c["pipe"], "")  # blank line above
        self.assertEqual(docgen.first_sentence(c["hl"]), "Highlighter sweep, left to right.")
        self.assertEqual(docgen.first_sentence(c["bar"]), "A \\| in the text must not break the table.")
        self.assertEqual(len(docgen.first_sentence("word " * 100, 40)), 40)

    def test_render_lists_every_helper_and_the_scenes_that_call_it(self):
        out = docgen.render_kit_helpers(DESK, {"b": "<script>D.hl(tl, 0); // D.cam(tl, 1)</script>", "a": "<script>D.hl(tl, 0)</script>"})
        for h in ("D.bar", "D.cam", "D.hl", "D.pipe"):
            self.assertIn(f"`{h}`", out)
        self.assertIn("| `D.hl` | Highlighter sweep, left to right. | `a`, `b` |", out)
        self.assertIn("| `D.cam` | none | none |", out)  # named only in a comment: not a use
        self.assertIn("kit version 9", out)
        self.assertIn("`keys`, `rng`", out)
        self.assertEqual(out, docgen.render_kit_helpers(DESK, {"a": "<script>D.hl(tl, 0)</script>",
                                                                 "b": "<script>D.hl(tl, 0); // D.cam(tl, 1)</script>"}))

    def test_splice_replaces_only_between_markers(self):
        doc = "intro\n<!-- generated:x -->\nold\n<!-- /generated:x -->\nouter\n"
        self.assertEqual(docgen.splice(doc, "x", "new"), "intro\n<!-- generated:x -->\nnew\n<!-- /generated:x -->\nouter\n")
        self.assertEqual(docgen.splice(docgen.splice(doc, "x", "new"), "x", "new"), docgen.splice(doc, "x", "new"))
        for bad in ("no markers", "<!-- /generated:x --> <!-- generated:x -->", doc + doc):
            with self.assertRaises(SystemExit):
                docgen.splice(bad, "x", "new")

    def test_tests_section_reads_module_docstrings(self):
        out = docgen.render_tests({"test_b.py": '"""Second.\n\nmore"""', "test_a.py": '"""First line\ncontinued."""', "test_c.py": "x = 1"})
        self.assertLess(out.index("test_a.py"), out.index("test_b.py"))
        self.assertIn("| `test_a.py` | First line continued. |", out)
        self.assertIn("| `test_b.py` | Second. |", out)
        self.assertIn("| `test_c.py` | none |", out)

    def test_generated_sections_are_fresh(self):
        """Fails when desk.js, the demo scenes or a test docstring changed without `python3 docgen.py write`."""
        self.assertEqual(docgen.stale(), [], "run: python3 docgen.py write")

    def test_generated_helper_list_is_complete(self):
        import kitdemo
        text = (ENGINE / "README.md").read_text()
        for h in kitdemo.kit_helpers((ENGINE / "kit" / "desk.js").read_text()):
            self.assertIn(f"| `D.{h}` |", text)


class Notices(unittest.TestCase):
    def test_libs_notices_carry_version_source_and_licence_text(self):
        text = libs.notices(["roughjs", "d3", "d3"])
        self.assertEqual(text, libs.notices(["d3", "roughjs"]))
        self.assertLess(text.index("d3 7.9.0 (ISC)"), text.index("roughjs 4.6.6 (MIT)"))
        for e in libs.APPROVED.values():
            self.assertIn(e["source"], text)
            self.assertIn((libs.LIB / e["licence_file"]).read_text().strip()[:60], text)
        self.assertEqual(text.count("roughjs 4.6.6"), 1)
        self.assertEqual(libs.notices([]), "")
        with self.assertRaises(SystemExit) as cm:
            libs.notices(["d33"])
        self.assertIn("did you mean d3", str(cm.exception))

    def test_empty_licence_text_fails_loudly(self):
        with self.assertRaises(SystemExit):
            libs.notices_text(libs.resolve(["d3"]), lambda e: "  \n")

    def test_font_notices_one_block_per_family(self):
        m = {"source": "google/fonts", "commit": "c" * 40, "pin_reason": {"B Sans": "v3 sits 1 px high"},
             "files": [{"family": "B Sans", "weight": 700, "source": "ofl/bsans/B.ttf", "licence": "OFL-1.1", "licence_file": "LICENCES/b.txt"},
                       {"family": "B Sans", "weight": 400, "source": "ofl/bsans/B.ttf", "licence": "OFL-1.1", "licence_file": "LICENCES/b.txt"},
                       {"family": "A Mono", "weight": 400, "source": "apache/amono/A.ttf", "licence": "Apache-2.0", "licence_file": "LICENCES/a.txt"}]}
        text = fonts.notices_text(m, ["B Sans", "A Mono", "B Sans"], lambda rel: f"licence of {rel}")
        self.assertLess(text.index("A Mono (Apache-2.0)"), text.index("B Sans (OFL-1.1), weights 400, 700"))
        self.assertEqual(text.count("licence of LICENCES/b.txt"), 1)
        self.assertIn(f"google/fonts@{'c' * 40} ofl/bsans/B.ttf", text)
        self.assertIn("pinned: v3 sits 1 px high", text)
        self.assertNotIn("pinned", text.split("-" * 72)[0])  # A Mono has no pin
        with self.assertRaises(SystemExit):
            fonts.notices_text(m, ["B San"], lambda rel: "x")

    def test_real_font_notices(self):
        text = fonts.notices(["Special Elite", "Inter"])
        self.assertIn("Special Elite (Apache-2.0)", text)
        self.assertIn("Inter (OFL-1.1)", text)
        self.assertEqual(fonts.notices([]), "")


class Allowlists(unittest.TestCase):
    def test_every_vendored_thing_is_allowed(self):
        self.assertEqual([n for n, e in libs.APPROVED.items() if e["licence"] not in libs.LICENCE_ALLOWLIST], [])
        m = fonts.load_manifest()
        self.assertEqual([e["file"] for e in m["files"] + m["kit"] if e["licence"] not in fonts.LICENCE_ALLOWLIST], [])
        for why in list(libs.LICENCE_ALLOWLIST.values()) + list(fonts.LICENCE_ALLOWLIST.values()):
            self.assertTrue(why.strip())

    def test_pin_reason_validation(self):
        m = {"files": [{"family": "Inter"}]}
        self.assertEqual(fonts.pin_reason_problems(m), [])
        self.assertEqual(fonts.pin_reason_problems({**m, "pin_reason": {"Inter": "3.x renders 1 px high"}}), [])
        self.assertEqual(len(fonts.pin_reason_problems({**m, "pin_reason": ["Inter"]})), 1)
        errs = fonts.pin_reason_problems({**m, "pin_reason": {"Intr": "x", "Inter": "  "}})
        self.assertEqual(len(errs), 2)
        self.assertIn("did you mean Inter", " ".join(errs))
        self.assertEqual(fonts.pin_reason_problems(fonts.load_manifest()), [])


class FolderDocs(unittest.TestCase):
    def test_kit_readme_names_every_entry(self):
        text = (ENGINE / "kit" / "README.md").read_text()
        for p in sorted((ENGINE / "kit").iterdir()):
            if p.name.startswith(".") or p.name == "README.md":
                continue
            self.assertIn(f"`{p.name}" + ("/`" if p.is_dir() else "`"), text, f"kit/README.md: add a line for {p.name}")


if __name__ == "__main__":
    unittest.main()
