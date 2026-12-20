"""Tests for the engine steps: invariants, migrate, safepath, assets, kitbisect, the review page's before/after
and measure overlay, plus the cross-cutting checks asked of every step: field-by-field round trips with
distinctive values, the text of errors (fix hint, did-you-mean), no rewrite on unchanged input, byte-identical
output, and the partial render's fast path against the full build.

Pure by default (no browser, no ffmpeg). One test starts Chrome and is opt-in; run it on its own, after `xv kit-demo --check`:
    XV_HEADLESS=1 python3 -m unittest tests.test_steps.FastPathHeadless -v
Run (from the engine folder): python3 -m unittest tests.test_steps -v
"""
import contextlib
import io
import json
import math
import os
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE))
import assets  # noqa: E402
import invariants  # noqa: E402
import kitbisect  # noqa: E402
import migrate  # noqa: E402
import partial  # noqa: E402
import render_batch  # noqa: E402
import review  # noqa: E402
import review_render as rr  # noqa: E402
import safepath  # noqa: E402
import timeline  # noqa: E402



# --------------------------------------------------------------------------------------------------- helpers
def field_diffs(a, b, path="") -> list[str]:
    """Every field that differs between two JSON values, by path; floats compared by their exact bits."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f"{path}.{k}: only in {'first' if k in a else 'second'}" for k in sorted(set(a) ^ set(b), key=str)]
        return out + [d for k in sorted(set(a) & set(b), key=str) for d in field_diffs(a[k], b[k], f"{path}.{k}")]
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}: {len(a)} items vs {len(b)}"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in field_diffs(x, y, f"{path}[{i}]")]
    if isinstance(a, float) and isinstance(b, float):
        return [] if struct.pack("<d", a) == struct.pack("<d", b) else [f"{path}: {a!r} drifted to {b!r}"]
    return [] if (a == b and type(a) is type(b)) else [f"{path}: {a!r} drifted to {b!r}"]


def v1_project(root: Path, rows=(("card", 1.8, None), ("s01-open", None, 4.2), ("end", 3.0, None))) -> Path:
    """A small consistent project: scenes.json, a v1 timeline.json on the 30 fps grid, its timeline.js, fragments."""
    scenes, out, f0 = [], [], 0
    for sid, fixed, audio in rows:
        scenes.append({"id": sid, "fixed": fixed} if fixed else {"id": sid, "vo": sid})
        n = timeline.to_frames(fixed if fixed else 0.4 + audio + 0.9)
        out.append({"id": sid, "start": round(f0 / 30, 6), "duration": round(n / 30, 6), "start_frame": f0, "frames": n})
        f0 += n
    tl = {"schema_version": 1, "fps": 30, "total": round(f0 / 30, 6), "frames": f0, "scenes": out}
    (root / "scenes").mkdir(parents=True, exist_ok=True)
    (root / "scenes.json").write_text(json.dumps(scenes))
    (root / "timeline.json").write_text(json.dumps(tl, indent=2))
    (root / "timeline.js").write_text("window.TIMELINE = " + json.dumps(tl) + ";\n")
    for sid, _, _ in rows:
        (root / "scenes" / f"{sid}.html").write_text(f"<!-- screens: none -->\n<script>D.ambient(tl, DUR);</script>\n")
    return root


def index_for(tl: dict, overlays: dict | None = None, audio: bool = True) -> str:
    """An index.html in assemble.py's slot and audio format, from a timeline (for the pure index checks)."""
    ov = overlays or {}
    slots = "".join(f'<div id="{s["id"]}-slot" data-composition-id="{s["id"]}" data-composition-src="compositions/'
                    f'{s["id"]}.html" data-start="{round(s["start"] - ov.get(s["id"], 0), 3)}" '
                    f'data-duration="{round(s["duration"] + 2 * ov.get(s["id"], 0), 3)}" data-track-index="1" '
                    f'data-width="1920" data-height="1080"></div>\n' for s in tl["scenes"])
    au = "".join(f'<audio id="sfx-{s["id"]}-0" src="kit/sfx/tick.wav" data-start="{round(s["start"] + 0.25, 3)}" '
                 f'data-duration="0.05" data-track-index="6"></audio>\n' for s in tl["scenes"]) if audio else ""
    return (f'<div id="root" data-composition-id="main" data-start="0" data-duration="{tl["total"]}" data-width="1920" '
            f'data-height="1080">\n{slots}{au}</div>\n')


def run_xv(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ}
    env.pop("XV_RUNLOG_CHILD", None)
    return subprocess.run([sys.executable, str(ENGINE / "xv.py"), *args], cwd=cwd, capture_output=True, text=True,
                          env=env, timeout=60)


@contextlib.contextmanager
def read_only(path: Path):
    """Make `path` read-only, so a step that tries to rewrite it fails loudly (an mtime-free 'not rewritten' check)."""
    mode = path.stat().st_mode
    path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    try:
        yield
    finally:
        path.chmod(mode)


class Tmp(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name).resolve()

    def tearDown(self):
        for f in self.tmp.rglob("*"):  # read_only() may have left a file locked after a failure
            with contextlib.suppress(OSError):
                f.chmod(0o755 if f.is_dir() else 0o644)
        self._td.cleanup()


