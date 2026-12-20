"""Tests for the probe, audit, curves and qc additions: pure functions only (no browser, no network).

Run (from the engine folder): python3 -m unittest tests.test_probe_audit -v
"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the engine root
import audit  # noqa: E402
import curves  # noqa: E402
import probe  # noqa: E402
import qc  # noqa: E402


def rot(deg, sx=1.0, sy=1.0):
    """[a, b, c, d] of R(deg) · diag(sx, sy)."""
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return [c * sx, s * sx, -s * sy, c * sy]


def raw(m, box=(0, 0, 100, 40), text=False, font=20.0, parent=":scope", visible=True, opacity=1.0, own_det=1.0):
    return {"m": m, "own_det": own_det, "box": list(box), "text": text, "font_px": font, "parent": parent,
            "visible": visible, "opacity": opacity}


class EffectiveScale(unittest.TestCase):
    def test_plain_scale_gives_the_axis_scales(self):
        self.assertEqual(probe.singular_values([2, 0, 0, 0.5]), (2.0, 0.5))

    def test_rotation_does_not_change_the_stretch(self):
        smax, smin = probe.singular_values(rot(37, 1.5, 0.75))
        self.assertAlmostEqual(smax, 1.5, places=9)
        self.assertAlmostEqual(smin, 0.75, places=9)

    def test_shear_is_measured_where_scaleX_would_say_1(self):
        # [[1, 1], [0, 1]]: gsap's scaleX reads 1, but the shape is stretched by the golden ratio
        smax, smin = probe.singular_values([1, 0, 1, 1])
        self.assertAlmostEqual(smax, (1 + math.sqrt(5)) / 2, places=9)
        self.assertAlmostEqual(smin, (math.sqrt(5) - 1) / 2, places=9)
        self.assertAlmostEqual(smax * smin, 1.0, places=9)  # |det| is kept

    def test_text_px_uses_the_smallest_stretch(self):
        g = probe.enrich_geometry(raw(rot(90, 1.0, 0.5), text=True, font=40))
        self.assertAlmostEqual(g["text_px"], 20.0, places=3)
        self.assertIsNone(probe.enrich_geometry(raw([1, 0, 0, 1], text=False))["text_px"])


class Degenerate(unittest.TestCase):
    def test_zero_determinant_is_reported_not_fudged(self):
        """singular-transform-fudge: a scale-0 transform must be flagged and keep its zero, never be nudged by 1e-4."""
        g = probe.enrich_geometry(raw([0, 0, 0, 0], own_det=0))
        self.assertEqual((g["degenerate"], g["cause"], g["det"], g["s_min"]), ("zero", "self", 0, 0))

    def test_tiny_scale_is_not_degenerate(self):
        """scale-to-zero-then-back: a 0.0001 scale is tiny but finite and non-zero; it must not read as degenerate."""
        g = probe.enrich_geometry(raw([1e-4, 0, 0, 1e-4]))
        self.assertIsNone(g["degenerate"])
        self.assertGreater(g["s_min"], 0)

    def test_non_finite_and_ancestor_cause(self):
        g = probe.enrich_geometry(raw([math.nan, 0, 0, 1], own_det=1))
        self.assertEqual((g["degenerate"], g["s_max"], g["det"]), ("non-finite", None, None))
        g = probe.enrich_geometry(raw([0, 0, 0, 1], own_det=1.0))
        self.assertEqual((g["degenerate"], g["cause"]), ("zero", "ancestor"))

    def test_settle_is_checked(self):
        with self.assertRaises(SystemExit) as e:
            probe.Session(Path("."), settle="frames")
        self.assertIn("did you mean frame", str(e.exception))


def codes(fs):
    return [f["code"] for f in fs]


def geo(times, rec):
    """{t: {target: rec(t)}} for the given float times; rec returns a dict of target → enriched record."""
    return {f"{t:.3f}": rec(t) for t in times}


def rec(m=(1, 0, 0, 1), **kw):
    return probe.enrich_geometry(raw(list(m), **kw))


class GeometryAudit(unittest.TestCase):
    T = [0.0, 0.5, 1.0, 1.5]

    def test_small_text_held_is_flagged_once(self):
        g = geo(self.T, lambda t: {"#cap": rec((0.5, 0, 0, 0.5), text=True, font=20)})
        fs = audit.geometry_audit(g, "s")
        self.assertEqual([(f["code"], f["t"], f["target"]) for f in fs], [("text_small", 0.0, "#cap")])
        self.assertIn("10 px", fs[0]["detail"])

    def test_entrance_passing_through_small_is_not(self):
        g = geo(self.T, lambda t: {"#cap": rec((0.5, 0, 0, 0.5) if t == 0.5 else (1, 0, 0, 1), text=True, font=20)})
        self.assertEqual(audit.geometry_audit(g, "s"), [])

    def test_squash_on_text_but_not_uniform_scale(self):
        g = geo(self.T, lambda t: {"#a": rec(rot(30, 1.0, 0.7), text=True, font=40),
                                   "#b": rec(rot(30, 2.0, 2.0), text=True, font=40)})
        fs = audit.geometry_audit(g, "s")
        self.assertEqual([(f["code"], f["target"]) for f in fs], [("text_squash", "#a")])

    def test_stuck_at_zero_and_non_finite(self):
        g = geo(self.T, lambda t: {"#z": rec((0, 0, 0, 0), own_det=0), "#hidden": rec((0, 0, 0, 0), own_det=0,
                                                                                    visible=False)})
        self.assertEqual([(f["code"], f["severity"]) for f in audit.geometry_audit(g, "s")], [("stuck_at_zero", "warn")])
        waiting = [{"start": 2.0, "end": 2.5, "target": "#z", "targets": ["#z"], "props": ["scale"]}]
        self.assertEqual(audit.geometry_audit(g, "s", tweens=waiting), [])  # waits at 0 for its entrance
        done = [{"start": 0.0, "end": 0.2, "target": "#z", "targets": ["#z"], "props": ["scale"]}]
        self.assertEqual(codes(audit.geometry_audit(g, "s", tweens=done)), ["stuck_at_zero"])  # scaled away, still shown
        g = geo(self.T, lambda t: {"#n": rec((math.nan, 0, 0, 1)) if t == 1.0 else rec()})
        fs = audit.geometry_audit(g, "s")
        self.assertEqual([(f["code"], f["t"], f["severity"]) for f in fs], [("non_finite", 1.0, "error")])

    def row(self, lefts, w=100, top=10, parent=".row"):
        return {f"#i{k}": rec(box=(x, top, w, 40), parent=parent) for k, x in enumerate(lefts)}

    def test_near_equal_gaps_flagged_exact_and_clearly_different_not(self):
        near = geo(self.T, lambda t: self.row([0, 124, 249.5]))          # gaps 24, 25.5
        fs = audit.geometry_audit(near, "s")
        self.assertEqual([(f["code"], f["target"]) for f in fs], [("near_equal_gaps", ".row")])
        self.assertIn("24, 25.5", fs[0]["detail"])
        for lefts in ([0, 124, 248, 372], [0, 124, 300]):                # exactly equal; 24 vs 76
            self.assertEqual(audit.geometry_audit(geo(self.T, lambda t: self.row(lefts)), "s"), [])

    def test_gap_run_tolerance_is_in_screen_px_and_needs_three_boxes(self):
        b = [("a", 0, 10), ("b", 20, 30), ("c", 41, 51)]                 # gaps 10, 11
        self.assertEqual(audit.gap_runs(b, 0.1, 2.0), [(["a", "b", "c"], [10, 11])])
        self.assertEqual(audit.gap_runs(b, 0.1, 0.5), [])
        self.assertEqual(audit.gap_runs(b[:2], 0.1, 2.0), [])
        self.assertEqual(audit.gap_runs([("a", 0, 10), ("b", 5, 15), ("c", 26, 36)], 0.1, 2.0), [])  # overlap

    def test_columns_and_sibling_groups(self):
        col = {f"#c{k}": rec(box=(10, y, 100, 40), parent=".col") for k, y in enumerate([0, 60, 121])}
        other = {"#x": rec(box=(500, 0, 100, 40), parent=".elsewhere")}
        fs = audit.geometry_audit(geo(self.T, lambda t: {**col, **other}), "s")
        self.assertEqual([(f["code"], f["target"]) for f in fs], [("near_equal_gaps", ".col")])
        self.assertIn("column", fs[0]["detail"])

    def test_deterministic_and_times(self):
        g = geo(self.T, lambda t: self.row([0, 124, 249.5]))
        self.assertEqual(audit.geometry_audit(g, "s"), audit.geometry_audit(dict(reversed(list(g.items()))), "s"))
        self.assertEqual(audit.geometry_times(2.0, 30), [0.0, 0.5, 1.0, 1.5])
        self.assertEqual(audit.geometry_times(0.0, 30), [0.0])


class CodeLint(unittest.TestCase):
    SRC = """<div class="x">Date.now() in prose is not code</div>
