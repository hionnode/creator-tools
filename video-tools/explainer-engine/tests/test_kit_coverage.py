"""Every kit component has a demo that is also its test (pure; no browser).

The kit demo (kit/demo, built by `xv kit-demo`) is the showcase and the regression net at once: each scene shows
helpers in use, asserts what they are for with D.expect (checked in the headless build), and is recorded in
kit/demo/goldens.json (`xv kit-demo --check`). These tests keep that true as the kit grows:

- every `D.<name>` helper in desk.js is called in some demo scene, or is plumbing listed in PLUMBING with a reason;
- every pure `Desk.<name>` function is exercised by a node test in tests/;
- every demo scene asserts something (≥ 1 D.expect) and is listed in scenes.json, timeline.json and goldens.json.

A new helper without a demo, or a demo without a check, fails here.
"""
import json
import re
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE))
import kitdemo  # noqa: E402

KIT = ENGINE / "kit"
DEMO = KIT / "demo"

# Helpers that draw nothing on their own: setup, geometry and layering. Each still runs inside demos through the
# helpers that call it; the reason says why it gets no scene of its own.
PLUMBING = {
    "init": "sets a start state at t = 0; used by every helper that needs one",
    "allowOverlap": "marks deliberate layering for `hyperframes check`; no motion",
    "box": "map lookup (label → screen box); exercised by every map-driven helper",
    "lines": "map lookup of one phrase's line boxes; exercised by D.hl with `sub`",
    "pad": "box arithmetic",
    "union": "box arithmetic",
    "center": "box arithmetic",
    "find": "DOM lookup by text",
    "screen": "DOM lookup of a screen layer",
    "sfx": "queues a sound cue; no picture",
    "keys": "the pure Desk.keys, re-exported; tested in node and shown by keys-fold through D.keysEase",
}


strip_comments = kitdemo.strip_comments


def kit_helpers() -> list[str]:
    return kitdemo.kit_helpers((KIT / "desk.js").read_text())


def pure_functions() -> list[str]:
    return kitdemo.pure_functions((KIT / "desk.js").read_text())


def scene_code() -> dict[str, str]:
    return {f.stem: strip_comments(f.read_text()) for f in sorted((DEMO / "scenes").glob("*.html"))}


class Coverage(unittest.TestCase):
    def test_every_helper_has_a_demo_or_a_reason(self):
        code = "\n".join(scene_code().values())
        missing = [h for h in kit_helpers() if h not in PLUMBING and not re.search(r"\bD\.%s\b" % h, code)]
        self.assertEqual(missing, [], "kit helpers with no demo scene: add one to kit/demo/scenes (with D.expect), "
                                      "or list the helper in PLUMBING with a reason")

    def test_plumbing_names_are_real(self):
        self.assertEqual(sorted(set(PLUMBING) - set(kit_helpers())), [], "PLUMBING lists helpers desk.js no longer has")

    def test_every_pure_function_has_a_node_test(self):
        tests = "\n".join(p.read_text() for p in (ENGINE / "tests").glob("test_*.py"))
        untested = [f for f in pure_functions() if not re.search(r"\bD\.%s\(" % f, tests)]
        self.assertEqual(untested, [], "pure Desk functions no test calls (tests run them as D.<name>(...) in node)")

    def test_every_scene_asserts_something(self):
        bare = [sid for sid, c in scene_code().items() if "D.expect(" not in c]
        self.assertEqual(bare, [], "demo scenes with no D.expect: a showcase that checks nothing is not a test")

    def test_scene_lists_agree(self):
        files = set(scene_code())
        listed = {s["id"] for s in json.loads((DEMO / "scenes.json").read_text())}
        timeline = {s["id"] for s in json.loads((DEMO / "timeline.json").read_text())["scenes"]}
        goldens = set(json.loads((DEMO / "goldens.json").read_text())["scenes"])
        self.assertEqual(listed, files, "scenes.json vs kit/demo/scenes/*.html")
        self.assertEqual(timeline, files, "timeline.json vs kit/demo/scenes/*.html")
        self.assertEqual(goldens, files, "goldens.json vs the scenes: run `xv kit-demo --record` after adding one")

    def test_timeline_is_contiguous(self):
        t = json.loads((DEMO / "timeline.json").read_text())
        order = [s["id"] for s in json.loads((DEMO / "scenes.json").read_text())]
        self.assertEqual([s["id"] for s in t["scenes"]], order)
        at = 0.0
        for s in t["scenes"]:
            self.assertAlmostEqual(s["start"], at, places=6, msg=s["id"])
            at += s["duration"]
        self.assertAlmostEqual(t["total"], at, places=6)