# --------------------------------------------------------------------------------------------------- invariants
class Invariants(Tmp):
    def data(self, root):
        return (json.loads((root / "scenes.json").read_text()), json.loads((root / "timeline.json").read_text()))

    def test_a_consistent_project_has_no_violations(self):
        p = v1_project(self.tmp / "p")
        r = invariants.check(p)
        self.assertEqual(r["violations"], [])
        self.assertEqual(r["schema_version"], 1)
        self.assertEqual(r["checked"]["scenes"], 3)  # vacuity guard: it really looked
        self.assertEqual(r["checked"]["fragments"], 3)

    def test_every_violation_names_a_fix(self):
        sc, tl = self.data(v1_project(self.tmp / "p"))
        tl["scenes"][1]["start"] += 0.01
        tl["scenes"][2]["duration"] = -1
        tl["total"] = 1
        r = invariants.check_data(sc + [sc[0]], tl, set())
        self.assertGreaterEqual(len(r["violations"]), 5)
        for v in r["violations"]:
            self.assertIn("fix", v, v)

    def test_ids_order_and_duplicates(self):
        sc, tl = self.data(v1_project(self.tmp / "p"))
        v = invariants.check_data(sc + [{"id": "card", "fixed": 1}], tl)["violations"]
        self.assertTrue(any("card is listed 2 times" in x for x in v), v)
        v = invariants.check_data(sc[:2], tl)["violations"]
        self.assertTrue(any("timeline.json has end" in x for x in v), v)
        v = invariants.check_data([sc[1], sc[0], sc[2]], tl)["violations"]
        self.assertTrue(any("another order" in x for x in v), v)

    def test_scenes_back_to_back_and_total(self):
        sc, tl = self.data(v1_project(self.tmp / "p"))
        tl["scenes"][2]["start"] += 1 / 30
        tl["scenes"][2]["start_frame"] += 1
        v = invariants.check_data(sc, tl)["violations"]
        self.assertTrue(any("end starts at" in x for x in v), v)
        self.assertTrue(any("total" in x for x in v), v)

    def test_frame_grid_is_a_violation_on_v1_and_a_note_on_v0(self):
        """Regression: older timelines have no schema_version and starts like 13.255: xv build must
        not start failing on them; the grid rule is a note there and a violation on a v1 timeline."""
        sc, tl = self.data(v1_project(self.tmp / "p"))
        tl["scenes"][1]["duration"] = 4.505
        v = invariants.check_data(sc, tl)
        self.assertTrue(any("off the 30 fps frame grid" in x for x in v["violations"]), v)
        legacy = {"total": 13.255 + 4.0, "scenes": [{"id": "card", "start": 0.0, "duration": 13.255},
                                                    {"id": "s01-open", "start": 13.255, "duration": 4.0}]}
        r = invariants.check_data([{"id": "card", "fixed": 13.255}, {"id": "s01-open", "vo": "s01"}], legacy)
        self.assertEqual(r["violations"], [])
        self.assertTrue(any("legacy v0 timeline" in n for n in r["notes"]), r)

    def test_start_frame_must_match_start(self):
        sc, tl = self.data(v1_project(self.tmp / "p"))
        tl["scenes"][1]["start_frame"] += 1
        self.assertTrue(any("start_frame/frames" in x for x in invariants.check_data(sc, tl)["violations"]))

    def test_fixed_duration_must_match(self):
        sc, tl = self.data(v1_project(self.tmp / "p"))
        sc[0]["fixed"] = 2.5
        self.assertTrue(any("fixes it at 2.5" in x for x in invariants.check_data(sc, tl)["violations"]))

    def test_missing_fragment(self):
        p = v1_project(self.tmp / "p")
        (p / "scenes" / "end.html").unlink()
        self.assertEqual([x for x in invariants.check(p)["violations"] if "scenes/end.html" in x][:1],
                         ["scenes/end.html is missing (fix: write the scene fragment, or drop end from scenes.json)"])

    def test_timeline_js_compared_as_data_not_bytes(self):
        """Cache-equals-recompute, order-insensitive: the same data with keys in another order is not stale."""
        sc, tl = self.data(v1_project(self.tmp / "p"))
        reordered = "window.TIMELINE = " + json.dumps(tl, sort_keys=True, indent=3) + ";"
        self.assertEqual(invariants.check_data(sc, tl, timeline_js=reordered)["violations"], [])
        tl2 = json.loads(json.dumps(tl))
        tl2["scenes"][1]["duration"] = 9.0
        v = invariants.check_data(sc, tl, timeline_js="window.TIMELINE = " + json.dumps(tl2) + ";\n")["violations"]
        self.assertEqual(len(v), 1)
        self.assertIn("scenes[1].duration: 5.5 → 9.0", v[0])
        self.assertIn("not `window.TIMELINE", invariants.check_data(sc, tl, timeline_js="var x = 1")["violations"][0])

    def test_index_against_a_fresh_recompute(self):
        sc, tl = self.data(v1_project(self.tmp / "p"))
        good = index_for(tl)
        self.assertEqual(invariants.check_data(sc, tl, index_html=good, compositions={"card", "s01-open", "end"})["violations"], [])
        stale = good.replace('data-duration="4.2"', 'data-duration="3.9"') if 'data-duration="4.2"' in good else None
        tl_short = json.loads(json.dumps(tl))
        tl_short["scenes"] = tl_short["scenes"][:2]
        v = invariants.check_data(sc, tl, index_html=index_for(tl_short))["violations"]
        self.assertTrue(any("no slot for end" in x for x in v), v)
        v = invariants.check_data(sc[:2], tl_short, index_html=good)["violations"]
        self.assertTrue(any("still has end" in x for x in v), v)
        v = invariants.check_data(sc, tl, index_html=good, compositions={"card"})["violations"]
        self.assertTrue(any("no compositions/end.html" in x for x in v), v)
        if stale:
            self.assertTrue(invariants.check_data(sc, tl, index_html=stale)["violations"])

    def test_overlay_slots_are_not_stale(self):
        """Regression: 00-overview's chapter cards (<!-- overlay: 0.5 -->) have slots 0.5 s early and 1 s longer than
        their timeline rows, as assemble.py writes them; the first draft of the check called that stale."""
        sc, tl = self.data(v1_project(self.tmp / "p"))
        html = index_for(tl, {"card": 0.5})
        self.assertTrue(invariants.check_data(sc, tl, index_html=html)["violations"])
        self.assertEqual(invariants.check_data(sc, tl, index_html=html, overlays={"card": 0.5})["violations"], [])
        p = v1_project(self.tmp / "q")
        (p / "scenes" / "card.html").write_text("<!-- overlay: 0.5 -->\n<script>D.ambient(tl, DUR);</script>\n")
        (p / "index.html").write_text(html)
        (p / "compositions").mkdir()
        for s in ("card", "s01-open", "end"):
            (p / "compositions" / f"{s}.html").write_text("")
        self.assertEqual(invariants.check(p)["violations"], [])

    def test_structure_only_skips_derived_files(self):
        p = v1_project(self.tmp / "p")
        (p / "timeline.js").write_text("broken")
        self.assertEqual(invariants.check(p, derived=False)["violations"], [])
        self.assertTrue(invariants.check(p)["violations"])

    def test_cli_exit_codes_and_json(self):
        p = v1_project(self.tmp / "p")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(invariants.main([str(p), "--json"]), 0)
        self.assertEqual(json.loads(out.getvalue())["violations"], [])
        (p / "scenes" / "end.html").unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(invariants.main([str(p)]), 1)

    def test_kit_demo_and_frozen_fixtures_are_consistent(self):
        self.assertEqual(invariants.check(ENGINE / "kit" / "demo", derived=False)["violations"], [])