<script>
  const t0 = Date.now();          // wall clock
  // Math.random() in a comment is fine
  /* setTimeout(f, 10) */
  const r = Math.random();
  const label = "performance.now() in a string";
  setTimeout(() => go(), 100);
  requestAnimationFrame(step);
  const d = new Date();
  const ok = Math.random(); // dk-allow: clock
  console.log("left over");
  debugger;
</script>
"""

    def test_wall_clock_reads_in_scene_code_with_file_and_line(self):
        fs = audit.code_lint(self.SRC, "scenes/s01.html", "s01")
        got = [(f["code"], f["target"]) for f in fs]
        self.assertEqual(sorted(got), sorted([
            ("wall_clock", "scenes/s01.html:3"), ("wall_clock", "scenes/s01.html:6"),
            ("wall_clock", "scenes/s01.html:7"),  # in a string: still flagged (cheap lint; rename the label)
            ("wall_clock", "scenes/s01.html:8"), ("wall_clock", "scenes/s01.html:9"),
            ("wall_clock", "scenes/s01.html:10"), ("debug_output", "scenes/s01.html:12"),
            ("debug_output", "scenes/s01.html:13")]))
        self.assertTrue(all(f["severity"] == "warn" for f in fs))

    def test_clean_scene_and_no_script(self):
        self.assertEqual(audit.code_lint("<script>tl.to('#a', {x: 1}, D.rng ? 0 : 1);</script>", "f"), [])
        self.assertEqual(audit.code_lint("<p>setTimeout(</p>", "f"), [])

    def test_thresholds_live_in_one_table(self):
        self.assertIs(audit.DEAD_BEAT, audit.THRESHOLDS["dead_beat"])
        self.assertEqual(audit.AMBIENT_SHARE, audit.THRESHOLDS["ambient_share"])
        self.assertEqual(audit.EMPHASIS_WINDOW, audit.THRESHOLDS["emphasis_window"])
        for code in ("wall_clock", "debug_output", "non_finite", "stuck_at_zero", "text_small", "text_squash",
                     "near_equal_gaps"):
            self.assertIn(code, audit.SEVERITY)


class Kinks(unittest.TestCase):
    def tw(self, s, e, props=("x",), target="#a"):
        return {"start": s, "end": e, "target": target, "targets": [target], "props": list(props)}

    def test_joins_are_shared_frames_on_the_same_lane(self):
        ws = [self.tw(0, 1), self.tw(1, 2), self.tw(1, 2, ("opacity",)), self.tw(2, 2), self.tw(0, 0.5, ("autoAlpha",))]
        self.assertEqual(curves.joins(ws, 10), [(10, "#a", "x")])
        self.assertEqual(curves.joins([self.tw(0, 1, ("scaleX",)), self.tw(1, 2, ("scale",))], 10), [(10, "#a", "scale")])

    def test_kink_at_a_join_by_one_sided_differences(self):
        """kink-check-by-finite-difference: a linear move handing over to a slow ease is a velocity jump at the key."""
        v = [0, 10, 20, 30, 31, 32]
        k = curves.kink_at(v, 3, floor=2.0)
        self.assertEqual((k["before"], k["after"], k["jump"]), (10, 1, 9))
        self.assertIsNone(curves.kink_at([0, 10, 20, 30, 40, 50], 3, 2.0))   # same speed both sides
        self.assertIsNone(curves.kink_at([0, 1, 2, 3, 3.5, 4], 3, 2.0))       # under the floor
        self.assertIsNotNone(curves.kink_at([0, 5, 10, 15, 10, 5], 3, 2.0))   # a reversal
        self.assertIsNone(curves.kink_at([0, 5], 1, 2.0))                     # no neighbour after

    def test_find_kinks_skips_invisible_and_untracked(self):
        times = [i / 10 for i in range(6)]
        vals = [0, 10, 20, 30, 31, 32]
        st = lambda vis: {f"{t:.3f}": {"#a": {"x": v, "visible": vis}} for t, v in zip(times, vals)}
        ws = [self.tw(0, 0.3), self.tw(0.3, 0.5), self.tw(0, 0.3, target="#gone"), self.tw(0.3, 0.5, target="#gone")]
        self.assertEqual([(k["target"], k["t"]) for k in curves.find_kinks(st(True), times, ws, ["x"], 10)], [("#a", 0.3)])
        self.assertEqual(curves.find_kinks(st(False), times, ws, ["x"], 10), [])

    def test_spike_ratio_is_qc_s_not_a_copy(self):
        self.assertEqual(curves.RATIO, qc.COMMON["pop_ratio"])


class QcTable(unittest.TestCase):
    def report(self):
        return {"motion": {"longest_hold": 2.0, "frozen_share": 0.01, "pops": []},
                "loudness": {"lufs": -14.0, "true_peak": -1.5, "lra": 5.0},
                "storyboard": {"frames": 2, "undeclared": []}, "captions": [],
                "seams": {"mode": "warn", "kept": 1, "declared": 1, "findings": [
                    {"rule": "unmapped", "scene": "s1", "declared": "swoosh"}]}}

    def test_every_verdict_names_its_gate_and_thresholds(self):
        cfg = {**qc.COMMON, **qc.PRESETS["explainer"]}
        v = {x["check"]: x for x in qc.verdicts(self.report(), cfg)}
        self.assertEqual(v["longest hold"]["thresholds"], {"max_hold": 6.0, "still_max": 8.0, "min_hold": 0.5})
        self.assertEqual(v["integrated loudness"]["thresholds"], {"lufs": [-15.0, -13.0]})
        self.assertEqual(v["seams: known transition words"]["gate"], "advisory")
        self.assertTrue(all(x["gate"] in ("blocking", "mode", "advisory") for x in v.values()))

    def test_views_come_from_the_one_table(self):
        self.assertEqual(qc.PRESETS["shorts"], {"max_hold": 1.5, "frozen_share": 0.05})
        self.assertEqual(set(qc.COMMON) | {"max_hold", "frozen_share"}, set(qc.THRESHOLDS))
        for name, c in qc.CHECKS.items():
            self.assertTrue(set(c["thresholds"]) <= set(qc.THRESHOLDS), name)
            if c["gate"] != "blocking":
                self.assertTrue(c.get("why"), f"{name}: a non-blocking check must say why")

    def test_unknown_check_and_silent_advisory_fail_loudly(self):
        """advisory-gate-and-duplicated-thresholds: a check can't be quietly advisory or unlisted."""
        with self.assertRaises(ValueError) as e:
            qc.gate({"check": "longest holds", "ok": True, "detail": ""}, qc.COMMON)
        self.assertIn("did you mean longest hold", str(e.exception))
        with self.assertRaises(ValueError):
            qc.gate({"check": "true peak", "ok": True, "level": "warn", "detail": ""}, qc.COMMON)


if __name__ == "__main__":
    unittest.main()
