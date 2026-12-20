// Shared helpers: DOM builder, API client, router, formatting, the recorder and live voice meters.

export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === 'html') el.innerHTML = v;            // only ever used with our own static markup
    else if (v === true) el.setAttribute(k, '');
    else el.setAttribute(k, v);
  }
  for (const c of kids.flat(Infinity)) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export const $ = (sel, root = document) => root.querySelector(sel);

export async function api(path, opts = {}) {
  const o = { method: opts.method || (opts.body !== undefined || opts.raw ? 'POST' : 'GET'), headers: {} };
  if (opts.raw) { o.body = opts.raw; o.headers['Content-Type'] = opts.type || 'application/octet-stream'; }
  else if (opts.body !== undefined) { o.body = JSON.stringify(opts.body); o.headers['Content-Type'] = 'application/json'; }
  Object.assign(o.headers, opts.headers || {});
  const r = await fetch('/api/' + path, o);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

let toastTimer;
export function toast(msg, kind = '') {
  let t = $('#toast');
  if (!t) { t = h('div', { id: 'toast', role: 'status', 'aria-live': 'polite' }); document.body.append(t); }
  t.textContent = msg;
  t.className = 'show ' + kind;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = ''), 3600);
}

// ---------------------------------------------------------------- router + polling

const routes = [];
let cleanup = [];
export function route(pattern, fn) { routes.push([new RegExp('^' + pattern + '$'), fn]); }
export function onLeave(fn) { cleanup.push(fn); }
export function every(ms, fn) { const id = setInterval(fn, ms); onLeave(() => clearInterval(id)); return id; }
export function go(hash) { if (location.hash === hash) render(); else location.hash = hash; }

