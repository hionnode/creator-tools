"""desk.js pure helpers for layout, colour, curves and morphs, run in node (ideas seen in Graphite): ranges with units, stepped time,
palette spread, text-on-fill contrast, Poisson scatter, repeat layout, relative placement, the zoom grid level,
boxes that meet, number trimming, the ready gate's verdict and trace.

Each test names the property the helper is FOR (no two scatter points closer than minDist, the last palette item
ends on the last stop, the grid cell never under its minimum, ...), so a helper that returns something plausible
but wrong fails here. Run behind the session's headless lock (node)."""
import json
import math
import shutil
import subprocess
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
DESK = json.dumps(str(ENGINE / "kit" / "desk.js"))


def js(expr: str, setup: str = ""):
    """Evaluate `expr` with D = window.Desk in node and return it as JSON."""
    code = "global.window = {}; require(%s); const D = window.Desk; %s console.log(JSON.stringify(%s));" % (DESK, setup, expr)
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def js_async(expr: str, setup: str = ""):
    """Await `expr` (a promise) in node and return {ok: value} or {err: message}."""
    code = ("global.window = {}; require(%s); const D = window.Desk; %s"
            "Promise.resolve().then(() => %s).then((v) => console.log(JSON.stringify({ok: v})),"
            " (e) => console.log(JSON.stringify({err: e.message})));") % (DESK, setup, expr)
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def js_error(expr: str) -> str:
    """The message `expr` throws (fails the test if it does not throw)."""
    code = ("global.window = {}; require(%s); const D = window.Desk;"
            "try { %s; console.log(JSON.stringify(null)); } catch (e) { console.log(JSON.stringify(e.message)); }") % (DESK, expr)
    msg = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    if msg is None:
        raise AssertionError(f"did not throw: {expr}")
    return msg


QUIET = "console.warn = () => {};"  # checkRange's soft warning would print into the test log