def meta_table(desk_js: str) -> dict[str, dict]:
    """Desk.meta as written in desk.js: one line per helper, `name: { doc: "…", params: { p: "unit", … }, … },`."""
    body = re.search(r"const META = \{\n(.*?)\n  \};", desk_js, flags=re.S)
    out = {}
    for line in (body[1].splitlines() if body else []):
        m = re.match(r'\s+(\w+): \{ doc: "(.*?)", params: \{([^{}]*)\}', line)
        if m:
            out[m[1]] = {"doc": m[2], "params": re.findall(r"(\w+): \"", m[3])}
    return out


def signature_names(desk_js: str, helper: str) -> list[str] | None:
    """Parameter names of `D.<helper> = (…) =>` (positional and destructured options; not tl, rest or opts), or None
    when the helper is an alias (D.keys = keys)."""
    m = re.search(r"(?m)^\s*D\.%s = (\((?:.|\n)*?\)) =>" % helper, desk_js)
    if not m:
        return None
    def top(text):  # split at commas outside brackets (defaults hold objects and "rgba(…, …)")
        parts, depth, cur = [], 0, ""
        for ch in text:
            depth += ch in "{[("
            depth -= ch in "}])"
            if ch == "," and depth == 0:
                parts.append(cur.strip()); cur = ""
            else:
                cur += ch
        return [p for p in parts + [cur.strip()] if p]
    names = []
    for p in top(re.sub(r"//[^\n]*", "", m[1])[1:-1]):
        for q in top(p[1:p.rindex("}")]) if p.startswith("{") else [p]:
            n = re.match(r"(\.\.\.)?\s*(\w+)", q)
            if n and not n[1]:
                names.append(n[2])
    return [n for n in names if n not in ("tl", "opts")]


class Meta(unittest.TestCase):
    """Desk.meta (one-signature-many-outputs): one entry per D.* helper with a one-line doc and each
    parameter's unit, so the generated docs and argument checks read one table, not several hand lists."""

    def setUp(self):
        self.js = (KIT / "desk.js").read_text()
        self.meta = meta_table(self.js)

    def test_every_helper_has_an_entry_and_no_stale_ones(self):
        self.assertEqual(sorted(set(kit_helpers()) - set(self.meta)), [], "helpers with no Desk.meta entry")
        self.assertEqual(sorted(set(self.meta) - set(kit_helpers())), [], "Desk.meta entries for helpers desk.js no longer has")

    def test_docs_are_one_short_line(self):
        bad = [k for k, v in self.meta.items() if not v["doc"] or len(v["doc"]) > 120 or not v["doc"].endswith(".")]
        self.assertEqual(bad, [], "each doc is one sentence of at most 120 characters")

    def test_params_match_the_signature(self):
        """A renamed or added option must show up in the table, and the table must not name options that are gone."""
        drift = {}
        for h, v in self.meta.items():
            names = signature_names(self.js, h)
            if names is not None and sorted(names) != sorted(v["params"]):
                drift[h] = {"signature": sorted(names), "meta": sorted(v["params"])}
        self.assertEqual(drift, {})

    def test_the_table_is_parsed_whole(self):
        self.assertGreater(len(self.meta), 60, "meta_table parsed too few lines: the literal's format changed")


class StripComments(unittest.TestCase):
    def test_mentions_in_comments_do_not_count(self):
        c = strip_comments("<!-- D.swap -->\n// D.toast here\nconst u = 'https://x';  /* D.fly */ D.cam(tl)")
        self.assertNotIn("D.swap", c)
        self.assertNotIn("D.toast", c)
        self.assertNotIn("D.fly", c)
        self.assertIn("https://x", c)
        self.assertIn("D.cam", c)


class Describe(unittest.TestCase):
    def test_checks_and_summary_parse(self):
        html = """<script>
  // First line of the summary,
  // second line.
  const x = 1;
  D.expect(1.5, el, { x: 0 }, "lands at \\"zero\\"");
  // D.expect(9, el, { x: 0 }, "commented out");
  D.expect(end, cam, { scale: 1.8 }, "at a computed time");
</script>"""
        self.assertEqual(kitdemo.scene_summary(html), "First line of the summary, second line.")
        self.assertEqual(kitdemo.scene_checks(html), [{"t": 1.5, "label": 'lands at "zero"'}, {"t": "end", "label": "at a computed time"}])

    def test_describe_matches_the_demo(self):
        d = kitdemo.describe()
        self.assertEqual(d["schema_version"], 1)
        self.assertEqual([s["id"] for s in d["scenes"]], [s["id"] for s in json.loads((DEMO / "scenes.json").read_text())])
        self.assertTrue(all(s["checks"] for s in d["scenes"]), "every scene's checks parse (literal labels)")
        self.assertEqual(json.dumps(d, sort_keys=True), json.dumps(kitdemo.describe(), sort_keys=True), "deterministic")


if __name__ == "__main__":
    unittest.main()
