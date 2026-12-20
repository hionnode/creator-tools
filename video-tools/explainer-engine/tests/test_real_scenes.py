"""Real scenes as fixtures: every kit or format change must still load the scenes real videos are made of.

Kit demos test helpers one at a time; real scenes use them in the combinations videos actually need, with wiring no
hand-made fixture reproduces (idea seen in Graphite, which runs every document upgrade on its real demo artworks;
MIT/Apache-2.0). Each fixture is a frozen project folder (scenes.json, timeline.json, scenes/*.html,
FROZEN.json saying where it came from). This folder holds only the engine's own scenes:

  tests/fixtures/kit-demo     a frozen copy of the kit demo (kit/demo)

A project keeps its own frozen scenes in <project>/tests/fixtures/. Run them with

  XV_PROJECT=../my-project python3 -m unittest tests.test_real_scenes -v     (from the engine folder)

(XV_PROJECT may list several folders, separated by ':'). For every fixture, without a browser:
  - invariants.py finds no structural violation (scenes.json, timeline.json, fragments);
  - migrate.py upgrades its JSON without error, and a current-version file comes back unchanged;
  - every D.* helper and Desk.* function it calls exists in today's kit, or is listed as renamed in migrate.ALIASES
    (so a rename without an alias fails here, naming the scene and the helper);
  - xv's scene lint reports no errors.
Rendering the fixtures needs the project's design screens, so the headless build is the project's own
`./xv build` / `kit-demo --check`, not this test.
"""
import json
import os
import re
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE))
import invariants  # noqa: E402
import kitdemo  # noqa: E402
import migrate  # noqa: E402
import xv  # noqa: E402

CORE_FIXTURES = ENGINE / "tests" / "fixtures"
D_OWN = {"root", "cam", "drift", "over", "cursor", "MAP", "cues", "checks"}  # fields of the D object, not helpers


def fixture_roots() -> list[Path]:
    roots = [CORE_FIXTURES]
    for proj in filter(None, os.environ.get("XV_PROJECT", "").split(":")):
        f = Path(proj).resolve() / "tests" / "fixtures"
        if not f.is_dir():
            raise SystemExit(f"XV_PROJECT={proj}: no tests/fixtures/ there\n  fix: freeze some scenes into "
                             f"{f} (scenes.json, timeline.json, scenes/*.html, FROZEN.json)")
        roots.append(f)
    return roots


def fixtures() -> list[Path]:
    return sorted(d for r in fixture_roots() for d in r.iterdir() if (d / "scenes.json").is_file())


def names_used(code: str) -> tuple[set, set]:
    code = kitdemo.strip_comments(code)
    return (set(re.findall(r"(?<![\w.$])D\.(\w+)", code)) - D_OWN,
            set(re.findall(r"(?<![\w.$])Desk\.(\w+)", code)) - {"version", "scene"})


class RealScenes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        js = (ENGINE / "kit" / "desk.js").read_text()
        cls.helpers, cls.pure = set(kitdemo.kit_helpers(js)), set(kitdemo.pure_functions(js))
        cls.renamed = {(k, o) for k, o, _, _ in migrate.ALIASES}
        cls.fx = fixtures()

    def test_the_core_corpus_is_there(self):
        """Vacuity guard: an empty or moved fixtures folder must fail, not pass with nothing checked."""
        names = {f.name for f in self.fx}
        self.assertIn("kit-demo", names)
        n = sum(len(list((f / "scenes").glob("*.html"))) for f in self.fx)
        self.assertGreaterEqual(n, 30, f"only {n} frozen scenes found")

    def test_every_fixture_says_where_it_came_from(self):
        for f in self.fx:
            with self.subTest(fixture=f.name):
                meta = json.loads((f / "FROZEN.json").read_text())
                self.assertEqual(meta["schema_version"], 1)
                self.assertTrue(meta["from"] and meta["frozen"])

    def test_invariants_hold(self):
        for f in self.fx:
            with self.subTest(fixture=f.name):
                r = invariants.check(f, derived=False)
                self.assertEqual(r["violations"], [], f"{f.name}: invariant violations")
                self.assertGreater(r["checked"].get("fragments", 0), 0, f"{f.name}: no scene checked")

    def test_migration_loads_and_current_files_do_not_change(self):
        for f in self.fx:
            for kind, name in migrate.FILES.items():
                if not (f / name).exists():
                    continue
                with self.subTest(fixture=f.name, file=name):
                    raw = json.loads((f / name).read_text())
                    doc, changes = migrate.upgrade(kind, raw)
                    if migrate.version(raw) == migrate.CURRENT[kind] or migrate.version(raw) in migrate.LEGACY.get(kind, ()):
                        self.assertEqual(changes, [], f"{f.name}/{name}: upgrading a current file changed it")
                        self.assertEqual(doc, raw)

    def test_every_helper_called_exists_or_is_renamed(self):
        for f in self.fx:
            for s in sorted((f / "scenes").glob("*.html")):
                with self.subTest(scene=f"{f.name}/{s.name}"):
                    d_names, desk_names = names_used(s.read_text())
                    gone = sorted({f"D.{n}" for n in d_names if n not in self.helpers and ("helper", n) not in self.renamed}
                                  | {f"Desk.{n}" for n in desk_names if n not in self.pure and ("pure", n) not in self.renamed})
                    self.assertEqual(gone, [], f"{f.name}/{s.name} calls names the kit no longer has: add each to "
                                               "migrate.ALIASES (old → new) or restore it")

    def test_scene_lint_has_no_errors(self):
        for f in self.fx:
            tl = {r["id"]: r for r in json.loads((f / "timeline.json").read_text())["scenes"]}
            for sid, row in tl.items():
                with self.subTest(scene=f"{f.name}/{sid}"):
                    errs = [m for lvl, m in xv.lint_scene(f, sid, row.get("text", "")) if lvl == "error"]
                    self.assertEqual(errs, [])


if __name__ == "__main__":
    unittest.main()
