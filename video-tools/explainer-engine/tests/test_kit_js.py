"""desk.js pure helpers, run in node: did-you-mean, OKLab colour, loop positions, expectation checks, and
the edge cases found in the existing pure helpers (keys, keysEase, rng, burstRays, textOrder, shape/path output)."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
DESK = json.dumps(str(ENGINE / "kit" / "desk.js"))


def js(expr: str):
    """Evaluate `expr` with D = window.Desk in node and return it as JSON."""
    code = "global.window = {}; require(%s); const D = window.Desk; console.log(JSON.stringify(%s));" % (DESK, expr)
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def js_error(expr: str) -> str:
    """The message `expr` throws (fails the test if it does not throw)."""
    code = ("global.window = {}; require(%s); const D = window.Desk;"
            "try { %s; console.log(JSON.stringify(null)); } catch (e) { console.log(JSON.stringify(e.message)); }") % (DESK, expr)
    msg = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    if msg is None:
        raise AssertionError(f"did not throw: {expr}")
    return msg


def rgba(s: str) -> list[float]:
    m = re.fullmatch(r"rgba\((\d+), (\d+), (\d+), ([\d.]+)\)", s)
    assert m, s
    return [float(x) for x in m.groups()]


@unittest.skipUnless(shutil.which("node"), "node not installed")
class Nearest(unittest.TestCase):
    LABELS = ["Inbox", "Sources", "Settings", "Garden notes", "Planting queue"]

    def test_exact_first(self):
        self.assertEqual(js('D.nearest("Sources", %s)' % json.dumps(self.LABELS))[0], "Sources")

    def test_typo_and_case_and_spaces(self):
        self.assertEqual(js('D.nearest("Sourcse", %s, 1)' % json.dumps(self.LABELS)), ["Sources"])
        self.assertEqual(js('D.nearest("  garden   NOTES ", %s, 1)' % json.dumps(self.LABELS)), ["Garden notes"])

    def test_prefix_counts_as_near(self):          # labels are matched by "starts with", so a short want is near
        self.assertEqual(js('D.nearest("Planting", %s, 1)' % json.dumps(self.LABELS)), ["Planting queue"])

    def test_ties_follow_candidate_order_and_dedupe(self):
        self.assertEqual(js('D.nearest("ab", ["ax", "xb", "ay", "AX"], 3)'), ["ax", "xb", "ay"])
        self.assertEqual(js('D.nearest("ab", ["ay", "xb", "ax"], 3)'), ["ay", "xb", "ax"])
        self.assertEqual(js('D.nearest("x", [], 3)'), [])
        self.assertEqual(len(js('D.nearest("S", %s)' % json.dumps(self.LABELS))), 3)

    def test_unknown_option_names_suggest(self):
        self.assertIn('did you mean "center"', js_error('D.textOrder(5, "centre")'))
        self.assertIn('did you mean "circle"', js_error('D.shapePath("circel", 10, 10)'))
        self.assertIn('"alternate"', js_error('D.positionAt(0, {period: 1, direction: "altenate"})'))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class MixOklab(unittest.TestCase):
    def test_endpoints_exact(self):
        self.assertEqual(js('D.mixOklab("#ff0000", "#00ff00", 0)'), "rgba(255, 0, 0, 1)")
        self.assertEqual(js('D.mixOklab("#ff0000", "#00ff00", 1)'), "rgba(0, 255, 0, 1)")
        self.assertEqual(js('D.mixOklab("#1A6B5A", "#7A4B12", 0)'), "rgba(26, 107, 90, 1)")

    def test_midpoint_is_not_srgb_and_brighter(self):
        mid = rgba(js('D.mixOklab("#ff0000", "#00ff00", 0.5)'))
        self.assertNotEqual(mid[:3], [128, 128, 0])
        self.assertGreater(sum(mid[:3]), 128 + 128)      # the sRGB midpoint is the muddy (128, 128, 0)
        self.assertEqual(mid[3], 1)

    def test_input_forms(self):
        self.assertEqual(js('D.mixOklab("#f00", "#f00", 0.5)'), "rgba(255, 0, 0, 1)")
        self.assertEqual(js('D.mixOklab("rgb(10, 20, 30)", "#000", 0)'), "rgba(10, 20, 30, 1)")
        self.assertEqual(js('D.mixOklab("rgba(10,20,30,.1)", "#000", 0)'), "rgba(10, 20, 30, 0.1)")
        self.assertEqual(js('D.mixOklab("#ff000080", "#000", 0)'), "rgba(255, 0, 0, 0.502)")
        self.assertEqual(js('D.mixOklab("rgb(100% 0% 0% / 50%)", "#000", 0)'), "rgba(255, 0, 0, 0.5)")

    def test_alpha_lerp_and_fade_keeps_colour(self):
        self.assertEqual(rgba(js('D.mixOklab("rgba(0,0,255,0)", "rgba(0,0,255,1)", 0.25)'))[3], 0.25)
        for p in (0.25, 0.5, 0.75):                         # premultiplied: no darkening on the way to transparent
            r, g, b, a = rgba(js('D.mixOklab("#B5305C", "rgba(0,0,0,0)", %s)' % p))
            self.assertEqual([r, g, b], [181, 48, 92])
            self.assertAlmostEqual(a, 1 - p, places=3)

    def test_bad_input_throws(self):
        for bad in ('"red"', '"var(--red)"', '"#12"', '"rgb(1,2)"', '"hsl(0 50% 50%)"'):
            self.assertIn("colour: can't read", js_error('D.mixOklab(%s, "#000", 0.5)' % bad))
        self.assertIn("mixOklab: p", js_error('D.mixOklab("#000", "#fff", NaN)'))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PositionAt(unittest.TestCase):
    def at(self, times, **o):
        return js("%s.map(t => D.positionAt(t, %s))" % (json.dumps(times), json.dumps(o)))

    def test_every_direction(self):   # before, start, mid, end of first period, mid 2nd, end (t = total), after
        times = [-1, 0, 0.5, 1, 1.5, 2, 3]
        self.assertEqual(self.at(times, period=1, iterations=2, direction="normal"), [0, 0, 0.5, 0, 0.5, 1, 1])
        self.assertEqual(self.at(times, period=1, iterations=2, direction="reverse"), [1, 1, 0.5, 1, 0.5, 0, 0])
        self.assertEqual(self.at(times, period=1, iterations=2, direction="alternate"), [0, 0, 0.5, 1, 0.5, 0, 0])
        self.assertEqual(self.at(times, period=1, iterations=2, direction="alternateReverse"), [1, 1, 0.5, 0, 0.5, 1, 1])

    def test_exact_end_states(self):
        self.assertEqual(self.at([3, 9], period=1, iterations=3, direction="alternate"), [1, 1])
        self.assertEqual(self.at([3], period=1, iterations=3, direction="alternateReverse"), [0])
        self.assertEqual(self.at([2.5, 4], period=1, iterations=2.5, direction="normal"), [0.5, 0.5])  # part iteration

    def test_boundary_belongs_to_next_period(self):
        self.assertEqual(self.at([0.5, 1.0], period=0.5, iterations=4, direction="normal"), [0, 0])
        self.assertEqual(self.at([0.5, 1.0], period=0.5, iterations=4, direction="alternate"), [1, 0])

    def test_infinity_start_rate(self):
        self.assertEqual(self.at([1000.25], period=1, iterations=float("inf"), direction="normal"), [0.25])
        self.assertEqual(self.at([0, 2, 2.25], start=2, period=1, iterations=2, direction="reverse"), [1, 1, 0.75])
        self.assertEqual(self.at([0.25], period=1, iterations=2, rate=2), [0.5])

    def test_bad_input_throws(self):
        self.assertIn("period", js_error("D.positionAt(0, {period: 0})"))
        self.assertIn("iterations", js_error("D.positionAt(0, {period: 1, iterations: 0})"))
        self.assertIn("rate", js_error("D.positionAt(0, {period: 1, rate: -1})"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class CheckProps(unittest.TestCase):
    ACTUAL = {"x": 10, "y": 0, "scale": 1, "opacity": 1, "visible": True, "rotation": 0}

    def check(self, expected, tol=None, actual=None):
        return js("D.checkProps(%s, %s, %s)" % (json.dumps(actual or self.ACTUAL), json.dumps(expected), json.dumps(tol or {})))

    def test_pass_and_default_tolerance(self):
        self.assertEqual(self.check({"x": 10.4, "y": 0, "scale": 1.009, "opacity": 0.995, "visible": True, "rotation": -0.4}), [])

    def test_fail(self):
        self.assertEqual(self.check({"x": 12, "visible": False}),
                         [{"prop": "x", "want": 12, "got": 10}, {"prop": "visible", "want": False, "got": True}])

    def test_custom_tolerance(self):
        self.assertEqual(self.check({"x": 12}, {"x": 3}), [])
        self.assertEqual(len(self.check({"x": 10.4}, {"x": 0.1})), 1)

    def test_missing_prop_fails_and_unknown_prop_throws(self):
        self.assertEqual(self.check({"x": 10, "scale": 1}, actual={"x": 10}), [{"prop": "scale", "want": 1, "got": None}])
        self.assertIn('did you mean "opacity"', js_error('D.checkProps({}, {opactiy: 1})'))

    def test_text_is_exact_and_new_numeric_props(self):  # text, rotationY, dashoffset (D.expect only)
        act = {**self.ACTUAL, "text": "97%", "rotationY": 179.8, "dashoffset": 0.004}
        self.assertEqual(self.check({"text": "97%", "rotationY": 180, "dashoffset": 0}, actual=act), [])
        self.assertEqual(self.check({"text": "97 %"}, actual=act), [{"prop": "text", "want": "97 %", "got": "97%"}])
        self.assertEqual(self.check({"text": ""}, actual={**act, "text": ""}), [])
        self.assertEqual(len(self.check({"dashoffset": 1.01}, actual={**act, "dashoffset": 1})), 0)  # within 0.01
        self.assertEqual(len(self.check({"dashoffset": 0.5}, actual=act)), 1)


READ = """
  global.getComputedStyle = (e) => e._cs;
  global.gsap = { getProperty: (e, p) => (e._gs || {})[p] ?? 0 };
  const mk = (cs, gs, parent = null, text = "") => ({ nodeType: 1, _cs: { display: "block", visibility: "visible",
    opacity: "1", strokeDashoffset: "0px", ...cs }, _gs: gs || {}, parentElement: parent, textContent: text });
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ReadProps(unittest.TestCase):
    """Desk.readProps with a stub DOM and gsap: what a check or probe reads in the browser."""

    def read(self, setup: str):
        return js("(() => { %s %s })()" % (READ, setup))

    def test_reads_gsap_transform_opacity_text_and_dash(self):
        r = self.read('return D.readProps(mk({opacity: "0.5", strokeDashoffset: "1.01px"}, {x: 3, y: -4, scaleX: 1.2, '
                      'rotation: 90, rotationY: 180}, null, "  Hello \\n  world "));')
        self.assertEqual(r, {"x": 3, "y": -4, "scale": 1.2, "rotation": 90, "opacity": 0.5, "visible": True,
                             "text": "Hello world", "rotationY": 180, "dashoffset": 1.01})

    def test_hidden_ancestor_hides_but_stops_at_root(self):
        self.assertFalse(self.read('const p = mk({opacity: "0"}); return D.readProps(mk({}, {}, p)).visible;'))
        self.assertTrue(self.read('const p = mk({opacity: "0"}); const r = mk({}, {}, p); '
                                  'return D.readProps(mk({}, {}, r), r).visible;'))
        self.assertFalse(self.read('return D.readProps(mk({display: "none"})).visible;'))
        self.assertFalse(self.read('return D.readProps(mk({visibility: "hidden"})).visible;'))

    def test_not_an_element_throws(self):
        self.assertIn("expected an element", js_error("D.readProps(null)"))
        self.assertIn("expected an element", js_error("D.readProps({nodeType: 3})"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ParseColor(unittest.TestCase):
    def test_hex_forms(self):
        self.assertEqual(js('D.parseColor("#abc")'), [170, 187, 204, 1])
        self.assertEqual(js('D.parseColor(" #AABBCC ")'), [170, 187, 204, 1])
        self.assertEqual(js('D.parseColor("#aabbcc00")'), [170, 187, 204, 0])
        self.assertEqual(js('D.parseColor("#abcf")'), [170, 187, 204, 1])

    def test_rgb_forms(self):
        self.assertEqual(js('D.parseColor("rgb(1, 2, 3)")'), [1, 2, 3, 1])
        self.assertEqual(js('D.parseColor("rgba(1,2,3,.5)")'), [1, 2, 3, 0.5])
        self.assertEqual(js('D.parseColor("rgb(100% 0% 0% / 50%)")')[:3], [255, 0, 0])

    def test_unreadable_names_fail_loudly(self):
        for bad in ("blue", "transparent", "#abcde", "rgb(1, 2)", ""):
            self.assertIn("can't read", js_error('D.parseColor(%s)' % json.dumps(bad)), bad)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ExistingHelperEdges(unittest.TestCase):
    """Edge cases found in a review of mojs's spec suite against our older pure helpers."""

    def test_keys_rejects_duplicate_and_non_finite(self):
        self.assertIn("two keys at t=0", js_error("D.keys([[0, 0], [0, 5], [1, 10]])"))
        self.assertIn("finite", js_error("D.keys([[0, 0], [1, NaN]])"))
        self.assertIn("finite", js_error("D.keys([[0, 0], [Infinity, 1]])"))

    def test_keys_ease_rejects_flat_curve(self):
        self.assertIn("first and last values are equal", js_error("D.keysEase([[0, 3], [0.5, 9], [1, 3]])"))

    def test_rng_every_seed_distinct_and_repeatable(self):
        a, b, c = js("[0, 1, 2].map(s => { const r = D.rng(s); return [r(), r(), r()]; })")
        self.assertNotEqual(a, b)
        self.assertNotEqual(b, c)
        self.assertEqual(b, js("(() => { const r = D.rng(1); return [r(), r(), r()]; })()"))
        self.assertIn("seed", js_error('D.rng("x")'))

    def test_burst_jitter_range(self):
        self.assertIn("jitter must be in [0, 1]", js_error("D.burstRays(8, {jitter: 2.5})"))
        rays = js("D.burstRays(12, {jitter: 1, seed: 3})")
        self.assertTrue(all(r["scale"] > 0 for r in rays))

    def test_text_order_unknown_throws(self):
        self.assertIn("unknown order", js_error('D.textOrder(4, "sideways")'))

    def test_no_exponent_or_nan_in_paths(self):
        d = js('[D.shapePath("circle", 1e-7, 3e-9), D.pathFromPoints([[1e-9, -1e-12], [5e-8, 2]]), D.shapePath("rect", 0.000001, 4, {radius: 1})]')
        for s in d:
            self.assertNotRegex(s, r"e[-+]?\d|NaN|Infinity|-0(?![.\d])", s)
        self.assertIn("finite", js_error('D.shapePath("rect", NaN, 4)'))
        self.assertIn("finite", js_error("D.pathFromPoints([[0, 0], [NaN, 1]])"))

    def test_every_shape_kind_stays_in_its_box(self):
        """Stricter than test_explainer's version: every kind, x against w and y against h separately."""
        w, h = 100, 40
        kinds = ["circle", "rect", "polygon", "line", "cross", "equal", "zigzag", "curve", "check", "arrow"]
        paths = js("%s.map(k => D.shapePath(k, %d, %d, {points: 5, radius: 8}))" % (json.dumps(kinds), w, h))
        for k, d in zip(kinds, paths):
            self.assertTrue(d.startswith("M"), k)
            for cmd, args in re.findall(r"([MLHVAQCZ])([^MLHVAQCZ]*)", d):
                n = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", args)]
                if cmd == "H":
                    pts = [(x, 0) for x in n]
                elif cmd == "V":
                    pts = [(0, y) for y in n]
                elif cmd == "A":                          # rx ry rot large sweep x y: only the end point is on the path
                    pts = [(n[5], n[6])]
                elif cmd == "Q":                          # control point may bow outside (the curve's belly); end must not
                    pts = [(n[2], n[3])]
                    self.assertTrue(0 <= n[0] <= w, k)
                else:
                    pts = list(zip(n[0::2], n[1::2]))
                for x, y in pts:
                    self.assertTrue(-0.01 <= x <= w + 0.01 and -0.01 <= y <= h + 0.01, f"{k}: {x},{y} outside {w}×{h}")


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(shutil.which("node"), "node not installed")
class Spring(unittest.TestCase):
    """Desk.springAt / springSettle / springEase: the style tokens motion.zeta and motion.omega_hz."""

    def samples(self, z, w, d="null"):
        return js("(() => { const e = D.springEase(%s, %s, %s); return Array.from({length: 201}, (_, i) => e(i / 200)); })()" % (z, w, d))

    def test_ends_exactly_at_0_and_1(self):
        for z, w in [(0.7, 2.0), (1.0, 3.0), (1.3, 1.0)]:
            s = self.samples(z, w)
            self.assertEqual((s[0], s[-1]), (0, 1), (z, w))

    def test_overshoots_only_when_underdamped(self):
        self.assertGreater(max(self.samples(0.7, 2.0)), 1.03)
        for z in (1.0, 1.3):
            s = self.samples(z, 1.5)
            self.assertLessEqual(max(s), 1.0 + 1e-9, z)
            self.assertTrue(all(b >= a - 1e-12 for a, b in zip(s, s[1:])), f"zeta {z} is monotone")

    def test_settle_time_holds_the_tolerance(self):
        for z, w in [(0.7, 2.0), (0.85, 1.4), (1.0, 3.0), (1.3, 1.0)]:
            d = js("D.springSettle(%s, %s)" % (z, w))
            after = js("Array.from({length: 400}, (_, i) => Math.abs(1 - D.springAt(%s, %s, %s + i / 100)))" % (z, w, d))
            self.assertLessEqual(max(after), 0.005 + 1e-9, (z, w, d))

    def test_stiffer_settles_sooner(self):
        self.assertLess(js("D.springSettle(0.8, 3.0)"), js("D.springSettle(0.8, 1.5)"))

    def test_deterministic_and_bad_input_fails(self):
        self.assertEqual(self.samples(0.85, 1.6), self.samples(0.85, 1.6))
        self.assertIn("must be > 0", js_error("D.springAt(0, 2, 0.1)"))
        self.assertIn("must be > 0", js_error("D.springEase(0.8, 2, 0)"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PrimitiveMath(unittest.TestCase):
    """Pure helpers: springTrack, logZoom, swirlAt."""

    def test_spring_track_is_continuous_across_retargets_and_settles(self):
        v = js("(() => { const f = D.springTrack([[0, 100], [0.3, 40], [0.6, 80, 4]], 0.8, 2);"
               " return [0.3 - 1e-6, 0.3, 0.6 - 1e-6, 0.6, 0, 5].map(f); })()")
        self.assertAlmostEqual(v[0], v[1], places=3)   # no jump at a retarget
        self.assertAlmostEqual(v[2], v[3], places=3)
        self.assertEqual(v[4], 0)
        self.assertAlmostEqual(v[5], 80, places=3)
        self.assertEqual(js("D.springTrack([[1, 10]], 0.8, 2, 5)(0.5)"), 5)  # before the first change: from

    def test_spring_track_rejects_bad_input(self):
        self.assertIn("time order", js_error("D.springTrack([[1, 10], [0.5, 2]], 0.8, 2)"))
        self.assertIn("non-empty", js_error("D.springTrack([], 0.8, 2)"))

    def test_log_zoom_geometric(self):
        self.assertEqual(js("[0, 0.5, 1, -1, 2].map(D.logZoom(1, 64))"), [1, 8, 64, 1, 64])
        self.assertAlmostEqual(js("D.logZoom(2, 8)(0.25) / D.logZoom(2, 8)(0)"), js("D.logZoom(2, 8)(1) / D.logZoom(2, 8)(0.75)"))
        self.assertIn("> 0", js_error("D.logZoom(0, 4)"))

    def test_swirl_is_seeded_bounded_and_needs_a_seed(self):
        a = js("[0, 1, 2].map((i) => D.swirlAt(i, 1.5, { seed: 4, w: 300, h: 200, amp: 10 }))")
        self.assertEqual(a, js("[0, 1, 2].map((i) => D.swirlAt(i, 1.5, { seed: 4, w: 300, h: 200, amp: 10 }))"))
        self.assertNotEqual(a, js("[0, 1, 2].map((i) => D.swirlAt(i, 1.5, { seed: 5, w: 300, h: 200, amp: 10 }))"))
        ys = js("Array.from({length: 50}, (_, i) => D.swirlAt(i, 7.3, { seed: 2, w: 300, h: 200 }).y)")
        self.assertTrue(all(0 <= y < 200 for y in ys))
        self.assertIn("seed", js_error("D.swirlAt(0, 1, { seed: 0 })"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class FormatCount(unittest.TestCase):  # D.count's text, grouped with a fixed separator (never the locale)
    def test_grouping_prefix_suffix_decimals(self):
        self.assertEqual(js('[D.formatCount(87000, {sep: ","}), D.formatCount(999), D.formatCount(1000, {sep: ","}),'
                            ' D.formatCount(1234567.891, {decimals: 2, sep: ",", prefix: "$", suffix: " bn"})]'),
                         ["87,000", "999", "1,000", "$1,234,567.89 bn"])

    def test_rounding_carries_and_no_negative_zero(self):
        self.assertEqual(js('[D.formatCount(999.6), D.formatCount(-0.04, {decimals: 1}), D.formatCount(-1500, {sep: " "})]'),
                         ["1000", "0.0", "-1 500"])

    def test_no_separator_by_default_and_bad_input_throws(self):
        self.assertEqual(js("D.formatCount(87000)"), "87000")
        self.assertIn("not a finite number", js_error("D.formatCount(NaN)"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class CalloutLayout(unittest.TestCase):  # D.callout's geometry (ring, label, connector), screen px
    def lay(self, box, **opts):
        return js("D.calloutLayout(%s, 1440, 900, %s)" % (json.dumps(box), json.dumps(opts)))

    def test_auto_side_flips_at_62_percent(self):
        # centre x = 0.62 × 1440 = 892.8: just left of it → label right; at it → label left
        self.assertEqual(self.lay({"x": 792.7, "y": 400, "w": 200, "h": 60})["side"], "right")
        self.assertEqual(self.lay({"x": 792.8, "y": 400, "w": 200, "h": 60})["side"], "left")
        self.assertEqual(self.lay({"x": 100, "y": 400, "w": 200, "h": 60}, side="left")["side"], "left")

    def test_label_beside_the_ring_with_the_gap(self):
        L = self.lay({"x": 260, "y": 260, "w": 300, "h": 70})  # the demo's left-hand target
        self.assertEqual(L["ring"], {"cx": 410, "cy": 295, "rx": 188, "ry": 61.5})
        self.assertEqual(L["label"], {"x": 626, "y": 265, "w": 300, "h": 60})
        R = self.lay({"x": 1000, "y": 560, "w": 220, "h": 70}, width=280)
        self.assertEqual((R["side"], R["label"]["x"], R["label"]["y"]), ("left", 658.8, 565))
        A = self.lay({"x": 600, "y": 400, "w": 200, "h": 60}, side="above")
        self.assertLess(A["label"]["y"] + A["label"]["h"], A["ring"]["cy"] - A["ring"]["ry"])
        B = self.lay({"x": 600, "y": 400, "w": 200, "h": 60}, side="below")
        self.assertGreater(B["label"]["y"], B["ring"]["cy"] + B["ring"]["ry"])

    def test_label_clamped_inside_the_80px_safe_margin(self):
        for box, side in [({"x": 1250, "y": 30, "w": 120, "h": 40}, "right"), ({"x": 20, "y": 840, "w": 120, "h": 40}, "left"),
                          ({"x": 600, "y": 10, "w": 200, "h": 40}, "above"), ({"x": 600, "y": 860, "w": 200, "h": 30}, "below")]:
            L = self.lay(box, side=side)["label"]
            self.assertGreaterEqual(L["x"], 80, (box, side)); self.assertGreaterEqual(L["y"], 80, (box, side))
            self.assertLessEqual(L["x"] + L["w"], 1360, (box, side)); self.assertLessEqual(L["y"] + L["h"], 820, (box, side))

    def test_connector_starts_on_the_ellipse_edge_facing_the_label(self):
        for box, side in [({"x": 260, "y": 260, "w": 300, "h": 70}, "auto"), ({"x": 1000, "y": 560, "w": 220, "h": 70}, "auto"),
                          ({"x": 1250, "y": 30, "w": 120, "h": 40}, "right"), ({"x": 600, "y": 400, "w": 200, "h": 60}, "below")]:
            L = self.lay(box, side=side)
            r, (fx, fy), (tx, ty) = L["ring"], L["from"], L["to"]
            on = ((fx - r["cx"]) / r["rx"]) ** 2 + ((fy - r["cy"]) / r["ry"]) ** 2
            self.assertAlmostEqual(on, 1, delta=0.01, msg=(box, side))           # on the ring
            # it faces the label: the start lies on the segment from the centre to the label anchor
            cross = (fx - r["cx"]) * (ty - r["cy"]) - (fy - r["cy"]) * (tx - r["cx"])
            self.assertAlmostEqual(cross / max(1, abs(tx - r["cx"]) + abs(ty - r["cy"])), 0, delta=0.5, msg=(box, side))
            self.assertGreater((fx - r["cx"]) * (tx - r["cx"]) + (fy - r["cy"]) * (ty - r["cy"]), 0)
        L = self.lay({"x": 260, "y": 260, "w": 300, "h": 70})
        self.assertEqual(L["to"], [626, 295])                                 # the middle of the label's near (left) side
        self.assertEqual(L["from"], [598, 295])                               # the ring's right-most point

    def test_deterministic(self):
        expr = 'JSON.stringify(D.calloutLayout({x: 333.3, y: 222.2, w: 111.1, h: 44.4}, 1440, 900, {side: "below", gap: 17}))'
        self.assertEqual(js(expr), js(expr))

    def test_bad_input_throws_with_a_hint(self):
        self.assertIn('did you mean "right"', js_error('D.calloutLayout({x: 0, y: 0, w: 10, h: 10}, 1440, 900, {side: "rigth"})'))
        self.assertIn("sides: auto, left, right, above, below", js_error('D.calloutLayout({x: 0, y: 0, w: 10, h: 10}, 1440, 900, {side: "up"})'))
        self.assertIn("target box", js_error('D.calloutLayout({x: 0, y: 0, w: NaN, h: 10}, 1440, 900)'))
        self.assertIn("target box", js_error('D.calloutLayout(null, 1440, 900)'))
        self.assertIn("width must be", js_error('D.calloutLayout({x: 0, y: 0, w: 10, h: 10}, 1440, 900, {width: -1})'))
