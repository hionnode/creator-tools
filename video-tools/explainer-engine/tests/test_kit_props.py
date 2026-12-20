"""Property tests for desk.js pure helpers (idea seen in Graphite's test suite, MIT/Apache-2.0).

Each class checks a property over many seeded inputs rather than a few hand-picked cases:
- KeysProperties (spline-property-tests, rate-kink-and-overshoot-tests): D.keys / D.keysEase stay within each
  segment's two keys, hit every key, and carry their slope through interior keys (no rate kink).
- OklabOracle (spec-transcribed-oracle): D.mixOklab against a slow, literal transcription of the published OKLab
  reference conversion over a grid of colours.
- RngPrefix (prefix-stable-seeded-randomness): a seed's first k draws never depend on how many are asked for later.
- HitTargets (hit-target-centre-edge-miss): the point the cursor clicks, resolved against the screen map.
- PropsRoundTrip (distinctive-values-round-trip): readProps / checkProps carry non-default, precision-sensitive
  values through unchanged (compared bit for bit inside node, since JSON drops -0).
"""
import json
import random
import shutil
import struct
import unittest

from tests.test_kit_js import js, rgba

SEED = 18  # every generated input comes from this seed, so a failure always reproduces


def gen_key_sets(n_sets=60, seed=SEED):
    """Seeded key sets [[t, v], ...]: strictly increasing times (gaps >= 0.05), values with flat runs, sign changes
    and monotone stretches mixed in."""
    r = random.Random(seed)
    sets = []
    for s in range(n_sets):
        n = r.randint(2, 8)
        t = r.uniform(-2, 2)
        pts = []
        for i in range(n):
            if i:
                t += r.uniform(0.05, 1.5)
            kind = r.random()
            if pts and kind < 0.15:
                v = pts[-1][1]                        # a flat run (d = 0)
            elif s % 3 == 0:
                v = (pts[-1][1] if pts else 0) + r.uniform(0, 40)   # monotone non-decreasing set
            else:
                v = r.uniform(-100, 100)
            pts.append([round(t, 6), round(v, 6)])
        sets.append(pts)
    return sets


def segment_of(pts, t):
    """Index i of the segment [t_i, t_{i+1}] that holds t (the last one for t at the end)."""
    for i in range(len(pts) - 1):
        if t <= pts[i + 1][0]:
            return i
    return len(pts) - 2