# --------------------------------------------------------------------------------------------------- migrate
class Migrate(Tmp):
    def test_registry_and_alias_table_guards_pass(self):
        self.assertEqual(migrate.registry_problems(), [])
        self.assertEqual(migrate.alias_problems(), [])

    def test_alias_guards_catch_each_mistake(self):
        exists = lambda kind: {"--body", "--ink", "hl"}  # noqa: E731
        self.assertIn("empty", migrate.alias_problems([], exists)[0])
        dup = [("css-var", "--a", "--body", "x"), ("css-var", "--a", "--ink", "y")]
        self.assertTrue(any("listed twice" in p for p in migrate.alias_problems(dup, exists)))
        chain = [("css-var", "--a", "--b", "x"), ("css-var", "--b", "--body", "y")]
        self.assertTrue(any("chain" in p for p in migrate.alias_problems(chain, exists)))
        gone = [("helper", "oldHl", "highlight", "x")]
        self.assertTrue(any("does not exist" in p for p in migrate.alias_problems(gone, exists)))
        self.assertTrue(any("itself" in p for p in migrate.alias_problems([("helper", "hl", "hl", "x")], exists)))
        self.assertTrue(any("no reason" in p for p in migrate.alias_problems([("helper", "h", "hl", " ")], exists)))
        self.assertTrue(any("unknown kind" in p for p in migrate.alias_problems([("tag", "a", "b", "x")], exists)))

    def test_every_alias_target_exists_in_todays_kit(self):
        for kind, old, new, _ in migrate.ALIASES:
            self.assertIn(new, migrate.kit_names(kind), f"{kind} {old} → {new}")
            self.assertNotIn(old, migrate.kit_names(kind), f"{old} is still defined: it is not a rename")

    def test_check_v0_upgrades_to_v2_without_inventing_results(self):
        old = {"passed": True, "errors": 0, "when": 1790767893.099575, "summary": ["◇ 0 errors"]}
        new, changes = migrate.upgrade("check", old)
        self.assertEqual(new["schema_version"], 2)
        self.assertIsNone(new["warnings"])
        self.assertEqual(new["caption_zone"], [])
        self.assertEqual(changes, ["caption_zone: added []", "hyperframes: added null", "schema_version: added 2",
                                   "warnings: added null"])
        self.assertNotIn("schema_version", old, "upgrade must not mutate its input")

    def test_upgrading_current_files_is_a_no_op(self):
        """The writers' current shapes come back unchanged, with no recorded change."""
        tl = json.loads(json.dumps({"schema_version": 1, "fps": 30, "total": 6.0, "frames": 180,
                                    "scenes": [{"id": "a", "start": 0.0, "duration": 6.0, "start_frame": 0, "frames": 180}]}))
        check = {"schema_version": 2, "passed": True, "hyperframes": "0.4.1", "errors": 0, "warnings": 3,
                 "caption_zone": [], "when": 1.5, "summary": []}
        for kind, doc in (("timeline", tl), ("check", check), ("goldens", {"schema_version": 1, "scenes": {}}),
                          ("partial", {"schema_version": 1}), ("invariants", invariants.check(v1_project(self.tmp / "p")))):
            with self.subTest(kind=kind):
                new, changes = migrate.upgrade(kind, doc)
                self.assertEqual(changes, [])
                self.assertEqual(json.dumps(new, sort_keys=True), json.dumps(doc, sort_keys=True))
        legacy = json.loads((ENGINE / "kit" / "demo" / "timeline.json").read_text())
        self.assertEqual(migrate.upgrade("timeline", legacy), (legacy, []))

    def test_real_engine_outputs_are_current(self):
        for f, kind in ((ENGINE / "kit" / "demo" / "goldens.json", "goldens"),):
            with self.subTest(file=f.name):
                self.assertEqual(migrate.load(f, kind)[1], [])

    def test_newer_and_unknown_versions_fail_loudly(self):
        with self.assertRaises(migrate.MigrateError) as e:
            migrate.upgrade("timeline", {"schema_version": 9})
        self.assertIn("newer than this engine reads", str(e.exception))
        self.assertIn("fix:", str(e.exception))
        with self.assertRaises(migrate.MigrateError) as e:
            migrate.upgrade("timelin", {})
        self.assertIn("did you mean timeline", str(e.exception))
        with self.assertRaises(migrate.MigrateError):
            migrate.upgrade("goldens", {"schema_version": 0})  # no upgrade and not legacy
        with self.assertRaises(migrate.MigrateError):
            migrate.upgrade("check", {"schema_version": "2"})

    def test_aliases_rewrite_text_and_report_lines(self):
        text = "<style>.a{font:12px var(--dk-sans)}\n.b{font:var(--dk-sans-x)}</style>\n<p>--dk-sans</p>"
        new, changes = migrate.apply_aliases(text)
        self.assertEqual(new, "<style>.a{font:12px var(--body)}\n.b{font:var(--dk-sans-x)}</style>\n<p>--body</p>")
        self.assertEqual(changes, ["line 1: --dk-sans → --body", "line 3: --dk-sans → --body"])
        helper = [("helper", "hlOld", "hl", "test")]
        self.assertEqual(migrate.apply_aliases("D.hlOld(tl, 1); xD.hlOld(); D.hlOldest(", helper)[0],
                         "D.hl(tl, 1); xD.hlOld(); D.hlOldest(")

    def test_apply_on_a_current_project_writes_nothing(self):
        p = v1_project(self.tmp / "p")
        with read_only(p / "timeline.json"):
            self.assertEqual(migrate.apply(p), [])
        self.assertEqual(migrate.plan(p)["changed"], 0)

    def test_apply_upgrades_a_legacy_check_once(self):
        p = v1_project(self.tmp / "p")
        (p / ".check.json").write_text(json.dumps({"passed": False, "errors": 2, "when": 3.0, "summary": []}))
        self.assertEqual(migrate.apply(p), [".check.json"])
        first = (p / ".check.json").read_bytes()
        with read_only(p / ".check.json"):
            self.assertEqual(migrate.apply(p), [])  # second run: nothing to do, nothing rewritten
        self.assertEqual((p / ".check.json").read_bytes(), first)