@unittest.skipUnless(shutil.which("node"), "node not installed")
class CheckRange(unittest.TestCase):
    def test_inside_is_silent(self):
        self.assertEqual(js('D.checkRange("d", 2, {unit: "s", soft: [0.1, 8], hard: [0, 60]})'), "")

    def test_soft_warns_with_unit_and_does_not_throw(self):
        w = js('D.checkRange("d", 40, {unit: "s", soft: [0.1, 8], hard: [0, 60]})', QUIET)
        self.assertIn("40 s", w)
        self.assertIn("[0.1, 8] s", w)

    def test_soft_warning_goes_to_console_warn_not_error(self):
        got = js("out", "const out = []; console.warn = (m) => out.push(['warn', m]); console.error = (m) => out.push(['error', m]);"
                    'D.checkRange("fps", 90, {unit: "fps", soft: [6, 60]});')
        self.assertEqual([k for k, _ in got], ["warn"])

    def test_hard_throws_with_unit_and_range(self):
        msg = js_error('D.checkRange("d", -1, {unit: "s", hard: [0, 60]})')
        self.assertIn("-1 s", msg)
        self.assertIn("[0, 60] s", msg)

    def test_open_bounds_and_non_numbers(self):
        self.assertEqual(js('D.checkRange("x", 1e9, {hard: [0, null]})'), "")
        self.assertIn("must be a number", js_error('D.checkRange("x", "3", {hard: [0, 1]})'))
        self.assertIn("must be a number", js_error('D.checkRange("x", NaN)'))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class QuantizeTime(unittest.TestCase):
    def test_holds_inside_a_step_and_changes_at_the_boundary(self):
        q = js("[0, 0.124, 0.125, 0.249, 0.25, 0.37, 0.375, 0.38].map((t) => D.quantizeTime(t, 0.125))")
        self.assertEqual(q, [0, 0, 0.125, 0.125, 0.25, 0.25, 0.375, 0.375])

    def test_float_noise_lands_on_the_step(self):
        """The bug: 0.3 + 0.075 / 0.125 is 2.9999…, so a plain floor held the previous step one frame too long."""
        self.assertEqual(js("D.quantizeTime(0.3 + 0.075, 0.125)"), 0.375)

    def test_bad_step_falls_back_to_real_time(self):
        self.assertEqual(js("[D.quantizeTime(0.33, 0), D.quantizeTime(0.33, Infinity), D.quantizeTime(0.33, NaN)]"), [0.33] * 3)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PaletteSpread(unittest.TestCase):
    STOPS = '["#ff0000", "#0000ff"]'

    def test_even_ends_on_both_stops_and_never_wraps(self):
        c = js("D.paletteSpread(5, %s)" % self.STOPS)
        self.assertEqual(c[0], "rgba(255, 0, 0, 1)")
        self.assertEqual(c[-1], "rgba(0, 0, 255, 1)")   # clamped: a wrap would put the last item back on red
        self.assertEqual(len(set(c)), 5)

    def test_reverse(self):
        self.assertEqual(js("D.paletteSpread(5, %s, {reverse: true})" % self.STOPS), js("D.paletteSpread(5, %s).reverse()" % self.STOPS))

    def test_cycle_repeats_every_k(self):
        c = js('D.paletteSpread(7, %s, {mode: "cycle", every: 3})' % self.STOPS)
        self.assertEqual(c[0:3], c[3:6])
        self.assertEqual(c[6], c[0])
        self.assertEqual(c[2], "rgba(0, 0, 255, 1)")

    def test_seeded_is_repeatable_and_seed_dependent(self):
        a = js('D.paletteSpread(6, %s, {mode: "seeded", seed: 4})' % self.STOPS)
        self.assertEqual(a, js('D.paletteSpread(6, %s, {mode: "seeded", seed: 4})' % self.STOPS))
        self.assertNotEqual(a, js('D.paletteSpread(6, %s, {mode: "seeded", seed: 5})' % self.STOPS))

    def test_three_stops_pass_the_middle_one(self):
        self.assertEqual(js('D.paletteSpread(3, ["#ff0000", "#00ff00", "#0000ff"])')[1], "rgba(0, 255, 0, 1)")

    def test_edges_and_errors(self):
        self.assertEqual(js('D.paletteSpread(1, ["#ff0000", "#0000ff"])'), ["rgba(255, 0, 0, 1)"])
        self.assertEqual(js('D.paletteSpread(0, ["#ff0000"])'), [])
        self.assertEqual(js('D.paletteSpread(2, ["#123456"])'), ["rgba(18, 52, 86, 1)"] * 2)
        self.assertIn('did you mean "even"', js_error('D.paletteSpread(3, ["#000"], {mode: "evn"})'))
        self.assertIn("every", js_error('D.paletteSpread(3, ["#000"], {mode: "cycle"})'))
        self.assertIn("can't read", js_error('D.paletteSpread(3, ["tomato"])'))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TextOn(unittest.TestCase):
    def test_light_and_dark_backgrounds(self):
        self.assertEqual(js('D.textOn("#FFCF70")'), "#000000")   # highlighter yellow: dark text
        self.assertEqual(js('D.textOn("#1E5AA8")'), "#ffffff")   # house blue: light text
        self.assertEqual(js('D.textOn("#ffffff")'), "#000000")
        self.assertEqual(js('D.textOn("#000000")'), "#ffffff")

    def test_flips_at_the_wcag_midpoint(self):
        # grey 117 has luminance 0.178 (< 0.179: white text); grey 118 has 0.182 (black text)
        self.assertEqual(js('[D.textOn("rgb(117, 117, 117)"), D.textOn("rgb(118, 118, 118)")]'), ["#ffffff", "#000000"])

    def test_both_choices_meet_their_contrast(self):
        """Over a sweep of greys the pick always has the higher WCAG contrast ratio of the two."""
        for g in range(0, 256, 5):
            pick = js('D.textOn("rgb(%d, %d, %d)")' % (g, g, g))
            c = g / 255
            lin = c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
            vs_black, vs_white = (lin + 0.05) / 0.05, 1.05 / (lin + 0.05)
            self.assertEqual(pick, "#000000" if vs_black > vs_white else "#ffffff", g)

    def test_translucent_is_composited_over_the_backdrop(self):
        self.assertEqual(js('D.textOn("rgba(0, 0, 0, 0.2)", "#ffffff")'), "#000000")   # a faint shade on white is light
        self.assertEqual(js('D.textOn("rgba(0, 0, 0, 0.9)", "#ffffff")'), "#ffffff")
        self.assertIn("backdrop", js_error('D.textOn("rgba(0, 0, 0, 0.5)")'))
        self.assertIn("opaque", js_error('D.textOn("rgba(0, 0, 0, 0.5)", "#ffffff80")'))

    def test_custom_inks(self):
        self.assertEqual(js('D.textOn("#1E5AA8", null, {dark: "#16212E", light: "#F2F5F8"})'), "#F2F5F8")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class Scatter(unittest.TestCase):
    POLY = "[[300, 200], [900, 160], [1180, 420], [1000, 760], [420, 720], [220, 480]]"

    @staticmethod
    def inside(poly, x, y):
        c = False
        j = len(poly) - 1
        for i in range(len(poly)):
            (xi, yi), (xj, yj) = poly[i], poly[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                c = not c
            j = i
        return c

    def test_no_two_points_closer_than_min_dist(self):
        for shape, d in ((self.POLY, 46), ('{"x": 0, "y": 0, "w": 400, "h": 300}', 20)):
            pts = js("D.scatter(%s, %d, 3)" % (shape, d))
            self.assertGreater(len(pts), 10)
            closest = min(math.dist(a, b) for i, a in enumerate(pts) for b in pts[i + 1:])
            self.assertGreaterEqual(closest, d, shape)

    def test_every_point_is_inside_the_shape(self):
        poly = json.loads(self.POLY)
        pts = js("D.scatter(%s, 40, 9)" % self.POLY)
        self.assertEqual([p for p in pts if not self.inside(poly, *p)], [])
        box = js('D.scatter({x: 10, y: 20, w: 300, h: 100}, 15, 2)')
        self.assertTrue(all(10 <= x <= 310 and 20 <= y <= 120 for x, y in box))

    def test_fills_evenly(self):
        """Poisson-disk is maximal: no empty patch could take another point (every probe within 2 × minDist of one)."""
        pts = js('D.scatter({x: 0, y: 0, w: 400, h: 300}, 25, 1)')
        for gx in range(10, 400, 40):
            for gy in range(10, 300, 40):
                self.assertLess(min(math.dist((gx, gy), p) for p in pts), 50, (gx, gy))

    def test_seeded_and_byte_identical(self):
        a = js("D.scatter(%s, 46, 7)" % self.POLY)
        self.assertEqual(json.dumps(a), json.dumps(js("D.scatter(%s, 46, 7)" % self.POLY)))
        self.assertNotEqual(a, js("D.scatter(%s, 46, 8)" % self.POLY))
        self.assertTrue(all(round(v, 2) == v for p in a for v in p), "points are rounded to 0.01 px")

    def test_errors(self):
        self.assertIn("minDist", js_error('D.scatter({x: 0, y: 0, w: 10, h: 10}, 0)'))
        self.assertIn("polygon", js_error("D.scatter([[0, 0], [1, 1]], 5)"))
        self.assertIn("more than", js_error('D.scatter({x: 0, y: 0, w: 4000, h: 4000}, 1)'))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class RepeatLayout(unittest.TestCase):
    def test_radial_positions_and_outward_turn(self):
        s = js('D.repeatLayout("radial", 4, {cx: 100, cy: 100, r: 50})')
        self.assertEqual([(p["x"], p["y"], p["angle"]) for p in s], [(100, 50, 0), (150, 100, 90), (100, 150, 180), (50, 100, 270)])
        self.assertEqual([p["i"] for p in s], [0, 1, 2, 3])

    def test_partial_sweep_includes_both_ends(self):
        s = js('D.repeatLayout("radial", 3, {cx: 0, cy: 0, r: 10, start: 0, sweep: 180})')
        self.assertEqual([(p["x"], p["y"]) for p in s], [(10, 0), (0, 10), (-10, 0)])

    def test_grid_and_points(self):
        g = js('D.repeatLayout("grid", 5, {cols: 2, x: 10, y: 20, dx: 30, dy: 40})')
        self.assertEqual([(p["x"], p["y"]) for p in g], [(10, 20), (40, 20), (10, 60), (40, 60), (10, 100)])
        p = js('D.repeatLayout("points", null, {points: [[1.234, 5], [6, 7]]})')
        self.assertEqual([(q["x"], q["y"]) for q in p], [(1.23, 5), (6, 7)])

    def test_errors(self):
        self.assertIn('did you mean "radial"', js_error('D.repeatLayout("radail", 3)'))
        self.assertIn("2 points", js_error('D.repeatLayout("points", 3, {points: [[0, 0], [1, 1]]})'))
        self.assertIn("n must", js_error('D.repeatLayout("grid", 0)'))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class Place(unittest.TestCase):
    def test_chains_resolve_from_the_anchor(self):
        p = js('D.place({a: {x: 100, y: 50, w: 200, h: 40}, b: {below: "a", gap: 10, w: 100, h: 20},'
               ' c: {below: "b", gap: 5, w: 100, h: 20}, d: {right: "a", gap: 8, w: 60, h: 20, align: "center"},'
               ' e: {above: "a", gap: 4, w: 100, h: 10, align: "end"}, f: {left: "a", gap: 2, w: 30, h: 40}})')
        self.assertEqual(p["b"], {"x": 100, "y": 100, "w": 100, "h": 20})
        self.assertEqual(p["c"], {"x": 100, "y": 125, "w": 100, "h": 20})
        self.assertEqual(p["d"], {"x": 308, "y": 60, "w": 60, "h": 20})
        self.assertEqual(p["e"], {"x": 200, "y": 36, "w": 100, "h": 10})
        self.assertEqual(p["f"], {"x": 68, "y": 50, "w": 30, "h": 40})

    def test_order_follows_the_specs_not_the_walk(self):
        self.assertEqual(list(js('D.place({c: {below: "a", w: 1, h: 1}, a: {x: 0, y: 0, w: 1, h: 1}})')), ["c", "a"])

    def test_moving_the_anchor_moves_the_group(self):
        a = js('D.place({a: {x: 0, y: 0, w: 10, h: 10}, b: {below: "a", w: 10, h: 10}, c: {right: "b", w: 5, h: 5}})')
        b = js('D.place({a: {x: 7, y: 3, w: 10, h: 10}, b: {below: "a", w: 10, h: 10}, c: {right: "b", w: 5, h: 5}})')
        self.assertEqual([(b[k]["x"] - a[k]["x"], b[k]["y"] - a[k]["y"]) for k in "abc"], [(7, 3)] * 3)

    def test_cycle_names_the_loop(self):
        msg = js_error('D.place({a: {below: "b", w: 1, h: 1}, b: {right: "c", w: 1, h: 1}, c: {below: "a", w: 1, h: 1}})')
        self.assertIn("a → b → c → a is a cycle", msg)

    def test_unknown_anchor_suggests(self):
        msg = js_error('D.place({title: {x: 0, y: 0, w: 1, h: 1}, sub: {below: "titel", w: 1, h: 1}})')
        self.assertIn('"sub" is placed against "titel"', msg)
        self.assertIn('did you mean "title"', msg)

    def test_other_errors(self):
        self.assertIn("one side", js_error('D.place({a: {x: 0, y: 0}, b: {below: "a", right: "a"}})'))
        self.assertIn("needs x and y", js_error('D.place({a: {w: 1, h: 1}})'))
        self.assertIn('did you mean "center"', js_error('D.place({a: {x: 0, y: 0}, b: {below: "a", align: "centre"}})'))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class GridLevel(unittest.TestCase):
    def test_cell_never_under_min_over_a_zoom_sweep(self):
        levels = js("Array.from({length: 401}, (_, i) => D.gridLevel(Math.pow(1 / 64, i / 400), {base: 48, min: 24}))")
        self.assertTrue(all(l["screen"] >= 24 for l in levels))
        self.assertTrue(all(l["screen"] < 48 for l in levels if l["m"] > 0), "a doubled cell is under 2 × min")
        self.assertEqual(levels[0], {"m": 0, "cells": 1, "screen": 48, "fine": 0})
        self.assertEqual((levels[-1]["m"], levels[-1]["screen"]), (5, 24))   # 48 / 64 = 0.75 px, × 2^5 = 24

    def test_levels_only_double_and_fine_lines_never_pop(self):
        levels = js("Array.from({length: 801}, (_, i) => D.gridLevel(Math.pow(1 / 64, i / 800), {base: 48, min: 24}))")
        for a, b in zip(levels, levels[1:]):
            self.assertIn(b["m"] - a["m"], (0, 1))
            if b["m"] == a["m"] + 1 and a["m"] > 0:
                # the old main lines become the new fine lines: fine opacity just after ≈ 1, just before the old
                # fine lines had faded to ≈ 0
                self.assertGreater(b["fine"], 0.95)
                self.assertLess(a["fine"], 0.05)

    def test_zooming_in_stays_at_base(self):
        self.assertEqual(js("D.gridLevel(3)"), {"m": 0, "cells": 1, "screen": 144, "fine": 0})

    def test_errors(self):
        self.assertIn("scale", js_error("D.gridLevel(0)"))
        self.assertIn("base and min", js_error("D.gridLevel(1, {min: 0})"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class MeetBoxes(unittest.TestCase):
    def test_same_line_neighbours_meet_and_split_the_gap(self):
        b = js("D.meetBoxes([{x: 0, y: 0, w: 50, h: 20}, {x: 62, y: 2, w: 40, h: 20}, {x: 110, y: 0, w: 30, h: 20}])")
        self.assertEqual(b, [{"x": 0, "y": 0, "w": 56, "h": 20}, {"x": 56, "y": 2, "w": 50, "h": 20}, {"x": 106, "y": 0, "w": 34, "h": 20}])
        self.assertEqual([round(p["x"] + p["w"] - q["x"], 6) for p, q in zip(b, b[1:])], [0, 0])

    def test_other_lines_wide_gaps_and_overlaps_are_left_alone(self):
        src = [{"x": 0, "y": 0, "w": 10, "h": 20}, {"x": 15, "y": 40, "w": 10, "h": 20},   # next line
               {"x": 100, "y": 0, "w": 10, "h": 20},                                       # 90 px away
               {"x": 105, "y": 0, "w": 10, "h": 20}]                                       # overlaps the last
        self.assertEqual(js("D.meetBoxes(%s, {maxGap: 32})" % json.dumps(src)), src)

    def test_input_order_kept(self):
        b = js("D.meetBoxes([{x: 60, y: 0, w: 10, h: 10}, {x: 0, y: 0, w: 50, h: 10}])")
        self.assertEqual(b, [{"x": 55, "y": 0, "w": 15, "h": 10}, {"x": 0, "y": 0, "w": 55, "h": 10}])

    def test_errors(self):
        self.assertIn("box 1", js_error("D.meetBoxes([{x: 0, y: 0, w: 1, h: 1}, {x: 0}])"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class FormatCountTrim(unittest.TestCase):
    def test_default_text_is_unchanged(self):
        self.assertEqual(js('[D.formatCount(8.1, {decimals: 2}), D.formatCount(3, {decimals: 2}), D.formatCount(8.1, {decimals: 2, trim: false})]'),
                         ["8.10", "3.00", "8.10"])

    def test_trims_only_when_exact(self):
        got = js("[8.1, 3, 8.0999, 3.104, 1234.5].map((v) => D.formatCount(v, {decimals: 2, trim: true, sep: ','}))")
        self.assertEqual(got, ["8.1", "3", "8.10", "3.10", "1,234.5"])

    def test_float_noise_snaps(self):
        """Graphite's case: 29.999999999999996 at 2 decimals must read "30", not "30.00" or "29.99"."""
        self.assertEqual(js("D.formatCount(29.999999999999996, {decimals: 2, trim: true})"), "30")
        self.assertEqual(js("D.formatCount(0.1 + 0.2, {decimals: 2, trim: true})"), "0.3")

    def test_no_negative_zero(self):
        self.assertEqual(js("[D.formatCount(-0, {decimals: 2, trim: true}), D.formatCount(-0.004, {decimals: 2, trim: true}), D.formatCount(-1e-15, {decimals: 1, trim: true})]"),
                         ["0", "0.00", "0"])
        self.assertEqual(js('D.formatCount(-2.5, {decimals: 2, trim: true, prefix: "$"})'), "-$2.5")


FAKE_DOC = """
const el = (fam, text) => ({ childNodes: [{ nodeType: 3, textContent: text }], fam });
const mkRoot = (els, imgs) => ({ id: "s1", querySelectorAll: (q) => (q === "img" ? imgs : els) });
const win = { getComputedStyle: (e) => ({ fontFamily: e.fam }), rough: {} };
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ReadyGate(unittest.TestCase):
    def test_verdict_names_each_unresolved_resource(self):
        v = js('D.readyVerdict({fonts: [{family: "Newsreader", status: "error"}, {family: "IBM Plex Sans", status: "loaded"}],'
               ' used: ["Newsreader", "IBM Plex Sans", "Georgia"], images: [{src: "a.png", ok: true}, {src: "b.png", ok: false}],'
               ' libs: [{name: "roughjs", global: "rough", present: false}]})')
        self.assertEqual(len(v), 3)
        self.assertIn("font 'Newsreader' is declared but never loaded", v[0])
        self.assertIn("b.png", v[1])
        self.assertIn("window.rough", v[2])

    def test_all_resolved_is_empty(self):
        self.assertEqual(js('D.readyVerdict({fonts: [{family: "\\"X\\"", status: "loaded"}, {family: "X", status: "error"}], used: ["X"]})'), [])
        self.assertEqual(js("D.readyVerdict()"), [])
        self.assertIn("never became ready", js("D.readyVerdict({fontsTimedOut: true})")[0])

    def test_gate_resolves_when_everything_loaded(self):
        r = js_async('D.ready(mkRoot([el("Newsreader", "Hi")], [{getAttribute: () => "a.png", decode: () => Promise.resolve()}]),'
                     ' {libs: ["roughjs"], doc: {fonts: Object.assign([{family: "Newsreader", status: "loaded"}], {ready: Promise.resolve()})}, win})',
                     FAKE_DOC)
        self.assertEqual(r, {"ok": {"ok": True, "failures": []}})

    def test_gate_fails_loudly_on_a_broken_image_a_missing_lib_and_a_hung_font(self):
        r = js_async('D.ready(mkRoot([el("Newsreader", "Hi")], [{getAttribute: () => "b.png", decode: () => Promise.reject(new Error("x"))}]),'
                     ' {libs: ["d3"], timeout: 50, doc: {fonts: Object.assign([{family: "Newsreader", status: "loading"}], {ready: new Promise(() => {})})}, win})',
                     FAKE_DOC)
        self.assertIn("err", r)
        for part in ("s1 has unresolved resources", "never became ready", "'Newsreader'", "b.png", "window.d3"):
            self.assertIn(part, r["err"])

    def test_non_strict_returns_the_failures(self):
        r = js_async('D.ready(mkRoot([], []), {libs: ["d3"], strict: false, doc: {fonts: Object.assign([], {ready: Promise.resolve()})}, win})', FAKE_DOC)
        self.assertEqual(r["ok"]["ok"], False)
        self.assertEqual(len(r["ok"]["failures"]), 1)

    def test_unknown_lib_suggests(self):
        r = js_async('D.ready(mkRoot([], []), {libs: ["rough"], doc: {fonts: Object.assign([], {ready: Promise.resolve()})}, win})', FAKE_DOC)
        self.assertIn('did you mean "roughjs"', r["err"])


@unittest.skipUnless(shutil.which("node"), "node not installed")
class Trace(unittest.TestCase):
    def test_silent_by_default(self):
        got = js("[D.trace('cam', {k: 2}), out]", "const out = []; console.debug = (m) => out.push(m);")
        self.assertEqual(got, [None, []])

    def test_prints_one_line_when_on(self):
        got = js("[D.trace('cam', 'push', {k: 2}), out]", "const out = []; console.debug = (m) => out.push(m); D.trace.on = true;")
        self.assertEqual(got, ['[dk] cam: push {"k":2}', ['[dk] cam: push {"k":2}']])



# ---------- part 2: curves, paths, morphs, gradient stops ----------

def cubics(d: str):
    """Segments of a "M x y C x y x y x y …" path (one subpath) as [(p0, c1, c2, p3)]."""
    import re
    parts = re.findall(r"[MCLZ]|-?[\d.]+", d)
    out, cur, i = [], None, 0
    while i < len(parts):
        c = parts[i]
        if c == "M":
            cur = (float(parts[i + 1]), float(parts[i + 2])); i += 3
        elif c == "C":
            v = [float(x) for x in parts[i + 1:i + 7]]
            seg = (cur, (v[0], v[1]), (v[2], v[3]), (v[4], v[5]))
            out.append(seg); cur = seg[3]; i += 7
        else:
            i += 1
    return out


def bez(seg, t):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = seg
    u = 1 - t
    return (u ** 3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3,
            u ** 3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class CurveThrough(unittest.TestCase):
    PTS = "[[0, 0], [1, 2], [2.5, 1], [3, 3], [5, 2]]"

    def test_passes_every_point(self):
        got = js("[0, 1, 2.5, 3, 5].map(D.curveThrough(%s))" % self.PTS)
        for g, want in zip(got, [0, 2, 1, 3, 2]):
            self.assertAlmostEqual(g, want, places=9)

    def test_flat_beyond_the_ends_and_order_free(self):
        self.assertEqual(js("[-10, -0.001, 5.001, 99].map(D.curveThrough(%s))" % self.PTS), [0, 0, 2, 2])
        self.assertEqual(js("[0.3, 1.7, 4.2].map(D.curveThrough(%s))" % self.PTS),
                         js("[0.3, 1.7, 4.2].map(D.curveThrough(%s.reverse()))" % self.PTS))

    def test_no_kink_at_interior_points_and_natural_ends(self):
        """Slopes just left and right of each interior point agree (C1); curvature is ~0 at both ends (natural)."""
        e = 1e-5
        for x in (1, 2.5, 3):
            l, m, r = js("[%r, %r, %r].map(D.curveThrough(%s))" % (x - e, x, x + e, self.PTS))
            self.assertAlmostEqual((m - l) / e, (r - m) / e, delta=1e-3, msg=x)
        a, b, c = js("[1e-4, 2e-4, 3e-4].map(D.curveThrough(%s))" % self.PTS)
        self.assertAlmostEqual((c - 2 * b + a) / 1e-8, 0, delta=0.05)

    def test_two_points_are_a_straight_line(self):
        self.assertEqual(js("[0, 0.25, 1].map(D.curveThrough([[0, 10], [1, 20]]))"), [10, 12.5, 20])

    def test_a_later_point_at_the_same_x_wins(self):
        """Two points at one x would make the spline's system singular; the later one stands, nothing blows up."""
        got = js("[1, 0.5].map(D.curveThrough([[0, 0], [1, 2], [2, 0], [1 + 1e-12, 5]]))")
        self.assertAlmostEqual(got[0], 5, places=6)
        self.assertTrue(math.isfinite(got[1]))

    def test_errors(self):
        self.assertIn("at least 2", js_error("D.curveThrough([[1, 1], [1, 2]])"))
        self.assertIn("finite", js_error("D.curveThrough([[0, 0], [1, NaN]])"))
        self.assertIn("list", js_error("D.curveThrough(3)"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PathModes(unittest.TestCase):
    SPIKY = "[[100, 500], [200, 480], [300, 200], [400, 190], [500, 520], [600, 510]]"

    def test_default_and_boolean_forms_are_unchanged(self):
        self.assertEqual(js("D.pathFromPoints(%s)" % self.SPIKY), js("D.pathFromPoints(%s, true)" % self.SPIKY))
        self.assertEqual(js("D.pathFromPoints(%s, {})" % self.SPIKY), js("D.pathFromPoints(%s)" % self.SPIKY))
        self.assertEqual(js("D.pathFromPoints([[0, 0], [10, 10], [20, 0]], {smooth: false})"), "M0 0L10 10L20 0")

    def test_monotone_never_leaves_each_pieces_box(self):
        """Catmull-Rom overshoots this data (checked, so the test can fail); the monotone curve stays inside every
        segment's own box of its two points, and passes through every point."""
        pts = json.loads(self.SPIKY)
        def worst(d):
            w = 0
            for k, seg in enumerate(cubics(d)):
                (xa, ya), (xb, yb) = pts[k], pts[k + 1]
                for i in range(101):
                    x, y = bez(seg, i / 100)
                    w = max(w, min(xa, xb) - x, x - max(xa, xb), min(ya, yb) - y, y - max(ya, yb))
            return w
        self.assertGreater(worst(js("D.pathFromPoints(%s)" % self.SPIKY)), 10)
        mono = js('D.pathFromPoints(%s, {mode: "monotone"})' % self.SPIKY)
        self.assertLessEqual(worst(mono), 0.01)  # path numbers are rounded to 0.01 px
        self.assertEqual([s[3] for s in cubics(mono)], [tuple(map(float, p)) for p in pts[1:]])

    def test_monotone_takes_any_route_and_repeated_points(self):
        loop = js('D.pathFromPoints([[0, 0], [100, 0], [100, 100], [100, 100], [0, 100]], {mode: "monotone"})')
        self.assertEqual(len(cubics(loop)), 3)  # the repeated point has no chord and is dropped
        self.assertNotIn("NaN", loop)

    def test_simplify_joins_near_collinear_points(self):
        self.assertEqual(js("D.pathFromPoints([[0, 0], [10, 0.4], [20, -0.3], [30, 0], [30, 50]], {smooth: false, simplify: 1})"),
                         "M0 0L30 0L30 50")  # the corner stays, the noise goes
        dense = "[...Array(61).keys()].map((i) => [i * 14, Math.round(18 * Math.sin(i / 4) * 100) / 100])"
        self.assertLess(len(cubics(js("D.pathFromPoints(%s, {simplify: 2})" % dense))), 20)
        self.assertEqual(len(cubics(js("D.pathFromPoints(%s)" % dense))), 60)

    def test_errors(self):
        self.assertIn('did you mean "monotone"', js_error('D.pathFromPoints([[0, 0], [1, 1]], {mode: "monotne"})'))
        self.assertIn("simplify", js_error("D.pathFromPoints([[0, 0], [1, 1]], {simplify: -1})"))
        self.assertIn("finite", js_error('D.pathFromPoints([[0, 0], [NaN, 1], [2, 2]], {mode: "monotone"})'))


CIRCLE = 'D.shapePath("circle", 200, 200)'
SQUARE = 'D.shapePath("rect", 200, 200)'


@unittest.skipUnless(shutil.which("node"), "node not installed")
class MorphPath(unittest.TestCase):
    def test_counts_match_and_ends_are_exact(self):
        got = js("(() => { const a = %s, b = %s, f = D.morphPath(a, b); return [f(0) === a, f(1) === b, f(-1) === a, f(2) === b,"
                 " f.counts, (f.from.match(/C/g) || []).length, (f.to.match(/C/g) || []).length, (f(0.37).match(/C/g) || []).length]; })()"
                 % (CIRCLE, 'D.shapePath("polygon", 200, 200, {points: 5})'))
        self.assertEqual(got[:4], [True] * 4)
        self.assertEqual(got[4], [5])  # circle: 4 quarter arcs, one split to meet the pentagon's 5 sides
        self.assertEqual(got[5:], [5, 5, 5])

    def test_arcs_become_cubics_on_the_circle(self):
        """The circle's two arcs are cut into ≤ 90° cubics whose curve stays on the circle (within 0.1 px)."""
        d = js("D.morphPath(%s, %s).from" % (CIRCLE, CIRCLE))
        segs = cubics(d)
        self.assertEqual(len(segs), 4)
        for seg in segs:
            for i in range(11):
                x, y = bez(seg, i / 10)
                self.assertAlmostEqual(math.hypot(x - 100, y - 100), 100, delta=0.1)

    def test_lines_keep_their_handles_on_the_anchors(self):
        segs = cubics(js("D.morphPath(%s, %s).to" % (CIRCLE, SQUARE)))
        self.assertTrue(all(s[1] == s[0] and s[2] == s[3] for s in segs), "a line promoted to a cubic stays straight")

    def test_relative_and_shorthand_commands_read_the_same(self):
        same = js('[D.morphPath("M10 10L60 10L60 60Z", "M0 0H5V5Z").from, D.morphPath("m10 10l50 0l0 50z", "M0 0H5V5Z").from,'
                  ' D.morphPath("M10 10H60V60Z", "M0 0H5V5Z").from]')
        self.assertEqual(same[0], same[1])
        self.assertEqual(same[0], same[2])
        q = js('D.morphPath("M0 0Q50 100 100 0", "M0 0Q50 100 100 0").from')
        self.assertEqual(q, "M0 0C33.33 66.67 66.67 66.67 100 0")  # the 2/3 rule

    def test_missing_subpaths_grow_from_a_point(self):
        f = js('(() => { const f = D.morphPath(D.shapePath("cross", 100, 100), D.shapePath("check", 100, 100)); return [f.counts, f.to]; })()')
        self.assertEqual(len(f[0]), 2)
        self.assertEqual(f[1].count("M"), 2)

    def test_closed_rings_are_turned_to_travel_least(self):
        """The same square written from another corner morphs onto itself: no anchor travels."""
        self.assertEqual(js('D.morphPath("M0 0H100V100H0Z", "M100 100H0V0H100Z").travel'), 0)

    def test_deterministic(self):
        expr = "D.morphPath(%s, %s)(0.4)" % (CIRCLE, SQUARE)
        self.assertEqual(js(expr), js(expr))

    def test_errors(self):
        self.assertIn("unknown path command", js_error('D.morphPath("M0 0X10 10", "M0 0L1 1")'))
        self.assertIn("needs 6 numbers", js_error('D.morphPath("M0 0C1 1 2", "M0 0L1 1")'))
        self.assertIn("non-empty", js_error('D.morphPath("", "M0 0L1 1")'))
        self.assertIn("start with", js_error('D.morphPath("L10 10", "M0 0L1 1")'))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class MorphChain(unittest.TestCase):
    SMALL = '"M95 100A5 5 0 1 1 105 100A5 5 0 1 1 95 100"'

    def test_distance_shares_follow_the_travel(self):
        got = js("(() => { const s = [%s, %s, %s], c = D.morphChain(s, {distribute: 'distance'}), a = D.morphPath(s[0], s[1]).travel,"
                 " b = D.morphPath(s[1], s[2]).travel; return [c.legs, a / (a + b)]; })()" % (self.SMALL, CIRCLE, SQUARE))
        self.assertAlmostEqual(got[0][0][1], got[1], places=5)
        self.assertEqual(got[0][1][1], 1)

    def test_time_is_equal_and_still_legs_fall_back(self):
        self.assertEqual(js("D.morphChain([%s, %s, %s]).legs" % (self.SMALL, CIRCLE, SQUARE)), [[0, 0.5], [0.5, 1]])
        self.assertEqual(js("D.morphChain([%s, %s, %s], {distribute: 'distance'}).legs" % (SQUARE, SQUARE, SQUARE)), [[0, 0.5], [0.5, 1]])

    def test_ends_and_leg_joins_are_exact(self):
        got = js("(() => { const s = [%s, %s, %s], c = D.morphChain(s); return [c(0) === s[0], c(0.5) === s[1], c(1) === s[2]]; })()"
                 % (self.SMALL, CIRCLE, SQUARE))
        self.assertEqual(got, [True, True, True])

    def test_errors(self):
        self.assertIn('did you mean "distance"', js_error("D.morphChain([%s, %s], {distribute: 'distanse'})" % (CIRCLE, SQUARE)))
        self.assertIn("at least 2", js_error("D.morphChain([%s])" % CIRCLE))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class OklabStops(unittest.TestCase):
    @staticmethod
    def worst(stops, a, b):
        """Largest gap (8-bit levels) between the renderer's straight blend of neighbouring stops and Desk.mixOklab."""
        return js("(() => { const s = %s, lv = (c) => { const q = D.parseColor(c); return [q[0], q[1], q[2], q[3] * 255]; }; let w = 0;"
                  " for (let k = 0; k <= 400; k++) { const u = k / 400; let j = 0; while (j < s.length - 2 && u > s[j + 1].offset) j++;"
                  " const A = lv(s[j].color), B = lv(s[j + 1].color), q = (u - s[j].offset) / (s[j + 1].offset - s[j].offset),"
                  " T = lv(D.mixOklab(%s, %s, u)); w = Math.max(w, ...T.map((v, i) => Math.abs(v - (A[i] + (B[i] - A[i]) * q)))); } return w; })()"
                  % (json.dumps(stops), json.dumps(a), json.dumps(b)))

    def test_stays_within_tolerance_and_the_plain_pair_does_not(self):
        for a, b in (("#ff0000", "#0000ff"), ("#B5305C", "#1E5AA8"), ("#FFCF70", "#16212E")):
            stops = js("D.oklabStops([%s, %s])" % (json.dumps(a), json.dumps(b)))
            self.assertGreater(self.worst([stops[0], stops[-1]], a, b), 2, (a, b))   # so the check can fail
            self.assertLessEqual(self.worst(stops, a, b), 2.5, (a, b))  # 2 levels + rounding between probes
            self.assertEqual(stops[0], {"offset": 0, "color": js("D.mixOklab(%s, %s, 0)" % (json.dumps(a), json.dumps(b)))})
            self.assertEqual(stops[-1]["offset"], 1)
            offs = [s["offset"] for s in stops]
            self.assertEqual(offs, sorted(set(offs)))

    def test_easy_ramps_need_no_extra_stops(self):
        self.assertEqual(len(js('D.oklabStops(["#808080", "#808080"])')), 2)
        self.assertEqual(len(js('D.oklabStops(["#ff0000", "#0000ff"], {depth: 0})')), 2)

    def test_several_colours_pass_each_one(self):
        s = js('D.oklabStops(["#ff0000", "#00ff00", "#0000ff"])')
        mid = [x for x in s if x["offset"] == 0.5]
        self.assertEqual(mid, [{"offset": 0.5, "color": "rgba(0, 255, 0, 1)"}])

    def test_deterministic(self):
        self.assertEqual(json.dumps(js('D.oklabStops(["#FFCF70", "#1E5AA8", "#B5305C"])')),
                         json.dumps(js('D.oklabStops(["#FFCF70", "#1E5AA8", "#B5305C"])')))

    def test_errors(self):
        self.assertIn("at least 2", js_error('D.oklabStops(["#000"])'))
        self.assertIn("tol", js_error('D.oklabStops(["#000", "#fff"], {tol: 0})'))
        self.assertIn("depth", js_error('D.oklabStops(["#000", "#fff"], {depth: 30})'))
        self.assertIn("can't read", js_error('D.oklabStops(["#000", "tomato"])'))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TangentAt(unittest.TestCase):
    def test_a_regular_path_reads_its_chord(self):
        self.assertAlmostEqual(js("D.tangentAt((l) => ({x: l * 0.6, y: l * 0.8}), 5, 10)"), math.degrees(math.atan2(0.8, 0.6)), places=9)

    def test_a_zero_length_start_finds_the_real_direction(self):
        """The bug: where the path has no length around L (a handle on its anchor, a zero-length first piece) the
        chord is (0, 0) and atan2 gave 0°, so an auto-rotated marker snapped flat on the first frame."""
        self.assertAlmostEqual(js("D.tangentAt((l) => ({x: 0, y: Math.max(0, l - 3)}), 0, 20)"), 90, places=9)
        self.assertAlmostEqual(js("D.tangentAt((l) => ({x: -Math.min(l, 17), y: 0}), 20, 20)"), 180, places=9)

    def test_no_direction_anywhere_gives_the_fallback(self):
        self.assertEqual(js("[D.tangentAt(() => ({x: 3, y: 3}), 0, 0), D.tangentAt(() => ({x: 3, y: 3}), 1, 2, {fallback: 45})]"), [0, 45])



@unittest.skipUnless(shutil.which("node"), "node not installed")
class Meta(unittest.TestCase):
    def test_desk_meta_is_loaded_and_plain(self):
        """Desk.meta reaches the browser as plain data (docgen reads it); the coverage test checks its rows."""
        got = js("[Object.keys(D.meta).length, D.meta.onTwos.params.fps, D.meta.onTwos.ranges.fps.hard, JSON.parse(JSON.stringify(D.meta)).morph.doc]")
        self.assertGreater(got[0], 60)
        self.assertEqual(got[1:3], ["fps", [1, 240]])
        self.assertTrue(got[3].endswith("."))


if __name__ == "__main__":
    unittest.main()