@unittest.skipUnless(shutil.which("node"), "node not installed")
class KeysProperties(unittest.TestCase):
    """D.keys is a monotone cubic (Fritsch-Carlson): these are the properties that promise rests on."""

    N = 501
    SETS = gen_key_sets()

    @classmethod
    def setUpClass(cls):
        sets = json.dumps(cls.SETS)
        cls.samples = js("""%s.map(P => { const f = D.keys(P), a = P[0][0], b = P[P.length - 1][0];
          return [...Array(%d).keys()].map(i => { const t = a + (b - a) * i / %d; return [t, f(t)]; }); })""" % (sets, cls.N, cls.N - 1))
        cls.at_keys = js("%s.map(P => { const f = D.keys(P); return P.map(([t]) => f(t)); })" % sets)
        # one-sided difference quotients either side of every interior key (absolute step h)
        cls.slopes = js("""%s.map(P => { const f = D.keys(P), h = 1e-7;
          return P.slice(1, -1).map(([t]) => [(f(t) - f(t - h)) / h, (f(t + h) - f(t)) / h]); })""" % sets)
        ease_sets = json.dumps([p for p in cls.SETS if p[0][1] != p[-1][1]])
        cls.ease_sets = json.loads(ease_sets)
        cls.ease = js("""%s.map(P => { const e = D.keysEase(P), h = 1e-7, a = P[0][0], b = P[P.length - 1][0];
          const ps = P.map(([t]) => (t - a) / (b - a));
          return { samples: [...Array(%d).keys()].map(i => [i / %d, e(i / %d)]), at: ps.map(p => e(p)),
                   slopes: ps.slice(1, -1).map(p => [(e(p) - e(p - h)) / h, (e(p + h) - e(p)) / h]) }; })"""
                     % (ease_sets, cls.N, cls.N - 1, cls.N - 1))

    def test_every_sample_stays_within_its_segment_keys(self):
        for pts, samples in zip(self.SETS, self.samples):
            for t, v in samples:
                i = segment_of(pts, t)
                lo, hi = sorted((pts[i][1], pts[i + 1][1]))
                self.assertTrue(lo - 1e-9 <= v <= hi + 1e-9, f"overshoot {v} outside [{lo}, {hi}] at t={t} in {pts}")

    def test_hits_every_key(self):
        for pts, got in zip(self.SETS, self.at_keys):
            for (t, v), g in zip(pts, got):
                self.assertAlmostEqual(g, v, delta=1e-9, msg=f"key [{t}, {v}] of {pts}")

    def test_no_slope_jump_at_interior_keys(self):
        for pts, slopes in zip(self.SETS, self.slopes):
            secants = [abs((b[1] - a[1]) / (b[0] - a[0])) for a, b in zip(pts, pts[1:])]
            tol = 1e-3 * (1 + max(secants))
            for (t, _), (left, right) in zip(pts[1:-1], slopes):
                self.assertLessEqual(abs(left - right), tol, f"rate kink at t={t}: {left} vs {right} in {pts}")

    def test_smooth_kink_is_far_below_the_linear_kink(self):
        """Where the two secants differ (a linear blend would turn a corner), the kit's slope jump is < 1/10 of it."""
        checked = 0
        for pts, slopes in zip(self.SETS, self.slopes):
            for i, (left, right) in enumerate(slopes, start=1):
                d0 = (pts[i][1] - pts[i - 1][1]) / (pts[i][0] - pts[i - 1][0])
                d1 = (pts[i + 1][1] - pts[i][1]) / (pts[i + 1][0] - pts[i][0])
                if abs(d1 - d0) > 1:
                    self.assertLess(abs(left - right), abs(d1 - d0) / 10, f"key {i} of {pts}")
                    checked += 1
        self.assertGreater(checked, 50)             # the generator really produces corners to compare against

    def test_monotone_keys_give_a_monotone_curve(self):
        monotone = [i for i, p in enumerate(self.SETS) if all(b[1] >= a[1] for a, b in zip(p, p[1:]))]
        self.assertGreater(len(monotone), 10)
        for i in monotone:
            vals = [v for _, v in self.samples[i]]
            for a, b in zip(vals, vals[1:]):
                self.assertGreaterEqual(b, a - 1e-9, f"monotone keys {self.SETS[i]} went down")

    def test_keys_ease_same_properties_in_progress_space(self):
        for pts, e in zip(self.ease_sets, self.ease):
            a, b = pts[0][0], pts[-1][0]
            v0, span = pts[0][1], pts[-1][1] - pts[0][1]
            norm = [[(t - a) / (b - a), (v - v0) / span] for t, v in pts]
            self.assertEqual(e["samples"][0][1], 0)
            self.assertAlmostEqual(e["samples"][-1][1], 1, delta=1e-12)
            for p, v in e["samples"]:
                i = segment_of(norm, p)
                lo, hi = sorted((norm[i][1], norm[i + 1][1]))
                self.assertTrue(lo - 1e-9 <= v <= hi + 1e-9, f"ease overshoot {v} at p={p} in {pts}")
            for (p, v), g in zip(norm, e["at"]):
                self.assertAlmostEqual(g, v, delta=1e-9, msg=f"ease key p={p} of {pts}")
            secants = [abs((y[1] - x[1]) / (y[0] - x[0])) for x, y in zip(norm, norm[1:])]
            for (left, right) in e["slopes"]:
                self.assertLessEqual(abs(left - right), 1e-3 * (1 + max(secants)), f"ease rate kink in {pts}")