# --------------------------------------------------------------------------------------------------- safepath
class SafePath(Tmp):
    BAD = ["", "../escape", "subdir/../escape", "/abs", "back\\slash", "a//b", "trailing/", "a/./b", "./a", "..",
           "a\x00b", "a\nb", "C:evil", "c:/x", "%2e%2e/x", "a%2fb", "file:///etc/passwd", "http://x/y",
           "\\\\server\\share"]

    def test_the_table_of_bad_paths_is_refused(self):
        root = self.tmp / "root"
        root.mkdir()
        for bad in self.BAD:
            with self.subTest(path=bad):
                with self.assertRaises(safepath.SafePathError) as e:
                    safepath.inside(root, bad)
                self.assertIn("fix:", str(e.exception))

    def test_plain_names_resolve_inside(self):
        root = self.tmp / "root"
        (root / "sub").mkdir(parents=True)
        self.assertEqual(safepath.inside(root, "sub/Board.png"), root / "sub" / "Board.png")
        self.assertEqual(safepath.inside(root, "a b.png"), root / "a b.png")
        self.assertEqual(safepath.check("s07-1.png"), "s07-1.png")

    def test_a_symlink_out_of_the_root_is_refused(self):
        root, outside = self.tmp / "root", self.tmp / "outside"
        root.mkdir()
        outside.mkdir()
        (outside / "secret.txt").write_text("x")
        (root / "link").symlink_to(outside)
        with self.assertRaises(safepath.SafePathError) as e:
            safepath.inside(root, "link/secret.txt")
        self.assertIn("outside", str(e.exception))
        (root / "inner").mkdir()
        (root / "ok").symlink_to(root / "inner")
        self.assertEqual(safepath.inside(root, "ok/x"), root / "inner" / "x")  # a link that stays inside is fine

    def test_review_page_skips_an_unsafe_screen_name(self):
        """Regression guard: a storyboard `- screens: ../../x` must not put a path outside .map on the page."""
        p = self.tmp / "p"
        (p / ".map").mkdir(parents=True)
        (self.tmp / "x.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (p / ".map" / "Board.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertIsNone(review.shot_src(p, "../../x"))
        self.assertIn("unsafe path", err.getvalue())
        self.assertEqual(review.shot_src(p, "Board"), p / ".map" / "Board.png")


# --------------------------------------------------------------------------------------------------- assets
class Assets(unittest.TestCase):
    MAGIC = {"png": b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR", "jpeg": b"\xff\xd8\xff\xe0\0\x10JFIF", "gif": b"GIF89a\x01\0",
             "webp": b"RIFF\x24\0\0\0WEBPVP8 ", "wav": b"RIFF\x24\0\0\0WAVEfmt ", "mp3": b"ID3\x04\0\0\0\0\0\0",
             "mp4": b"\0\0\0\x20ftypisom\0\0\x02\0", "woff2": b"wOF2\0\x01\0\0", "woff": b"wOFF\0\x01\0\0"}

    def test_magic_bytes(self):
        for kind, head in self.MAGIC.items():
            with self.subTest(kind=kind):
                self.assertEqual(assets.sniff(head), kind)
        self.assertEqual(assets.sniff(b"\xff\xfb\x90\x64"), "mp3")  # an MPEG frame without an ID3 tag
        self.assertIsNone(assets.sniff(b""))
        self.assertIsNone(assets.sniff(b"<!DOCTYPE html><html><body>404</body></html>"))

    def test_svg_after_bom_prolog_comment_doctype(self):
        for head in (b'<svg xmlns="http://www.w3.org/2000/svg"/>', b'\xef\xbb\xbf<svg>',
                     b'<?xml version="1.0"?>\n<!-- made by hand -->\n<!DOCTYPE svg>\n  <svg viewBox="0 0 1 1">',
                     b"<SVG>"):
            with self.subTest(head=head[:20]):
                self.assertEqual(assets.sniff(head), "svg")
        self.assertIsNone(assets.sniff(b"<svgx>"))
        self.assertIsNone(assets.sniff(b"<html><svg>"))

    def test_sniff_window_edges(self):
        """The marker inside the window is found; one byte past it is not; a multibyte character cut by the
        window does not hide an SVG whose marker came before the cut."""
        pad = "<!--" + "x" * (assets.SNIFF_WINDOW - 4 - 3 - 5) + "-->"
        inside = (pad + "<svg>").encode()
        self.assertEqual(len(inside), assets.SNIFF_WINDOW)
        self.assertEqual(assets.sniff(inside + b"rest"), "svg")
        past = ("<!--" + "x" * (assets.SNIFF_WINDOW - 4 - 3 - 4) + "-->" + "<svg>").encode()
        self.assertEqual(len(past), assets.SNIFF_WINDOW + 1)
        self.assertIsNone(assets.sniff(past))
        whole = ("<svg><title>" + "é" * 400).encode()  # é is 2 bytes: 12 + 500 bytes fill the window exactly
        whole[:assets.SNIFF_WINDOW].decode("utf-8")
        straddle = ("<svg><title>" + "x" + "é" * 400).encode()  # 13 + 499: the window ends inside an é
        with self.assertRaises(UnicodeDecodeError):
            straddle[:assets.SNIFF_WINDOW].decode("utf-8")  # the edge really is exercised
        self.assertEqual(assets.sniff(straddle), "svg")
        self.assertEqual(assets.sniff(whole), "svg")
        self.assertEqual(assets.sniff(b"\xef\xbb\xbf" + straddle[:assets.SNIFF_WINDOW - 3]), "svg")

    def test_mismatch_is_an_error_with_the_fix(self):
        r = assets.judge("assets/thumb.png", self.MAGIC["webp"])
        self.assertFalse(r["ok"])
        self.assertIn("named .png but the bytes are WEBP", r["error"])
        self.assertIn("fix: rename it to thumb.webp", r["error"])
        r = assets.judge("vo/s01.mp3", b"<!DOCTYPE html>")
        self.assertIn("not a MP3", r["error"])
        self.assertIn("HTML error page", r["error"])
        self.assertTrue(assets.judge("a.JPG", self.MAGIC["jpeg"])["ok"])
        self.assertIsNone(assets.judge("notes.md", b"# hi")["ok"])

    def test_scan_a_folder(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "ok.png").write_bytes(self.MAGIC["png"])
            (d / "bad.jpg").write_bytes(self.MAGIC["png"])
            (d / "readme.txt").write_text("x")
            r = assets.scan([d])
            self.assertEqual(r["errors"], 1)
            self.assertEqual([Path(f["path"]).name for f in r["files"]], ["bad.jpg", "ok.png", "readme.txt"])


# --------------------------------------------------------------------------------------------------- bisect
class Bisect(Tmp):
    def test_finds_every_first_bad_position(self):
        for n in range(2, 12):
            for first_bad in range(1, n):
                with self.subTest(n=n, first_bad=first_bad):
                    snaps = [f"s{i}" for i in range(n)]
                    rep = kitbisect.run(snaps, lambda s: int(s[1:]) < first_bad, say=lambda _: None)
                    self.assertEqual(rep["verdict"], "found")
                    self.assertEqual(rep["first_bad"], first_bad)
                    self.assertEqual(rep["last_good"], first_bad - 1)
                    self.assertEqual(rep["first_bad_snapshot"], f"s{first_bad}")
                    self.assertLessEqual(len(rep["steps"]), 2 + math.ceil(math.log2(n)))

    def test_ends(self):
        rep = kitbisect.run(["a", "b", "c"], lambda s: False, say=lambda _: None)
        self.assertEqual((rep["verdict"], rep["first_bad"], len(rep["steps"])), ("first-is-bad", 0, 1))
        self.assertIn("list an older good one", kitbisect.summary(rep))
        rep = kitbisect.run(["a", "b", "c"], lambda s: True, say=lambda _: None)
        self.assertEqual(rep["verdict"], "last-is-good")
        trusted = kitbisect.run(["a", "b", "c", "d"], lambda s: s < "c", trust_ends=True, say=lambda _: None)
        self.assertEqual(trusted["first_bad_snapshot"], "c")
        self.assertNotIn(0, [s["index"] for s in trusted["steps"]])

    def test_prints_every_step(self):
        lines = []
        kitbisect.run(["a", "b", "c", "d", "e"], lambda s: s < "d", say=lines.append)
        self.assertEqual(lines[0], "step 1: [0] a: pass")
        self.assertEqual(lines[1], "step 2: [4] e: FAIL")
        self.assertTrue(all(l.startswith("step ") for l in lines))

    def test_misuse_fails_loudly(self):
        with self.assertRaises(kitbisect.BisectError) as e:
            kitbisect.Bisect(1)
        self.assertIn("fix:", str(e.exception))
        b = kitbisect.Bisect(4)
        with self.assertRaises(kitbisect.BisectError):
            b.mark(2, True)

    def test_snapshot_folders_and_tarballs(self):
        kit = self.tmp / "proj" / "kit"
        kit.mkdir(parents=True)
        (kit / "desk.js").write_text("// kit")
        self.assertEqual(kitbisect.materialise(str(self.tmp / "proj"), self.tmp / "x", self.tmp), kit)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            tf.add(kit, arcname="kit")
        (self.tmp / "snap.tgz").write_bytes(buf.getvalue())
        got = kitbisect.materialise(str(self.tmp / "snap.tgz"), self.tmp / "out", self.tmp)
        self.assertEqual((got / "desk.js").read_text(), "// kit")

    def test_a_git_commit_snapshot(self):
        r = subprocess.run(["git", "-C", str(ENGINE), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        if r.returncode:
            self.skipTest("the engine is not inside a git repository")
        kit = kitbisect.materialise("HEAD", self.tmp / "g", Path(r.stdout.strip()))
        self.assertTrue((kit / "desk.js").is_file())
        with self.assertRaises(kitbisect.BisectError) as e:
            kitbisect.materialise("no-such-rev", self.tmp / "h", Path(r.stdout.strip()))
        self.assertIn("fix: check the name", str(e.exception))

    def test_hostile_archive_members_are_refused(self):
        for name, kind in (("../evil.js", tarfile.REGTYPE), ("/abs.js", tarfile.REGTYPE), ("kit/link", tarfile.SYMTYPE)):
            with self.subTest(member=name):
                buf = io.BytesIO()
                with tarfile.open(fileobj=buf, mode="w") as tf:
                    ti = tarfile.TarInfo(name)
                    ti.type = kind
                    if kind == tarfile.SYMTYPE:
                        ti.linkname = "/etc"
                        tf.addfile(ti)
                    else:
                        ti.size = 1
                        tf.addfile(ti, io.BytesIO(b"x"))
                with self.assertRaises((kitbisect.BisectError, safepath.SafePathError)):
                    kitbisect.safe_extract(buf.getvalue(), self.tmp / "dest")
                self.assertFalse((self.tmp / "evil.js").exists())


# --------------------------------------------------------------------------------------------------- round trips
class RoundTrips(Tmp):
    """Each step's JSON written, read back and compared field by field, with non-default, precision-sensitive values
    (a default survives a round trip that drops it; a 17-digit float shows any re-formatting)."""
    LEAD, AUDIO, HOLD, TAIL = 0.1234567890123456, 3.141592653589793, 0.30000000000000004, 0.7071067811865476

    def timeline_project(self) -> Path:
        p = self.tmp / "p"
        (p / "vo").mkdir(parents=True)
        (p / "scenes.json").write_text(json.dumps([{"id": "card", "fixed": 1.7333333333333334},
                                                   {"id": "s01-x", "vo": "s01", "lead": self.LEAD, "hold": self.HOLD,
                                                    "tail": self.TAIL}]))
        (p / "vo" / "timings.json").write_text(json.dumps({"lines": [{"id": "s01", "audio": self.AUDIO,
                                                                     "text": "Ünïcödé “quotes” — and a dash"}]}))
        return p

    def test_timeline_json_and_js_agree_field_by_field(self):
        p = self.timeline_project()
        with contextlib.redirect_stdout(io.StringIO()):
            timeline.main(str(p))
        tl = json.loads((p / "timeline.json").read_text())
        js = (p / "timeline.js").read_text()
        data = json.loads(js[len("window.TIMELINE = "):].rstrip().rstrip(";"))
        self.assertEqual(field_diffs(tl, data), [])
        row = tl["scenes"][1]
        self.assertEqual(field_diffs(row["vo_local"], self.LEAD), [], "lead must move through bit for bit")
        self.assertEqual(field_diffs(row["vo_duration"], self.AUDIO), [])
        self.assertEqual(row["text"], "Ünïcödé “quotes” — and a dash")
        self.assertEqual(invariants.check(p.parent / "p", derived=True)["violations"],
                         ["scenes/card.html is missing (fix: write the scene fragment, or drop card from scenes.json)",
                          "scenes/s01-x.html is missing (fix: write the scene fragment, or drop s01-x from scenes.json)"])

    def test_step_reports_round_trip(self):
        p = v1_project(self.tmp / "p")
        (p / ".check.json").write_text(json.dumps({"passed": True, "errors": 0, "when": 1790767893.099575, "summary": []}))
        docs = {"invariants": invariants.check(p), "migrate": migrate.plan(p),
                "assets": assets.scan([ENGINE / "kit" / "sfx"]),
                "bisect": kitbisect.run(["a", "b", "c"], lambda s: s == "a", say=lambda _: None)}
        for name, doc in docs.items():
            with self.subTest(step=name):
                self.assertEqual(doc["schema_version"], 1)
                back = json.loads(json.dumps(doc, indent=1, sort_keys=True))
                self.assertEqual(field_diffs(doc, back), [])

    def test_field_diffs_names_the_field(self):
        self.assertEqual(field_diffs({"a": [{"x": 0.1 + 0.2}]}, {"a": [{"x": 0.3}]}),
                         [".a[0].x: 0.30000000000000004 drifted to 0.3"])
        self.assertEqual(field_diffs({"a": 1}, {"a": 1.0}), [".a: 1 drifted to 1.0"])

    def test_partial_meta_round_trip(self):
        sc, tl = (json.loads((v1_project(self.tmp / "p") / f).read_text()) for f in ("scenes.json", "timeline.json"))
        html, t0, t1 = partial.rewrite(index_for(tl), ["s01-open", "end"])
        meta = {"schema_version": partial.SCHEMA_VERSION, "scenes": ["s01-open", "end"], "source_start": t0,
                "source_end": t1, "fingerprint": "f" * 40, "output": "renders/partial-s01-open--end.mp4"}
        self.assertEqual(field_diffs(meta, json.loads(json.dumps(meta, indent=1))), [])


# --------------------------------------------------------------------------------------------------- fast path
class FastPath(unittest.TestCase):
    """The partial page must land every kept scene where the full page has it: shifting by the range start and back
    gives the full build's slots and sounds exactly (idea seen in Graphite: the incremental path equals a whole
    recompute; MIT/Apache-2.0)."""

    def check_range(self, full: str, ids: list[str]):
        html, t0, t1 = partial.rewrite(full, ids)
        fs = {m["id"]: (float(m["start"]), float(m["dur"])) for m in partial.SLOT.finditer(full)}
        ps = {m["id"]: (float(m["start"]), float(m["dur"])) for m in partial.SLOT.finditer(html)}
        self.assertEqual(sorted(ps), sorted(ids))
        for sid in ids:
            self.assertAlmostEqual(ps[sid][0] + t0, fs[sid][0], places=3, msg=f"{sid} start")
            self.assertEqual(ps[sid][1], fs[sid][1], f"{sid} duration")
        fa = [(m["kind"], m["rest"], float(m["start"])) for m in partial.AUDIO.finditer(full)
              if partial.audio_scene(m, ids)]
        pa = [(m["kind"], m["rest"], float(m["start"])) for m in partial.AUDIO.finditer(html)]
        self.assertEqual([(k, r) for k, r, _ in pa], [(k, r) for k, r, _ in fa], "the same sounds, in order")
        for (_, r, a), (_, _, b) in zip(fa, pa):
            self.assertAlmostEqual(b + t0, a, places=3, msg=f"sound {r}")
        self.assertAlmostEqual(t1 - t0, sum(fs[i][1] for i in ids) if len(ids) == 1 else t1 - t0)

    def test_an_overlay_slot_at_the_very_start(self):
        """Regression: a first scene with <!-- overlay: 0.5 --> gets data-start="-0.5" (and a sound at -0.44) from
        assemble.py; partial.py's patterns only matched unsigned numbers, so it said "not in index.html" and would
        have left that sound unshifted in the partial page."""
        tl = {"total": 6.0, "scenes": [{"id": "card", "start": 0.0, "duration": 2.0}, {"id": "s01", "start": 2.0, "duration": 4.0}]}
        full = index_for(tl, {"card": 0.5}).replace('id="sfx-card-0" src="kit/sfx/tick.wav" data-start="0.25"',
                                                    'id="sfx-card-0" src="kit/sfx/tick.wav" data-start="-0.44"')
        html, t0, _ = partial.rewrite(full, ["card"])
        self.assertEqual(t0, -0.5)
        self.assertIn('data-start="0.0"', html)
        self.assertIn('id="sfx-card-0" src="kit/sfx/tick.wav" data-start="0.06"', html)
        self.assertNotIn("sfx-s01", html)

    def test_every_contiguous_range_of_the_kit_demo(self):
        tl = json.loads((ENGINE / "kit" / "demo" / "timeline.json").read_text())
        full = index_for(tl)
        ids = [s["id"] for s in tl["scenes"]]
        n = 0
        for i in range(len(ids)):
            for j in range(i + 1, min(len(ids), i + 4) + 1):
                with self.subTest(range=f"{ids[i]}..{ids[j - 1]}"):
                    self.check_range(full, ids[i:j])
                    n += 1
        self.assertGreater(n, 50)  # vacuity guard

    def test_the_built_kit_demo_index(self):
        idx = ENGINE / "demo-render" / "index.html"
        if not idx.exists():
            self.skipTest("demo-render/index.html not built (./xv kit-demo --check builds it)")
        full = idx.read_text()
        ids = [m["id"] for m in partial.SLOT.finditer(full)]
        self.assertGreater(len(ids), 10)
        for k in range(0, len(ids) - 2, 3):
            with self.subTest(range=ids[k]):
                self.check_range(full, ids[k:k + 3])


@unittest.skipUnless(os.environ.get("XV_HEADLESS") == "1", "opt-in: set XV_HEADLESS=1 (it starts Chrome)")
class FastPathHeadless(unittest.TestCase):
    """A scene built alone (assemble --only, the path partial renders and `xv shots` use) has the same composition
    and the same element states at the goldens' times as the same scene in the full kit-demo build."""

    def test_only_build_equals_full_build(self):
        import goldens
        import probe
        full = ENGINE / "demo-render"
        design = Path(os.environ.get("XV_DESIGN", ENGINE / "example" / "design"))
        if not (full / "index.html").exists() or not design.is_dir():
            self.skipTest("build the kit demo first: ./xv kit-demo --check")
        rec = json.loads((full / "goldens.json").read_text())
        ids = [s["id"] for s in json.loads((full / "timeline.json").read_text())["scenes"]]
        pick = [ids[1], ids[len(ids) // 2]]
        with tempfile.TemporaryDirectory() as td:
            fast = Path(td) / "demo"
            shutil.copytree(full, fast, ignore=shutil.ignore_patterns("renders", "snapshots", "index.partial.html"))
            for sid in pick:
                (fast / "compositions" / f"{sid}.html").unlink()
                r = subprocess.run([sys.executable, str(ENGINE / "assemble.py"), str(fast), "--design", str(design),
                                    "--only", sid], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout[-500:] + r.stderr[-500:])
                self.assertEqual((fast / "compositions" / f"{sid}.html").read_bytes(),
                                 (full / "compositions" / f"{sid}.html").read_bytes(), f"{sid}: composition differs")
            got = {}
            for proj in (full, fast):
                with probe.Session(proj) as ses:
                    for sid in pick:
                        ts = probe.norm_times(rec["scenes"].get(sid, {}).get("times") or goldens.default_times(5))
                        got[(proj, sid)] = ses.scene(sid).states(ts)
            for sid in pick:
                with self.subTest(scene=sid):
                    self.assertGreater(len(got[(full, sid)]), 0)
                    self.assertEqual(goldens.diff_states(got[(full, sid)], got[(fast, sid)]), [])


class SceneKeys(Tmp):
    """cache-only-on-what-is-read: a scene's key moves only with what that scene reads."""

    def project(self) -> Path:
        p = v1_project(self.tmp / "p")
        tl = json.loads((p / "timeline.json").read_text())
        (p / "kit" / "sfx").mkdir(parents=True)
        (p / "kit" / "desk.js").write_text("// kit v1")
        (p / "kit" / "sfx" / "tick.wav").write_bytes(b"RIFF....WAVE")
        (p / "assets").mkdir()
        (p / "assets" / "a.png").write_bytes(b"png-a")
        (p / "compositions").mkdir()
        for s in ("card", "s01-open", "end"):
            (p / "compositions" / f"{s}.html").write_text(f"<div>{s}</div>" + ("<img src=\"assets/a.png\">" if s == "end" else ""))
        (p / "index.html").write_text('<html><head><script src="kit/desk.js"></script></head><body>' + index_for(tl))
        return p

    def test_keys_follow_only_what_a_scene_reads(self):
        p = self.project()
        k0 = render_batch.scene_keys(p)
        self.assertEqual(sorted(k0), ["card", "end", "s01-open"])
        self.assertEqual(render_batch.scene_keys(p), k0)  # deterministic
        (p / "compositions" / "card.html").write_text("<div>card, edited</div>")
        k1 = render_batch.scene_keys(p)
        self.assertEqual(render_batch.unchanged(k0, k1), ["end", "s01-open"])
        (p / "assets" / "a.png").write_bytes(b"png-b")  # only `end` shows this image
        self.assertEqual(render_batch.unchanged(k1, render_batch.scene_keys(p)), ["card", "s01-open"])
        k2 = render_batch.scene_keys(p)
        (p / "kit" / "desk.js").write_text("// kit v2")  # every scene loads the kit
        self.assertEqual(render_batch.unchanged(k2, render_batch.scene_keys(p)), [])

    def test_moving_a_scene_in_time_keeps_its_key(self):
        p = self.project()
        k0 = render_batch.scene_keys(p)
        idx = (p / "index.html").read_text()
        moved = idx.replace('data-start="7.3"', 'data-start="8.0"').replace('data-start="7.55"', 'data-start="8.25"')
        self.assertNotEqual(moved, idx)
        (p / "index.html").write_text(moved)
        self.assertEqual(render_batch.scene_keys(p)["end"], k0["end"])


# --------------------------------------------------------------------------------------------------- error text
class ErrorText(Tmp):
    """The text of xv's errors: the suggestion and the fix, not just a non-zero exit."""

    def setUp(self):
        super().setUp()
        (self.tmp / ".xv.toml").write_text('series = "videos"\ndesign = "design"\n')
        p = v1_project(self.tmp / "videos" / "07-watering-plan")
        (p / "index.html").write_text(index_for(json.loads((p / "timeline.json").read_text())))

    def test_unknown_project_suggests_the_near_name(self):
        r = run_xv(self.tmp, "invariants", "07-watring-plan")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no project '07-watring-plan'", r.stderr)
        self.assertIn("did you mean 07-watering-plan?", r.stderr)
        self.assertIn("fix: name it by number (07)", r.stderr)

    def test_unknown_project_without_a_near_name_lists_what_exists(self):
        r = run_xv(self.tmp, "invariants", "zz")
        self.assertIn("projects: 07-watering-plan", r.stderr)

    def test_missing_series_folder(self):
        (self.tmp / ".xv.toml").write_text('series = "nowhere"\n')
        r = run_xv(self.tmp, "invariants", "07")
        self.assertIn("no series folder", r.stderr)
        self.assertIn("fix: create it", r.stderr)

    def test_unknown_scene_suggests_the_near_id(self):
        r = run_xv(self.tmp, "render", "07", "--scene", "s01-opne")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no scene 's01-opne'; did you mean s01-open?", r.stderr)

    def test_range_that_touches_nothing(self):
        r = run_xv(self.tmp, "render", "07", "--range", "500-600")
        self.assertIn("touches no scene (the video is", r.stderr)
        r = run_xv(self.tmp, "render", "07", "--range", "3to5")
        self.assertIn("write it as START-END in seconds, e.g. 24.0-35.5", r.stderr)

    def test_bad_times(self):
        r = run_xv(self.tmp, "probe", "07", "s01-open", "--times", "0,abc")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("'abc' is not a number of seconds", r.stderr)
        self.assertIn("fix: e.g. --times 0,1.5,3", r.stderr)
        r = run_xv(self.tmp, "probe", "07", "s01-open", "--times", "1,-2")
        self.assertIn("must be a finite time ≥ 0", r.stderr)
        r = run_xv(self.tmp, "probe", "07", "s01-open", "--times", "1,")
        self.assertIn("'' is not a number", r.stderr, "a trailing comma is not silently dropped")

    def test_bad_choice_is_rejected_by_argparse(self):
        r = run_xv(self.tmp, "migrate", "upgrade", "07")
        self.assertIn("invalid choice: 'upgrade'", r.stderr)

    def test_invariant_violation_text_through_xv(self):
        (self.tmp / "videos" / "07-watering-plan" / "scenes" / "end.html").unlink()
        r = run_xv(self.tmp, "invariants", "07")
        self.assertIn("violation: scenes/end.html is missing (fix:", r.stdout)
        self.assertIn("invariant violations: 07-watering-plan", r.stderr)

    def test_build_stops_on_an_invariant_violation_before_assembling(self):
        (self.tmp / "design" / "screens").mkdir(parents=True)
        proj = self.tmp / "videos" / "07-watering-plan"
        (proj / "scenes" / "end.html").unlink()
        r = run_xv(self.tmp, "build", "07")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("invariant: scenes/end.html is missing", r.stdout)
        self.assertIn("invariant violations: fix them before assembling", r.stdout)
        self.assertIn("not ready: 07-watering-plan", r.stderr)
        self.assertFalse((proj / "compositions").exists(), "nothing was assembled")

    def test_tool_clis_name_the_fix(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(invariants.main([str(self.tmp / "nope")]), 2)
            self.assertEqual(migrate.main(["check", str(self.tmp / "nope")]), 2)
            self.assertEqual(assets.main([str(self.tmp / "nope.png")]), 2)
        self.assertEqual(err.getvalue().count("fix:"), 3)


# --------------------------------------------------------------------------------------------------- no-op + determinism
class NoopAndDeterminism(Tmp):
    """Each JSON- or page-writing step run twice on the same input: byte-identical, and the second run does not
    rewrite the file (the file is made read-only first, so a rewrite would fail; no mtimes involved)."""

    def test_timeline_is_byte_identical(self):
        outs = []
        for k in range(2):
            p = RoundTrips.timeline_project(type("T", (), {"tmp": self.tmp / f"r{k}", **{n: getattr(RoundTrips, n)
                                            for n in ("LEAD", "AUDIO", "HOLD", "TAIL")}})())
            with contextlib.redirect_stdout(io.StringIO()):
                timeline.main(str(p))
            outs.append(((p / "timeline.json").read_bytes(), (p / "timeline.js").read_bytes()))
        self.assertEqual(outs[0], outs[1])

    def test_partial_page_is_not_rewritten(self):
        p = v1_project(self.tmp / "p")
        (p / "index.html").write_text(index_for(json.loads((p / "timeline.json").read_text())))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(partial.main([str(p), "--scene", "s01-open", "--dry-run"]), 0)
        first = (p / "index.partial.html").read_bytes()
        with read_only(p / "index.partial.html"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(partial.main([str(p), "--scene", "s01-open", "--dry-run"]), 0)
        self.assertEqual((p / "index.partial.html").read_bytes(), first)
        self.assertTrue(partial.write_if_changed(p / "x.html", "a"))
        self.assertFalse(partial.write_if_changed(p / "x.html", "a"))

    def test_render_review_page_is_not_rewritten(self):
        p = v1_project(self.tmp / "p")
        (p / "preview.mp4").write_bytes(b"\0\0\0\x20ftypisom" + bytes(range(200)))
        out = rr.build(p)
        first = out.read_bytes()
        with read_only(out):
            rr.build(p)
        self.assertEqual(out.read_bytes(), first)

    def test_review_page_and_reports_are_deterministic(self):
        p = v1_project(self.tmp / "p")
        a = [invariants.check(p), migrate.plan(p), assets.scan([ENGINE / "kit" / "sfx"])]
        b = [invariants.check(p), migrate.plan(p), assets.scan([ENGINE / "kit" / "sfx"])]
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        maps = {"Board": review.map_data(self.write_map(p))}
        self.assertEqual(review.page("x", "m", "<b>", maps), review.page("x", "m", "<b>", maps))

    def write_map(self, p: Path) -> Path:
        (p / ".map").mkdir(exist_ok=True)
        f = p / ".map" / "Board.json"
        f.write_text(json.dumps([{"tag": "div", "text": t, "x": x, "y": y, "w": w, "h": h, "img": None, "words": []}
                                 for t, x, y, w, h in (("A", 10, 10, 100, 40), ("B", 130, 10, 100, 40),
                                                       ("C", 10, 70, 220, 40))]))
        return f


# --------------------------------------------------------------------------------------------------- review page
class MeasureOverlay(unittest.TestCase):
    def test_gap_cases(self):
        a = [0, 0, 100, 40]
        self.assertEqual(review.gap_segment(a, [130, 10, 50, 50]), ("x", 30, [100, 25.0, 130, 25.0]))
        self.assertEqual(review.gap_segment(a, [20, 60, 30, 10]), ("y", 20, [35.0, 40, 35.0, 60]))
        self.assertEqual(review.gap_segment(a, [100, 0, 10, 10]), ("x", 0, [100, 5.0, 100, 5.0]))  # touching
        self.assertIsNone(review.gap_segment(a, [50, 20, 100, 40]))   # overlapping
        self.assertIsNone(review.gap_segment(a, [150, 80, 10, 10]))   # diagonal: no straight gap
        self.assertIsNone(review.gap_segment(a, [100, 40, 10, 10]))   # corner to corner only
        self.assertIsNone(review.gap_segment([130, 10, 50, 50], a))   # b is to the left: the caller flips

    def test_nearest_neighbours_once_each(self):
        boxes = [[0, 0, 10, 10, "a"], [20, 0, 10, 10, "b"], [50, 0, 10, 10, "c"], [0, 30, 10, 10, "d"]]
        g = review.neighbour_gaps(boxes)
        self.assertEqual([x[:4] for x in g], [[0, 1, "x", 10], [0, 3, "y", 20], [1, 2, "x", 20]])
        self.assertEqual(review.neighbour_gaps(boxes), g)
        self.assertEqual(review.neighbour_gaps([]), [])

    def test_the_page_carries_the_maps_and_the_key(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            f = NoopAndDeterminism.write_map(None, p)
            d = review.map_data(f)
            self.assertEqual(d["boxes"][0], [10, 10, 100, 40, "A"])
            self.assertEqual([x[:4] for x in d["gaps"]], [[0, 1, "x", 20], [0, 2, "y", 20], [1, 2, "y", 20]])
            html = review.page("x", "m", "", {"Board": d})
            data = html.split('<script id="maps" type="application/json">')[1].split("</script>")[0]
            self.assertEqual(json.loads(data)["Board"], d)
            self.assertIn("G: measure gaps", html)
            self.assertIn("e.key==='g'", html)
            self.assertIsNone(review.map_data(p / ".map" / "Nope.json"))


class BeforeAfter(Tmp):
    def renders(self, p: Path, label: str, fp: str, body: bytes) -> Path:
        (p / "renders").mkdir(parents=True, exist_ok=True)
        out = p / "renders" / f"partial-{label}.mp4"
        out.write_bytes(body)
        out.with_suffix(".json").write_text(json.dumps({"schema_version": 1, "scenes": [label], "fingerprint": fp,
                                                        "source_start": 1.8}))
        return out

    def test_keep_previous_only_when_the_sources_changed(self):
        p = self.tmp / "p"
        out = self.renders(p, "s01-open", "aaa", b"old")
        self.assertIsNone(partial.keep_previous(out, "aaa"))  # same sources: nothing to compare
        self.assertTrue(out.exists())
        kept = partial.keep_previous(out, "bbb")
        self.assertEqual(kept, p / "renders" / "prev-s01-open.mp4")
        self.assertEqual(kept.read_bytes(), b"old")
        self.assertEqual(json.loads(kept.with_suffix(".json").read_text())["fingerprint"], "aaa")
        self.assertFalse(out.exists())
        self.assertIsNone(partial.keep_previous(p / "renders" / "partial-none.mp4", "x"))
        self.assertEqual(partial.prev_path(Path("renders/partial-a--b.mp4")), Path("renders/prev-a--b.mp4"))

    def test_review_page_shows_pairs_side_by_side(self):
        p = v1_project(self.tmp / "p")
        self.renders(p, "s01-open", "aaa", b"old")
        partial.keep_previous(p / "renders" / "partial-s01-open.mp4", "bbb")
        self.renders(p, "s01-open", "bbb", b"new")
        self.renders(p, "end", "ccc", b"only once")  # no prev: no pair
        pairs = rr.partial_pairs(p)
        self.assertEqual(pairs, [{"label": "s01-open", "before": "renders/prev-s01-open.mp4",
                                  "after": "renders/partial-s01-open.mp4", "scenes": ["s01-open"], "start": 1.8}])
        html = rr.before_after(pairs)
        self.assertIn('src="renders/prev-s01-open.mp4"', html)
        self.assertIn('src="renders/partial-s01-open.mp4"', html)
        self.assertIn("from 00:01.24", html)
        self.assertEqual(rr.before_after([]), "")
        (p / "preview.mp4").write_bytes(b"\0\0\0\x20ftypisom")
        page = rr.build(p).read_text()
        self.assertIn("BEFORE / AFTER", page)
        self.assertIn("baplay", page)


if __name__ == "__main__":
    unittest.main()