export async function render() {
  cleanup.forEach((f) => { try { f(); } catch (e) { /* ignore */ } });
  cleanup = [];
  const path = location.hash.replace(/^#/, '') || '/';
  const main = $('#main');
  for (const [re, fn] of routes) {
    const m = path.match(re);
    if (m) {
      main.replaceChildren(h('div', { class: 'loading' }, 'Loading…'));
      try { await fn(main, ...m.slice(1)); } catch (e) { main.replaceChildren(h('div', { class: 'error-box' }, e.message)); console.error(e); }
      window.dispatchEvent(new CustomEvent('routed', { detail: path }));
      return;
    }
  }
  main.replaceChildren(h('p', {}, 'Not found.'));
}

// ---------------------------------------------------------------- formatting

export const fmtTime = (s) => `${Math.floor(Math.max(0, s) / 60)}:${String(Math.floor(Math.max(0, s) % 60)).padStart(2, '0')}`;
export const countWords = (t) => (t.match(/[A-Za-z0-9][A-Za-z0-9'’\-./]*/g) || []).length;
export const today = () => new Date().toISOString().slice(0, 10);
export function daysBetween(a, b) { return Math.round((Date.parse(b) - Date.parse(a)) / 86400000); }
export function prettyDate(iso) { return new Date(iso + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' }); }

export function levelDots(level, { weak = false, provisional = false } = {}) {
  return h('span', { class: 'dots', 'aria-label': `level ${level} of 4` },
    [1, 2, 3, 4].map((i) => h('span', { class: 'dot' + (i <= level ? (provisional ? ' prov' : weak ? ' on weak' : ' on') : '') })));
}

// ---------------------------------------------------------------- recorder + live meters

export async function getMic() {
  return navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
}

// Records `stream` and runs live meters on it. meters(cb) gets {db, pitch, silence, syllRate, pauses} ~20×/s.
export class Recorder {
  constructor(stream, onMeter) {
    this.stream = stream;
    this.onMeter = onMeter;
    const types = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'];
    this.type = types.find((t) => window.MediaRecorder && MediaRecorder.isTypeSupported(t)) || '';
    this.chunks = [];
  }
  start() {
    this.rec = new MediaRecorder(this.stream, this.type ? { mimeType: this.type } : undefined);
    this.rec.ondataavailable = (e) => e.data.size && this.chunks.push(e.data);
    this.rec.start(250);
    this.t0 = performance.now();
    this._meters();
  }
  elapsed() { return (performance.now() - this.t0) / 1000; }
  stop() {
    return new Promise((res) => {
      this.rec.onstop = () => res(new Blob(this.chunks, { type: this.rec.mimeType || 'audio/webm' }));
      this.rec.stop();
      cancelAnimationFrame(this.raf);
      this.ctx && this.ctx.close();
    });
  }
  _meters() {
    if (!this.onMeter) return;
    const ctx = (this.ctx = new AudioContext());
    const src = ctx.createMediaStreamSource(this.stream);
    const an = ctx.createAnalyser();
    an.fftSize = 2048;
    src.connect(an);
    const buf = new Float32Array(an.fftSize);
    let silentSince = null, pauses = 0, lastPeak = 0, peaks = [], env = 0, prevEnv = 0, rising = false, floor = -60;
    const pitches = [];
    const tick = () => {
      an.getFloatTimeDomainData(buf);
      let sum = 0;
      for (const v of buf) sum += v * v;
      const rms = Math.sqrt(sum / buf.length);
      const db = 20 * Math.log10(rms + 1e-9);
      floor = Math.min(floor * 0.999 + db * 0.001, db < floor ? db : floor + 0.02);
      const voiced = db > Math.max(floor + 12, -50);
      const now = performance.now() / 1000;
      if (!voiced) { if (silentSince == null) silentSince = now; }
      else { if (silentSince != null && now - silentSince >= 0.25) pauses++; silentSince = null; }
      // syllable nuclei: peaks of the smoothed loudness envelope
      prevEnv = env; env = env * 0.6 + db * 0.4;
      if (env > prevEnv) rising = true;
      else if (rising && voiced && env < prevEnv && now - lastPeak > 0.1) { peaks.push(now); lastPeak = now; rising = false; }
      peaks = peaks.filter((t) => now - t < 6);
      const pitch = voiced ? autoPitch(buf, ctx.sampleRate) : null;
      if (pitch) { pitches.push(12 * Math.log2(pitch / 100)); if (pitches.length > 120) pitches.shift(); }
      const mean = pitches.reduce((a, b) => a + b, 0) / (pitches.length || 1);
      const sd = Math.sqrt(pitches.reduce((a, b) => a + (b - mean) ** 2, 0) / (pitches.length || 1));
      this.onMeter({ db, voiced, pitch, pitchSd: pitches.length > 30 ? sd : null,
        silence: silentSince == null ? 0 : now - silentSince, pauses, syllRate: peaks.length / 6 });
      this.raf = requestAnimationFrame(tick);
    };
    tick();
  }
}

function autoPitch(buf, sr) {
  // plain autocorrelation over 70–400 Hz; good enough for a live meter
  const n = buf.length, minLag = Math.floor(sr / 400), maxLag = Math.floor(sr / 70);
  let best = 0, bestLag = 0;
  for (let lag = minLag; lag <= maxLag; lag++) {
    let c = 0;
    for (let i = 0; i < n - lag; i += 2) c += buf[i] * buf[i + lag];
    if (c > best) { best = c; bestLag = lag; }
  }
  let e = 0;
  for (let i = 0; i < n; i += 2) e += buf[i] * buf[i];
  return best / (e + 1e-9) > 0.3 && bestLag ? sr / bestLag : null;
}

// A small live level/waveform strip for the test runner.
export function levelBars(count = 48) {
  const bars = Array.from({ length: count }, () => h('span', { class: 'lb' }));
  const el = h('div', { class: 'levelbars', 'aria-hidden': 'true' }, bars);
  let i = 0;
  el.push = (db) => {
    const v = Math.max(0.06, Math.min(1, (db + 60) / 50));
    bars[i % count].style.height = `${Math.round(v * 100)}%`;
    bars.forEach((b, j) => b.classList.toggle('now', j === i % count));
    i++;
  };
  return el;
}