# ---------------------------------------------------------------------------------------------------------------
# OKLab reference, transcribed literally (slow on purpose) from Björn Ottosson, "A perceptual color space for image
# processing" (2020, bottosson.github.io/posts/oklab), with sRGB transfer functions per IEC 61966-2-1 (knees 0.04045
# and 0.0031308). Written from the published reference, not from desk.js, so a speed or rounding tweak there cannot
# drift unnoticed. Interpolation: premultiplied alpha, as CSS Color 4 §12.3 describes.

def srgb_to_linear(c8):
    c = c8 / 255.0
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(x):
    x = min(1.0, max(0.0, x))
    if x <= 0.0031308:
        return 255.0 * (12.92 * x)
    return 255.0 * (1.055 * x ** (1 / 2.4) - 0.055)


def cbrt(x):
    return x ** (1 / 3) if x >= 0 else -((-x) ** (1 / 3))


def linear_srgb_to_oklab(r, g, b):
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_, m_, s_ = cbrt(l), cbrt(m), cbrt(s)
    return (0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
            1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
            0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_)


def oklab_to_linear_srgb(L, a, b):
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    return (+4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def oracle_mix(A, B, p):
    """[r, g, b, a] (0-255, alpha 0-1) ×2 → the mixed [r, g, b, a], channels rounded as CSS rgba() would print."""
    if p <= 0:
        return [round(A[0]), round(A[1]), round(A[2]), A[3]]
    if p >= 1:
        return [round(B[0]), round(B[1]), round(B[2]), B[3]]
    alpha = A[3] + (B[3] - A[3]) * p
    la = linear_srgb_to_oklab(*(srgb_to_linear(c) for c in A[:3]))
    lb = linear_srgb_to_oklab(*(srgb_to_linear(c) for c in B[:3]))
    lab = [(x * A[3] * (1 - p) + y * B[3] * p) / alpha for x, y in zip(la, lb)]
    return [round(linear_to_srgb(c)) for c in oklab_to_linear_srgb(*lab)] + [alpha]


STEPS = [0, 1, 17, 64, 128, 200, 254, 255]       # the knee (≈10/255), both ends, and a spread between


@unittest.skipUnless(shutil.which("node"), "node not installed")
class OklabOracle(unittest.TestCase):
    """D.parseColor / D.mixOklab against the transcribed reference above, within 1/255 per channel."""

    @classmethod
    def setUpClass(cls):
        grid = [[r, g, b] for r in STEPS for g in STEPS for b in STEPS]       # 512 colours
        rnd = random.Random(SEED)
        cls.pairs = [(rnd.choice(grid), rnd.choice(grid)) for _ in range(300)] + [(c, c) for c in grid[::7]]
        cls.alpha_pairs = [(rnd.choice(grid) + [rnd.choice([0.25, 0.5, 1])], rnd.choice(grid) + [rnd.choice([0, 0.4, 1])])
                           for _ in range(60)]
        cls.ps = [0, 0.25, 0.5, 0.75, 1]
        hexes = lambda c: "#" + "".join("%02x" % v for v in c[:3])
        cls.got = js("%s.map(([a, b]) => %s.map(p => D.mixOklab(a, b, p)))"
                     % (json.dumps([[hexes(a), hexes(b)] for a, b in cls.pairs]), json.dumps(cls.ps)))
        cls.got_alpha = js("%s.map(([a, b]) => %s.map(p => D.mixOklab(a, b, p)))"
                           % (json.dumps([["rgba(%d, %d, %d, %s)" % tuple(a), "rgba(%d, %d, %d, %s)" % tuple(b)]
                                          for a, b in cls.alpha_pairs]), json.dumps(cls.ps)))
        cls.parsed = js("%s.map(c => D.parseColor(c))" % json.dumps([hexes(c) for c in grid]))
        cls.grid = grid

    def test_parse_color_reads_the_grid_exactly(self):
        self.assertEqual(self.parsed, [c + [1] for c in self.grid])

    def close(self, got, want, ctx):
        for i in range(3):
            self.assertLessEqual(abs(got[i] - want[i]), 1, f"channel {i}: {got} vs reference {want} ({ctx})")
        self.assertAlmostEqual(got[3], want[3], delta=0.0015, msg=ctx)   # alpha printed to 3 decimals

    def test_mix_matches_the_reference_over_the_grid(self):
        worst = 0
        for (a, b), row in zip(self.pairs, self.got):
            for p, s in zip(self.ps, row):
                got, want = rgba(s), oracle_mix(a + [1], b + [1], p)
                worst = max(worst, *(abs(got[i] - want[i]) for i in range(3)))
                self.close(got, want, f"mix {a} → {b} at p={p}")
        self.assertLessEqual(worst, 1)

    def test_mix_of_a_colour_with_itself_round_trips(self):   # forward then inverse conversion is the identity
        for (a, b), row in zip(self.pairs, self.got):
            if a == b:
                for s in row:
                    self.close(rgba(s), a + [1], f"{a} with itself")

    def test_premultiplied_alpha_matches_the_reference(self):
        for (a, b), row in zip(self.alpha_pairs, self.got_alpha):
            for p, s in zip(self.ps, row):
                want = oracle_mix(a, b, p)
                if 0 < p < 1 and want[3] <= 0:          # fully transparent mid-mix prints as transparent black;
                                                          # the ends are returned as given
                    want = [0, 0, 0, 0]
                self.close(rgba(s), want, f"mix {a} → {b} at p={p}")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class RngPrefix(unittest.TestCase):
    """Asking for more seeded values only appends: the first k never change (so adding an item keeps the others)."""

    SEEDS = [0, 1, 2, 7, 18, 12345, 2 ** 31 - 1, 4294967295]

    def test_first_k_draws_do_not_depend_on_the_total(self):
        out = js("""%s.map(s => [5, 50, 500].map(n => { const r = D.rng(s); return [...Array(n)].map(() => r()); }))"""
                 % json.dumps(self.SEEDS))
        for seed, (a, b, c) in zip(self.SEEDS, out):
            self.assertEqual(b[:5], a, seed)
            self.assertEqual(c[:50], b, seed)
            self.assertTrue(all(0 <= x < 1 for x in c), seed)

    def test_two_seeds_differ(self):
        out = js("%s.map(s => { const r = D.rng(s); return [r(), r(), r(), r()]; })" % json.dumps(self.SEEDS))
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                self.assertNotEqual(out[i], out[j], (self.SEEDS[i], self.SEEDS[j]))

    def test_burst_ray_jitter_is_prefix_stable_across_count(self):
        """burstRays' jitter (scale, and the angle's offset in steps) for ray i is the same whatever the count; the
        even spacing itself changes with count by design."""
        out = js("""[3, 8, 24].map(n => { const step = 360 / n;
          return D.burstRays(n, {jitter: 0.8, seed: 18, rotate: 10}).map((r, i) => [r.scale, (r.angle - 10 - i * step) / step]); })""")
        for short, long in zip(out, out[1:]):
            for (s1, o1), (s2, o2) in zip(short, long):
                self.assertEqual(s1, s2)
                self.assertAlmostEqual(o1, o2, delta=1e-12)

    def test_swirl_particle_does_not_depend_on_its_neighbours(self):
        a = js("[0, 1, 2].map(i => D.swirlAt(i, 1.5, {seed: 18}))")
        b = js("[2, 1, 0, 3, 4].map(i => D.swirlAt(i, 1.5, {seed: 18}))")
        self.assertEqual(a, b[2::-1])


# A stub DOM and gsap, enough to build a scene and read where the cursor clicks (the ring D.click drops at the tip).
SCENE = """
  const mkEl = () => ({ style: {}, children: [], firstElementChild: { style: {} },
    appendChild(c) { this.children.push(c); return c; }, insertBefore(c) { this.children.push(c); return c; },
    setAttribute() {}, querySelectorAll() { return []; }, classList: { contains: () => false } });
  global.document = { createElement: () => mkEl() };
  global.gsap = { set() {} };
  const scr = { dataset: { screen: "Home" } };
  const S = D.scene({ querySelector: (s) => (s === ".dk-screen" ? scr : mkEl()), querySelectorAll: () => [scr] }, %s);
  const tl = { set() {}, fromTo() {} };
  const clickAt = () => { D2.click(tl, 1); const r = S.over.children[S.over.children.length - 1];
    return [parseFloat(r.style.left), parseFloat(r.style.top)]; };
  const D2 = S;
"""

# Two rows sharing an edge (y = 140) and one standing alone; screen px, as screen_map.py writes them.
HIT_MAP = {"Home": [["Inbox", 10, 100, 200, 40, []], ["Sources", 10, 140, 200, 40, []],
                    ["Settings", 300, 100, 120, 32, []]]}


def resolve(rows, x, y):
    """The label whose box holds (x, y), half-open [x, x + w) × [y, y + h), so a shared edge belongs to exactly one
    box. A test-local resolver: neither desk.js nor screen_map.py turns a point back into a box."""
    hits = [r[0] for r in rows if r[1] <= x < r[1] + r[3] and r[2] <= y < r[2] + r[4]]
    assert len(hits) <= 1, hits
    return hits[0] if hits else None


@unittest.skipUnless(shutil.which("node"), "node not installed")
class HitTargets(unittest.TestCase):
    """Where the kit's cursor clicks, resolved against the screen map: centre and just inside the edge hit the named
    box, 1 px outside misses it, and the neighbour at the same point is never returned."""

    ROWS = HIT_MAP["Home"]

    def run_scene(self, body):
        return js("(() => { %s %s })()" % (SCENE % json.dumps(HIT_MAP), body))

    def test_move_to_a_box_clicks_its_centre(self):
        for label, x, y, w, h, _ in self.ROWS:
            at = self.run_scene('D2.move(tl, 0, D2.box(%s)); return clickAt();' % json.dumps(label))
            self.assertEqual(at, [x + w / 2, y + h / 2])
            self.assertEqual(resolve(self.ROWS, *at), label)

    def test_just_inside_hits_and_just_outside_misses(self):
        for label, x, y, w, h, _ in self.ROWS:
            inside = [(x + 1, y + 1), (x + 2, y + h / 2), (x + w - 2, y + h - 2), (x + w / 2, y + 1)]
            outside = [(x - 1, y + h / 2), (x + w / 2, y - 1), (x + w + 1, y + h / 2), (x + w / 2, y + h + 1)]
            pts = inside + outside
            got = self.run_scene("return %s.map(([x, y]) => { D2.cursorAt(tl, 0.5, x, y); return clickAt(); });"
                                 % json.dumps(pts))
            self.assertEqual(got, [list(p) for p in pts])                 # the ring sits exactly at the tip
            for p in got[:4]:
                self.assertEqual(resolve(self.ROWS, *p), label, p)
            for p in got[4:]:
                self.assertNotEqual(resolve(self.ROWS, *p), label, p)

    def test_neighbour_at_the_same_point_is_not_returned(self):
        at = self.run_scene('D2.move(tl, 0, D2.box("Sources")); return clickAt();')
        self.assertEqual(resolve(self.ROWS, *at), "Sources")
        self.assertNotEqual(resolve(self.ROWS, *at), "Inbox")
        # the shared edge y = 140 belongs to Sources only; 1 px above it is Inbox
        self.assertEqual(resolve(self.ROWS, 100, 140), "Sources")
        self.assertEqual(resolve(self.ROWS, 100, 139), "Inbox")
        # and the box the kit hands back is the map's own row, untouched
        self.assertEqual(self.run_scene('return [D2.box("Inbox"), D2.box("Sources")];'),
                         [{"x": 10, "y": 100, "w": 200, "h": 40}, {"x": 10, "y": 140, "w": 200, "h": 40}])


# Distinctive, precision-sensitive values: none is a default, so a field that is dropped or reset shows up.
ODD = {"x": "0.1 + 0.2", "y": "-0", "scaleX": "1e-7", "rotation": "123.45678901234567", "rotationY": "-179.99999999999997"}


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PropsRoundTrip(unittest.TestCase):
    """readProps → checkProps → JSON (the probe → goldens path) with odd values, compared bit for bit."""

    BODY = """
      global.getComputedStyle = (e) => e._cs;
      global.gsap = { getProperty: (e, p) => e._gs[p] };
      const gs = { x: %(x)s, y: %(y)s, scaleX: %(scaleX)s, rotation: %(rotation)s, rotationY: %(rotationY)s };
      const el = { nodeType: 1, parentElement: null, textContent: "0.30000000000000004 €",
        _cs: { display: "block", visibility: "visible", opacity: String(0.1 + 0.2), strokeDashoffset: "0.12345678901234568px" }, _gs: gs };
      const r = D.readProps(el);
      const want = { x: gs.x, y: gs.y, scale: gs.scaleX, rotation: gs.rotation, rotationY: gs.rotationY,
        opacity: 0.1 + 0.2, dashoffset: 0.12345678901234568, text: "0.30000000000000004 €", visible: true };
      const same = Object.fromEntries(Object.keys(want).map(k => [k, Object.is(r[k], want[k])]));
      const zeroTol = Object.fromEntries(Object.keys(want).map(k => [k, 0]));
      return { same, fails: D.checkProps(r, want, zeroTol), json: JSON.stringify(r),
               negZero: Object.is(r.y, -0), bits: [r.x, r.rotation, r.rotationY, r.opacity, r.dashoffset] };
    """

    @classmethod
    def setUpClass(cls):
        cls.out = js("(() => { %s })()" % (cls.BODY % ODD))

    def test_every_prop_survives_readprops_bit_for_bit(self):
        self.assertEqual(self.out["same"], {k: True for k in self.out["same"]})
        self.assertTrue(self.out["negZero"])

    def test_checkprops_passes_its_own_reading_at_zero_tolerance(self):
        self.assertEqual(self.out["fails"], [])

    def test_json_to_python_keeps_17_digit_floats(self):
        """node's JSON (shortest round-trip form) parsed in Python gives the same doubles, bit for bit."""
        r = json.loads(self.out["json"])
        want = [0.1 + 0.2, 123.45678901234567, -179.99999999999997, 0.1 + 0.2, 0.12345678901234568]
        got = [r["x"], r["rotation"], r["rotationY"], r["opacity"], r["dashoffset"]]
        self.assertEqual([struct.pack("<d", g) for g in got], [struct.pack("<d", w) for w in want])
        self.assertEqual(r["scale"], 1e-7)
        self.assertEqual(r["text"], "0.30000000000000004 €")

    def test_negative_zero_does_not_survive_json(self):
        """Documents a transport limit, not a kit bug: JSON.stringify(-0) is "0", so goldens see y = 0, not -0. A
        check that needs the sign of zero must compare inside the page."""
        self.assertEqual(json.loads(self.out["json"])["y"], 0)
        self.assertEqual(str(json.loads(self.out["json"])["y"]), "0")

    def test_dashoffset_minus_zero_reads_as_zero(self):
        """By design: readProps reads dashoffset with `parseFloat(...) || 0` (an unreadable value counts as drawn),
        which also maps -0 to +0. Harmless on screen; pinned so a change is deliberate."""
        out = js("""(() => { global.getComputedStyle = (e) => e._cs; global.gsap = { getProperty: () => 0 };
          const r = D.readProps({ nodeType: 1, parentElement: null, textContent: "", _cs: { display: "block",
            visibility: "visible", opacity: "1", strokeDashoffset: "-0px" } });
          return [Object.is(r.dashoffset, 0), Object.is(r.dashoffset, -0)]; })()""")
        self.assertEqual(out, [True, False])


if __name__ == "__main__":
    unittest.main()
