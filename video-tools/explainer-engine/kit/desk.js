/* Explainer kit: helpers every scene script shares. Loaded once by the master index.html (after GSAP).

   A scene script gets `D = Desk.scene(root, MAP)` and one paused timeline `tl`. Every helper takes the timeline
   and a scene-local time `t` and adds seek-safe tweens (fromTo / absolute values only). Coordinates are SCREEN
   pixels (the 1440×900 design file); the camera converts them. MAP is the screen_map.py element list per screen,
   injected by assemble.py, so boxes never depend on measuring the DOM at render time.

   Camera: the stage sits at (110, 9) at 1.18×. k = 1 shows the whole screen; the clamp keeps at most the ground
   margin visible at any zoom, so a push onto an edge (the sidebar) lands the same way in every scene. */
(function () {
  // a project's stage.json can ask for "bleed": the screen fills the frame at 4/3 (1920×1200, 60 px cropped
  // top and bottom), so full-frame styles (collage, newsprint) have no card and no ground. Default: the card.
  const BLEED = typeof document !== "undefined" && document.documentElement.dataset.dkStage === "bleed";
  // bleed overscans 2.5 % (1968×1230, 24 px past each side) so a slow stage drift never shows the ground
  const SX = BLEED ? -24 : 110, SY = BLEED ? -75 : 9, S = BLEED ? 1968 / 1440 : 1.18, W = 1920, H = 1080;
  const CURSOR_SVG = '<svg viewBox="0 0 26 34"><path d="M2 2 L2 27 L8.5 21 L13 31.5 L17.5 29.5 L13 19.5 L22 19.5 Z" ' +
    'fill="#16212E" stroke="#FFFFFF" stroke-width="2" stroke-linejoin="round"/></svg>';

  /* Measured curves (idea seen in motion-video-kit). keys = [[t, v], …] read off reference footage, e.g. a
     fold's angle per frame. Monotone cubic (Fritsch–Carlson) with zero end slopes: passes through every key, never
     overshoots, and keeps the reference's own fast part and dwell, which a smoothstep blend would move. Pure f(t). */
  function keys(pts) {
    if (!Array.isArray(pts)) throw new Error("keys: expected a list of [t, v] pairs");
    const P = pts.map(([t, v]) => [+t, +v]).sort((a, b) => a[0] - b[0]), n = P.length;
    if (n < 2) throw new Error("keys: need at least 2 [t, v] pairs");
    P.forEach(([t, v], i) => {
      if (!Number.isFinite(t) || !Number.isFinite(v)) throw new Error(`keys: key ${i} is not a pair of finite numbers (got [${t}, ${v}])`);
      if (i && t === P[i - 1][0]) throw new Error(`keys: two keys at t=${t}; times must be strictly increasing (drop or move one)`);
    });
    const d = [], m = new Array(n).fill(0);
    for (let i = 0; i < n - 1; i++) d.push((P[i + 1][1] - P[i][1]) / (P[i + 1][0] - P[i][0]));
    for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
    for (let i = 0; i < n - 1; i++) {
      if (d[i] === 0) { m[i] = 0; m[i + 1] = 0; continue; }
      const a = m[i] / d[i], b = m[i + 1] / d[i], s = a * a + b * b;
      if (s > 9) { const k = 3 / Math.sqrt(s); m[i] = k * a * d[i]; m[i + 1] = k * b * d[i]; }
    }
    const f = (t) => {
      if (t <= P[0][0]) return P[0][1];
      if (t >= P[n - 1][0]) return P[n - 1][1];
      let i = 0;
      while (t > P[i + 1][0]) i++;
      const h = P[i + 1][0] - P[i][0], u = (t - P[i][0]) / h, u2 = u * u, u3 = u2 * u;
      return (2 * u3 - 3 * u2 + 1) * P[i][1] + (u3 - 2 * u2 + u) * h * m[i] + (-2 * u3 + 3 * u2) * P[i + 1][1] + (u3 - u2) * h * m[i + 1];
    };
    f.start = P[0][0]; f.end = P[n - 1][0]; f.from = P[0][1]; f.to = P[n - 1][1];
    return f;
  }
  // The same curve as a GSAP ease (progress 0–1 → 0–1), so any tween can borrow the measured timing at any duration.
  // A damped spring as a GSAP ease (style tokens: motion.zeta, motion.omega_hz). The spring runs in real
  // seconds, so the ease needs the tween's duration: p in [0, 1] maps to t = p * duration. Overshoots only when
  // zeta < 1; ends exactly at 1. springSettle gives the time it stays within `tol` of 1 for good, so a tween can
  // last exactly as long as the spring needs. Pure.
  function springAt(zeta, omegaHz, t) {
    if (!(zeta > 0) || !(omegaHz > 0)) throw new Error(`spring: zeta and omega_hz must be > 0 (got ${zeta}, ${omegaHz})`);
    const w = 2 * Math.PI * omegaHz;
    if (zeta < 1) {
      const wd = w * Math.sqrt(1 - zeta * zeta);
      return 1 - Math.exp(-zeta * w * t) * (Math.cos(wd * t) + (zeta * w / wd) * Math.sin(wd * t));
    }
    if (zeta === 1) return 1 - Math.exp(-w * t) * (1 + w * t);
    const r = Math.sqrt(zeta * zeta - 1), a = -w * (zeta - r), b = -w * (zeta + r);
    return 1 - (b * Math.exp(a * t) - a * Math.exp(b * t)) / (b - a);
  }
  function springSettle(zeta, omegaHz, tol = 0.005) {
    springAt(zeta, omegaHz, 0);  // validates
    const w = 2 * Math.PI * omegaHz;
    // the deviation is bounded by an exponential envelope: step forward until the envelope is inside tol
    const env = zeta < 1 ? (t) => Math.exp(-zeta * w * t) / Math.sqrt(1 - zeta * zeta)
      : (t) => Math.abs(1 - springAt(zeta, omegaHz, t));
    let t = 0;
    while (env(t) > tol && t < 60) t += 1 / 240;
    return Math.round(t * 1000) / 1000;
  }
  function springEase(zeta, omegaHz, duration = null) {
    const d = duration == null ? springSettle(zeta, omegaHz) : duration;
    if (!(d > 0)) throw new Error(`springEase: duration must be > 0 (got ${duration})`);
    return (p) => (p >= 1 ? 1 : p <= 0 ? 0 : springAt(zeta, omegaHz, p * d));
  }

  // A value that can be retargeted many times and stays a pure function of t (spring-track): the sum of one
  // closed-form spring per change. changes = [[t, to, omegaHz?], ...] in time order; each change springs from the
  // previous target with its own omega (default omegaHz), so a retarget mid-flight keeps position and velocity
  // continuous. Pure.
  function springTrack(changes, zeta, omegaHz, from = 0) {
    if (!Array.isArray(changes) || !changes.length) throw new Error("springTrack: changes must be a non-empty [[t, to], ...]");
    let prevT = -Infinity, prevTo = from;
    const steps = changes.map(([t, to, w = omegaHz]) => {
      if (!(Number.isFinite(t) && Number.isFinite(to))) throw new Error(`springTrack: bad change [${t}, ${to}]`);
      if (t < prevT) throw new Error(`springTrack: changes must be in time order (${t} after ${prevT})`);
      springAt(zeta, w, 0);
      const step = { t, d: to - prevTo, w };
      prevT = t; prevTo = to;
      return step;
    });
    return (time) => steps.reduce((v, s) => (time >= s.t ? v + s.d * springAt(zeta, s.w, time - s.t) : v), from);
  }
  // Constant perceived zoom speed (log-zoom): scale grows exponentially, so equal times cover equal ratios;
  // half-way is the geometric mean of the two scales. Pure.
  function logZoom(from, to) {
    if (!(from > 0 && to > 0)) throw new Error(`logZoom: scales must be > 0 (got ${from}, ${to})`);
    return (p) => from * Math.pow(to / from, Math.min(1, Math.max(0, p)));
  }
  // Seeded ambient particle (shape-swirl): particle i at time t (seconds) inside a w × h box drifts up at
  // `rise` px/s and sways on its own sine; it wraps from the top back to the bottom. Same seed, same i, same t: same
  // point. Pure.
  function swirlAt(i, t, { seed = 1, w = 400, h = 300, amp = 24, freq = 0.4, rise = 40 } = {}) {
    if (!Number.isInteger(seed) || seed < 1) throw new Error(`swirlAt: a whole-number seed >= 1 is required (got ${seed})`);
    const r = rng(seed * 10007 + i);
    const x0 = r() * w, y0 = r() * h, ph = r() * Math.PI * 2, f = freq * (0.6 + r() * 0.8), sp = rise * (0.6 + r() * 0.8);
    const y = (((y0 - sp * t) % h) + h) % h;
    return { x: x0 + amp * Math.sin(2 * Math.PI * f * t + ph), y };
  }

  function keysEase(pts) {
    const f = keys(pts), span = f.to - f.from;
    if (span === 0) throw new Error(`keysEase: first and last values are equal (${f.from}); nothing to ease`);
    return (p) => (f(f.start + p * (f.end - f.start)) - f.from) / span;
  }

  // Seeded random in [0, 1) (mulberry32): every render and every render chunk gets the same values. Never Math.random.
  // Every integer seed (0 included) has its own sequence; seeds 1, 2, … never change.
  function rng(seed = 1) {
    if (typeof seed !== "number" || !Number.isFinite(seed)) throw new Error(`rng: seed must be a finite number (got ${seed})`);
    let s = seed >>> 0;
    return () => { s = (s + 0x6D2B79F5) >>> 0; let x = s; x = Math.imul(x ^ (x >>> 15), x | 1);
      x ^= x + Math.imul(x ^ (x >>> 7), x | 61); return ((x ^ (x >>> 14)) >>> 0) / 4294967296; };
  }

  /* Shape marks (the shape set seen in mo.js, our own geometry). An SVG path in a w×h box, drawn later by its
     stroke. Kinds: circle rect polygon line cross equal zigzag curve check arrow. Pure. */
  const SHAPES = ["circle", "rect", "polygon", "line", "cross", "equal", "zigzag", "curve", "check", "arrow"];
  function shapePath(kind, w, h, { points = 3, radius = 0 } = {}) {
    if (!SHAPES.includes(kind)) throw new Error(`shape: unknown kind "${kind}"${didYouMean(kind, SHAPES)}; kinds: ${SHAPES.join(", ")}`);
    if (!(Number.isFinite(w) && Number.isFinite(h) && w >= 0 && h >= 0)) throw new Error(`shape: w and h must be finite numbers >= 0 (got ${w} × ${h})`);
    const f = num, cx = w / 2, cy = h / 2;
    switch (kind) {
      case "circle": return `M${f(cx)} 0A${f(cx)} ${f(cy)} 0 1 1 ${f(cx)} ${f(h)}A${f(cx)} ${f(cy)} 0 1 1 ${f(cx)} 0`;
      case "rect": {
        const r = Math.min(radius, w / 2, h / 2);
        return r ? `M${f(r)} 0H${f(w - r)}A${f(r)} ${f(r)} 0 0 1 ${f(w)} ${f(r)}V${f(h - r)}A${f(r)} ${f(r)} 0 0 1 ${f(w - r)} ${f(h)}` +
          `H${f(r)}A${f(r)} ${f(r)} 0 0 1 0 ${f(h - r)}V${f(r)}A${f(r)} ${f(r)} 0 0 1 ${f(r)} 0` : `M0 0H${f(w)}V${f(h)}H0Z`;
      }
      case "polygon": {
        const n = Math.max(3, points | 0);
        return [...Array(n).keys()].map((i) => { const a = -Math.PI / 2 + (i * 2 * Math.PI) / n;
          return `${i ? "L" : "M"}${f(cx + cx * Math.cos(a))} ${f(cy + cy * Math.sin(a))}`; }).join("") + "Z";
      }
      case "line": return `M0 ${f(cy)}H${f(w)}`;
      case "cross": return `M0 0L${f(w)} ${f(h)}M${f(w)} 0L0 ${f(h)}`;
      case "equal": return `M0 ${f(h * 0.3)}H${f(w)}M0 ${f(h * 0.7)}H${f(w)}`;
      case "zigzag": {
        const n = Math.max(2, points | 0);
        return `M0 ${f(cy)}` + [...Array(n).keys()].map((i) => `L${f(((i + 0.5) * w) / n)} ${i % 2 ? f(h) : 0}`).join("") + `L${f(w)} ${f(cy)}`;
      }
      case "curve": return `M0 ${f(h * 0.2)}Q${f(cx)} ${f(h * 1.2)} ${f(w)} ${f(h * 0.2)}`;
      case "check": return `M0 ${f(h * 0.55)}L${f(w * 0.38)} ${f(h)}L${f(w)} 0`;
      case "arrow": {
        const k = Math.min(h / 2, w * 0.3);
        return `M0 ${f(cy)}H${f(w)}M${f(w - k)} ${f(cy - k)}L${f(w)} ${f(cy)}L${f(w - k)} ${f(cy + k)}`;
      }
    }
  }

  /* Burst rays: the angle (degrees) and length scale of each ray. Evenly spread over `degree`, turned by
     `rotate`, with seeded jitter (0 = perfectly even). Pure. */
  function burstRays(count, { degree = 360, rotate = 0, jitter = 0, seed = 1 } = {}) {
    if (!(Number.isInteger(count) && count >= 1)) throw new Error(`burst: count must be a whole number >= 1 (got ${count})`);
    if (!(jitter >= 0 && jitter <= 1)) throw new Error(`burst: jitter must be in [0, 1] (got ${jitter}); above 1 a ray can turn inside out`);
    const rnd = rng(seed), step = degree / (degree >= 360 ? count : Math.max(1, count - 1));
    return [...Array(count).keys()].map((i) => ({ angle: rotate + i * step + jitter * (rnd() - 0.5) * step,
      scale: 1 + jitter * (rnd() - 0.5) }));
  }

  /* A path through points: straight segments, or a smooth Catmull-Rom curve through every point. Pure.
     Options (pass an object in place of `smooth`; the boolean form is unchanged): mode "monotone" draws a
     curve that never swings past its points (catmull-rom-overshoot): x and y are each a monotone cubic over the
     chord length, so every piece stays inside its two points' box. Use it for data (a chart line, a trend); Catmull-
     Rom invents peaks there. simplify: px drops points within that distance of the line through their kept
     neighbours (Ramer–Douglas–Peucker; first and last stay), so a dense trace draws as fewer, evener pieces
     (merge-two-curves-into-one). Ideas seen in Graphite (MIT/Apache-2.0). */
  const PATH_MODES = ["catmull", "monotone"];
  function pathFromPoints(pts, opts = true) {
    const f = num;
    if (!Array.isArray(pts) || pts.length < 2) throw new Error("path: need at least 2 [x, y] points");
    const o = opts && typeof opts === "object" ? opts : { smooth: opts };
    const { smooth = true, mode = "catmull", simplify = 0 } = o;
    if (!PATH_MODES.includes(mode)) throw new Error(`path: unknown mode "${mode}"${didYouMean(mode, PATH_MODES)}; modes: ${PATH_MODES.join(", ")}`);
    if (!(Number.isFinite(simplify) && simplify >= 0)) throw new Error(`path: simplify must be a distance in px >= 0 (got ${simplify})`);
    if (simplify > 0 || mode !== "catmull") {
      pts.forEach((p, i) => { if (!Array.isArray(p) || !Number.isFinite(+p[0]) || !Number.isFinite(+p[1]))
        throw new Error(`path: point ${i} is not a pair of finite numbers (got ${JSON.stringify(p)})`); });
      pts = pts.map(([x, y]) => [+x, +y]);
    }
    if (simplify > 0) pts = simplifyPoints(pts, simplify);
    if (!smooth || pts.length === 2) return pts.map(([x, y], i) => `${i ? "L" : "M"}${f(x)} ${f(y)}`).join("");
    if (mode === "monotone") {
      const P = pts.filter((p, i) => !i || p[0] !== pts[i - 1][0] || p[1] !== pts[i - 1][1]);  // a repeated point has no chord
      if (P.length < 2) return `M${f(P[0][0])} ${f(P[0][1])}L${f(P[0][0])} ${f(P[0][1])}`;
      const s = [0];
      for (let i = 1; i < P.length; i++) s.push(s[i - 1] + Math.hypot(P[i][0] - P[i - 1][0], P[i][1] - P[i - 1][1]));
      const mx = fcSlopes(s, P.map((p) => p[0])), my = fcSlopes(s, P.map((p) => p[1]));
      let d = `M${f(P[0][0])} ${f(P[0][1])}`;
      for (let i = 0; i < P.length - 1; i++) {
        const h = (s[i + 1] - s[i]) / 3;
        d += `C${f(P[i][0] + mx[i] * h)} ${f(P[i][1] + my[i] * h)} ${f(P[i + 1][0] - mx[i + 1] * h)} ${f(P[i + 1][1] - my[i + 1] * h)} ` +
          `${f(P[i + 1][0])} ${f(P[i + 1][1])}`;
      }
      return d;
    }
    let d = `M${f(pts[0][0])} ${f(pts[0][1])}`;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
      d += `C${f(p1[0] + (p2[0] - p0[0]) / 6)} ${f(p1[1] + (p2[1] - p0[1]) / 6)} ${f(p2[0] - (p3[0] - p1[0]) / 6)} ` +
        `${f(p2[1] - (p3[1] - p1[1]) / 6)} ${f(p2[0])} ${f(p2[1])}`;
    }
    return d;
  }

  /* Split-text order: the delay slot of each of n parts. forward, backward, center (middle first, pairs
     together), edges (outside in), random (seeded, so every render is the same). Pure. */
  const ORDERS = ["forward", "backward", "center", "edges", "random"];
  function textOrder(n, order = "forward", seed = 1) {
    if (!ORDERS.includes(order)) throw new Error(`textOrder: unknown order "${order}"${didYouMean(order, ORDERS)}; orders: ${ORDERS.join(", ")}`);
    const mid = (n - 1) / 2, far = Math.floor(mid);
    if (order === "backward") return [...Array(n).keys()].map((i) => n - 1 - i);
    if (order === "center") return [...Array(n).keys()].map((i) => Math.floor(Math.abs(i - mid)));
    if (order === "edges") return [...Array(n).keys()].map((i) => far - Math.floor(Math.abs(i - mid)));
    if (order === "random") {
      const rnd = rng(seed);
      const p = [...Array(n).keys()];
      for (let i = n - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [p[i], p[j]] = [p[j], p[i]]; }
      const slot = new Array(n);
      p.forEach((idx, k) => { slot[idx] = k; });
      return slot;
    }
    return [...Array(n).keys()];
  }

  // A path number: 2 decimals, never exponent notation, never "-0", never NaN (bad geometry fails loudly).
  function num(n) {
    if (!Number.isFinite(+n)) throw new Error(`path: not a finite number (${n})`);
    const v = +(+n).toFixed(2);
    return v === 0 ? 0 : v;
  }

  /* ---------- pure helpers behind errors, colour, loops and checks (ideas seen in Theatre.js) ---------- */
  // "Did you mean": the n candidates nearest to `want`, compared case- and space-insensitively. Distance is the
  // edit distance to the whole label or to its first want.length characters (labels are matched by "starts with"),
  // whichever is smaller; ties go to the whole-label distance, then to candidate order. Duplicates are dropped. Pure.
  function lev(a, b) {
    let prev = [...Array(b.length + 1).keys()];
    for (let i = 1; i <= a.length; i++) {
      const cur = [i];
      for (let j = 1; j <= b.length; j++)
        cur.push(Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)));
      prev = cur;
    }
    return prev[b.length];
  }
  function nearest(want, candidates, n = 3) {
    const key = (s) => String(s ?? "").replace(/\s+/g, " ").trim().toLowerCase();
    const w = key(want), seen = new Set(), scored = [];
    [...(candidates || [])].forEach((c, i) => {
      const k = key(c);
      if (!k || seen.has(k)) return;
      seen.add(k);
      const whole = lev(w, k);
      scored.push({ c: String(c), d: Math.min(whole, lev(w, k.slice(0, w.length))), whole, i });
    });
    scored.sort((a, b) => a.d - b.d || a.whole - b.whole || a.i - b.i);
    return scored.slice(0, n).map((s) => s.c);
  }
  const clip = (s, n = 48) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
  function didYouMean(want, candidates, n = 3) {
    const hits = nearest(want, candidates, n);
    return hits.length ? ` (did you mean ${hits.map((h) => `"${clip(h)}"`).join(", ")}?)` : "";
  }

  // CSS colour → [r, g, b, a] (0–255, alpha 0–1). Hex (#rgb, #rgba, #rrggbb, #rrggbbaa) and rgb()/rgba(), comma or
  // space syntax, numbers or percentages. Anything else (a name, var(--x)) throws: resolve it first. Pure.
  function parseColor(c) {
    const s = String(c).trim().toLowerCase();
    let m = s.match(/^#([0-9a-f]{3,8})$/);
    if (m && [3, 4, 6, 8].includes(m[1].length)) {
      const h = m[1].length < 6 ? [...m[1]].map((x) => x + x).join("") : m[1];
      const v = [0, 2, 4, 6].map((i) => parseInt(h.slice(i, i + 2) || "ff", 16));
      return [v[0], v[1], v[2], v[3] / 255];
    }
    m = s.match(/^rgba?\(\s*([^)]*)\)$/);
    if (m) {
      const parts = m[1].split(/\s*[,/]\s*|\s+/).filter(Boolean);
      const val = (p, max) => { const x = parseFloat(p); return p.endsWith("%") ? (x / 100) * max : x; };
      if ((parts.length === 3 || parts.length === 4) && parts.every((p) => /^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?%?$/.test(p))) {
        const rgb = parts.slice(0, 3).map((p) => Math.min(255, Math.max(0, val(p, 255))));
        const a = parts.length === 4 ? Math.min(1, Math.max(0, val(parts[3], 1))) : 1;
        return [...rgb, a];
      }
    }
    throw new Error(`colour: can't read "${c}"; use #rgb, #rrggbb, #rrggbbaa, rgb(r, g, b) or rgba(r, g, b, a)`);
  }
  const fmtColor = ([r, g, b, a]) => `rgba(${Math.round(r)}, ${Math.round(g)}, ${Math.round(b)}, ${+a.toFixed(3)})`;
  const toLin = (c) => { c /= 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
  const toSrgb = (c) => { c = Math.min(1, Math.max(0, c)); return 255 * (c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055); };
  function toOklab([r, g, b]) {
    const R = toLin(r), G = toLin(g), B = toLin(b);
    const l = Math.cbrt(0.4122214708 * R + 0.5363325363 * G + 0.0514459929 * B);
    const m = Math.cbrt(0.2119034982 * R + 0.6806995451 * G + 0.1073969566 * B);
    const s = Math.cbrt(0.0883024619 * R + 0.2817188376 * G + 0.6299787005 * B);
    return [0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
      0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s];
  }
  function fromOklab([L, A, Bb]) {
    const l = (L + 0.3963377774 * A + 0.2158037573 * Bb) ** 3, m = (L - 0.1055613458 * A - 0.0638541728 * Bb) ** 3,
      s = (L - 0.0894841775 * A - 1.2914855480 * Bb) ** 3;
    return [toSrgb(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
      toSrgb(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
      toSrgb(-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)];  // gamut clamp in linear light, then encode
  }
  // Blend two CSS colours in OKLab (perceptual: no muddy grey-purple middle), p 0–1. Alpha is lerped linearly and
  // the colour is premultiplied by it, so a fade to transparent keeps its colour instead of darkening. The ends
  // are returned exactly. Returns "rgba(r, g, b, a)". Pure.
  function mixOklab(a, b, p) {
    const A = parseColor(a), B = parseColor(b);
    if (typeof p !== "number" || Number.isNaN(p)) throw new Error(`mixOklab: p must be a number 0–1 (got ${p})`);
    if (p <= 0) return fmtColor(A);
    if (p >= 1) return fmtColor(B);
    const alpha = A[3] + (B[3] - A[3]) * p;
    if (alpha <= 0) return fmtColor([0, 0, 0, 0]);
    const la = toOklab(A), lb = toOklab(B);
    const lab = la.map((v, i) => (v * A[3] + (lb[i] * B[3] - v * A[3]) * p) / alpha);
    return fmtColor([...fromOklab(lab), alpha]);
  }

  // Loop position (Theatre.js's positionAt idea, our code): progress 0–1 at time t of a loop that starts at `start`,
  // runs `iterations` times (Infinity allowed) of `period` seconds at `rate`, in a direction. Before the start it
  // holds the start state; at and after the end it holds the exact end state (alternate ×2 ends at 0, ×3 at 1).
  // A time exactly on a period boundary belongs to the next period. Pure f(t).
  const DIRECTIONS = ["normal", "reverse", "alternate", "alternateReverse"];
  function positionAt(t, { start = 0, period, iterations = 1, direction = "normal", rate = 1 } = {}) {
    if (!DIRECTIONS.includes(direction))
      throw new Error(`positionAt: unknown direction "${direction}"${didYouMean(direction, DIRECTIONS)}; directions: ${DIRECTIONS.join(", ")}`);
    if (!(Number.isFinite(period) && period > 0)) throw new Error(`positionAt: period must be a number > 0 (got ${period})`);
    if (!(iterations > 0)) throw new Error(`positionAt: iterations must be > 0 or Infinity (got ${iterations})`);
    if (!(Number.isFinite(rate) && rate > 0)) throw new Error(`positionAt: rate must be a number > 0 (got ${rate})`);
    if (!Number.isFinite(t) || !Number.isFinite(start)) throw new Error(`positionAt: t and start must be finite (got ${t}, ${start})`);
    const x = Math.max(0, ((t - start) * rate) / period);
    let i, f;
    if (x >= iterations) { i = Math.ceil(iterations) - 1; f = iterations - i; }
    else { i = Math.floor(x); f = x - i; }
    const odd = i % 2 === 1;
    return { normal: f, reverse: 1 - f, alternate: odd ? 1 - f : f, alternateReverse: odd ? f : 1 - f }[direction];
  }

  // Expectations (D.expect): the props a check may name, and the default tolerance of each.
  // D.expect only (the goldens record the first six): `text` (whitespace-normalised textContent, exact), `rotationY`
  // (3D turns such as a fold) and `dashoffset` (an SVG stroke's computed dash offset; kit marks use pathLength 1, so
  // 1.01 is undrawn and 0 is fully drawn).
  const PROBE_PROPS = { x: 0.5, y: 0.5, scale: 0.01, opacity: 0.01, rotation: 0.5, visible: 0, text: 0, rotationY: 0.5, dashoffset: 0.01 };
  // Compare a probe reading with what a check expected. Returns the failures [{prop, want, got}] (empty = pass).
  // A prop missing from `actual` fails with got: null. Pure.
  function checkProps(actual, expected, tol = {}) {
    const out = [];
    for (const [k, want] of Object.entries(expected || {})) {
      if (!(k in PROBE_PROPS)) throw new Error(`checkProps: unknown prop "${k}"${didYouMean(k, Object.keys(PROBE_PROPS))}`);
      const got = actual ? actual[k] : undefined;
      const missing = got === undefined || got === null || (typeof got === "number" && Number.isNaN(got));
      if (missing) { out.push({ prop: k, want, got: null }); continue; }
      const ok = k === "visible" ? !!got === want : k === "text" ? String(got) === want : Math.abs(got - want) <= (tol[k] ?? PROBE_PROPS[k]) + 1e-9;  // + 1e-9: a value exactly at the tolerance passes, as in goldens.py
      if (!ok) out.push({ prop: k, want, got });
    }
    return out;
  }
  // Read an element's checked props in the browser: x, y, scale, rotation from GSAP; opacity from computed style;
  // visible = displayed, visibility visible and opacity > 0.01 for the element and every ancestor up to `root`
  // (default: the whole document).
  function readProps(el, root = null) {
    if (!el || el.nodeType !== 1) throw new Error("readProps: expected an element");
    const g = (p) => +gsap.getProperty(el, p);
    let visible = true;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const st = getComputedStyle(e);
      if (st.display === "none" || st.visibility === "hidden" || st.visibility === "collapse" || +st.opacity <= 0.01) { visible = false; break; }
      if (e === root) break;
    }
    return { x: g("x"), y: g("y"), scale: g("scaleX"), rotation: g("rotation"), opacity: +getComputedStyle(el).opacity, visible,
      text: norm(el.textContent), rotationY: g("rotationY"), dashoffset: parseFloat(getComputedStyle(el).strokeDashoffset) || 0 };
  }

  function norm(s) { return (s || "").replace(/\s+/g, " ").trim(); }
  function ownText(el) {
    let s = "";
    for (const n of el.childNodes) if (n.nodeType === 3) s += n.textContent;
    return norm(s);
  }
  function el(tag, cls, css, html) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (css) Object.assign(e.style, css);
    if (html) e.innerHTML = html;
    return e;
  }

  function scene(root, MAP) {
    const q = (s) => root.querySelector(s);
    const cam = q(".dk-cam"), drift = q(".dk-drift"), over = q(".dk-over");
    const cursor = el("div", "dk-cursor", { opacity: 0 }, CURSOR_SVG);
    over.appendChild(cursor);
    let firstScreen = null;
    const D = { root, cam, drift, over, cursor, MAP, cues: [], checks: [] };
    // A set at t = 0 inside a paused timeline does not render while the playhead sits exactly at 0, so the first
    // frame would show the un-set state: every t = 0 set also applies immediately (and stays on the timeline for seeks).
    const setAt = (tl, target, vars, t) => { if (t === 0) gsap.set(target, vars); tl.set(target, vars, t); return t; };
    // Set a start state at t = 0 (applied now and on the timeline, so any seek starts from it).
    D.init = (tl, target, vars) => setAt(tl, target, vars, 0);
    // Mark deliberate layering (a card dragged over others, a modal inset, a flying copy) for `hyperframes check`:
    // the attribute is not inherited, so it goes on the element and every descendant.
    D.allowOverlap = (els) => [].concat(els).filter(Boolean).forEach((e) =>
      [e, ...e.querySelectorAll("*")].forEach((n) => {
        n.setAttribute("data-layout-allow-overlap", "");
        n.setAttribute("data-layout-allow-occlusion", "");
      }));
    // SFX cues (scene-local seconds). The helpers below add their own; assemble.py collects them into index.html.
    D.sfx = (name, t, volume = 0.55) => { D.cues.push([name, Math.max(0, +t.toFixed(3)), volume]); return t; };

    const screenNames = () => [...root.querySelectorAll(".dk-screen[data-screen]")].map((e) => e.dataset.screen);
    // The screen layer named `name` in this scene; throws with the names it has (did you mean).
    D.screen = (name) => {
      const s = root.querySelector(`.dk-screen[data-screen="${name}"]`);
      if (!s) {
        const have = screenNames();
        throw new Error(`no screen ${name}: this scene has ${have.length ? have.join(", ") : "no screens"}` +
          `${didYouMean(name, have)}. Fix: name it in the fragment's <!-- screens: … --> line (then ./xv map NN), or use one above`);
      }
      return s;
    };
    // "not found" help for a map lookup: no map for the screen at all, or the nearest labels in it.
    const mapMiss = (text, screen, nth, rows) => {
      if (!MAP[screen]) {
        const have = Object.keys(MAP);
        return ` — there is no map for screen "${screen}"${didYouMean(screen, have)}; mapped: ${have.length ? have.join(", ") : "none"}.` +
          ` Fix: list it in <!-- screens: … --> and run ./xv map NN`;
      }
      if (rows.length) return ` — only ${rows.length} label(s) start with it, and nth = ${nth} asks for #${nth + 1}. Fix: lower nth`;
      return `${didYouMean(text, MAP[screen].map((r) => r[0]))}. Labels match by "starts with", case and spaces exact.` +
        ` Fix: copy the exact label from .map/${screen}.json, or re-map with ./xv map NN if the design changed`;
    };
    firstScreen = root.querySelector(".dk-screen")?.dataset.screen;

    /* ---------- finding things ---------- */
    // The first element (document order) in a screen whose own text starts with `text`.
    D.find = (text, screen = firstScreen, nth = 0) => {
      const want = norm(text);
      const hits = [...D.screen(screen).querySelectorAll("*")].filter((e) => ownText(e).startsWith(want));
      if (!hits[nth]) {
        const texts = [...D.screen(screen).querySelectorAll("*")].map(ownText).filter(Boolean);
        throw new Error(`find: "${text}" not in ${screen}` + (hits.length
          ? ` — only ${hits.length} element(s) start with it, and nth = ${nth} asks for #${nth + 1}. Fix: lower nth`
          : `${didYouMean(text, texts)}. find matches an element's own text by "starts with", case and spaces exact.` +
            ` Fix: copy the exact text from the screen`));
      }
      return hits[nth];
    };
    // Climb from an element to the nearest card-like ancestor (inline border or background), or `levels` up.
    D.block = (text, screen = firstScreen, levels = 0, nth = 0) => {
      let e = typeof text === "string" ? D.find(text, screen, nth) : text;
      if (levels) { for (let i = 0; i < levels; i++) e = e.parentElement; return e; }
      for (let i = 0; i < 8 && e.parentElement && !e.parentElement.classList.contains("dk-screen"); i++) {
        const st = e.getAttribute("style") || "";
        if (i > 0 && /border(:|-bottom|-top)|background(-color)?:\s*#(?!F2F5F8)/i.test(st)) return e;
        e = e.parentElement;
      }
      return e;
    };
    // Box {x, y, w, h} in screen px from the map; `text` may also be a literal box.
    D.box = (text, screen = firstScreen, nth = 0) => {
      if (typeof text === "object") return text;
      const rows = (MAP[screen] || []).filter((r) => r[0].startsWith(norm(text)));
      if (!rows[nth]) throw new Error(`box: "${text}" not in map of ${screen}` + mapMiss(text, screen, nth, rows));
      const [, x, y, w, h] = rows[nth];
      return { x, y, w, h };
    };
    // Line boxes covering the phrase `sub` inside the element whose text starts with `text` (one box per line).
    D.lines = (text, sub, screen = firstScreen, nth = 0) => {
      const rows = (MAP[screen] || []).filter((r) => r[0].startsWith(norm(text)));
      if (!rows[nth]) throw new Error(`lines: "${text}" not in map of ${screen}` + mapMiss(text, screen, nth, rows));
      const words = rows[nth][5] || [];
      let joined = "", starts = [];
      words.forEach((w) => { starts.push(joined.length); joined += (joined ? " " : "") + w[0]; });
      starts = words.map((_, i) => (i ? starts[i] + 1 : 0));
      const at = joined.toLowerCase().indexOf(norm(sub).toLowerCase());
      if (at < 0) {
        const n = norm(sub).split(" ").length, spans = words.map((_, i) => words.slice(i, i + n).map((w) => w[0]).join(" "));
        throw new Error(`lines: "${sub}" not in "${joined.slice(0, 60)}…"${didYouMean(sub, spans)}.` +
          ` Fix: copy the exact phrase (case is ignored, spacing and punctuation are not)`);
      }
      const end = at + norm(sub).length;
      const hit = words.filter((w, i) => starts[i] < end && starts[i] + w[0].length > at);
      const byLine = [];
      for (const w of hit) {
        const line = byLine.find((l) => Math.abs(l.y - w[2]) < 4);
        if (line) { line.w = w[1] + w[3] - line.x; } else byLine.push({ x: w[1], y: w[2], w: w[3], h: w[4] });
      }
      return byLine;
    };
    // A box grown by px (and py) on each side.
    D.pad = (b, px = 6, py = px) => ({ x: b.x - px, y: b.y - py, w: b.w + 2 * px, h: b.h + 2 * py });
    // The smallest box holding all the boxes given.
    D.union = (...bs) => {
      const x = Math.min(...bs.map((b) => b.x)), y = Math.min(...bs.map((b) => b.y));
      return { x, y, w: Math.max(...bs.map((b) => b.x + b.w)) - x, h: Math.max(...bs.map((b) => b.y + b.h)) - y };
    };
    const cx = (b) => b.x + b.w / 2, cy = (b) => b.y + b.h / 2;
    // A box's centre {x, y}.
    D.center = (b) => ({ x: cx(b), y: cy(b) });

    /* ---------- camera ---------- */
    function camXY(x, y, k) {
      const X = SX + S * x, Y = SY + S * y;
      let tx = W / 2 - k * X, ty = H / 2 - k * Y;
      tx = Math.min(SX - SX * k, Math.max(W - SX - (W - SX) * k, tx));
      ty = Math.min(SY - SY * k, Math.max(H - SY - (H - SY) * k, ty));
      return { x: tx, y: ty, scale: k };
    }
    const cursorScale = (k) => 1.15 / (k + 0.15);
    let camNow = { x: 720, y: 450, k: 1 };
    // Cut the camera to (x, y) at zoom k at time t, with no move.
    D.camSet = (tl, t, { x = 720, y = 450, k = 1 } = {}) => {
      setAt(tl, cam, camXY(x, y, k), t);
      setAt(tl, cursor, { scale: cursorScale(k) }, t);
      camNow = { x, y, k };
      return t;
    };
    // Move the camera from where it is to (x, y, k) over d s.
    D.cam = (tl, t, { x = camNow.x, y = camNow.y, k = camNow.k, d = 1.0, ease = "power3.inOut" } = {}) => {
      const from = camXY(camNow.x, camNow.y, camNow.k), to = camXY(x, y, k);
      tl.fromTo(cam, from, { ...to, duration: d, ease, immediateRender: false }, t);
      tl.fromTo(cursor, { scale: cursorScale(camNow.k) }, { scale: cursorScale(k), duration: d, ease, immediateRender: false }, t);
      camNow = { x, y, k };
      return t + d;
    };
    // Move the camera onto a box's centre at zoom k (D.cam's options).
    D.camOn = (tl, t, box, k, opts = {}) => D.cam(tl, t, { x: cx(box), y: cy(box), k, ...opts });
    // Slow ambient breathing on the drift layer for the whole scene (never on the camera itself).
    // The slow breath rises to 1 + amount and settles back to 1 by the scene's end (sine), so every boundary sits at
    // scale 1. It used to end at 1 + amount and restart at 1: an ~11 px jump at the frame edge on every carried cut
    // (the critics' "page twitches" and seams' carried-frame warnings).
    D.ambient = (tl, dur, amount = 0.012) =>
      tl.fromTo(drift, { scale: 1 }, { scale: 1 + amount, duration: dur / 2, ease: "sine.inOut", yoyo: true, repeat: 1 }, 0);
    // Desk.keys (a measured curve: monotone cubic through [t, v] keys), for scene code.
    D.keys = keys;
    // Desk.keysEase: the measured curve as a GSAP ease, for scene code.
    D.keysEase = keysEase;

    /* ---------- cursor ---------- */
    let cur = { x: 720, y: 450 };
    // Put the cursor at (x, y) at time t, shown or hidden, with no move.
    D.cursorAt = (tl, t, x, y, show = true) => {
      setAt(tl, cursor, { x, y, opacity: show ? 1 : 0 }, t);
      cur = { x, y };
      return t;
    };
    // Fade the cursor in over d s.
    D.cursorShow = (tl, t, d = 0.25) => tl.fromTo(cursor, { opacity: 0 }, { opacity: 1, duration: d, immediateRender: false }, t);
    // Fade the cursor out over d s.
    D.cursorHide = (tl, t, d = 0.25) => tl.fromTo(cursor, { opacity: 1 }, { opacity: 0, duration: d, immediateRender: false }, t);
    // An eased arc: x and y run on different eases, so the path bows instead of teleporting in a straight line.
    D.move = (tl, t, x, y, d = 0.8) => {
      if (typeof x === "object") ({ x, y } = D.center(x));
      tl.fromTo(cursor, { x: cur.x }, { x, duration: d, ease: "power2.inOut", immediateRender: false }, t);
      tl.fromTo(cursor, { y: cur.y }, { y, duration: d, ease: "sine.inOut", immediateRender: false }, t);
      cur = { x, y };
      return t + d;
    };
    // 120 ms press to 0.92 plus a ring at the tip; `target` (an element) presses with it.
    D.click = (tl, t, target = null) => {
      const ring = el("div", "dk-ring", { left: cur.x + "px", top: cur.y + "px", opacity: 0 });
      over.insertBefore(ring, cursor);
      // The press scales the cursor's own svg; the camera's zoom compensation keeps the outer .dk-cursor scale, so a
      // click during a camera move no longer fights the camera for one property (audit: 61 conflicts).
      const tip = cursor.firstElementChild;
      D.sfx("tick", t, 0.5);
      tl.fromTo(tip, { scale: 1 }, { scale: 0.92, duration: 0.06, ease: "power1.in", immediateRender: false }, t);
      tl.fromTo(tip, { scale: 0.92 }, { scale: 1, duration: 0.14, ease: "back.out(2)", immediateRender: false }, t + 0.06);
      tl.fromTo(ring, { scale: 0.3, opacity: 0.9 }, { scale: 1.5, opacity: 0, duration: 0.45, ease: "power2.out", immediateRender: false }, t + 0.04);
      if (target) {
        tl.fromTo(target, { scale: 1 }, { scale: 0.96, duration: 0.06, immediateRender: false }, t);
        tl.fromTo(target, { scale: 0.96 }, { scale: 1, duration: 0.2, ease: "back.out(2)", immediateRender: false }, t + 0.06);
      }
      return t + 0.2;
    };

    /* ---------- marks ---------- */
    // Highlighter sweep (#FFCF70 at 85 %), left to right, behind the words via multiply.
    // `sub` highlights just that phrase inside the element (one bar per wrapped line, swept in reading order).
    // A list of boxes gets one bar each, swept in list order; `join: true` widens bars on one line to meet
    // (Desk.meetBoxes: no slivers between per-word bars), for gaps up to maxGap px.
    D.hl = (tl, t, box, { d = 0.55, pad = 3, hold = null, screen, sub = null, nth = 0, join = false, maxGap = 32,
                           drawn = false } = {}) => {
      if (Array.isArray(box)) {
        let bs = box.map((b) => D.pad(area(b, screen), pad));
        if (join) bs = meetBoxes(bs, { maxGap });
        const total = bs.reduce((a, b) => a + b.w, 0) || 1;
        let tt = t;
        return bs.map((b) => { const dd = (d * b.w) / total; const m = D.hl(tl, tt, b, { d: dd, pad: 0, drawn, hold: hold == null ? null : hold + (t + d - tt - dd) }); tt += dd; return m; });
      }
      if (sub) {
        const ls = D.lines(box, sub, screen, nth), total = ls.reduce((a, l) => a + l.w, 0);
        let tt = t;
        return ls.map((l) => { const dd = d * l.w / total; const m = D.hl(tl, tt, l, { d: dd, pad, drawn, hold: hold == null ? null : hold + (t + d - tt - dd) }); tt += dd; return m; });
      }
      const b = D.box(box, screen, nth);
      const m = el("div", "dk-hl", { left: b.x - pad + "px", top: b.y - pad + "px", width: b.w + 2 * pad + "px",
        height: b.h + 2 * pad + "px", opacity: 0 });
      over.insertBefore(m, cursor);
      if (drawn) {  // already swept from t = 0: a highlight carried across a cut
        setAt(tl, m, { opacity: 1, scaleX: 1 }, 0);
        if (hold != null) tl.fromTo(m, { opacity: 1 }, { opacity: 0, duration: 0.3, immediateRender: false }, t + hold);
        return m;
      }
      setAt(tl, m, { opacity: 1 }, t);
      tl.fromTo(m, { scaleX: 0 }, { scaleX: 1, duration: d, ease: "power2.out", immediateRender: false }, t);
      if (hold != null) tl.fromTo(m, { opacity: 1 }, { opacity: 0, duration: 0.3, immediateRender: false }, t + d + hold);
      return m;
    };
    // Red (or blue / green) outline that draws on by scaling in; optional pulses.
    D.outline = (tl, t, box, { color = "", pad = 6, pulses = 0, radius = 10, screen, hold = null } = {}) => {
      const b = D.pad(D.box(box, screen), pad);
      const o = el("div", "dk-outline " + color, { left: b.x + "px", top: b.y + "px", width: b.w + "px",
        height: b.h + "px", borderRadius: radius + "px", opacity: 0 });
      over.insertBefore(o, cursor);
      tl.fromTo(o, { opacity: 0, scale: 1.06 }, { opacity: 1, scale: 1, duration: 0.35, ease: "power2.out", immediateRender: false }, t);
      for (let i = 0; i < pulses; i++)
        tl.fromTo(o, { scale: 1 }, { scale: 1.035, duration: 0.22, yoyo: true, repeat: 1, ease: "sine.inOut", immediateRender: false }, t + 0.4 + i * 0.5);
      if (hold != null) tl.fromTo(o, { opacity: 1 }, { opacity: 0, duration: 0.3, immediateRender: false }, t + hold);
      return o;
    };
    /* ---------- shapes, bursts, paths (ideas seen in mo.js, our own code, no second runtime) ---------- */
    const SVGNS = "http://www.w3.org/2000/svg";
    const ROLES = ["red", "blue", "green", "amber"];
    // A role name or any CSS colour; anything else throws (an unknown word used to draw an invisible mark).
    const ink = (c) => {
      if (ROLES.includes(c)) return `var(--${c})`;
      if (typeof CSS !== "undefined" && CSS.supports && !CSS.supports("color", c))
        throw new Error(`colour: "${c}" is neither a role (${ROLES.join(", ")}) nor a CSS colour${didYouMean(String(c), ROLES)}; e.g. "var(--ink)"`);
      return c;
    };
    // An area: a map box by text (as D.box) or explicit screen pixels {x, y, w, h}.
    const area = (a, screen) => (a && typeof a === "object" && "x" in a ? { w: 0, h: 0, ...a } : D.box(a, screen));
    const svgIn = (x, y, w, h) => {
      const g = document.createElementNS(SVGNS, "svg");
      g.setAttribute("class", "dk-svg");
      g.setAttribute("width", w); g.setAttribute("height", h); g.setAttribute("viewBox", `0 0 ${w} ${h}`);
      Object.assign(g.style, { position: "absolute", left: x + "px", top: y + "px", overflow: "visible", pointerEvents: "none" });
      over.insertBefore(g, cursor);
      D.allowOverlap(g);
      return g;
    };
    const pathEl = (g, d, color, sw) => {
      const q = document.createElementNS(SVGNS, "path");
      q.setAttribute("d", d); q.setAttribute("fill", "none"); q.setAttribute("stroke", ink(color));
      q.setAttribute("stroke-width", sw); q.setAttribute("stroke-linecap", "round"); q.setAttribute("stroke-linejoin", "round");
      q.setAttribute("pathLength", "1"); q.style.strokeDasharray = "1 3"; // gap > 1: offset 1.01 hides it with no end dot
      g.appendChild(q);
      return q;
    };
    // Shape mark: draw a circle / rect / polygon / line / cross / equal / zigzag / curve / check / arrow over an area,
    // stroke first to last (d seconds). Red = a gate or "false", green = done or "true", blue = the assistant working,
    // amber = attention. `hold` fades it after that many seconds. Returns the time it's fully drawn.
    D.shape = (tl, t, kind, where, { color = "red", sw = 4, d = 0.5, pad = 6, points = 3, radius = 8, screen, hold = null,
                                     ease = "power2.inOut" } = {}) => {
      const b = D.pad(area(where, screen), pad);
      const g = svgIn(b.x, b.y, b.w, b.h), q = pathEl(g, shapePath(kind, b.w, b.h, { points, radius }), color, sw);
      // autoRound: false, or GSAP rounds the px offset to whole numbers and a pathLength-1 stroke jumps from undrawn to
      // drawn halfway through instead of drawing on (found by the shapes demo's D.expect).
      // 1.01, not 1: a zero-length dash with a round cap shows as a dot.
      setAt(tl, q, { strokeDashoffset: 1.01, autoRound: false }, 0);
      tl.fromTo(q, { strokeDashoffset: 1.01, autoRound: false }, { strokeDashoffset: 0, duration: d, ease, immediateRender: false, autoRound: false }, t);
      if (hold != null) tl.fromTo(g, { opacity: 1 }, { opacity: 0, duration: 0.3, immediateRender: false }, t + hold);
      return t + d;
    };
    // Burst accent: rays (or dots) fly out from a point and shrink away, for a REAL event (a stamp, a count landing).
    // `at` is {x, y} or an area (its centre). Seeded, so every render matches. Returns when it has gone.
    const ROUGH_KINDS = ["rect", "ellipse", "underline", "cross", "check"];
    // The rough.js stroke builder behind D.rough and D.callout: an svg over `b` (already padded) holding the seeded
    // strokes, each drawn on in turn over d seconds. Returns { g, paths, end }.
    const roughMark = (tl, t, kind, b, { seed, color = "red", sw = 3, d = 0.7, roughness = 1.4, bowing = 1.2,
                                        ease = "power2.inOut", drawn = false } = {}) => {
      if (typeof rough === "undefined") throw new Error('rough: roughjs is not loaded; add "roughjs" to the project\'s libs.json');
      if (!ROUGH_KINDS.includes(kind)) throw new Error(`rough: unknown kind "${kind}"${didYouMean(kind, ROUGH_KINDS)}; kinds: ${ROUGH_KINDS.join(", ")}`);
      if (!Number.isInteger(seed) || seed < 1) throw new Error(`rough: a whole-number seed >= 1 is required (got ${seed}); unseeded rough.js uses Math.random`);
      const w = b.w, h = b.h, o = { seed, roughness, bowing, strokeWidth: sw };
      const gen = rough.generator();
      const shapes = { rect: () => [gen.rectangle(0, 0, w, h, o)], ellipse: () => [gen.ellipse(w / 2, h / 2, w, h, o)],
        underline: () => [gen.line(0, h, w, h * 0.92, o)], cross: () => [gen.line(0, 0, w, h, o), gen.line(w, 0, 0, h, o)],
        check: () => [gen.linearPath([[0, h * 0.55], [w * 0.38, h], [w, 0]], o)] }[kind]();
      const g = svgIn(b.x, b.y, w, h);
      g.style.overflow = "visible";
      const paths = shapes.flatMap((s) => gen.toPaths(s)).map((p) => pathEl(g, p.d, color, sw));
      const each = d / paths.length;
      // drawn: already finished from t = 0 (a mark carried across a cut; a 0.01 s redraw left one undrawn frame)
      if (drawn) { paths.forEach((q) => setAt(tl, q, { strokeDashoffset: 0, autoRound: false }, 0)); return { g, paths, end: t }; }
      paths.forEach((q, i) => {
        setAt(tl, q, { strokeDashoffset: 1.01, autoRound: false }, 0);
        tl.fromTo(q, { strokeDashoffset: 1.01, autoRound: false }, { strokeDashoffset: 0, duration: each, ease, immediateRender: false, autoRound: false }, t + i * each);
      });
      return { g, paths, end: t + d };
    };
    // Hand-drawn mark from rough.js (the project's libs.json must list "roughjs"): the strokes are computed
    // once from a required whole-number seed (rough.js is otherwise random) and drawn on by tl, path after path,
    // like D.shape. kinds: rect, ellipse, underline, cross, check. Returns the time it is fully drawn.
    D.rough = (tl, t, kind, where, { seed, color = "red", sw = 3, d = 0.7, roughness = 1.4, bowing = 1.2, pad = 8, screen,
                                     hold = null, ease = "power2.inOut", drawn = false } = {}) => {
      if (typeof rough === "undefined") throw new Error('rough: roughjs is not loaded; add "roughjs" to the project\'s libs.json');
      const b = D.pad(area(where, screen), pad);
      const { g, end } = roughMark(tl, t, kind, b, { seed, color, sw, d, roughness, bowing, ease, drawn });
      if (hold != null) tl.fromTo(g, { opacity: 1 }, { opacity: 0, duration: 0.3, immediateRender: false }, t + hold);
      return end;
    };
    // Callout (idea seen in HyperFrames motion-graphics @7880d41; our own code): a hand-drawn ring around
    // a target (a map phrase or {x, y, w, h}), a short connector from the ring's edge, then a label chip (mono, ink
    // on paper, a thin border in the colour role) that pops in with back.out. Two seeded rough.js ellipses, turned
    // −4° and +3°: the first draws over d, the second over 0.5 s from t + 0.15. Geometry: Desk.calloutLayout
    // (side "auto" = right of a target left of 62 % of the screen, else left; clamped to an 80 px safe margin).
    // Needs "roughjs" in libs.json. Returns { ring: [svg, svg], connector, label, end } (end = the label has settled).
    D.callout = (tl, t, box, label, { side = "auto", color = "red", seed = 1, d = 0.6, screen, gap = 28, width = 300,
                                      height = 60, sw = 3 } = {}) => {
      if (typeof rough === "undefined") throw new Error('callout: roughjs is not loaded; add "roughjs" to the project\'s libs.json');
      if (box && typeof box === "object" && box.nodeType === 1)
        throw new Error("callout: pass the target as a map phrase or {x, y, w, h} in screen px, not an element (use D.box)");
      const stroke = ink(color);  // an unknown colour throws here, before anything is added
      const L = calloutLayout(area(box, screen), 1440, 900, { side, gap, width, height });
      const { cx, cy, rx, ry } = L.ring;
      const ring = [[0, d, 0, 0, -4], [0.15, 0.5, 6, 4, 3]].map(([dt, dd, ex, ey, rot], i) => {
        const b = { x: cx - rx - ex, y: cy - ry - ey, w: 2 * (rx + ex), h: 2 * (ry + ey) };
        const { g } = roughMark(tl, t + dt, "ellipse", b, { seed: seed + i, color, sw, d: dd, roughness: 1.1, bowing: 1 });
        setAt(tl, g, { rotation: rot, transformOrigin: "50% 50%" }, 0);
        return g;
      });
      D.sfx("tick", t, 0.35);
      const tc = t + Math.max(d, 0.65) - 0.05;
      const cg = svgIn(0, 0, 1, 1);
      const connector = pathEl(cg, `M${num(L.from[0])} ${num(L.from[1])}L${num(L.to[0])} ${num(L.to[1])}`, color, sw);
      setAt(tl, connector, { strokeDashoffset: 1.01, autoRound: false }, 0);
      tl.fromTo(connector, { strokeDashoffset: 1.01, autoRound: false },
        { strokeDashoffset: 0, duration: 0.35, ease: "power2.out", immediateRender: false, autoRound: false }, tc);
      // the chip fits its text up to `width` and hugs the wrapper's side that faces the ring, so the connector meets it
      const wrap = D.add("", { visible: true, css: { left: "0px", top: "0px", width: width + "px", height: height + "px", display: "flex",
        justifyContent: { right: "flex-start", left: "flex-end" }[L.side] || "center", alignItems: "flex-start" } });
      const chip = el("div", "dk-callout", { maxWidth: width + "px", minHeight: height + "px", boxSizing: "border-box",
        display: "flex", alignItems: "center", padding: "10px 14px", background: "var(--paper)", color: "var(--ink)",
        border: `2px solid ${stroke}`, borderRadius: "6px", font: "500 24px/1.2 var(--mono)", letterSpacing: "0.01em",
        boxShadow: "0 6px 16px rgba(22, 33, 46, 0.12)" });
      chip.textContent = String(label);
      wrap.appendChild(chip);
      D.allowOverlap(wrap);
      // the wrapper carries the place (x, y = the layout's label corner); the chip inside scales (trap)
      setAt(tl, wrap, { x: L.label.x, y: L.label.y }, 0);
      setAt(tl, chip, { opacity: 0, scale: 0.6, transformOrigin: L.side === "right" ? "0% 50%" : L.side === "left" ? "100% 50%" : "50% 50%" }, 0);
      const tl0 = tc + 0.3;
      tl.fromTo(chip, { opacity: 0, scale: 0.6 }, { opacity: 1, scale: 1, duration: 0.3, ease: "back.out(2.4)", immediateRender: false }, tl0);
      return { ring, connector, label: chip, wrap, layout: L, end: tl0 + 0.3 };
    };
    /* ---------- primitives: each has a kit demo scene that asserts what it is for ---------- */
    // strike-and-replace: a line strikes through old text (D.shape "line" at mid-height), the old text dims, then
    // `replace` (an element) rises in. Returns when the replacement has landed.
    D.strike = (tl, t, where, { replace = null, target = null, color = "red", d = 0.35, sw = 4, dim = 0.45, screen } = {}) => {
      const end = D.shape(tl, t, "line", where, { color, d, sw, pad: 2, screen, ease: "power2.out" });
      if (target) tl.fromTo(target, { opacity: 1 }, { opacity: dim, duration: 0.25, immediateRender: false }, end);
      if (replace) D.reveal(tl, end + 0.05, replace, { x: 0, y: 14, d: 0.35 });
      return end + 0.4;
    };
    // redaction-bar: a solid bar covers `where` from the first frame, then wipes away from `from` at t.
    // A list of areas gets one bar each, the i-th wiping at t + i × each; `join: true` makes bars on one
    // line meet (Desk.meetBoxes), so a redacted phrase reads as one band. Returns the bars.
    D.redact = (tl, t, where, { d = 0.35, color = "var(--ink)", from = "left", pad = 3, screen, join = false, maxGap = 32, each = 0 } = {}) => {
      if (!["left", "right"].includes(from)) throw new Error(`redact: from must be "left" or "right"${didYouMean(from, ["left", "right"])}`);
      if (Array.isArray(where)) {
        let bs = where.map((w) => D.pad(area(w, screen), pad));
        if (join) bs = meetBoxes(bs, { maxGap });
        return bs.map((b, i) => D.redact(tl, t + i * each, b, { d, color, from, pad: 0 }));
      }
      const b = D.pad(area(where, screen), pad);
      const bar = el("div", "dk-redact", { position: "absolute", left: b.x + "px", top: b.y + "px", width: b.w + "px", height: b.h + "px",
        background: color, transformOrigin: from === "left" ? "100% 50%" : "0% 50%" });
      over.insertBefore(bar, cursor);
      D.allowOverlap(bar);
      setAt(tl, bar, { scaleX: 1 }, 0);
      tl.fromTo(bar, { scaleX: 1 }, { scaleX: 0, duration: d, ease: "power2.inOut", immediateRender: false }, t);
      // once wiped away it is hidden too, not left as a visible box at scale 0 (audit stuck_at_zero)
      tl.fromTo(bar, { autoAlpha: 1 }, { autoAlpha: 0, duration: 0, immediateRender: false }, t + d);
      return bar;
    };
    // spring-in: an entrance on a closed-form spring (Desk.springEase), lasting exactly its settle time.
    D.springIn = (tl, t, target, { x = 0, y = 40, zeta = 0.85, omega = 2.2 } = {}) => {
      const d = springSettle(zeta, omega);
      D.reveal(tl, t, target, { x, y, d, ease: springEase(zeta, omega, d) });
      return t + d;
    };
    // hold-drift: a held element keeps a slow sub-pixel drift so the frame never freezes.
    D.drift = (tl, t0, t1, target, { px = 3, scale = 1.012 } = {}) => {
      tl.fromTo(target, { x: 0, scale: 1 }, { x: px, scale, duration: t1 - t0, ease: "none", immediateRender: false }, t0);
      return t1;
    };
    // feather-spotlight: the frame dims except a soft ellipse; stops = [[t, where], ...] (where = null fades it out).
    D.spotlight = (tl, stops, { dim = 0.62, feather = 0.55, d = 0.6, screen } = {}) => {
      if (!stops.length || !stops[0][1]) throw new Error("spotlight: the first stop needs a box");
      const O = 400, g = el("div", "dk-spot", { position: "absolute", left: -O + "px", top: -O + "px", width: "2400px", height: "1800px",
        opacity: 0, pointerEvents: "none",
        background: `radial-gradient(ellipse var(--rx) var(--ry) at var(--cx) var(--cy), rgba(12,10,8,0) 0%, rgba(12,10,8,0) ${Math.round(feather * 100)}%, rgba(12,10,8,${dim}) 100%)` });
      over.insertBefore(g, cursor);
      D.allowOverlap(g);
      const vars = (w) => { const b = area(w, screen); return { "--cx": (cx(b) + O) + "px", "--cy": (cy(b) + O) + "px",
        "--rx": (b.w / 2 + 24) / feather + "px", "--ry": (b.h / 2 + 24) / feather + "px" }; };
      setAt(tl, g, vars(stops[0][1]), 0);
      tl.fromTo(g, { opacity: 0 }, { opacity: 1, duration: 0.35, immediateRender: false }, stops[0][0]);
      let prev = vars(stops[0][1]);
      for (const [t, w] of stops.slice(1)) {
        if (!w) { tl.fromTo(g, { opacity: 1 }, { opacity: 0, duration: 0.35, immediateRender: false }, t); continue; }
        const next = vars(w);
        tl.fromTo(g, { ...prev }, { ...next, duration: d, ease: "power2.inOut", immediateRender: false }, t);
        prev = next;
      }
      return g;
    };
    // focus-pull: attention moves from one layer to another without a cut: `from` blurs and dims, `to` sharpens.
    D.focusPull = (tl, t, from, to, { blur = 10, dim = 0.75, d = 0.6 } = {}) => {
      setAt(tl, to, { filter: `blur(${blur}px)`, opacity: dim }, 0);
      tl.fromTo(from, { filter: "blur(0px)", opacity: 1 }, { filter: `blur(${blur}px)`, opacity: dim, duration: d, ease: "power2.inOut", immediateRender: false }, t);
      tl.fromTo(to, { filter: `blur(${blur}px)`, opacity: dim }, { filter: "blur(0px)", opacity: 1, duration: d, ease: "power2.inOut", immediateRender: false }, t);
      return t + d;
    };
    // parallax-layers: layers slide at different speeds; layers = [[el, factor], ...], factor 1 moves dx in full.
    D.parallax = (tl, t0, t1, layers, { dx = -160, dy = 0 } = {}) => {
      for (const [e, f] of layers)
        tl.fromTo(e, { x: 0, y: 0 }, { x: dx * f, y: dy * f, duration: t1 - t0, ease: "none", immediateRender: false }, t0);
      return t1;
    };
    // ken-burns-move: `target` (a still, transform-origin 0 0, inside a vw × vh window) pans and zooms so the box
    // `from` fills the window at t0 and `to` fills it at t1. Boxes are in the still's own pixels.
    D.kenBurns = (tl, t0, t1, target, from, to, { vw, vh, ease = "sine.inOut" } = {}) => {
      if (!(vw > 0 && vh > 0)) throw new Error("kenBurns: give the window size { vw, vh }");
      const st = (b) => { const k = Math.max(vw / b.w, vh / b.h); return { scale: k, x: -b.x * k, y: -b.y * k }; };
      setAt(tl, target, { transformOrigin: "0 0", ...st(from) }, 0);
      tl.fromTo(target, st(from), { ...st(to), duration: t1 - t0, ease, immediateRender: false }, t0);
      return t1;
    };
    // log-zoom: scale from → to at constant perceived speed (Desk.logZoom), linear in time.
    D.logZoom = (tl, t, target, { from = 1, to = 64, d = 3 } = {}) => {
      const z = logZoom(from, to), pr = { p: 0 };
      setAt(tl, target, { scale: from }, 0);
      tl.fromTo(pr, { p: 0 }, { p: 1, duration: d, ease: "none", immediateRender: false, onUpdate: () => gsap.set(target, { scale: z(pr.p) }) }, t);
      return t + d;
    };
    // shape-flood: a shape grows past the frame (cover) and, with `back`, contracts again after that many seconds.
    D.flood = (tl, t, target, { cover = 30, d = 0.6, back = null } = {}) => {
      tl.fromTo(target, { scale: 1 }, { scale: cover, duration: d, ease: "power3.in", immediateRender: false }, t);
      if (back != null) tl.fromTo(target, { scale: cover }, { scale: 1, duration: d, ease: "power3.out", immediateRender: false }, t + back);
      return t + (back != null ? back + d : d);
    };
    // shape-swirl: seeded ambient particles (Desk.swirlAt) inside a box, drifting from t0 to t1. Returns the dots.
    D.swirl = (tl, t0, t1, where, { count = 24, seed, size = 6, color = "var(--hl-solid)", amp = 24, freq = 0.4, rise = 40, screen } = {}) => {
      if (!Number.isInteger(seed) || seed < 1) throw new Error(`swirl: a whole-number seed >= 1 is required (got ${seed})`);
      const b = area(where, screen), o = { seed, w: b.w, h: b.h, amp, freq, rise };
      const dots = Array.from({ length: count }, (_, i) => {
        const e = el("div", "dk-mote", { position: "absolute", left: b.x + "px", top: b.y + "px", width: size + "px", height: size + "px",
          borderRadius: "50%", background: color, opacity: 0.85 });
        over.insertBefore(e, cursor);
        D.allowOverlap(e);
        setAt(tl, e, swirlAt(i, 0, o), 0);
        return e;
      });
      const pr = { p: 0 };
      tl.fromTo(pr, { p: 0 }, { p: 1, duration: t1 - t0, ease: "none", immediateRender: false,
        onUpdate: () => dots.forEach((e, i) => gsap.set(e, swirlAt(i, pr.p * (t1 - t0), o))) }, t0);
      return dots;
    };

    // Burst accent: rays (lines or dots) fly out from a point or a box's centre and fade (Desk.burstRays).
    D.burst = (tl, t, at, { count = 8, r0 = 18, r1 = 64, kind = "line", len = 16, size = 5, color = "red", sw = 3, d = 0.5,
                            degree = 360, rotate = 0, jitter = 0.25, seed = 1, screen } = {}) => {
      if (!["line", "dot"].includes(kind)) throw new Error(`burst: unknown kind "${kind}"${didYouMean(kind, ["line", "dot"])}; kinds: line, dot`);
      const c = at && typeof at === "object" && "x" in at && !("w" in at) ? at : D.center(area(at, screen));
      const rays = burstRays(count, { degree, rotate, jitter, seed });
      const g = svgIn(c.x, c.y, 1, 1);
      const els = rays.map(() => {
        const e = document.createElementNS(SVGNS, kind === "dot" ? "circle" : "line");
        if (kind === "dot") e.setAttribute("fill", ink(color));
        else { e.setAttribute("stroke", ink(color)); e.setAttribute("stroke-width", sw); e.setAttribute("stroke-linecap", "round"); }
        g.appendChild(e);
        return e;
      });
      const draw = (p) => {
        const out = 1 - Math.pow(1 - p, 3), fade = p < 0.6 ? 1 : 1 - (p - 0.6) / 0.4;
        rays.forEach((r, i) => {
          const a = (r.angle * Math.PI) / 180, R = (r0 + (r1 - r0) * out) * r.scale, e = els[i];
          const ux = Math.cos(a), uy = Math.sin(a);
          if (kind === "dot") {
            e.setAttribute("cx", (R * ux).toFixed(2)); e.setAttribute("cy", (R * uy).toFixed(2));
            e.setAttribute("r", (size * (1 - out * 0.7)).toFixed(2));
          } else {
            const L = len * (1 - out) * r.scale;
            e.setAttribute("x1", (R * ux).toFixed(2)); e.setAttribute("y1", (R * uy).toFixed(2));
            e.setAttribute("x2", ((R + L) * ux).toFixed(2)); e.setAttribute("y2", ((R + L) * uy).toFixed(2));
          }
        });
        g.style.opacity = p <= 0 || p >= 1 ? "0" : String(fade);
      };
      draw(0);
      const pr = { p: 0 };
      tl.fromTo(pr, { p: 0 }, { p: 1, duration: d, ease: "none", immediateRender: false, onUpdate: () => draw(pr.p) }, t);
      return t + d;
    };
    // Motion along a path: `target` (an element or an HTML string) travels `path` (SVG d in screen pixels, or a list
    // of [x, y] points, smoothed) from `from` to `to` (0–1 of its length), turning with it when `rotate`. `trail` draws
    // the path behind it; `rail` shows the whole path faintly first. Pure f(t). Returns the arrival time.
    D.alongPath = (tl, t, target, path, { d = 1.4, ease = "power2.inOut", rotate = true, angle = 0, trail = true, rail = false,
                                          color = "blue", sw = 3, from = 0, to = 1, smooth = true } = {}) => {
      const dstr = Array.isArray(path) ? pathFromPoints(path, smooth) : path;
      const g = svgIn(0, 0, 1, 1);
      if (rail) { const r = pathEl(g, dstr, color, sw); r.style.strokeDasharray = "none"; r.style.opacity = "0.22"; }
      const tr = pathEl(g, dstr, color, sw);
      const holder = el("div", "dk-along", { position: "absolute", left: "0px", top: "0px" });
      const inner = typeof target === "string" ? el("div", "", {}, target) : target;
      inner.style.transform = "translate(-50%, -50%)";
      holder.appendChild(inner);
      over.insertBefore(holder, cursor);
      D.allowOverlap(holder);
      const total = tr.getTotalLength(); // geometry of our own path, not page layout
      const draw = (u) => {
        const L = total * u, P = tr.getPointAtLength(L);
        // the chord over ±0.5 px as before, widened only where it has no
        // length (a zero-length piece, a path under 1 px), so the marker never snaps to 0° there (Desk.tangentAt)
        const deg = rotate ? tangentAt((l) => tr.getPointAtLength(l), L, total) + angle : 0;
        // through gsap.set, not style.transform: probes, D.expect and goldens read GSAP's cache, which a direct style
        // write leaves stale (they read the first point forever; found by the paths demo's D.expect)
        gsap.set(holder, { x: +P.x.toFixed(2), y: +P.y.toFixed(2), rotation: +deg.toFixed(2) });
        tr.style.strokeDasharray = `${Math.max(0, u - from).toFixed(4)} 3`;
        tr.style.visibility = trail && u > from ? "visible" : "hidden";  // no round-cap dot before it moves
        tr.style.strokeDashoffset = (-from).toFixed(4);
      };
      draw(from);
      const pr = { u: from };
      tl.fromTo(pr, { u: from }, { u: to, duration: d, ease, immediateRender: false, onUpdate: () => draw(pr.u) }, t);
      return t + d;
    };

    // Shape morph (morph-point-count-matching, morph-constant-speed-distribution; ideas seen in Graphite):
    // `target` (an SVG <path>, or a selector in this scene) changes through `shapes` (path data, ≥ 2) over d s.
    // Desk.morphChain matches each pair (cubic segments, counts split to agree) and shares the time out by
    // `distribute`: "time" (equal legs) or "distance" (legs as long as their anchors travel: an even speed of change).
    // It starts as shapes[0] and ends exactly on the last shape's own path data. onUpdate(d, p) sees each written
    // path (e.g. a readout). Pure f(t). Returns the end time.
    D.morph = (tl, t, target, shapes, { d = 1.2, ease = "power2.inOut", distribute = "time", onUpdate = null } = {}) => {
      checkRange("morph: d", d, { unit: "s", hard: [0, null], soft: [0.2, 6] });
      const path = typeof target === "string" ? root.querySelector(target) : target;
      if (!path || path.tagName !== "path") throw new Error(`morph: target must be an SVG <path> in this scene (got ${typeof target === "string" ? `"${target}"` : path && path.tagName})`);
      const chain = morphChain(shapes, { distribute });
      const draw = (p) => { const s = chain(p); path.setAttribute("d", s); if (onUpdate) onUpdate(s, p); };
      draw(0);
      const pr = { p: 0 };
      tl.fromTo(pr, { p: 0 }, { p: 1, duration: d, ease, immediateRender: false, onUpdate: () => draw(pr.p) }, t);
      return t + d;
    };

    // Glow: blue = the assistant working (default); green = done; amber = attention; red = a gate.
    // `hold: true` keeps it on (no fade-out); otherwise it fades after `d`.
    // Colour roles follow the active style's CSS variables (a project can re-theme them); an "r,g,b"
    // string still works for a one-off colour.
    const GLOW_ROLES = ["blue", "green", "amber", "red"];
    const glowShadow = (c) => GLOW_ROLES.includes(c)
      ? `0 0 0 4px color-mix(in srgb, var(--${c}) 35%, transparent), 0 0 26px color-mix(in srgb, var(--${c}) 45%, transparent)`
      : `0 0 0 4px rgba(${c},.35), 0 0 26px rgba(${c},.45)`;
    // Glow ring around a mapped box, in a colour role, fading after d s unless held.
    D.glow = (tl, t, box, { d = 1.2, screen, radius = 8, color = "blue", hold = false } = {}) => {
      const b = D.pad(D.box(box, screen), 2);
      const g = el("div", "dk-glow", { left: b.x + "px", top: b.y + "px", width: b.w + "px", height: b.h + "px",
        borderRadius: radius + "px", opacity: 0, boxShadow: glowShadow(color) });
      over.insertBefore(g, cursor);
      D.allowOverlap(g);
      tl.fromTo(g, { opacity: 0 }, { opacity: 1, duration: 0.3, immediateRender: false }, t);
      if (!hold) tl.fromTo(g, { opacity: 1 }, { opacity: 0, duration: 0.5, immediateRender: false }, t + d);
      return g;
    };
    // Pulse an element's scale `times` times, `each` s apart.
    D.pulse = (tl, t, target, { scale = 1.06, times = 2, each = 0.24 } = {}) => {
      for (let i = 0; i < times; i++)
        tl.fromTo(target, { scale: 1 }, { scale, duration: each / 2, yoyo: true, repeat: 1, ease: "sine.inOut", immediateRender: false }, t + i * each * 1.4);
      return t + times * each * 1.4;
    };
    // Lift an element a few px with a soft shadow; `back` s later it settles again.
    D.lift = (tl, t, target, { y = -6, d = 0.3, back = null } = {}) => {
      tl.fromTo(target, { y: 0, boxShadow: "0 0 0 rgba(0,0,0,0)" }, { y, boxShadow: "0 10px 24px rgba(40,32,20,.16)", duration: d, ease: "power2.out", immediateRender: false }, t);
      if (back != null) tl.fromTo(target, { y }, { y: 0, boxShadow: "0 0 0 rgba(0,0,0,0)", duration: d, ease: "power2.inOut", immediateRender: false }, t + back);
      return t + d;
    };
    // Staggered arrival: each element rises `y` px and fades in; cap the whole group at ~0.5 s.
    D.stagger = (tl, t, els, { y = 16, each = 0.07, d = 0.45, x = 0, ease = "power3.out" } = {}) => {
      const list = [...els];
      const step = Math.min(each, list.length > 1 ? 0.6 / (list.length - 1) : each);
      list.forEach((e, i) => {
        setAt(tl, e, { opacity: 0, y, x }, 0);
        tl.fromTo(e, { opacity: 0, y, x }, { opacity: 1, y: 0, x: 0, duration: d, ease, immediateRender: false }, t + i * step);
      });
      return t + (list.length - 1) * step + d;
    };
    // Hide elements from t = 0 until a later arrival (use before D.stagger when the arrival is not at 0).
    D.hideAtStart = (tl, els) => [...(els.length !== undefined ? els : [els])].forEach((e) => setAt(tl, e, { opacity: 0 }, 0));
    // Number counter / odometer: text follows the timeline (onUpdate reads progress, so it is seek-safe).
    // `sep` groups thousands with a fixed character (never the machine's locale), `prefix` goes before the number
    // ("87,000"). Give it the styled inner element of a D.add wrapper: it rewrites its target's text.
    D.count = (tl, t, target, from, to, { d = 0.9, decimals = 0, suffix = "", prefix = "", sep = "", ease = "power2.out", trim = false } = {}) => {
      const p = { v: from };
      tl.fromTo(p, { v: from }, { v: to, duration: d, ease, immediateRender: false,
        onUpdate: () => { target.textContent = formatCount(p.v, { decimals, sep, prefix, suffix, trim }); } }, t);
      return t + d;
    };
    // A toast message pops in at (x, y), holds, then fades. Returns the element.
    D.toast = (tl, t, html, { x = 1100, y = 820, hold = 1.6 } = {}) => {
      const e = el("div", "dk-toast", { left: x + "px", top: y + "px", opacity: 0 }, html);
      over.insertBefore(e, cursor);
      D.sfx("pop", t, 0.35);
      tl.fromTo(e, { opacity: 0, y: 18 }, { opacity: 1, y: 0, duration: 0.35, ease: "power3.out", immediateRender: false }, t);
      tl.fromTo(e, { opacity: 1 }, { opacity: 0, duration: 0.3, immediateRender: false }, t + 0.35 + hold);
      return e;
    };
    // A copy of `source` (element or HTML) lifts from box `from` and arcs into box `to`, shrinking; then fades.
    D.fly = (tl, t, source, from, to, { d = 0.9, endScale = 0.25, fade = true, screen } = {}) => {
      const a = D.box(from, screen), b = D.box(to, screen);
      const g = el("div", "dk-ghost", { left: a.x + "px", top: a.y + "px", width: a.w + "px", height: a.h + "px",
        opacity: 0, transformOrigin: "50% 50%" }, typeof source === "string" ? source : source.outerHTML);
      if (typeof source !== "string") { const c = g.firstElementChild; c.style.margin = "0"; c.style.left = c.style.top = "0"; c.style.transform = "none"; c.style.opacity = "1"; }
      over.insertBefore(g, cursor);
      D.allowOverlap(g);
      const dx = cx(b) - cx(a), dy = cy(b) - cy(a);
      D.sfx("whoosh", t + 0.1, 0.3);
      tl.set(g, { opacity: 1 }, t);
      // the lift ends exactly where the flight's shrink begins (it used to overlap it by 0.05 s)
      tl.fromTo(g, { scale: 1, boxShadow: "0 0 0 rgba(0,0,0,0)" }, { scale: 1.05, boxShadow: "0 18px 36px rgba(0,0,0,.25)", duration: 0.15, ease: "power2.out", immediateRender: false }, t);
      tl.fromTo(g, { x: 0 }, { x: dx, duration: d, ease: "power2.inOut", immediateRender: false }, t + 0.15);
      tl.fromTo(g, { y: 0 }, { y: dy, duration: d, ease: "back.in(1.2)", immediateRender: false }, t + 0.15);
      tl.fromTo(g, { scale: 1.05 }, { scale: endScale, duration: d, ease: "power2.in", immediateRender: false }, t + 0.15);
      if (fade) tl.fromTo(g, { opacity: 1 }, { opacity: 0, duration: 0.2, immediateRender: false }, t + 0.15 + d - 0.05);
      return g;
    };
    // A banner or chip that lands like a stamp: 1.25 → 1 fast, with a red ring rippling out once.
    D.stamp = (tl, t, target, box, { screen } = {}) => {
      D.sfx("stamp", t + 0.14, 0.8);
      tl.fromTo(target, { scale: 1.25, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.18, ease: "power4.in", immediateRender: false }, t);
      const b = D.pad(D.box(box, screen), 4);
      const r = el("div", "dk-outline", { left: b.x + "px", top: b.y + "px", width: b.w + "px", height: b.h + "px", opacity: 0 });
      over.insertBefore(r, cursor);
      tl.fromTo(r, { opacity: 0.9, scale: 1 }, { opacity: 0, scale: 1.12, duration: 0.6, ease: "power2.out", immediateRender: false }, t + 0.16);
      return t + 0.2;
    };
    // Crossfade one screen layer into another (both stay mounted; only opacity changes). The outgoing layer is marked
    // as deliberate layering for `hyperframes check`. `clear: true` fades every overlay drawn so far (highlights,
    // outlines, glows sit above all screens and would otherwise stay on the new screen).
    const clearOverlays = (tl, t, d = 0.25) => [...over.children].filter((c) => c !== cursor)
      .forEach((c) => tl.to(c, { opacity: 0, duration: d, immediateRender: false }, t));
    // Fade every overlay drawn so far (marks, glows, outlines) at t; the cursor stays.
    D.clearOverlays = clearOverlays;
    // Crossfade from one screen layer to another; `clear` also fades the overlays.
    D.swap = (tl, t, from, to, d = 0.4, { clear = false } = {}) => {
      D.allowOverlap([D.screen(from), D.screen(to)]);
      if (clear) clearOverlays(tl, t, Math.min(0.25, d));
      tl.fromTo(D.screen(to), { opacity: 0 }, { opacity: 1, duration: d, ease: "power1.inOut", immediateRender: false }, t);
      tl.fromTo(D.screen(from), { opacity: 1 }, { opacity: 0, duration: d, ease: "power1.inOut", immediateRender: false }, t + d * 0.5);
      return t + d;
    };
    // Every screen after the first starts hidden.
    D.onlyFirstScreen = (tl) => [...root.querySelectorAll(".dk-screen")].slice(1).forEach((s) => setAt(tl, s, { opacity: 0 }, 0));

    /* ---------- the house transition: zoom through the next screen's sidebar item ---------- */
    const ZK = 1.8;
    // Outgoing half: cursor arcs to the sidebar item, clicks, the camera pushes onto it. Ends at the returned time.
    D.sidebarOut = (tl, t, label, { screen = firstScreen, move = 0.7 } = {}) => {
      const b = D.box(label, screen);
      D.move(tl, t, cx(b) - 30, cy(b) + 2, move);
      D.click(tl, t + move + 0.05);
      D.cam(tl, t + move + 0.2, { x: cx(b), y: cy(b), k: ZK, d: 0.55, ease: "power3.in" });
      D.sfx("whoosh", t + move + 0.3, 0.45);
      return t + move + 0.75;
    };
    // Incoming half: start pushed onto the same item (now highlighted on this screen), pull back to the full screen.
    D.sidebarIn = (tl, label, { screen = firstScreen, d = 0.75, to = { x: 720, y: 450, k: 1 } } = {}) => {
      const b = D.box(label, screen);
      D.camSet(tl, 0, { x: cx(b), y: cy(b), k: ZK });
      D.cursorAt(tl, 0, cx(b) - 30, cy(b) + 2, true);
      return D.cam(tl, 0.05, { ...to, d, ease: "power3.out" });
    };


    /* ---------- helpers scenes kept writing locally ---------- */
    // The element whose whole text is exactly `text` (so "5" does not hit "5,200" or "15 sources").
    D.exact = (text, screen = firstScreen, nth = 0) => {
      const want = norm(text);
      const hits = [...D.screen(screen).querySelectorAll("*")].filter((e) => norm(e.textContent) === want &&
        ![...e.children].some((c) => norm(c.textContent) === want));
      if (!hits[nth]) throw new Error(`exact: "${text}" not in ${screen}`);
      return hits[nth];
    };
    // An overlay element: `layer: "stage"` (screen px, moves with the camera; default) or "root" (frame px).
    // Starts hidden unless `visible`; marked as deliberate layering.
    D.add = (html, { css = {}, cls = "", layer = "stage", visible = false } = {}) => {
      const e = el("div", "dk-add " + cls, { position: "absolute", ...css }, html);
      if (!visible) e.style.opacity = "0";
      if (layer === "root") root.querySelector(".dk-root").appendChild(e); else over.insertBefore(e, cursor);
      D.allowOverlap(e);
      return e;
    };
    // Fade + slide in (hidden from t = 0 until then).
    D.reveal = (tl, t, target, { x = -10, y = 0, d = 0.3, ease = "power3.out" } = {}) => {
      setAt(tl, target, { opacity: 0, x, y }, 0);
      tl.fromTo(target, { opacity: 0, x, y }, { opacity: 1, x: 0, y: 0, duration: d, ease, immediateRender: false }, t);
      return t + d;
    };
    // Uncover an element with a clip mask from one side (text "printing", a line drawing itself, a bar filling).
    // `steps` gives a stepped, typewriter-like uncover without inventing any text.
    const INSET = { left: "inset(0% 100% 0% 0%)", right: "inset(0% 0% 0% 100%)", top: "inset(0% 0% 100% 0%)",
                    bottom: "inset(100% 0% 0% 0%)" };
    // Uncover an element with a clip mask from one side; `steps` for a stepped uncover.
    D.wipe = (tl, t, target, { d = 0.4, from = "left", steps = 0, ease = "power1.inOut" } = {}) => {
      setAt(tl, target, { clipPath: INSET[from] }, 0);
      tl.fromTo(target, { clipPath: INSET[from] }, { clipPath: "inset(0% 0% 0% 0%)", duration: d,
        ease: steps ? `steps(${steps})` : ease, immediateRender: false }, t);
      return t + d;
    };
    // A status dot / checkbox turning to a colour with a small pop and a tick.
    D.tick = (tl, t, target, { color = "#1A6B5A", from = "#D3DBE4", scale = 1.6, sfx = true } = {}) => {
      tl.fromTo(target, { backgroundColor: from }, { backgroundColor: color, duration: 0.18, immediateRender: false }, t);
      tl.fromTo(target, { scale: 1 }, { scale, duration: 0.12, yoyo: true, repeat: 1, ease: "sine.out", immediateRender: false }, t);
      if (sfx) D.sfx("tick", t, 0.4);
      return t + 0.25;
    };
    // Text the VIEWER types (a search box, a title field): characters appear at `cps`. Never use it for text the
    // product would write (the assistant never writes the script).
    // Split text in: animate the target's OWN text by letter, word or line. The words are never changed, only
    // wrapped in spans. Lines break only where the text has <br> or "\n" (layout is never measured at render time).
    // preset: fade · rise · drop · left · right · scale · blur · typewriter (instant per part, `each` = 1/cps).
    // order: forward · backward · center · edges · random (seeded). wordPause adds a beat at word breaks (letters,
    // forward/backward only). Returns the time the last part lands.
    D.textIn = (tl, t, target, { by = "word", preset = "rise", order = "forward", each = null, d = null, dist = 24,
                                 wordPause = 0, seed = 1, ease = "power3.out" } = {}) => {
      const BYS = ["letter", "word", "line"], PRESETS = ["fade", "rise", "drop", "left", "right", "scale", "blur", "typewriter"];
      if (!BYS.includes(by)) throw new Error(`textIn: unknown by "${by}"${didYouMean(by, BYS)}; by: ${BYS.join(", ")}`);
      if (!PRESETS.includes(preset)) throw new Error(`textIn: unknown preset "${preset}"${didYouMean(preset, PRESETS)}; presets: ${PRESETS.join(", ")}`);
      textOrder(0, order);  // fails early, with did-you-mean, on an unknown order
      if (!target.dataset.dkSplit) {
        const src = target.cloneNode(true);
        src.querySelectorAll("br").forEach((b) => b.replaceWith("\n"));
        const lines = src.textContent.split("\n").map((l) => l.replace(/\s+/g, " ").trim()).filter(Boolean);
        target.innerHTML = lines.map((l) => `<span class="dk-tl" style="display:block">` + l.split(" ").map((w) =>
          `<span class="dk-tw" style="display:inline-block;white-space:nowrap">` +
          [...w].map((c) => `<span class="dk-tc" style="display:inline-block">${c.replace(/[&<>]/g, (x) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[x])}</span>`).join("") +
          `</span>`).join(" ") + `</span>`).join("");
        target.dataset.dkSplit = "1";
      }
      const sel = { letter: ".dk-tc", word: ".dk-tw", line: ".dk-tl" }[by] || ".dk-tw";
      const parts = [...target.querySelectorAll(sel)];
      const type = preset === "typewriter";
      each = each ?? (type ? 1 / 16 : { letter: 0.03, word: 0.08, line: 0.25 }[by] ?? 0.08);
      d = d ?? (type ? 0.001 : 0.45);
      const FROM = { fade: {}, rise: { y: dist }, drop: { y: -dist }, left: { x: -dist }, right: { x: dist },
        scale: { scale: 0.6 }, blur: { filter: "blur(8px)" }, typewriter: {} }[preset] || {};
      const TO = { opacity: 1, ...(FROM.y !== undefined ? { y: 0 } : {}), ...(FROM.x !== undefined ? { x: 0 } : {}),
        ...(FROM.scale !== undefined ? { scale: 1 } : {}), ...(FROM.filter ? { filter: "blur(0px)" } : {}) };
      const from = { opacity: 0, ...FROM };
      const slot = textOrder(parts.length, order, seed);
      // word index of each part, for wordPause (letters only)
      const words = [...target.querySelectorAll(".dk-tw")];
      const wordOf = (p) => words.indexOf(p.closest(".dk-tw"));
      const pause = (p) => {
        if (!wordPause || by !== "letter" || !["forward", "backward"].includes(order)) return 0;
        const w = wordOf(p);
        return wordPause * (order === "backward" ? words.length - 1 - w : w);
      };
      let end = t;
      parts.forEach((p, i) => {
        const at = t + slot[i] * each + pause(p);
        setAt(tl, p, { ...from }, 0);  // fresh objects per tween: GSAP keeps and changes the vars it's given
        tl.fromTo(p, { ...from }, { ...TO, duration: d, ease: type ? "none" : ease, immediateRender: false }, at);
        end = Math.max(end, at + d);
      });
      return end;
    };
    // Type text into an element at cps characters per second.
    D.type = (tl, t, target, text, { cps = 16 } = {}) => {
      const p = { n: 0 }, d = text.length / cps;
      setAt(tl, target, { textContent: "" }, 0);
      tl.fromTo(p, { n: 0 }, { n: text.length, duration: d, ease: "none", immediateRender: false,
        onUpdate: () => { target.textContent = text.slice(0, Math.round(p.n)); } }, t);
      return t + d;
    };
    // Drag an element with the cursor from box `from` to box/point `to`: press, lift (scale + shadow, never a
    // tilt), an eased arc in lockstep with the cursor, drop with a settle. The cursor should already be on `from`.
    D.drag = (tl, t, target, from, to, { d = 0.9, lift = 1.04 } = {}) => {
      const a = D.center(D.box(from)), b = typeof to === "object" && "w" in to ? D.center(to) : to;
      const dx = b.x - a.x, dy = b.y - a.y;
      D.allowOverlap(target);
      setAt(tl, target, { position: target.style.position || "relative", zIndex: 20 }, 0);
      D.click(tl, t);
      tl.fromTo(target, { scale: 1, boxShadow: "0 0 0 rgba(0,0,0,0)" }, { scale: lift, boxShadow: "0 18px 34px rgba(40,32,20,.24)",
        duration: 0.18, ease: "power2.out", immediateRender: false }, t + 0.05);
      tl.fromTo(target, { x: 0 }, { x: dx, duration: d, ease: "power2.inOut", immediateRender: false }, t + 0.2);
      tl.fromTo(target, { y: 0 }, { y: dy, duration: d, ease: "sine.inOut", immediateRender: false }, t + 0.2);
      D.move(tl, t + 0.2, a.x + dx, a.y + dy, d);
      D.click(tl, t + 0.2 + d);
      tl.fromTo(target, { scale: lift, boxShadow: "0 18px 34px rgba(40,32,20,.24)" }, { scale: 1, boxShadow: "0 0 0 rgba(0,0,0,0)",
        duration: 0.3, ease: "back.out(2)", immediateRender: false }, t + 0.2 + d);
      return t + 0.5 + d;
    };
    // Show part of another screen layer (a modal, a popover) as an inset over the dimmed current screen.
    // Returns a function that closes it: `const close = D.inset(…); close(tl, t2)`.
    D.inset = (tl, t, screen, box, { under = firstScreen, dim = 0.74, d = 0.45, radius = 20 } = {}) => {
      const s = D.screen(screen), u = D.screen(under), b = D.box(box, screen);
      const clip = `inset(${b.y}px ${1440 - b.x - b.w}px ${900 - b.y - b.h}px ${b.x}px round ${radius}px)`;
      D.allowOverlap([s, u]);
      setAt(tl, s, { opacity: 0, clipPath: clip, transformOrigin: `${b.x + b.w / 2}px ${b.y + b.h / 2}px` }, 0);
      tl.fromTo(u, { filter: "brightness(1)" }, { filter: `brightness(${dim})`, duration: 0.3, immediateRender: false }, t);
      tl.fromTo(s, { opacity: 0, scale: 0.9 }, { opacity: 1, scale: 1, duration: d, ease: "back.out(1.7)", immediateRender: false }, t);
      D.sfx("pop", t, 0.4);
      return (tl2, t2) => {
        tl2.fromTo(s, { opacity: 1, scale: 1 }, { opacity: 0, scale: 0.94, duration: 0.3, ease: "power2.in", immediateRender: false }, t2);
        tl2.fromTo(u, { filter: `brightness(${dim})` }, { filter: "brightness(1)", duration: 0.35, immediateRender: false }, t2 + 0.05);
        return t2 + 0.35;
      };
    };
    // A fast horizontal whip from one screen layer to another (slide + blur streak + whoosh).
    D.whip = (tl, t, from, to, { dir = "left", d = 0.35, clear = true } = {}) => {
      const sgn = dir === "left" ? -1 : 1, f = D.screen(from), n = D.screen(to);
      D.allowOverlap([f, n]);
      if (clear) clearOverlays(tl, t, d * 0.6);
      tl.fromTo(f, { x: 0, filter: "blur(0px)", opacity: 1 }, { x: sgn * 420, filter: "blur(10px)", opacity: 0, duration: d, ease: "power2.in", immediateRender: false }, t);
      tl.fromTo(n, { x: -sgn * 420, filter: "blur(10px)", opacity: 0 }, { x: 0, filter: "blur(0px)", opacity: 1, duration: d, ease: "power2.out", immediateRender: false }, t + d * 0.45);
      D.sfx("whoosh", t, 0.45);
      return t + d * 1.45;
    };

    // A loading spinner turning from t0 to t1 (the one rotation allowed: an icon, never UI). ~1 turn per second.
    D.spin = (tl, t0, t1, target, { rps = 1.1 } = {}) => {
      const turns = Math.max(1, Math.round((t1 - t0) * rps));
      tl.fromTo(target, { rotation: 0 }, { rotation: 360 * turns, duration: t1 - t0, ease: "none", immediateRender: false }, t0);
      return t1;
    };

    /* ---------- colour, loops, expectations ---------- */
    // The first helper to drive a prop on an element sets its t = 0 state; later ones on the same prop must not
    // overwrite frame 0 with their own start value.
    const firstUse = new Map();
    const claim = (e, prop) => { const s = firstUse.get(e) || new Set(); firstUse.set(e, s); const first = !s.has(prop); s.add(prop); return first; };
    const listOf = (target) => {
      const l = typeof target === "string" ? [...root.querySelectorAll(target)]
        : target && target.nodeType === 1 ? [target] : [...(target || [])];
      if (!l.length) throw new Error(`no element for ${typeof target === "string" ? `"${target}"` : "the target"} in this scene`);
      return l;
    };
    // A colour a helper can mix: a hex / rgb() string, a house role (red, blue, green, amber) or var(--x), read from
    // the scene's CSS once at build time.
    const colourOf = (c) => {
      const v = ROLES.includes(c) ? `var(--${c})` : String(c).trim();
      const m = v.match(/^var\((--[\w-]+)\)$/);
      if (!m) return v;
      const r = getComputedStyle(root).getPropertyValue(m[1]).trim();
      if (!r) throw new Error(`colour: ${v} is not defined in this scene's CSS`);
      return r;
    };
    // Colour change blended in OKLab (no muddy middle: amber → green stays bright, red → blue passes violet, not
    // grey-brown). prop: a CSS colour property (backgroundColor, color, borderColor…) or an SVG attribute (fill,
    // stroke) on an SVG element. `from` is set at t = 0 (first colour helper on that prop only). Seek-safe: a proxy
    // tween whose onUpdate writes mixOklab(from, to, eased p). Returns the end time.
    D.colorTo = (tl, t, target, prop, from, to, { d = 0.5, ease = "power1.inOut" } = {}) => {
      const els = listOf(target), a = colourOf(from), b = colourOf(to);
      parseColor(a); parseColor(b);  // fail at build time, not mid-render
      const isAttr = (e) => e instanceof SVGElement && (prop === "fill" || prop === "stroke");
      const paint = (c) => els.forEach((e) => (isAttr(e) ? gsap.set(e, { attr: { [prop]: c } }) : gsap.set(e, { [prop]: c })));
      els.forEach((e) => { if (claim(e, prop)) setAt(tl, e, isAttr(e) ? { attr: { [prop]: mixOklab(a, b, 0) } } : { [prop]: mixOklab(a, b, 0) }, 0); });
      const pr = { p: 0 };
      tl.fromTo(pr, { p: 0 }, { p: 1, duration: d, ease, immediateRender: false, onUpdate: () => paint(mixOklab(a, b, pr.p)) }, t);
      return t + d;
    };
    // A seekable loop: numeric props (x, y, scale, scaleX, scaleY, opacity, rotation, xPercent, yPercent) go from
    // fromVars to toVars and back per Desk.positionAt (period, iterations — Infinity needs dur — direction normal ·
    // reverse · alternate · alternateReverse). `ease` shapes each period. The whole loop spans dur or
    // period × iterations and is a pure function of timeline time. Returns the end time.
    const LOOP_PROPS = ["x", "y", "scale", "scaleX", "scaleY", "opacity", "rotation", "xPercent", "yPercent"];
    // A seekable loop of numeric props between fromVars and toVars (Desk.positionAt).
    D.loop = (tl, t, target, fromVars, toVars, { period, iterations = 1, direction = "normal", ease = "none", dur = null } = {}) => {
      const els = listOf(target), props = Object.keys(toVars || {});
      if (!props.length) throw new Error("loop: toVars names no props");
      for (const k of props) {
        if (!LOOP_PROPS.includes(k)) throw new Error(`loop: can't loop "${k}"${didYouMean(k, LOOP_PROPS)}; props: ${LOOP_PROPS.join(", ")}`);
        if (!Number.isFinite(fromVars?.[k]) || !Number.isFinite(toVars[k])) throw new Error(`loop: "${k}" needs a number in both fromVars and toVars`);
      }
      const extra = Object.keys(fromVars || {}).filter((k) => !props.includes(k));
      if (extra.length) throw new Error(`loop: fromVars has ${extra.join(", ")} but toVars does not`);
      positionAt(0, { period, iterations, direction });  // validates period / iterations / direction
      const span = dur ?? period * iterations;
      if (!(Number.isFinite(span) && span > 0)) throw new Error(`loop: the loop never ends (iterations ${iterations}); give dur`);
      const ez = gsap.parseEase(ease);
      if (typeof ez !== "function") throw new Error(`loop: unknown ease "${ease}"`);
      const at = (u) => { const q = ez(positionAt(u, { period, iterations, direction })), v = {};
        for (const k of props) v[k] = fromVars[k] + (toVars[k] - fromVars[k]) * q; return v; };
      els.forEach((e) => { const v = at(0), own = {}; for (const k of props) if (claim(e, k)) own[k] = v[k];
        if (Object.keys(own).length) setAt(tl, e, own, 0); });
      const pr = { u: 0 };
      tl.fromTo(pr, { u: 0 }, { u: span, duration: span, ease: "none", immediateRender: false,
        onUpdate: () => { const v = at(pr.u); els.forEach((e) => gsap.set(e, { ...v })); } }, t);
      return t + span;
    };
    // A check the headless build runs: at scene-local time t, `target` (an element, or a selector inside
    // this scene) should have these props — x, y, scale, opacity, rotation, rotationY, dashoffset (numbers),
    // visible (true / false) and text (exact, whitespace-normalised).
    // Tolerances: 0.5 px, 0.01, 0.01, 0.5°, 0.5°, 0.01. The element gets a stable data-dk-probe id; the check goes on D.checks.
    let probeN = 0;
    // Record a check the headless build runs: target's props at scene-local time t.
    D.expect = (t, target, props, label = "") => {
      if (!(Number.isFinite(t) && t >= 0)) throw new Error(`expect: t must be scene-local seconds >= 0 (got ${t})`);
      const e = typeof target === "string" ? root.querySelector(target) : target;
      if (!e || e.nodeType !== 1) throw new Error(`expect: no element for ${typeof target === "string" ? `"${target}"` : "the target"} in this scene`);
      const keysIn = Object.keys(props || {});
      if (!keysIn.length) throw new Error("expect: props names nothing to check");
      for (const k of keysIn) {
        if (!(k in PROBE_PROPS)) throw new Error(`expect: unknown prop "${k}"${didYouMean(k, Object.keys(PROBE_PROPS))}; props: ${Object.keys(PROBE_PROPS).join(", ")}`);
        const ok = k === "visible" ? typeof props[k] === "boolean" : k === "text" ? typeof props[k] === "string" : Number.isFinite(props[k]);
        if (!ok) throw new Error(`expect: "${k}" must be ${k === "visible" ? "true or false" : k === "text" ? "a string" : "a number"} (got ${JSON.stringify(props[k])})`);
      }
      if (!e.dataset.dkProbe) e.dataset.dkProbe = `probe-${++probeN}`;
      D.checks.push({ t, sel: `[data-dk-probe="${e.dataset.dkProbe}"]`, props: { ...props }, label: String(label) });
      return t;
    };

    /* ---------- cards (shared look for every video in a series) ---------- */
    // Chapter card: red band wipes in, mono kicker + title rise, band wipes off to the right.
    // In a scene with `<!-- overlay: 0.5 -->` the paper ground also fades in over / out of the neighbours.
    D.chapterCard = (tl, dur, { kicker, title, overlay = 0 } = {}) => {
      const host = root.querySelector(".dk-root");
      const band = el("div", "dk-band", { transform: "scaleX(0)" });
      const text = el("div", "dk-cardtext", {}, `<div class="dk-kicker">${kicker}</div><div class="dk-title">${title}</div>`);
      host.appendChild(band); host.appendChild(text);
      const [k, ti] = text.children, paper = root.querySelector(".dk-paper");
      tl.fromTo(band, { scaleX: 0, transformOrigin: "0% 50%" }, { scaleX: 1, duration: 0.45, ease: "power3.inOut" }, 0.05);
      if (overlay) tl.fromTo(paper, { opacity: 0 }, { opacity: 1, duration: 0.3, ease: "none", immediateRender: false }, 0.3);
      tl.fromTo(k, { opacity: 0, y: 14 }, { opacity: 1, y: 0, duration: 0.4, ease: "power3.out" }, 0.4);
      tl.fromTo(ti, { opacity: 0, y: 28 }, { opacity: 1, y: 0, duration: 0.55, ease: "power3.out" }, 0.5);
      D.sfx("whoosh", 0.08, 0.4);
      const out = dur - overlay - 0.5;
      tl.fromTo([k, ti], { opacity: 1 }, { opacity: 0, duration: 0.25, immediateRender: false }, out - 0.15);
      if (overlay) tl.fromTo(paper, { opacity: 1 }, { opacity: 0, duration: 0.3, ease: "none", immediateRender: false }, out + 0.1);
      tl.fromTo(band, { scaleX: 1, transformOrigin: "100% 50%" }, { scaleX: 0, transformOrigin: "100% 50%", duration: 0.45,
        ease: "power3.inOut", immediateRender: false }, out);
      D.sfx("whoosh", out, 0.3);
      return out + 0.45;
    };
    // End card: the scene's screen (if any) fades into paper; optional closing lines one per `lineTimes` entry;
    // then the wordmark, a red hairline, the kicker and "Next: …".
    D.endCard = (tl, dur, { next = "", lines = [], lineTimes = [], mark = "", sub = "",  // set per project (.xv.toml end_mark / end_sub via xv new)
                           accentLast = true, hold = 0.9 } = {}) => {  // hold: s the last line stays before all leave
      const host = root.querySelector(".dk-root"), stage = root.querySelector(".dk-stagepos");
      if (stage) tl.fromTo(stage, { opacity: 1 }, { opacity: 0, duration: 0.6, ease: "power1.inOut" }, 0.1);
      let tw = 0.9;
      if (lines.length) {
        const box = el("div", "dk-endlines", {}, lines.map((l, i) =>
          `<div class="dk-endline${accentLast && i === lines.length - 1 ? " accent" : ""}">${l}</div>`).join(""));
        host.appendChild(box);
        const ls = [...box.children];
        ls.forEach((l, i) => {
          setAt(tl, l, { opacity: 0 }, 0);
          tl.fromTo(l, { opacity: 0, y: 30 }, { opacity: 1, y: 0, duration: 0.5, ease: "power3.out", immediateRender: false }, lineTimes[i] ?? 0.8 + i * 0.7);
        });
        const lastIn = Math.max(...ls.map((_, i) => lineTimes[i] ?? 0.8 + i * 0.7)) + hold;
        tl.fromTo(ls, { opacity: 1 }, { opacity: 0, duration: 0.35, immediateRender: false }, lastIn);
        tw = lastIn + 0.35;
      }
      const m = el("div", "dk-endmark", {}, `<div class="dk-word">${mark}</div><div class="dk-rule"></div>` +
        `<div class="dk-kicker dk-sub">${sub}</div>` + (next ? `<div class="dk-next">Next: ${next}</div>` : ""));
      host.appendChild(m);
      const [w, r, s, n] = m.children;
      [w, r, s, n].filter(Boolean).forEach((x) => setAt(tl, x, { opacity: 0 }, 0));
      tl.fromTo(w, { opacity: 0, scale: 1.06 }, { opacity: 1, scale: 1, duration: 0.7, ease: "power3.out", immediateRender: false }, tw);
      tl.fromTo(r, { opacity: 1, scaleX: 0 }, { opacity: 1, scaleX: 1, duration: 0.6, ease: "power2.inOut", immediateRender: false }, tw + 0.25);
      tl.fromTo(s, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.5, ease: "power3.out", immediateRender: false }, tw + 0.5);
      D.sfx("thump", tw + 0.2, 0.5);
      if (n) tl.fromTo(n, { opacity: 0 }, { opacity: 1, duration: 0.5, immediateRender: false }, Math.min(tw + 1.2, dur - 0.6));
      return tw + 1.7;
    };

    /* ---------- stepped time, repeats, zoom grid (ideas seen in Graphite, MIT/Apache-2.0; our own code) ---------- */
    // on-twos: `build(sub)` fills a nested paused timeline (its times run from 0 = t0); the scene plays it in held
    // steps of every / fps seconds from t0 to t1 (stop-motion, paper cut-out), while the rest of the scene stays
    // smooth. A progress tween drives it, so every frame is still a pure function of t. Returns t1.
    D.onTwos = (tl, t0, t1, build, { fps = 30, every = 2 } = {}) => {
      checkRange("onTwos: fps", fps, { unit: "fps", hard: [1, 240], soft: [6, 60] });
      checkRange("onTwos: every", every, { unit: "frames", hard: [1, 24], soft: [1, 4] });
      if (!Number.isInteger(every)) throw new Error(`onTwos: every must be a whole number of frames (got ${every})`);
      if (!(Number.isFinite(t0) && Number.isFinite(t1) && t1 > t0)) throw new Error(`onTwos: needs t1 > t0 (got ${t0}, ${t1})`);
      if (typeof build !== "function") throw new Error("onTwos: build(sub) must be a function that adds tweens to sub");
      const sub = gsap.timeline({ paused: true }), step = every / fps, span = t1 - t0;
      build(sub);
      sub.render(0, false, true);
      const pr = { u: 0 };
      tl.fromTo(pr, { u: 0 }, { u: span, duration: span, ease: "none", immediateRender: false,
        onUpdate: () => sub.time(quantizeTime(pr.u, step)) }, t0);
      return t1;
    };
    // repeat: n copies laid out by Desk.repeatLayout (radial · grid · points), each built by make(i, slot) with its
    // own index (an element or HTML), centred on its slot and, radial with `orient`, turned to point outward. Copies
    // pop in by `order` (as textIn), `each` s apart. Returns { items (the placed wrappers), inner, slots, end }.
    D.repeat = (tl, t, kind, n, make, { each = 0.05, d = 0.35, order = "forward", seed = 1, orient = true, ease = "back.out(1.6)", ...lay } = {}) => {
      if (typeof make !== "function") throw new Error("repeat: make(i, slot) must return an element or an HTML string");
      const slots = repeatLayout(kind, n, lay), rank = textOrder(slots.length, order, seed);
      const items = [], inner = [];
      slots.forEach((s, i) => {
        const c = make(i, s), e = typeof c === "string" ? el("div", "", {}, c) : c;
        if (!e || e.nodeType !== 1) throw new Error(`repeat: make(${i}) returned ${typeof c}; return an element or an HTML string`);
        const w = D.add("", { visible: true, css: { left: "0px", top: "0px" } });
        w.appendChild(e);
        D.allowOverlap(w);
        // the wrapper carries the place and turn about its own corner; the copy, centred on that corner, pops
        setAt(tl, w, { x: s.x, y: s.y, rotation: orient ? s.angle : 0, transformOrigin: "0 0" }, 0);
        setAt(tl, e, { xPercent: -50, yPercent: -50, opacity: 0, scale: 0.6 }, 0);
        tl.fromTo(e, { opacity: 0, scale: 0.6 }, { opacity: 1, scale: 1, duration: d, ease, immediateRender: false }, t + rank[i] * each);
        items.push(w); inner.push(e);
      });
      return { items, inner, slots, end: t + (slots.length ? Math.max(...rank) * each : 0) + d };
    };
    // grid: a backdrop grid that stays readable through a zoom (Desk.gridLevel): its cell doubles whenever it would
    // fall under `min` px on screen, and the half-size lines fade out before they go, so it never pops. zoom =
    // { from, to } (scale, at constant perceived speed like D.logZoom) or a function p (0–1) → scale. Lines pass
    // through (cx, cy), the zoom centre. A ruler (bottom left) is one cell wide and names its size. Returns the layers.
    D.grid = (tl, t0, t1, zoom, { base = 48, min = 24, cx = 720, cy = 450, color = "rgba(22, 33, 46, 0.16)", ruler = true,
                                  unit = "unit", at = { x: 80, y: 820 } } = {}) => {
      checkRange("grid: min", min, { unit: "px", hard: [1, null], soft: [8, 160] });
      checkRange("grid: base", base, { unit: "px", hard: [1, null] });
      if (!(Number.isFinite(t0) && Number.isFinite(t1) && t1 > t0)) throw new Error(`grid: needs t1 > t0 (got ${t0}, ${t1})`);
      const scaleAt = typeof zoom === "function" ? zoom : zoom && zoom.from > 0 && zoom.to > 0 ? logZoom(zoom.from, zoom.to) : null;
      if (!scaleAt) throw new Error("grid: zoom must be { from, to } (scales > 0) or a function p → scale");
      const lines = `linear-gradient(to right, ${color} 1px, transparent 1px), linear-gradient(to bottom, ${color} 1px, transparent 1px)`;
      const layer = () => { const g = el("div", "dk-grid", { position: "absolute", left: "0px", top: "0px", width: "1440px", height: "900px",
        pointerEvents: "none", backgroundImage: lines }); over.insertBefore(g, over.firstChild); D.allowOverlap(g); return g; };
      const fine = layer(), main = layer();
      let bar = null, label = null;
      if (ruler) {
        const r = D.add(`<div style="width:${min}px;height:4px;background:var(--ink);transform-origin:0 50%"></div>` +
          `<div style="font:500 18px/1.2 var(--mono);color:var(--ink);margin-top:8px;white-space:nowrap"></div>`,
          { visible: true, css: { left: at.x + "px", top: at.y + "px" } });
        [bar, label] = r.children;
      }
      const off = (s, c) => r2(((c % s) + s) % s) + "px";
      const draw = (p) => {
        const g = gridLevel(scaleAt(p), { base, min }), s = g.screen;
        main.style.backgroundSize = `${r2(s)}px ${r2(s)}px`;
        main.style.backgroundPosition = `${off(s, cx)} ${off(s, cy)}`;
        fine.style.backgroundSize = `${r2(s / 2)}px ${r2(s / 2)}px`;
        fine.style.backgroundPosition = `${off(s / 2, cx)} ${off(s / 2, cy)}`;
        gsap.set(fine, { opacity: r2(g.fine) });
        if (bar) { gsap.set(bar, { scaleX: s / min }); label.textContent = `1 cell = ${g.cells} ${unit}${g.cells === 1 ? "" : "s"}`; }
      };
      draw(0);
      const pr = { p: 0 };
      tl.fromTo(pr, { p: 0 }, { p: 1, duration: t1 - t0, ease: "none", immediateRender: false, onUpdate: () => draw(pr.p) }, t0);
      return { main, fine, ruler: bar, label, end: t1 };
    };

    return D;
  }

  // The text of a count at value v: fixed decimals, thousands grouped by `sep` (pure).
  // `trim: true` (idea seen in Graphite, MIT/Apache-2.0) drops trailing zeros only when the shown text is
  // exact (float noise of 1e-12 relative ignored: 29.999999999999996 shows "30"); a rounded value keeps its zeros
  // ("8.10" mid-count) so the viewer can tell. Off by default: the default text never changes.
  function formatCount(v, { decimals = 0, sep = "", prefix = "", suffix = "", trim = false } = {}) {
    if (!Number.isFinite(v)) throw new Error(`count: ${v} is not a finite number`);
    let [whole, frac] = Math.abs(v).toFixed(decimals).split(".");
    if (trim && frac !== undefined && Math.abs(Number(whole + "." + frac) - Math.abs(v)) <= 1e-12 * Math.max(1, Math.abs(v)))
      frac = frac.replace(/0+$/, "") || undefined;
    const grouped = sep ? whole.replace(/\B(?=(\d{3})+(?!\d))/g, sep) : whole;
    const neg = v < 0 && Number(Math.abs(v).toFixed(decimals)) !== 0;
    return (neg ? "-" : "") + prefix + grouped + (frac !== undefined ? "." + frac : "") + suffix;
  }

  /* Callout geometry (D.callout; idea seen in HyperFrames motion-graphics @7880d41): a ring around a
     target box and a label chip beside it, in screen px. The ring is an ellipse that encloses the box's corners
     (rx, ry grow with the box). side "auto" puts the label right when the box centre is left of 62 % of the screen
     width, else left. The label (width × height) sits `gap` px beyond the ring, then is clamped inside the screen
     with a `margin` (80 px) safe area. The connector runs from the ring's edge, in the direction of the label's
     facing anchor, to that anchor (the middle of the label's near side). Pure. */
  const CALLOUT_SIDES = ["auto", "left", "right", "above", "below"];
  function calloutLayout(box, screenW, screenH, { side = "auto", gap = 28, width = 300, height = 60, margin = 80 } = {}) {
    if (!CALLOUT_SIDES.includes(side))
      throw new Error(`callout: unknown side "${side}"${didYouMean(side, CALLOUT_SIDES)}; sides: ${CALLOUT_SIDES.join(", ")}`);
    const vals = box ? [box.x, box.y, box.w, box.h] : [];
    if (vals.length !== 4 || !vals.every(Number.isFinite) || box.w < 0 || box.h < 0)
      throw new Error(`callout: the target box must be {x, y, w, h} with finite numbers and w, h >= 0 (got ${JSON.stringify(box)})`);
    for (const [k, v] of Object.entries({ screenW, screenH, gap, width, height, margin }))
      if (!(Number.isFinite(v) && v >= 0)) throw new Error(`callout: ${k} must be a finite number >= 0 (got ${v})`);
    const cx = box.x + box.w / 2, cy = box.y + box.h / 2;
    const rx = (box.w / 2) * 1.12 + 20, ry = (box.h / 2) * 1.3 + 16;
    const s = side === "auto" ? (cx < 0.62 * screenW ? "right" : "left") : side;
    let x = { right: cx + rx + gap, left: cx - rx - gap - width }[s] ?? cx - width / 2;
    let y = { above: cy - ry - gap - height, below: cy + ry + gap }[s] ?? cy - height / 2;
    const clamp = (v, lo, hi) => (hi < lo ? (lo + hi) / 2 : Math.min(hi, Math.max(lo, v)));
    x = clamp(x, margin, screenW - margin - width);
    y = clamp(y, margin, screenH - margin - height);
    const to = { right: [x, y + height / 2], left: [x + width, y + height / 2], above: [x + width / 2, y + height],
      below: [x + width / 2, y] }[s];
    const dx = to[0] - cx, dy = to[1] - cy, k = 1 / Math.hypot(dx / rx, dy / ry);
    const from = Number.isFinite(k) ? [cx + dx * k, cy + dy * k] : [cx, cy];
    const r2 = (v) => Math.round(v * 100) / 100;
    return { side: s, ring: { cx: r2(cx), cy: r2(cy), rx: r2(rx), ry: r2(ry) },
      label: { x: r2(x), y: r2(y), w: width, h: height }, from: from.map(r2), to: to.map(r2) };
  }

  /* ---------- layout, colour and time helpers (ideas seen in Graphite, MIT/Apache-2.0; our own code) ---------- */
  const r2 = (v) => { const x = Math.round(v * 100) / 100; return x === 0 ? 0 : x; };

  // A helper parameter against its declared range (soft-hard-param-bounds). spec = { unit, soft: [lo, hi], hard:
  // [lo, hi] } (either bound may be null = open). Outside `hard` throws (a value the helper can't honour); outside
  // `soft` returns a warning and logs it with console.warn (likely a slip, e.g. a 40 s duration; never console.error,
  // which fails the build). Returns "" when the value is inside both. Opt-in: helpers call it for their own params.
  function checkRange(name, value, { unit = "", soft = null, hard = null } = {}) {
    const u = unit ? " " + unit : "", fmt = ([lo, hi]) => `[${lo ?? "-∞"}, ${hi ?? "∞"}]${u}`;
    const out = (r) => r && ((r[0] != null && value < r[0]) || (r[1] != null && value > r[1]));
    if (typeof value !== "number" || Number.isNaN(value)) throw new Error(`${name}: must be a number${u ? ` in${u}` : ""} (got ${JSON.stringify(value)})`);
    if (out(hard)) throw new Error(`${name}: ${value}${u} is outside the allowed range ${fmt(hard)}`);
    if (out(soft)) {
      const w = `${name}: ${value}${u} is outside the usual range ${fmt(soft)}; check it is meant`;
      if (typeof console !== "undefined") console.warn(w);
      return w;
    }
    return "";
  }

  // Scene-local time held in steps (quantize-time-on-twos): t snapped down to a multiple of `step` seconds, so
  // a group animates "on twos / threes". A step that is not a finite number > 0 gives t back unchanged. Pure.
  function quantizeTime(t, step) {
    if (!(Number.isFinite(step) && step > 0)) return t;
    return Math.floor(t / step + 1e-9) * step;  // + 1e-9: 0.375 / 0.125 lands on 3, not 2.9999…
  }

  // n colours spread along a palette (palette-spread-by-index; idea seen in Graphite's Assign Colors). stops are
  // CSS colours spaced evenly along a ramp, mixed in OKLab. mode "even": item i at i / (n − 1); "cycle": restarts
  // every `every` items; "seeded": a fixed-seed random position per item. The position is clamped to the ramp,
  // never wrapped, so the last item ends on the last stop (a wrap would land it back on the first). Pure.
  const SPREAD_MODES = ["even", "cycle", "seeded"];
  function paletteSpread(n, stops, { mode = "even", every = 0, seed = 1, reverse = false } = {}) {
    if (!SPREAD_MODES.includes(mode)) throw new Error(`paletteSpread: unknown mode "${mode}"${didYouMean(mode, SPREAD_MODES)}; modes: ${SPREAD_MODES.join(", ")}`);
    if (!(Number.isInteger(n) && n >= 0)) throw new Error(`paletteSpread: n must be a whole number >= 0 (got ${n})`);
    if (!Array.isArray(stops) || !stops.length) throw new Error("paletteSpread: stops must be a non-empty list of CSS colours");
    stops.forEach(parseColor);  // fail at build time on an unreadable colour
    if (mode === "cycle" && !(Number.isInteger(every) && every >= 1)) throw new Error(`paletteSpread: mode "cycle" needs every = a whole number >= 1 (got ${every})`);
    const rnd = rng(seed), m = stops.length;
    const at = (f) => {
      f = Math.min(1, Math.max(0, f));
      if (m === 1) return mixOklab(stops[0], stops[0], 0);
      const x = f * (m - 1), i = Math.min(m - 2, Math.floor(x));
      return mixOklab(stops[i], stops[i + 1], x - i);
    };
    return Array.from({ length: n }, (_, i) => {
      let f = mode === "seeded" ? rnd() : mode === "cycle" ? (every > 1 ? (i % every) / (every - 1) : 0) : (n > 1 ? i / (n - 1) : 0);
      return at(reverse ? 1 - f : f);
    });
  }

  // Black or white text for a background (wcag-contrast-text-pick). A translucent bg is composited over `backdrop`
  // (required then; opaque) in gamma sRGB, then the Rec. 709 relative luminance is compared with the WCAG midpoint,
  // the luminance whose contrast with black equals its contrast with white. Returns `dark` or `light`. Pure.
  function textOn(bg, backdrop = null, { dark = "#000000", light = "#ffffff" } = {}) {
    const B = parseColor(bg);
    let rgb = B.slice(0, 3);
    if (B[3] < 1) {
      if (backdrop == null) throw new Error(`textOn: "${bg}" is translucent; give the colour behind it as backdrop (e.g. "var(--paper)" resolved to hex)`);
      const K = parseColor(backdrop);
      if (K[3] < 1) throw new Error(`textOn: the backdrop "${backdrop}" must be opaque`);
      rgb = rgb.map((c, i) => B[3] * c + (1 - B[3]) * K[i]);
    }
    const lum = 0.2126 * toLin(rgb[0]) + 0.7152 * toLin(rgb[1]) + 0.0722 * toLin(rgb[2]);
    return lum > Math.sqrt(1.05 * 0.05) - 0.05 ? dark : light;  // ≈ 0.179; idea seen in Graphite (MIT/Apache-2.0)
  }

  // Seeded Poisson-disk points inside a box {x, y, w, h} or a polygon [[x, y], …] (poisson-scatter-in-shape; Bridson's
  // method): no two points closer than minDist, filled evenly, the same seed always giving the same list. Points
  // are rounded to 0.01 px before they are tested, so the rounded output keeps the distance. Pure.
  function scatter(shape, minDist, seed = 1, { k = 30, max = 5000 } = {}) {
    checkRange("scatter: minDist", minDist, { unit: "px", hard: [1e-6, null] });
    if (!Number.isInteger(seed)) throw new Error(`scatter: seed must be a whole number (got ${seed})`);
    let poly = null, bx;
    if (Array.isArray(shape)) {
      if (shape.length < 3 || !shape.every((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1])))
        throw new Error("scatter: a polygon needs at least 3 [x, y] points of finite numbers");
      poly = shape;
      const xs = shape.map((p) => p[0]), ys = shape.map((p) => p[1]);
      bx = { x: Math.min(...xs), y: Math.min(...ys), w: Math.max(...xs) - Math.min(...xs), h: Math.max(...ys) - Math.min(...ys) };
    } else if (shape && [shape.x, shape.y, shape.w, shape.h].every(Number.isFinite) && shape.w >= 0 && shape.h >= 0) bx = shape;
    else throw new Error(`scatter: shape must be {x, y, w, h} or a polygon [[x, y], …] (got ${JSON.stringify(shape)})`);
    if ((bx.w * bx.h) / (minDist * minDist) > max * 2)
      throw new Error(`scatter: minDist ${minDist} px would place more than ${max} points in this shape; raise minDist or max`);
    const inside = (x, y) => {
      if (x < bx.x || y < bx.y || x > bx.x + bx.w || y > bx.y + bx.h) return false;
      if (!poly) return true;
      let c = false;
      for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
        const [xi, yi] = poly[i], [xj, yj] = poly[j];
        if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c;
      }
      return c;
    };
    const rnd = rng(seed), cell = minDist / Math.SQRT2, cols = Math.max(1, Math.ceil(bx.w / cell) + 1);
    const grid = new Map(), pts = [], active = [];
    const key = (x, y) => Math.floor((y - bx.y) / cell) * cols + Math.floor((x - bx.x) / cell);
    const clear = (x, y) => {
      const gx = Math.floor((x - bx.x) / cell), gy = Math.floor((y - bx.y) / cell);
      for (let yy = gy - 2; yy <= gy + 2; yy++) for (let xx = gx - 2; xx <= gx + 2; xx++) {
        if (xx < 0 || xx >= cols) continue;
        const q = grid.get(yy * cols + xx);
        if (q && Math.hypot(q[0] - x, q[1] - y) < minDist) return false;
      }
      return true;
    };
    const add = (x, y) => { pts.push([x, y]); active.push(pts.length - 1); grid.set(key(x, y), [x, y]); };
    for (let i = 0; i < k * 100 && !pts.length; i++) {
      const x = r2(bx.x + rnd() * bx.w), y = r2(bx.y + rnd() * bx.h);
      if (inside(x, y)) add(x, y);
    }
    while (active.length && pts.length < max) {
      const ai = Math.floor(rnd() * active.length), [px, py] = pts[active[ai]];
      let found = false;
      for (let j = 0; j < k; j++) {
        const a = rnd() * 2 * Math.PI, rr = minDist * (1 + rnd());
        const x = r2(px + rr * Math.cos(a)), y = r2(py + rr * Math.sin(a));
        if (inside(x, y) && clear(x, y)) { add(x, y); found = true; break; }
      }
      if (!found) active.splice(ai, 1);
    }
    return pts;
  }

  // Where each copy of a repeat sits (repeat-with-copy-index). kind "radial": n copies on a circle (cx, cy, r) from
  // `start` degrees (−90 = top) over `sweep` (360 = full turn, else both ends included); angle is the copy's
  // rotation so a mark drawn pointing up points outward. "grid": `cols` across from (x, y), dx / dy apart. "points":
  // one copy per [x, y] in `points`. Returns [{i, x, y, angle}]. Pure.
  const REPEAT_KINDS = ["radial", "grid", "points"];
  function repeatLayout(kind, n, { cx = 720, cy = 450, r = 200, start = -90, sweep = 360, cols = 4, x = 0, y = 0, dx = 100, dy = 100,
                                   points = null } = {}) {
    if (!REPEAT_KINDS.includes(kind)) throw new Error(`repeat: unknown kind "${kind}"${didYouMean(kind, REPEAT_KINDS)}; kinds: ${REPEAT_KINDS.join(", ")}`);
    if (kind === "points") {
      if (!Array.isArray(points)) throw new Error('repeat: kind "points" needs points = [[x, y], …] (e.g. from Desk.scatter)');
      if (n != null && n !== points.length) throw new Error(`repeat: n = ${n} but ${points.length} points were given; pass n = null to use them all`);
      return points.map(([px, py], i) => ({ i, x: r2(px), y: r2(py), angle: 0 }));
    }
    if (!(Number.isInteger(n) && n >= 1)) throw new Error(`repeat: n must be a whole number >= 1 (got ${n})`);
    if (kind === "grid") {
      if (!(Number.isInteger(cols) && cols >= 1)) throw new Error(`repeat: cols must be a whole number >= 1 (got ${cols})`);
      return Array.from({ length: n }, (_, i) => ({ i, x: r2(x + (i % cols) * dx), y: r2(y + Math.floor(i / cols) * dy), angle: 0 }));
    }
    const step = sweep / (Math.abs(sweep) >= 360 ? n : Math.max(1, n - 1));
    return Array.from({ length: n }, (_, i) => {
      const a = start + i * step, rad = (a * Math.PI) / 180;
      return { i, x: r2(cx + r * Math.cos(rad)), y: r2(cy + r * Math.sin(rad)), angle: r2(a + 90) };
    });
  }

  // Relative placement (relative-anchor-layout; idea seen in Graphite's node layout): specs = { id: {x, y, w, h} }
  // for anchors, or { below | above | right | left: otherId, gap, w, h, align: start | center | end } for items
  // placed against another. Each is resolved by walking to its anchor (memoised per call); a cycle or an unknown
  // id throws, naming the ids. Returns { id: {x, y, w, h} } in the order given. Pure.
  const PLACE_SIDES = ["below", "above", "right", "left"], PLACE_ALIGN = ["start", "center", "end"];
  function place(specs) {
    if (!specs || typeof specs !== "object" || Array.isArray(specs)) throw new Error("place: specs must be { id: {...} }");
    const ids = Object.keys(specs), done = new Map();
    const resolve = (id, chain) => {
      if (done.has(id)) return done.get(id);
      if (!(id in specs)) throw new Error(`place: "${chain[chain.length - 1]}" is placed against "${id}", which is not in the specs${didYouMean(id, ids)}`);
      if (chain.includes(id)) throw new Error(`place: ${[...chain.slice(chain.indexOf(id)), id].join(" → ")} is a cycle; give one of them x and y`);
      const s = specs[id], side = PLACE_SIDES.filter((k) => k in s);
      const w = s.w ?? 0, h = s.h ?? 0;
      if (!(Number.isFinite(w) && Number.isFinite(h) && w >= 0 && h >= 0)) throw new Error(`place: "${id}" needs w, h as finite numbers >= 0`);
      let box;
      if (!side.length) {
        if (!(Number.isFinite(s.x) && Number.isFinite(s.y))) throw new Error(`place: "${id}" needs x and y, or one of ${PLACE_SIDES.join(", ")}: otherId`);
        box = { x: s.x, y: s.y, w, h };
      } else {
        if (side.length > 1) throw new Error(`place: "${id}" names ${side.join(" and ")}; use one side`);
        const align = s.align ?? "start", gap = s.gap ?? 0;
        if (!PLACE_ALIGN.includes(align)) throw new Error(`place: unknown align "${align}"${didYouMean(align, PLACE_ALIGN)}`);
        const a = resolve(s[side[0]], [...chain, id]);
        const across = (pos, len, size) => (align === "start" ? pos : align === "center" ? pos + (len - size) / 2 : pos + len - size);
        box = side[0] === "below" ? { x: across(a.x, a.w, w), y: a.y + a.h + gap }
          : side[0] === "above" ? { x: across(a.x, a.w, w), y: a.y - gap - h }
          : side[0] === "right" ? { x: a.x + a.w + gap, y: across(a.y, a.h, h) } : { x: a.x - gap - w, y: across(a.y, a.h, h) };
        box = { x: r2(box.x), y: r2(box.y), w, h };
      }
      done.set(id, box);
      return box;
    };
    return Object.fromEntries(ids.map((id) => [id, resolve(id, [])]));
  }

  // The grid level for an on-screen zoom (readable-grid-under-zoom; idea seen in Graphite's graph view): a grid of
  // `base` px cells at scale 1 doubles its cell while the cell on screen is under `min` px, so zooming out never
  // turns it to mush. Returns { m, cells (world cells per drawn cell, 2^m), screen (px, >= min), fine (opacity of the
  // half-size lines: 0 at level 0, 1 just before a level drops them) }. Pure.
  function gridLevel(scale, { base = 48, min = 24 } = {}) {
    if (!(Number.isFinite(scale) && scale > 0)) throw new Error(`grid: scale must be a number > 0 (got ${scale})`);
    if (!(base > 0 && min > 0)) throw new Error(`grid: base and min must be > 0 (got ${base}, ${min})`);
    let m = 0, s = base * scale;
    while (s < min && m < 60) { s *= 2; m++; }
    return { m, cells: 2 ** m, screen: s, fine: m ? Math.min(1, Math.max(0, s / min - 1)) : 0 };
  }

  // Boxes that meet (glyph-boxes-fill-gaps; idea seen in Graphite's text hit boxes): boxes on one line (centres
  // within half the shorter height) are widened so neighbours touch, each gap split evenly, when the gap is at most
  // maxGap px. Overlaps and boxes on other lines are left alone. Returns new boxes in the input order. Pure.
  function meetBoxes(boxes, { maxGap = 32 } = {}) {
    if (!Array.isArray(boxes)) throw new Error("meetBoxes: expected a list of {x, y, w, h}");
    const B = boxes.map((b, i) => {
      if (!b || ![b.x, b.y, b.w, b.h].every(Number.isFinite)) throw new Error(`meetBoxes: box ${i} is not {x, y, w, h} of finite numbers`);
      return { x: b.x, y: b.y, w: b.w, h: b.h, i };
    });
    const order = [...B].sort((a, b) => a.y + a.h / 2 - (b.y + b.h / 2) || a.x - b.x || a.i - b.i), lines = [];
    for (const b of order) {
      const L = lines.find((l) => Math.abs(l[0].y + l[0].h / 2 - (b.y + b.h / 2)) <= Math.min(l[0].h, b.h) / 2);
      if (L) L.push(b); else lines.push([b]);
    }
    for (const L of lines) {
      L.sort((a, b) => a.x - b.x || a.i - b.i);
      for (let j = 0; j + 1 < L.length; j++) {
        const a = L[j], b = L[j + 1], g = b.x - (a.x + a.w);
        if (g > 0 && g <= maxGap) { a.w += g / 2; b.x -= g / 2; b.w += g / 2; }
      }
    }
    return B.map(({ x, y, w, h }) => ({ x: r2(x), y: r2(y), w: r2(w), h: r2(h) }));
  }

  // The ready gate (no-render-with-unresolved-resources): what is still missing, as failure lines with a fix hint.
  // state = { fontsTimedOut, fonts: [{family, status}] (the document's @font-face list), used: [family] (first family
  // of each text element), images: [{src, ok}], libs: [{name, global, present}] }. A used family that is declared
  // but never "loaded" fails; generic and system families (not declared) are not judged. Pure.
  function readyVerdict({ fontsTimedOut = false, fonts = [], used = [], images = [], libs = [] } = {}) {
    const out = [];
    if (fontsTimedOut) out.push("fonts: document.fonts never became ready: check every @font-face url (fonts.py check)");
    const declared = new Map();
    for (const f of fonts) { const fam = String(f.family).replace(/["']/g, ""); declared.set(fam, [...(declared.get(fam) || []), f.status]); }
    for (const fam of [...new Set(used)].sort())
      if (declared.has(fam) && !declared.get(fam).includes("loaded"))
        out.push(`font '${fam}' is declared but never loaded: the text would render in a fallback (check the woff2 path, fonts.json and fonts.py check)`);
    for (const im of images) if (!im.ok) out.push(`image ${im.src} did not load or decode: check the path and the file`);
    for (const l of libs) if (!l.present) out.push(`lib '${l.name}' is listed but window.${l.global} is missing: check the project's libs.json and libs.py`);
    return out;
  }
  // Browser side of the gate: gathers the state for readyVerdict once fonts, images and libraries have settled (or
  // `timeout` ms passed; a load-time wait, never animation time) and resolves to { ok, failures }. With `strict`
  // (default) a failure rejects with every line, so a build that awaits it stops loudly. libs: names from libs.json.
  const LIB_GLOBALS = { d3: "d3", roughjs: "rough", gsap: "gsap" };
  async function ready(root, { libs = [], timeout = 8000, strict = true, doc = typeof document !== "undefined" ? document : null,
                               win = typeof window !== "undefined" ? window : {} } = {}) {
    if (!doc || !root) throw new Error("ready: needs a document and a scene root");
    const within = (p) => new Promise((res) => { let done = false;
      const tm = setTimeout(() => { if (!done) { done = true; res("timeout"); } }, timeout);
      Promise.resolve(p).then(() => { if (!done) { done = true; clearTimeout(tm); res("ok"); } },
        () => { if (!done) { done = true; clearTimeout(tm); res("error"); } }); });
    const fontsState = doc.fonts ? await within(doc.fonts.ready) : "ok";
    const fonts = doc.fonts ? [...doc.fonts].map((f) => ({ family: f.family, status: f.status })) : [];
    const used = [];
    for (const e of root.querySelectorAll("*")) {
      if (![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
      const getCS = win.getComputedStyle || (typeof getComputedStyle !== "undefined" ? getComputedStyle : null);
      if (getCS) used.push(getCS(e).fontFamily.split(",")[0].trim().replace(/["']/g, ""));
    }
    const imgs = [...root.querySelectorAll("img")];
    const images = await Promise.all(imgs.map(async (im) => ({ src: im.getAttribute("src") || "(no src)",
      ok: (await within(im.decode ? im.decode() : Promise.resolve())) === "ok" })));
    const libState = libs.map((name) => {
      const global = LIB_GLOBALS[name];
      if (!global) throw new Error(`ready: unknown lib "${name}"${didYouMean(name, Object.keys(LIB_GLOBALS))}`);
      return { name, global, present: typeof win[global] !== "undefined" };
    });
    const failures = readyVerdict({ fontsTimedOut: fontsState !== "ok", fonts, used, images, libs: libState });
    if (failures.length && strict) throw new Error(`ready: ${root.id || "scene"} has unresolved resources:\n` + failures.join("\n"));
    return { ok: !failures.length, failures };
  }

  /* ---------- curves, paths, morphs and gradients (ideas seen in Graphite, MIT/Apache-2.0; our own code) ---------- */
  // A value curve through control points (natural-spline-value-curve): points = [[x, y], …] in any order; sorted by
  // x, and of points sharing an x (within 1e-9) the one given later stands (so the system can't go singular). A
  // natural cubic spline (second derivative 0 at both ends), solved once; outside the points it holds the end values
  // flat. Passes through every point exactly; it may swing past them between points (use Desk.keys when it must
  // not). Returns f(x) with f.start, f.end (x range) and f.from, f.to (end values), like Desk.keys. Pure.
  // Idea seen in Graphite (MIT/Apache-2.0). The tridiagonal (Thomas) solve is the textbook one.
  function curveThrough(points) {
    if (!Array.isArray(points)) throw new Error("curveThrough: expected a list of [x, y] points");
    const byX = [];
    points.forEach((p, i) => {
      const x = +(p && p[0]), y = +(p && p[1]);
      if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error(`curveThrough: point ${i} is not a pair of finite numbers (got ${JSON.stringify(p)})`);
      const k = byX.findIndex((q) => Math.abs(q[0] - x) <= 1e-9);
      if (k >= 0) byX.splice(k, 1);  // a later point at the same x replaces the earlier one
      byX.push([x, y]);
    });
    const P = byX.sort((a, b) => a[0] - b[0]), n = P.length;
    if (n < 2) throw new Error(`curveThrough: need at least 2 points with different x (got ${n})`);
    // second derivatives M (natural: M[0] = M[n-1] = 0); interior rows h[i-1] M[i-1] + 2 (h[i-1] + h[i]) M[i] + h[i] M[i+1] = r[i]
    const h = [], M = new Array(n).fill(0);
    for (let i = 0; i < n - 1; i++) h.push(P[i + 1][0] - P[i][0]);
    if (n > 2) {
      const m = n - 2, c = new Array(m), r = new Array(m);
      for (let k = 0; k < m; k++) {
        const i = k + 1, diag = 2 * (h[i - 1] + h[i]);
        const rhs = 6 * ((P[i + 1][1] - P[i][1]) / h[i] - (P[i][1] - P[i - 1][1]) / h[i - 1]);
        const lower = k ? h[i - 1] : 0, den = diag - lower * (k ? c[k - 1] : 0);
        c[k] = h[i] / den;
        r[k] = (rhs - lower * (k ? r[k - 1] : 0)) / den;
      }
      for (let k = m - 1; k >= 0; k--) M[k + 1] = r[k] - (k < m - 1 ? c[k] * M[k + 2] : 0);
    }
    const f = (x) => {
      if (!(x > P[0][0])) return P[0][1];  // NaN holds the start too
      if (x >= P[n - 1][0]) return P[n - 1][1];
      let i = 0;
      while (x > P[i + 1][0]) i++;
      const a = P[i + 1][0] - x, b = x - P[i][0], hi = h[i];
      return (M[i] * a * a * a + M[i + 1] * b * b * b) / (6 * hi) + (P[i][1] / hi - (M[i] * hi) / 6) * a + (P[i + 1][1] / hi - (M[i + 1] * hi) / 6) * b;
    };
    f.start = P[0][0]; f.end = P[n - 1][0]; f.from = P[0][1]; f.to = P[n - 1][1];
    return f;
  }

  // Ramer–Douglas–Peucker: drop points within `tol` px of the line through the kept neighbours (first and last stay).
  function simplifyPoints(pts, tol) {
    const keep = new Array(pts.length).fill(false);
    keep[0] = keep[pts.length - 1] = true;
    const walk = (a, b) => {
      const [ax, ay] = pts[a], [bx, by] = pts[b], dx = bx - ax, dy = by - ay, L = Math.hypot(dx, dy);
      let far = -1, worst = tol;
      for (let i = a + 1; i < b; i++) {
        const [px, py] = pts[i];
        const dist = L ? Math.abs(dy * (px - ax) - dx * (py - ay)) / L : Math.hypot(px - ax, py - ay);
        if (dist > worst) { worst = dist; far = i; }
      }
      if (far >= 0) { keep[far] = true; walk(a, far); walk(far, b); }
    };
    walk(0, pts.length - 1);
    return pts.filter((_, i) => keep[i]);
  }
  // Monotone (Fritsch–Carlson) slopes of values v over increasing s, with secant slopes at the ends (Desk.keys holds
  // its ends flat instead; a drawn line should leave its end point in the direction of its data).
  function fcSlopes(s, v) {
    const n = s.length, d = [], m = new Array(n).fill(0);
    for (let i = 0; i < n - 1; i++) d.push((v[i + 1] - v[i]) / (s[i + 1] - s[i]));
    m[0] = d[0]; m[n - 1] = d[n - 2];
    for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
    for (let i = 0; i < n - 1; i++) {
      if (d[i] === 0) { m[i] = 0; m[i + 1] = 0; continue; }
      const a = m[i] / d[i], b = m[i + 1] / d[i], q = a * a + b * b;
      if (q > 9) { const k = 3 / Math.sqrt(q); m[i] = k * a * d[i]; m[i + 1] = k * b * d[i]; }
    }
    return m;
  }

  // ---------- path data → cubic segments (for morphs) ----------
  // parsePath(d) → [{ start: [x, y], segs: [[c1, c2, p], …], closed }]: every command (M L H V C S Q T A Z, absolute
  // or relative) becomes cubic segments. A line keeps its handles on its anchors (no false curvature; idea seen in
  // Graphite), a quadratic is raised by the 2/3 rule, an arc is cut into pieces of at most 90° (SVG's endpoint-to-
  // centre conversion, then the standard 4/3·tan(θ/4) handle). Z adds a closing line when the pen is not home. Pure.
  const PATH_ARGS = { M: 2, L: 2, H: 1, V: 1, C: 6, S: 4, Q: 4, T: 2, A: 7, Z: 0 };
  function parsePath(d) {
    if (typeof d !== "string" || !d.trim()) throw new Error("morph: a shape must be SVG path data (a non-empty string)");
    const toks = d.match(/[a-zA-Z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/g) || [];
    const subs = [];
    let i = 0, cmd = null, cur = [0, 0], sub = null, prevC = null, prevQ = null;
    const lerp = (a, b, k) => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k];
    const seg = (c1, c2, p) => {
      if (!sub) throw new Error(`morph: path data must start with M (got "${d.slice(0, 24)}")`);
      sub.segs.push([c1, c2, p]); cur = p;
    };
    const line = (p) => seg(cur, p, p);
    while (i < toks.length) {
      if (/[a-zA-Z]/.test(toks[i])) {
        cmd = toks[i++];
        if (!(cmd.toUpperCase() in PATH_ARGS)) throw new Error(`morph: unknown path command "${cmd}"${didYouMean(cmd.toUpperCase(), Object.keys(PATH_ARGS))}`);
      } else if (cmd === null) throw new Error(`morph: path data must start with a command (got "${toks[i]}")`);
      const U = cmd.toUpperCase(), rel = cmd !== U, n = PATH_ARGS[U];
      const a = toks.slice(i, i + n).map(Number);
      if (a.length < n || a.some((v) => !Number.isFinite(v))) throw new Error(`morph: "${cmd}" needs ${n} numbers in "${d.slice(0, 40)}"`);
      i += n;
      const pt = (x, y) => (rel ? [cur[0] + x, cur[1] + y] : [x, y]);
      let nextC = null, nextQ = null;
      if (U === "M") {
        const p = pt(a[0], a[1]);
        sub = { start: p, segs: [], closed: false }; subs.push(sub); cur = p;
        cmd = rel ? "l" : "L";  // further pairs after M are lines
      } else if (U === "L") line(pt(a[0], a[1]));
      else if (U === "H") line([rel ? cur[0] + a[0] : a[0], cur[1]]);
      else if (U === "V") line([cur[0], rel ? cur[1] + a[0] : a[0]]);
      else if (U === "C") { const c2 = pt(a[2], a[3]); seg(pt(a[0], a[1]), c2, pt(a[4], a[5])); nextC = c2; }
      else if (U === "S") {
        const c1 = prevC ? [2 * cur[0] - prevC[0], 2 * cur[1] - prevC[1]] : cur, c2 = pt(a[0], a[1]);
        seg(c1, c2, pt(a[2], a[3])); nextC = c2;
      } else if (U === "Q" || U === "T") {
        const q = U === "Q" ? pt(a[0], a[1]) : prevQ ? [2 * cur[0] - prevQ[0], 2 * cur[1] - prevQ[1]] : cur;
        const p = U === "Q" ? pt(a[2], a[3]) : pt(a[0], a[1]);
        seg(lerp(cur, q, 2 / 3), lerp(p, q, 2 / 3), p); nextQ = q;
      } else if (U === "A") arcTo(cur, a[0], a[1], a[2], a[3], a[4], pt(a[5], a[6])).forEach(([c1, c2, p]) => seg(c1, c2, p));
      else if (U === "Z") {
        if (!sub) throw new Error("morph: Z before any M");
        if (Math.hypot(cur[0] - sub.start[0], cur[1] - sub.start[1]) > 1e-9) line(sub.start);
        sub.closed = true; cur = sub.start;
        const home = sub.start;  // drawing on after Z starts a new subpath at the same point
        sub = { start: home, segs: [], closed: false }; subs.push(sub);
        if (i < toks.length && !/[a-zA-Z]/.test(toks[i])) throw new Error(`morph: numbers after Z in "${d.slice(0, 40)}"`);
      }
      prevC = nextC; prevQ = nextQ;
    }
    const out = subs.filter((s) => s.segs.length || !s.closed && subs.length === 1);
    if (!out.length) throw new Error(`morph: the path "${d.slice(0, 40)}" draws nothing`);
    return out.map((s) => (s.segs.length ? s : { ...s, segs: [[s.start, s.start, s.start]] }));
  }
  // An SVG arc as cubic pieces of at most 90° each (SVG 1.1 implementation notes, F.6.5–F.6.6). Zero radius = a line.
  function arcTo(p0, rx, ry, rotDeg, large, sweep, p1) {
    if (Math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 1e-12) return [];
    rx = Math.abs(rx); ry = Math.abs(ry);
    if (!rx || !ry) return [[p0, p1, p1]];
    const phi = (rotDeg * Math.PI) / 180, cos = Math.cos(phi), sin = Math.sin(phi);
    const dx = (p0[0] - p1[0]) / 2, dy = (p0[1] - p1[1]) / 2;
    const x1 = cos * dx + sin * dy, y1 = -sin * dx + cos * dy;
    const lam = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry);
    if (lam > 1) { const k = Math.sqrt(lam); rx *= k; ry *= k; }
    const num2 = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1, den = rx * rx * y1 * y1 + ry * ry * x1 * x1;
    const co = (large !== sweep ? 1 : -1) * Math.sqrt(Math.max(0, num2 / den));
    const cx1 = (co * rx * y1) / ry, cy1 = (-co * ry * x1) / rx;
    const cx = cos * cx1 - sin * cy1 + (p0[0] + p1[0]) / 2, cy = sin * cx1 + cos * cy1 + (p0[1] + p1[1]) / 2;
    const ang = (ux, uy, vx, vy) => Math.atan2(ux * vy - uy * vx, ux * vx + uy * vy);
    const t0 = ang(1, 0, (x1 - cx1) / rx, (y1 - cy1) / ry);
    let dt = ang((x1 - cx1) / rx, (y1 - cy1) / ry, (-x1 - cx1) / rx, (-y1 - cy1) / ry);
    if (!sweep && dt > 0) dt -= 2 * Math.PI;
    if (sweep && dt < 0) dt += 2 * Math.PI;
    const n = Math.max(1, Math.ceil(Math.abs(dt) / (Math.PI / 2) - 1e-9)), step = dt / n, k = (4 / 3) * Math.tan(step / 4);
    const at = (t) => [cx + rx * Math.cos(t) * cos - ry * Math.sin(t) * sin, cy + rx * Math.cos(t) * sin + ry * Math.sin(t) * cos];
    const dAt = (t) => [-rx * Math.sin(t) * cos - ry * Math.cos(t) * sin, -rx * Math.sin(t) * sin + ry * Math.cos(t) * cos];
    const out = [];
    for (let j = 0; j < n; j++) {
      const a = t0 + j * step, b = a + step, A = at(a), B = j === n - 1 ? p1 : at(b), dA = dAt(a), dB = dAt(b);
      out.push([[A[0] + k * dA[0], A[1] + k * dA[1]], [B[0] - k * dB[0], B[1] - k * dB[1]], B]);
    }
    return out;
  }
  // de Casteljau split of the cubic (p0, c1, c2, p3) at 0.5 → two segments [[c1, c2, p], [c1, c2, p]].
  function halve(p0, [c1, c2, p3]) {
    const m = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    const a = m(p0, c1), b = m(c1, c2), c = m(c2, p3), ab = m(a, b), bc = m(b, c), mid = m(ab, bc);
    return [[a, ab, mid], [bc, c, p3]];
  }
  const segLen = (p0, [c1, c2, p]) => Math.hypot(c1[0] - p0[0], c1[1] - p0[1]) + Math.hypot(c2[0] - c1[0], c2[1] - c1[1]) + Math.hypot(p[0] - c2[0], p[1] - c2[1]);
  // Split the longest segment (control-polygon length; first on a tie) at its middle until there are `n`. Graphite
  // splits the last one; splitting the longest spreads the new anchors where the outline has room.
  function splitTo(sub, n) {
    const segs = sub.segs.slice();
    while (segs.length < n) {
      let best = 0, bestL = -1;
      segs.forEach((s, j) => { const L = segLen(j ? segs[j - 1][2] : sub.start, s); if (L > bestL + 1e-9) { bestL = L; best = j; } });
      segs.splice(best, 1, ...halve(best ? segs[best - 1][2] : sub.start, segs[best]));
    }
    return { ...sub, segs };
  }
  const anchorsOf = (s) => [s.start, ...s.segs.map((g) => g[2])];
  // A closed outline may start anywhere on its ring: turn b's start to the anchor that makes the anchors travel least
  // (sum of squared distances; first on a tie), so a circle → square morph doesn't twist.
  function alignRing(a, b) {
    const n = b.segs.length, A = anchorsOf(a).slice(0, n);
    let best = 0, bestCost = Infinity;
    for (let k = 0; k < n; k++) {
      const B = anchorsOf(b);
      let cost = 0;
      for (let j = 0; j < n; j++) { const q = B[(j + k) % n]; cost += (A[j][0] - q[0]) ** 2 + (A[j][1] - q[1]) ** 2; }
      if (cost < bestCost - 1e-9) { bestCost = cost; best = k; }
    }
    if (!best) return b;
    return { ...b, start: b.segs[best - 1][2], segs: [...b.segs.slice(best), ...b.segs.slice(0, best)] };
  }
  function cubicD(subs) {
    const f = num, P = (p) => `${f(p[0])} ${f(p[1])}`;
    return subs.map((s) => `M${P(s.start)}` + s.segs.map(([c1, c2, p]) => `C${P(c1)} ${P(c2)} ${P(p)}`).join("") + (s.closed ? "Z" : "")).join("");
  }

  // Two outlines made morphable (morph-point-count-matching): both become cubic segments (parsePath), subpaths are
  // paired in order (a missing one grows from the other's last point), each pair is split until its segment counts
  // agree, and a closed pair is turned so its anchors travel least. Returns f(p) → path data: p <= 0 gives `a` and
  // p >= 1 gives `b` exactly as written; in between, every point is interpolated. f.from / f.to are the matched
  // cubic forms (same shapes as a and b), f.counts the segments per subpath, f.travel the summed anchor travel in px.
  // Idea seen in Graphite (MIT/Apache-2.0). Pure.
  function morphPath(a, b) {
    const A = parsePath(a), B = parsePath(b);
    const dot = (subs) => { const last = subs[subs.length - 1], p = last.segs[last.segs.length - 1][2];
      return { start: p, segs: [[p, p, p]], closed: false }; };
    while (A.length < B.length) A.push(dot(A));
    while (B.length < A.length) B.push(dot(B));
    const PA = [], PB = [];
    A.forEach((sa, j) => {
      const sb = B[j], n = Math.max(sa.segs.length, sb.segs.length);
      let ma = splitTo(sa, n), mb = splitTo(sb, n);
      if (ma.closed && mb.closed) mb = alignRing(ma, mb);
      const closed = ma.closed && mb.closed;
      PA.push({ ...ma, closed }); PB.push({ ...mb, closed });
    });
    const lerp = (p, q, k) => [p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k];
    let travel = 0;
    PA.forEach((s, j) => anchorsOf(s).forEach((p, k) => { const q = anchorsOf(PB[j])[k]; travel += Math.hypot(q[0] - p[0], q[1] - p[1]); }));
    const f = (p) => {
      if (typeof p !== "number" || Number.isNaN(p)) throw new Error(`morph: p must be a number 0–1 (got ${p})`);
      if (p <= 0) return a;
      if (p >= 1) return b;
      return cubicD(PA.map((s, j) => { const t = PB[j];
        return { start: lerp(s.start, t.start, p), closed: s.closed,
          segs: s.segs.map((g, k) => g.map((pt, m) => lerp(pt, t.segs[k][m], p))) }; }));
    };
    f.from = cubicD(PA); f.to = cubicD(PB); f.counts = PA.map((s) => s.segs.length); f.travel = +travel.toFixed(2);
    return f;
  }
  // Several outlines in a row (morph-constant-speed-distribution): f(p) over the whole chain. distribute "time" gives
  // every leg the same share of p; "distance" gives each leg a share in proportion to how far its anchors travel, so
  // the outline changes at an even speed (all legs still → equal shares). f.legs = [[p0, p1], …] per leg. Pure.
  const DISTRIBUTE = ["time", "distance"];
  function morphChain(shapes, { distribute = "time" } = {}) {
    if (!DISTRIBUTE.includes(distribute)) throw new Error(`morph: unknown distribute "${distribute}"${didYouMean(distribute, DISTRIBUTE)}; one of ${DISTRIBUTE.join(", ")}`);
    if (!Array.isArray(shapes) || shapes.length < 2) throw new Error("morph: give at least 2 shapes (path data strings)");
    const legs = shapes.slice(1).map((s, i) => morphPath(shapes[i], s));
    let w = legs.map((g) => (distribute === "distance" ? g.travel : 1));
    const sum = w.reduce((x, y) => x + y, 0);
    if (!(sum > 0)) { w = legs.map(() => 1); }
    const tot = w.reduce((x, y) => x + y, 0);
    let acc = 0;
    const cuts = w.map((x) => { const p0 = acc / tot; acc += x; return [p0, acc / tot]; });
    cuts[cuts.length - 1][1] = 1;
    const f = (p) => {
      if (typeof p !== "number" || Number.isNaN(p)) throw new Error(`morph: p must be a number 0–1 (got ${p})`);
      if (p <= 0) return shapes[0];
      if (p >= 1) return shapes[shapes.length - 1];
      let i = 0;
      while (i < cuts.length - 1 && p >= cuts[i][1]) i++;
      const [p0, p1] = cuts[i];
      return legs[i](p1 > p0 ? (p - p0) / (p1 - p0) : 1);
    };
    f.legs = cuts.map(([p0, p1]) => [+p0.toFixed(6), +p1.toFixed(6)]);
    return f;
  }

  // Gradient stops for an OKLab ramp (gradient-bake-adaptive-stops): an SVG gradient blends its stops in gamma sRGB,
  // so a two-stop red → blue goes muddy where Desk.mixOklab does not. Between each pair of colours (evenly spaced
  // along 0–1) the interval is halved while the straight sRGB blend of its ends strays more than `tol` 8-bit levels
  // (any channel, alpha counted × 255) from the OKLab mix at its quarter, half or three-quarter point (a steep part
  // can peak off-centre), at most `depth` halvings deep. Returns [{offset, color}], ends exact. For CSS use
  // linear-gradient(in oklab, …) instead. Idea seen in Graphite (MIT/Apache-2.0). Pure.
  function oklabStops(colors, { tol = 2, depth = 8 } = {}) {
    if (!Array.isArray(colors) || colors.length < 2) throw new Error("oklabStops: give at least 2 colours");
    if (!(Number.isFinite(tol) && tol > 0)) throw new Error(`oklabStops: tol must be a number of 8-bit levels > 0 (got ${tol})`);
    if (!(Number.isInteger(depth) && depth >= 0 && depth <= 20)) throw new Error(`oklabStops: depth must be a whole number 0–20 (got ${depth})`);
    colors.forEach((c) => parseColor(c));
    const lv = (c) => { const q = parseColor(c); return [q[0], q[1], q[2], q[3] * 255]; };
    const out = [{ offset: 0, color: mixOklab(colors[0], colors[0], 0) }];
    const span = 1 / (colors.length - 1);
    colors.slice(1).forEach((cb, j) => {
      const ca = colors[j], at = (u) => mixOklab(ca, cb, u);
      const walk = (u0, c0, u1, c1, lvl) => {
        const L0 = lv(c0), L1 = lv(c1);
        const worst = Math.max(...[0.25, 0.5, 0.75].map((q) => { const T = lv(at(u0 + (u1 - u0) * q));
          return Math.max(...T.map((v, k) => Math.abs(v - (L0[k] + (L1[k] - L0[k]) * q)))); }));
        if (worst > tol && lvl < depth) {
          const um = (u0 + u1) / 2, cm = at(um);
          walk(u0, c0, um, cm, lvl + 1); walk(um, cm, u1, c1, lvl + 1);
        } else out.push({ offset: +((j + u1) * span).toFixed(6), color: c1 });
      };
      walk(0, at(0), 1, at(1), 0);
    });
    return out;
  }

  // The direction of travel at arc length L on a path (zero-tangent-at-path-ends): the chord over ±h px around L.
  // Where that chord is (almost) zero — a handle on its anchor at an end, a zero-length piece, a path shorter than h —
  // the window widens step by step until it finds a direction, so an auto-rotated marker never snaps to 0° on the
  // first or last frame. A path with no direction anywhere gives `fallback`. pointAt(len) → {x, y}. Returns degrees.
  // Idea seen in Graphite (MIT/Apache-2.0). Pure given pointAt.
  function tangentAt(pointAt, L, total, { h = 0.5, fallback = 0 } = {}) {
    for (let w = h; ; w *= 2) {
      const Q = pointAt(Math.min(total, L + w)), R = pointAt(Math.max(0, L - w));
      const dx = Q.x - R.x, dy = Q.y - R.y;
      if (Math.hypot(dx, dy) > 1e-3) return (Math.atan2(dy, dx) * 180) / Math.PI;
      if (w >= total) return fallback;
    }
  }

  // Scene debugging that may stay in code (log-levels-with-commit-rules): Desk.trace(tag, ...values) prints one
  // "[dk] tag: …" line with console.debug only while Desk.trace.on is true (off by default, never shipped on), and
  // returns the line (or null). Temporary console.log prints are what the audit flags; trace is the kept kind.
  function trace(tag, ...vals) {
    if (!trace.on) return null;
    const line = `[dk] ${tag}: ` + vals.map((v) => (typeof v === "string" ? v : JSON.stringify(v))).join(" ");
    if (typeof console !== "undefined") console.debug(line);
    return line;
  }
  trace.on = false;

  // One table for every D.* helper (one-signature-many-outputs; idea seen in Graphite's node macro, MIT/Apache-2.0): a one-line doc and each parameter's unit ("s", "px", "×", "°", "0–1", … ; "" = not a number), plus
  // `ranges` where the helper itself enforces them (Desk.checkRange or a throw), so generated docs and tests read
  // one place. tests/test_kit_coverage.py fails when a helper has no entry or its parameters drift from the code.
  const META = {
    add: { doc: "Add an overlay element (stage or root layer).", params: { html: "", css: "", cls: "", layer: "", visible: "" } },
    allowOverlap: { doc: "Mark deliberate layering for `hyperframes check` (no motion).", params: { els: "" } },
    alongPath: { doc: "A marker travels a path, turning with it, with a trail.", params: { t: "s", target: "", path: "", d: "s", ease: "", rotate: "", angle: "°", trail: "", rail: "", color: "", sw: "px", from: "0–1", to: "0–1", smooth: "" } },
    ambient: { doc: "A slow breathing scale on the drift layer for the whole scene.", params: { dur: "s", amount: "×" } },
    block: { doc: "The nearest card-like ancestor of a text match, or `levels` up.", params: { text: "", screen: "", levels: "count", nth: "index" } },
    box: { doc: "A screen-map box {x, y, w, h} for a label (or a literal box).", params: { text: "", screen: "", nth: "index" } },
    burst: { doc: "Rays or dots fly out from a point and fade.", params: { t: "s", at: "", count: "count", r0: "px", r1: "px", kind: "", len: "px", size: "px", color: "", sw: "px", d: "s", degree: "°", rotate: "°", jitter: "0–1", seed: "integer", screen: "" }, ranges: { jitter: { soft: null, hard: [0, 1] }, count: { soft: null, hard: [1, null] } } },
    callout: { doc: "A hand-drawn ring, a connector and a label chip for a target.", params: { t: "s", box: "", label: "", side: "", color: "", seed: "integer", d: "s", screen: "", gap: "px", width: "px", height: "px", sw: "px" } },
    cam: { doc: "Move the camera to a point and zoom.", params: { t: "s", x: "px", y: "px", k: "×", d: "s", ease: "" } },
    camOn: { doc: "Move the camera onto a box's centre.", params: { t: "s", box: "", k: "×" } },
    camSet: { doc: "Cut the camera to a point and zoom, with no move.", params: { t: "s", x: "px", y: "px", k: "×" } },
    center: { doc: "A box's centre.", params: { b: "" } },
    chapterCard: { doc: "The series' chapter card.", params: { dur: "s", kicker: "", title: "", overlay: "s" } },
    clearOverlays: { doc: "Fade every overlay drawn so far.", params: { t: "s", d: "s" } },
    click: { doc: "A cursor click: press, ring, and the target presses with it.", params: { t: "s", target: "" } },
    colorTo: { doc: "Change a colour property, blended in OKLab.", params: { t: "s", target: "", prop: "", from: "", to: "", d: "s", ease: "" } },
    count: { doc: "A number counts from one value to another.", params: { t: "s", target: "", from: "", to: "", d: "s", decimals: "digits", suffix: "", prefix: "", sep: "", ease: "", trim: "" } },
    cursorAt: { doc: "Place the cursor, shown or hidden, with no move.", params: { t: "s", x: "px", y: "px", show: "" } },
    cursorHide: { doc: "Fade the cursor out.", params: { t: "s", d: "s" } },
    cursorShow: { doc: "Fade the cursor in.", params: { t: "s", d: "s" } },
    drag: { doc: "Drag an element with the cursor from one box to another.", params: { t: "s", target: "", from: "", to: "", d: "s", lift: "×" } },
    drift: { doc: "A slow sub-pixel drift on a held element.", params: { t0: "s", t1: "s", target: "", px: "px", scale: "×" } },
    endCard: { doc: "The series' end card.", params: { dur: "s", next: "", lines: "", lineTimes: "", mark: "", sub: "", accentLast: "", hold: "s" } },
    exact: { doc: "The element whose whole text is exactly `text`.", params: { text: "", screen: "", nth: "index" } },
    expect: { doc: "A check the headless build runs at scene time t.", params: { t: "s", target: "", props: "", label: "" } },
    find: { doc: "The first element in a screen whose own text starts with `text`.", params: { text: "", screen: "", nth: "index" } },
    flood: { doc: "A shape grows past the frame, and back with `back`.", params: { t: "s", target: "", cover: "×", d: "s", back: "s" } },
    fly: { doc: "A copy lifts from one box and arcs into another, shrinking.", params: { t: "s", source: "", from: "", to: "", d: "s", endScale: "×", fade: "", screen: "" } },
    focusPull: { doc: "Blur and dim one layer while another sharpens.", params: { t: "s", from: "", to: "", blur: "px", dim: "0–1", d: "s" } },
    glow: { doc: "A glow ring in a colour role around a box.", params: { t: "s", box: "", d: "s", screen: "", radius: "px", color: "", hold: "s" } },
    grid: { doc: "A backdrop grid that stays readable through a zoom.", params: { t0: "s", t1: "s", zoom: "", base: "px", min: "px", cx: "px", cy: "px", color: "", ruler: "", unit: "", at: "px" }, ranges: { min: { soft: [8, 160], hard: [1, null] }, base: { soft: null, hard: [1, null] } } },
    hideAtStart: { doc: "Hide elements from t = 0 until a later arrival.", params: { els: "" } },
    hl: { doc: "Highlighter sweep behind words (a box, a phrase, or a list of boxes).", params: { t: "s", box: "", d: "s", pad: "px", hold: "s", screen: "", sub: "", nth: "index", join: "", maxGap: "px", drawn: "" } },
    init: { doc: "Set a start state at t = 0, so any seek starts from it.", params: { target: "", vars: "" } },
    inset: { doc: "Show part of another screen as an inset over the dimmed current one.", params: { t: "s", screen: "", box: "", under: "", dim: "0–1", d: "s", radius: "px" } },
    kenBurns: { doc: "Pan and zoom a still from one box to another.", params: { t0: "s", t1: "s", target: "", from: "", to: "", vw: "px", vh: "px", ease: "" } },
    keys: { doc: "Desk.keys: a monotone cubic through measured [t, v] keys.", params: { pts: "" } },
    keysEase: { doc: "Desk.keysEase: measured keys as a GSAP ease.", params: { pts: "" } },
    lift: { doc: "Lift an element with a soft shadow, and settle it again.", params: { t: "s", target: "", y: "px", d: "s", back: "s" } },
    lines: { doc: "One box per wrapped line of the phrase `sub` inside an element.", params: { text: "", sub: "", screen: "", nth: "index" } },
    logZoom: { doc: "Scale at a constant perceived speed.", params: { t: "s", target: "", from: "×", to: "×", d: "s" } },
    loop: { doc: "A seekable loop of numeric props.", params: { t: "s", target: "", fromVars: "", toVars: "", period: "s", iterations: "count", direction: "", ease: "", dur: "s" } },
    morph: { doc: "An SVG path morphs through several shapes, ending exactly on the last.", params: { t: "s", target: "", shapes: "", d: "s", ease: "", distribute: "", onUpdate: "" }, ranges: { d: { soft: [0.2, 6], hard: [0, null] } } },
    move: { doc: "Move the cursor on an eased arc.", params: { t: "s", x: "px", y: "px", d: "s" } },
    onTwos: { doc: "Play a nested timeline in held steps (on twos or threes).", params: { t0: "s", t1: "s", build: "", fps: "fps", every: "frames" }, ranges: { fps: { soft: [6, 60], hard: [1, 240] }, every: { soft: [1, 4], hard: [1, 24] } } },
    onlyFirstScreen: { doc: "Every screen after the first starts hidden.", params: {} },
    outline: { doc: "An outline that scales on around a box, with optional pulses.", params: { t: "s", box: "", color: "", pad: "px", pulses: "count", radius: "px", screen: "", hold: "s" } },
    pad: { doc: "A box grown on each side.", params: { b: "", px: "px", py: "px" } },
    parallax: { doc: "Layers slide at different speeds.", params: { t0: "s", t1: "s", layers: "", dx: "px", dy: "px" } },
    pulse: { doc: "Pulse an element's scale a few times.", params: { t: "s", target: "", scale: "×", times: "count", each: "s" } },
    redact: { doc: "Redaction bars that cover from the first frame, then wipe away.", params: { t: "s", where: "", d: "s", color: "", from: "", pad: "px", screen: "", join: "", maxGap: "px", each: "s" } },
    repeat: { doc: "n copies (radial, grid or points), each built with its index.", params: { t: "s", kind: "", n: "count", make: "", each: "s", d: "s", order: "", seed: "integer", orient: "", ease: "" } },
    reveal: { doc: "Fade and slide an element in.", params: { t: "s", target: "", x: "px", y: "px", d: "s", ease: "" } },
    rough: { doc: "A hand-drawn rough.js mark, seeded, drawn on by the timeline.", params: { t: "s", kind: "", where: "", seed: "integer", color: "", sw: "px", d: "s", roughness: "", bowing: "", pad: "px", screen: "", hold: "s", ease: "", drawn: "" } },
    screen: { doc: "The screen layer with this name.", params: { name: "" } },
    sfx: { doc: "Queue a sound cue at scene time t.", params: { name: "", t: "s", volume: "0–1" } },
    shape: { doc: "Draw a shape mark (circle, rect, check, arrow, …) over an area.", params: { t: "s", kind: "", where: "", color: "", sw: "px", d: "s", pad: "px", points: "count", radius: "px", screen: "", hold: "s", ease: "" } },
    sidebarIn: { doc: "Start pushed onto a sidebar item, pull back to the full screen.", params: { label: "", screen: "", d: "s", to: "" } },
    sidebarOut: { doc: "Cursor to a sidebar item, click, push the camera onto it.", params: { t: "s", label: "", screen: "", move: "s" } },
    spin: { doc: "A loading spinner turning.", params: { t0: "s", t1: "s", target: "", rps: "turns/s" } },
    spotlight: { doc: "Dim the frame except a soft ellipse that moves between areas.", params: { stops: "", dim: "0–1", feather: "0–1", d: "s", screen: "" } },
    springIn: { doc: "An entrance on a closed-form spring, as long as it takes to settle.", params: { t: "s", target: "", x: "px", y: "px", zeta: "ratio", omega: "Hz" } },
    stagger: { doc: "Elements rise and fade in one after another.", params: { t: "s", els: "", y: "px", each: "s", d: "s", x: "px", ease: "" } },
    stamp: { doc: "A chip lands like a stamp, with a ring rippling out.", params: { t: "s", target: "", box: "", screen: "" } },
    strike: { doc: "Strike through old text, dim it, and bring in the replacement.", params: { t: "s", where: "", replace: "", target: "", color: "", d: "s", sw: "px", dim: "0–1", screen: "" } },
    swap: { doc: "Crossfade between two screen layers.", params: { t: "s", from: "", to: "", d: "s", clear: "" } },
    swirl: { doc: "Seeded ambient particles drifting inside a box.", params: { t0: "s", t1: "s", where: "", count: "count", seed: "integer", size: "px", color: "", amp: "px", freq: "Hz", rise: "px/s", screen: "" } },
    textIn: { doc: "Split text in by word, line or character, with a preset and an order.", params: { t: "s", target: "", by: "", preset: "", order: "", each: "s", d: "s", dist: "px", wordPause: "s", seed: "integer", ease: "" } },
    tick: { doc: "A status dot turns a colour with a pop and a tick.", params: { t: "s", target: "", color: "", from: "", scale: "×", sfx: "" } },
    toast: { doc: "A toast pops in, holds and fades.", params: { t: "s", html: "", x: "px", y: "px", hold: "s" } },
    type: { doc: "Type text the viewer types, at a steady rate.", params: { t: "s", target: "", text: "", cps: "chars/s" } },
    union: { doc: "The smallest box holding all the boxes given.", params: {} },
    whip: { doc: "A fast whip from one screen layer to another.", params: { t: "s", from: "", to: "", dir: "", d: "s", clear: "" } },
    wipe: { doc: "Uncover an element with a clip mask from one side.", params: { t: "s", target: "", d: "s", from: "", steps: "count", ease: "" } },
  };

  window.Desk = { scene, keys, keysEase, textOrder, shapePath, burstRays, pathFromPoints, rng, nearest, parseColor, mixOklab,
    positionAt, checkProps, readProps, springAt, springSettle, springEase, springTrack, logZoom, swirlAt, formatCount,
    calloutLayout, checkRange, quantizeTime, paletteSpread, textOn, scatter, repeatLayout, place, gridLevel, meetBoxes,
    readyVerdict, ready, trace, curveThrough, morphPath, morphChain, oklabStops, tangentAt, version: "6" };
  window.Desk.meta = META;
})();
