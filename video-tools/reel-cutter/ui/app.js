/* Reel Cutter review page (one video). Plain JS, no build, no CDN.
 *
 * Mounted by the router in channel.js at #/reel/<video id>. All requests go to
 * /api/reels/<id>/… and /media/<id>/…; the server stays up while the agent works,
 * but the reconnect overlay still covers a restart.
 */
'use strict';

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
const ASPECT = { '9x16': [9, 16], '1x1': [1, 1], '4x5': [4, 5] };
const OUT_W = { '9x16': 1080, '1x1': 1080, '4x5': 1080 };   // framing.OUTPUT_SIZE widths
const COLORS = { pending: '#5aa9ff', approve: '#3ddc84', reject: '#6b3a3a', maybe: '#ffb547', added: '#c084fc' };

const S = {
  vid: null,          // the video whose reel page is mounted
  state: null,        // last /api/reels/<vid>/state
  cands: [],          // working copies of candidates (with local edits)
  sel: null,          // selected candidate id
  mode: 'full',       // playback mode
  screen: null,
  dirty: false,
  online: false,
  selWords: null,     // [i0, i1] indices into S.words for transcript selection
  words: [],
  dragging: null,
  lastPhase: null,
  logSeen: 0,
};

// ---------- utils ----------
const fmt = (t) => { t = Math.max(0, t || 0); const m = Math.floor(t / 60), s = Math.floor(t % 60); const h = Math.floor(m / 60); return h ? `${h}:${String(m % 60).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`; };
const fmt2 = (t) => `${fmt(t)}.${String(Math.floor(((t || 0) % 1) * 10))}`;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const debounce = (fn, ms) => { let h; return (...a) => { clearTimeout(h); h = setTimeout(() => fn(...a), ms); }; };
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

async function api(path, body) {
  const opts = body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
  const r = await fetch(path, opts);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}

function setConn(ok, label) {
  const c = $('#conn'); c.className = 'conn ' + (ok ? 'ok' : 'bad'); $('span', c).textContent = label;
  S.online = ok;
}
function showReconnect(title, msg) {
  const ov = $('#reconnect'); const was = ov.classList.contains('hidden'); ov.classList.remove('hidden');
  $('#reconnect-title').textContent = title || 'Server away…';
  $('#reconnect-msg').textContent = msg || 'This tab reconnects on its own.';
  if (was && window.Loaders) Loaders.mount($('#reconnect-loader'), 'reconnect', { copy: title || 'Server away…', sub: msg || 'this tab reconnects on its own' });
}
function hideReconnect() { const ov = $('#reconnect'); if (!ov.classList.contains('hidden')) { ov.classList.add('hidden'); if (window.Loaders) Loaders.unmount($('#reconnect-loader')); } }

/* the shell's header: breadcrumbs (`[[label, href?], …]`, or `{sub}` for a grey suffix) and the page's action buttons */
function setCrumbs(parts) {
  const el = $('#crumbs'); if (!el) return;
  el.innerHTML = (parts || []).filter(Boolean).map((p, i) => p.sub != null ? `<span class="sub">${esc(p.sub)}</span>` : `${i ? '<span class="sep">/</span>' : ''}${p[1] ? `<a href="${esc(p[1])}">${esc(p[0])}</a>` : `<span class="cur">${esc(p[0])}</span>`}`).join('');
}
function setTopActions(html) { const el = $('#top-actions'); if (el) el.innerHTML = html || ''; }

function mount(tplId) {
  const tpl = $('#' + tplId);
  $('#screen').replaceChildren(tpl.content.cloneNode(true));
  S.screen = tplId;
}
const RA = (path) => `/api/reels/${S.vid}${path}`;
const MEDIA = (path) => `/media/${S.vid}${path}`;

// ---------- boot + polling (driven by the router) ----------
let reelTimer = null;
function startReel(vid) {
  if (S.vid === vid && reelTimer) return;
  stopReel();
  S.vid = vid; S.screen = null; S.state = null; S.lastPhase = null; S.cands = []; S.sel = null;
  reelTimer = setInterval(refresh, 2500);
  refresh();
}
function stopReel() {
  if (reelTimer) clearInterval(reelTimer); reelTimer = null;
  if (progressTimer) clearInterval(progressTimer); progressTimer = null;
  if (video) { try { video.pause(); } catch {} }
  if (window.Loaders) Loaders.unmount($('#progress-loader'));
  S.vid = null; S.screen = null; S.scene = null; S.selfcheck = null; S.scFor = null;
}
window.reelPage = { start: startReel, stop: stopReel };

async function refresh() {
  if (!S.vid) return;
  let st;
  try {
    st = await api(RA('/state'));
    if (!S.online) { setConn(true, 'connected'); hideReconnect(); }
  } catch (e) {
    if (S.online || S.lastPhase === null) { setConn(false, 'server away'); showReconnect(); }
    return;
  }
  S.state = st;
  const scKey = S.vid + ':' + (st.selfcheck?.saved_at || 'none');
  if (st.selfcheck && S.scFor !== scKey) {   // the agent's self-check: fetch again when a new round is saved
    S.scFor = scKey;
    api(RA('/selfcheck')).then((j) => { S.selfcheck = j; if (S.screen === 'tpl-review' && sel()) renderCard(); }).catch(() => {});
  }
  const t = (st.video && st.video.title) || (st.video_row && st.video_row.title) || S.vid;
  setCrumbs([['Library', '#/library'], [t, '#/video/' + S.vid], { sub: 'reels' }]);
  setTopActions(topActions(st)); const wb = $('#warn-badge'); if (wb) wb.onclick = toggleWarnPop;
  if (st.running === 'export') {   // the latest progress line, for the export button's status
    try { const pr = await api(RA('/progress?since=0')); const ln = (pr.log || []).slice(-1)[0]; S.lastLog = ln ? (ln.msg || ln.message || ln[1] || '') : ''; } catch { /* next poll */ }
    const el = $('#c-export'); if (el && el.nextElementSibling) el.nextElementSibling.textContent = S.lastLog || '';
  }
  const exKey = JSON.stringify([st.running === 'export', st.export?.package, st.error]);   // export progress → the card
  if (S.exKey !== exKey) { S.exKey = exKey; if (S.screen === 'tpl-review' && sel()) renderCard(); }
  route(st);
}

function route(st) {
  const phase = st.phase;
  const running = st.running;
  if (running === 'ingest' || (phase === 'ingesting')) return showProgress('ingest', { live: true, copy: 'Getting the video ready on this computer…', sub: 'download → 720p proxy → shot boundaries → transcript · then your agent picks candidates' });
  if (phase === 'new' && !st.workspace) return showNew(st);
  if (phase === 'new' && st.workspace) return showNew(st, st.error);
  if (phase === 'ingested') return showProgress('choose', { copy: 'Choosing candidates…', sub: `reading the transcript for ${st.inputs?.count || 'a few'} moments that stand alone · this page updates itself` });
  if (phase === 'planned' || phase === 'approved' && !running) {
    if (S.screen !== 'tpl-review') showReview(st);
    return;
  }
  if (phase === 'rendering' || running === 'render') return showProgress('render', { live: true, n: (st.candidates?.candidates || []).filter((c) => c.status === 'approve').length || 3, copy: 'Cutting the clips on this computer…', sub: 'crop tracked · captions burned in · audio normalised' });
  if (phase === 'done') return showDone(st);
}

// ---------- new run ----------
function showNew(st, error) {
  if (S.screen === 'tpl-new') { if (error) $('#new-note').textContent = 'Last attempt failed: ' + error; return; }
  mount('tpl-new');
  const note = $('#new-note');
  const url = st.video_row?.url || '';
  const inp = $('#new-form input[name=url]'); if (url) { inp.value = url; inp.readOnly = true; }
  if (st.video_row?.title) $('#new-form h1').textContent = 'Cut reels';
  note.textContent = (st.scribe ? 'Caption-grade transcription is on for approved clips.' : 'YouTube captions are used for timing.') + (error ? ' · Last attempt failed: ' + error : '');
  $('#new-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    const body = Object.fromEntries(f.entries());
    if (S.vid) body.video_id = S.vid;
    try {
      const r = await api('/api/start', body); S.logSeen = 0;
      if (r.video_id && r.video_id !== S.vid) { location.hash = '#/reel/' + r.video_id; return; }
      showProgress('ingest', { live: true, copy: 'Getting the video ready on this computer…', sub: 'download → proxy → shots → transcript' });
    } catch (err) { note.textContent = 'Could not start: ' + err.message; }
  });
}

// ---------- progress ----------
let progressTimer = null;
function showProgress(scene, opts = {}) {
  if (S.screen !== 'tpl-progress') { mount('tpl-progress'); S.logSeen = 0; $('#progress-log').textContent = ''; S.scene = null; S.renderDone = new Set(); S.renderCur = null; }
  if (opts.n) S.renderN = opts.n;
  const ld = $('#progress-loader');
  if (S.scene !== scene) { Loaders.mount(ld, scene, opts); S.scene = scene; } else Loaders.update(ld, scene === 'render' ? renderProgress() : opts);
  if (!progressTimer) progressTimer = setInterval(pollProgress, 1200);
  pollProgress();
}
// Render progress from the render log (replayed from 0 on mount). render.py writes, per clip:
// "c05: 1 range(s) …" → "c05: burning captions · encoding with videotoolbox" (one pass) → "c05: N caption cues burned"
// → "c05: normalising audio" → "c05: done → …".
// Each step is a share of that clip; overall % = (finished clips + share of the current one) / clips approved.
const RENDER_STEPS = [
  [/range\(s\)/, 'preparing', 0.02],
  [/transcrib|scribe/i, 'transcribing captions', 0.05],
  [/burning captions/, 'encoding + burning captions', 0.1],
  [/encoding with/, 'encoding', 0.1],
  [/caption cues burned/, 'normalising audio', 0.85],
  [/normalising audio/, 'normalising audio', 0.85],
];
function trackRender(msg) {
  const m = msg.match(/^(\w+): (.*)$/); if (!m) return;
  const [, id, rest] = m;
  if (/^(done|FAILED)\b/.test(rest)) { S.renderDone.add(id); S.renderCur = null; return; }
  const step = RENDER_STEPS.find(([re]) => re.test(rest));
  if (step) S.renderCur = { id, label: step[1], frac: step[2] };
}
function renderProgress() {
  const k = S.renderDone.size, n = Math.max(S.renderN || 1, k + (S.renderCur ? 1 : 0));
  const cur = S.renderCur, frac = cur ? cur.frac : 0;
  const pct = Math.min(99, Math.round(((k + frac) / n) * 100));
  const copy = cur ? `Reel ${k + 1} of ${n} · ${cur.label}…` : k >= n ? `All ${n} reels cut · finishing up…` : `Reel ${k + 1} of ${n} · starting…`;
  return { clip: Math.min(k + 1, n), n, pct, copy };
}
const STAGE_MAP = { download: 'download', proxy: 'proxy', shots: 'shots', transcript: 'transcript', stt: 'transcript', captions: 'transcript', signals: 'transcript', render: 'render', done: 'done' };
async function pollProgress() {
  if (S.screen !== 'tpl-progress') { clearInterval(progressTimer); progressTimer = null; return; }
  let p;
  try { p = await api(RA('/progress?since=' + S.logSeen)); } catch { return; }
  if (S.screen !== 'tpl-progress' || !$('#progress-log')) return;   // the screen moved on while the api answered
  const log = $('#progress-log');
  for (const l of p.log) {
    if (l.step === 'render') trackRender(String(l.msg));
    const html = `<span class="${l.step === 'error' ? 'err' : 'step'}">[${esc(l.step)}]</span> ${esc(l.msg)}`;
    const last = log.lastElementChild;
    if (l.step === 'download' && l.msg.includes('%') && last && last.dataset.step === 'download') { last.innerHTML = html; continue; }
    const line = document.createElement('div'); line.dataset.step = l.step; line.innerHTML = html; log.appendChild(line);
  }
  if (p.log.length || p.total < S.logSeen) { S.logSeen = p.total; log.scrollTop = log.scrollHeight; }
  // feed the scene: the last log line's stage tag and percentage
  const last = p.log[p.log.length - 1]; const ld = $('#progress-loader');
  if (last && ld?._loader) {
    const pct = (String(last.msg).match(/(\d{1,3})(?:\.\d+)?%/) || [])[1];
    const clip = (String(last.msg).match(/clip\s+(\d+)\s*(?:\/|of)\s*(\d+)/i) || []);
    if (ld._loader.name === 'ingest') Loaders.update(ld, { stage: STAGE_MAP[last.step] || last.step, pct: pct != null ? +pct : null, msg: `${last.step} · ${last.msg}`.slice(0, 80) });
    if (ld._loader.name === 'render') Loaders.update(ld, { ...renderProgress(), sub: `${S.renderDone.size} done · last: ${String(last.msg).slice(0, 70)}` });
  }
  const acts = $('#progress-actions');
  if (p.error && !p.running) {
    acts.innerHTML = '';
    if (p.phase === 'new') { const b = document.createElement('button'); b.textContent = 'Back'; b.onclick = () => { S.screen = null; refresh(); }; acts.appendChild(b); }
    if (p.phase === 'approved' || p.phase === 'rendering') { const b = document.createElement('button'); b.textContent = 'Retry render'; b.onclick = () => api(RA('/render'), {}); acts.appendChild(b); }
  }
  if (p.phase === 'ingested' && !p.running && S.scene !== 'choose') showProgress('choose', { copy: 'Choosing candidates…', sub: 'your agent reads the transcript next · this page updates itself' });
}

// ---------- review ----------
function showReview(st) {
  transcriptBound = false;
  mount('tpl-review');
  S.words = st.words || [];
  S.cands = (st.candidates?.candidates || []).map((c) => ({ ...c, cuts: (c.cuts || []).map((x) => [...x]), ratings: c.ratings || {}, _orig: { in: c.in, out: c.out, cuts: (c.cuts || []).map((x) => [...x]) } }));
  S.houseOverrides = st.draft?.house_overrides || st.candidates?.house_overrides || {};
  applyDraft(st.draft);
  S.sel = S.cands.find((c) => c.status !== 'reject')?.id || S.cands[0]?.id || null;
  $('#global-note').value = st.draft?.global_note || '';
  buildPlayer();
  buildTimelines();
  renderAll();
  bindReviewKeys();
  $('#btn-add').onclick = () => { const t = video ? video.currentTime : 0; addSectionAt(t, Math.min(dur(), t + 30)); };
  $('#wave-mode').onchange = (e) => { S.wave = e.target.checked; renderTranscript(); };
  $('#btn-notes').onclick = () => submit(false);
  $('#btn-approve').onclick = () => submit(true);
  $('#global-note').addEventListener('input', markDirty);
}

function applyDraft(draft) {
  if (!draft) return;
  const byId = Object.fromEntries(S.cands.map((c) => [c.id, c]));
  for (const it of draft.items || []) {
    const c = byId[it.id]; if (!c) continue;
    Object.assign(c, { in: it.in ?? c.in, out: it.out ?? c.out, cuts: it.cuts || c.cuts, status: it.status || c.status, title: it.title ?? c.title, ratings: it.ratings || c.ratings, aspect: it.aspect || c.aspect, framing_mode: it.framing_mode || c.framing_mode, framing_overrides: it.framing_overrides || c.framing_overrides, framing_rules: it.framing_rules || c.framing_rules, note: it.note ?? c.note, captions: it.captions || c.captions, overlay: it.overlay || c.overlay, visuals: it.visuals || c.visuals, word_notes: it.word_notes || c.word_notes });
  }
  for (const a of draft.added || []) {
    if (byId[a.id]) continue;
    S.cands.push(mkAdded(a.id, a.in, a.out, a));
  }
}
function mkAdded(id, tin, tout, extra = {}) {
  return { id, rank: S.cands.length + 1, in: tin, out: tout, cuts: [], title: extra.title || '', hook: '', why: 'added by you', signals: ['user_added'], aspect: extra.aspect || (S.state.inputs?.aspect || '9x16'), status: extra.status || 'approve', note: extra.note || '', ratings: {}, added: true, _orig: { in: tin, out: tout, cuts: [] } };
}

function sel() { return S.cands.find((c) => c.id === S.sel); }
function keptRanges(c) {
  const cuts = [...(c.cuts || [])].sort((a, b) => a[0] - b[0]);
  const out = []; let cur = c.in;
  for (const [a, b] of cuts) { if (a > cur) out.push([cur, Math.min(a, c.out)]); cur = Math.max(cur, b); }
  if (cur < c.out) out.push([cur, c.out]);
  return out.length ? out : [[c.in, c.out]];
}
const keptDur = (c) => keptRanges(c).reduce((s, [a, b]) => s + (b - a), 0);

// ---- snapping ----
function snapIn(t, free) {
  if (free || !S.words.length) return t;
  let best = null, bd = 1e9;
  for (let i = 0; i < S.words.length; i++) {
    const w = S.words[i]; if (w.start > t + 1.5) break; if (w.start < t - 1.5) continue;
    const gap = i ? w.start - S.words[i - 1].end : 9;
    const d = Math.abs(w.start - t) + (gap >= 0.35 ? 0 : 0.6);
    if (d < bd) { bd = d; best = w.start; }
  }
  if (best === null) { let m = 1e9; for (const w of S.words) { const d = Math.abs(w.start - t); if (d < m) { m = d; best = w.start; } } }
  return Math.max(0, best - 0.06);
}
function snapOut(t, free) {
  if (free || !S.words.length) return t;
  let best = null, bd = 1e9;
  for (let i = 0; i < S.words.length; i++) {
    const w = S.words[i]; if (w.end > t + 1.5) break; if (w.end < t - 1.5) continue;
    const gap = i + 1 < S.words.length ? S.words[i + 1].start - w.end : 9;
    const d = Math.abs(w.end - t) + (gap >= 0.35 ? 0 : 0.6);
    if (d < bd) { bd = d; best = w.end; }
  }
  if (best === null) { let m = 1e9; for (const w of S.words) { const d = Math.abs(w.end - t); if (d < m) { m = d; best = w.end; } } }
  return best + 0.12;
}

// step an edge to the previous/next word boundary
function stepIn(c, dir) {
  const cands = S.words.map((w) => w.start).filter((t) => dir < 0 ? t < c.in + 0.06 - 0.01 : t > c.in + 0.06 + 0.01);
  if (!cands.length) return;
  const t = dir < 0 ? Math.max(...cands) : Math.min(...cands);
  c.in = clamp(t - 0.06, 0, c.out - 1);
}
function stepOut(c, dir) {
  const cands = S.words.map((w) => w.end).filter((t) => dir < 0 ? t < c.out - 0.12 - 0.01 : t > c.out - 0.12 + 0.01);
  if (!cands.length) return;
  const t = dir < 0 ? Math.max(...cands) : Math.min(...cands);
  c.out = clamp(t + 0.12, c.in + 1, dur());
}
function afterEdgeChange(c) { c.cuts = (c.cuts || []).filter(([a, b]) => a >= c.in && b <= c.out); markDirty(); renderAll(); }

function addSectionAt(t0, t1) {
  const id = 'u' + String(S.cands.filter((c) => c.added).length + 1).padStart(2, '0');
  const c = mkAdded(id, snapIn(t0), snapOut(t1)); S.cands.push(c); select(c.id); markDirty(); seek(c.in);
  const inp = $('#c-title'); if (inp) inp.focus();
}
function deleteSection(id) {
  const i = S.cands.findIndex((c) => c.id === id); if (i < 0) return;
  S.cands.splice(i, 1); S.sel = S.cands[Math.min(i, S.cands.length - 1)]?.id || null; markDirty(); renderAll();
}

// ---- captions ----
const SIZE_FRAC = { s: 0.038, m: 0.046, l: 0.056 };
function capCfg(c) { return { ...(S.state.caption_defaults || {}), ...(c.captions || {}) }; }
function cueChunks(words, perCue) {
  const chunks = []; let cur = [];
  for (const w of words) {
    if (w.deleted || !(w.w || '').trim()) continue;
    if (cur.length) { const pause = w.start - cur[cur.length - 1].end; const last = cur[cur.length - 1].w; if (pause >= 0.25 || cur.length >= perCue || '.!?,;:'.includes(last.slice(-1))) { chunks.push(cur); cur = []; } }
    cur.push(w);
  }
  if (cur.length) chunks.push(cur);
  return chunks;
}
// The cue on screen at source time t, and which of its words is active. Mirrors reel/render.py.
function cueAt(c, t) {
  const cfg = capCfg(c); if (!cfg.enabled) return null;
  for (const [a, b] of keptRanges(c)) {
    if (t < a - 0.01 || t > b + 0.01) continue;
    const seg = S.words.filter((w) => w.end > a + 0.01 && w.start < b - 0.01);
    for (const chunk of cueChunks(seg, +cfg.words_per_cue || 3)) {
      const cs = Math.max(a, chunk[0].start), ce = Math.min(b, chunk[chunk.length - 1].end);
      if (t >= cs && t < ce) {
        let active = chunk.length - 1;
        for (let i = 0; i < chunk.length; i++) { const ns = i + 1 < chunk.length ? chunk[i + 1].start : ce; if (t < ns) { active = i; break; } }
        return { chunk, active, cfg };
      }
    }
  }
  return null;
}
function drawCaptions(ctx, W, H, c, t) {
  const cfg = capCfg(c);
  const cue = visualsAt(c, t, 'kinetic').length ? null : cueAt(c, t);   // a kinetic phrase replaces the captions
  const outT = t - c.in; // approximate output-timeline time for the title card
  const tall = c.aspect === '9x16';
  ctx.save(); ctx.textAlign = 'center'; ctx.textBaseline = 'alphabetic';
  const drawLine = (text, x, y, size, font, fill, box) => {
    ctx.font = `bold ${size}px "${font}", Helvetica, Arial, sans-serif`;
    const w = ctx.measureText(text).width;
    if (box) { ctx.fillStyle = 'rgba(0,0,0,.56)'; ctx.fillRect(x - w / 2 - size * .3, y - size * .95, w + size * .6, size * 1.3); }
    else { ctx.lineJoin = 'round'; ctx.lineWidth = Math.max(2, size / 7); ctx.strokeStyle = '#000'; ctx.strokeText(text, x, y); }
    ctx.fillStyle = fill; ctx.fillText(text, x, y);
  };
  if (cfg.title !== false && c.title && outT >= 0 && outT < 2.6 && t >= c.in) {
    const ts = H * 0.036; ctx.font = `bold ${ts}px "${cfg.font}", Helvetica, sans-serif`;
    const tl = []; let cur = '';
    for (const word of c.title.split(/\s+/)) { const test = cur ? cur + ' ' + word : word; if (cur && ctx.measureText(test).width > W * 0.86) { tl.push(cur); cur = word; } else cur = test; }
    if (cur) tl.push(cur);
    let ty = H * (tall ? 0.11 : 0.06) + ts;
    for (const line of tl) {
      const tw = ctx.measureText(line).width;
      ctx.fillStyle = 'rgba(0,0,0,.62)'; ctx.fillRect(W / 2 - tw / 2 - ts * .3, ty - ts * .95, tw + ts * .6, ts * 1.3);
      ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; ctx.fillText(line, W / 2, ty); ty += ts * 1.3;
    }
  }
  if (cue) {
    const size = H * SIZE_FRAC[cfg.size] || H * 0.046;
    const words = cue.chunk.map((w) => cfg.uppercase ? w.w.toUpperCase() : w.w);
    let y;
    if (cfg.position === 'top') y = H * (tall ? 0.20 : 0.10) + size;
    else if (cfg.position === 'middle') y = H / 2 + size * 0.35;
    else y = H - H * (tall ? 0.28 : 0.10);
    ctx.font = `bold ${size}px "${cfg.font}", Helvetica, Arial, sans-serif`;
    // wrap into lines that fit
    const maxW = W * 0.86; const lines = []; let cur = [];
    for (let i = 0; i < words.length; i++) { const test = [...cur, i]; if (cur.length && ctx.measureText(test.map((k) => words[k]).join(' ')).width > maxW) { lines.push(cur); cur = [i]; } else cur = test; }
    if (cur.length) lines.push(cur);
    const lh = size * 1.25; let ly = y - (lines.length - 1) * lh * (cfg.position === 'bottom' ? 1 : cfg.position === 'middle' ? 0.5 : 0);
    for (const line of lines) {
      const text = line.map((k) => words[k]).join(' ');
      const total = ctx.measureText(text).width; let x = W / 2 - total / 2;
      if (cfg.style === 'box') { ctx.fillStyle = 'rgba(0,0,0,.56)'; ctx.fillRect(x - size * .3, ly - size * .95, total + size * .6, size * 1.3); }
      for (const k of line) {
        const piece = words[k] + (k === line[line.length - 1] ? '' : ' '); const pw = ctx.measureText(piece).width;
        const fill = (cfg.style === 'highlight' && k === cue.active) ? cfg.highlight : cfg.color;
        ctx.textAlign = 'left';
        if (cfg.style !== 'box') { ctx.lineJoin = 'round'; ctx.lineWidth = Math.max(2, size / 7); ctx.strokeStyle = '#000'; ctx.strokeText(piece, x, ly); }
        ctx.fillStyle = fill; ctx.fillText(piece, x, ly); x += pw;
      }
      ly += lh;
    }
  }
  ctx.restore();
}

// ---- crop geometry ----
function cropGeom(sw, sh, aspect) {
  const [aw, ah] = ASPECT[aspect] || ASPECT['9x16']; const target = aw / ah;
  let w, h;
  if (sw / sh > target) { h = sh; w = Math.round(h * target); } else { w = sw; h = Math.round(w / target); }
  return { w, h, x: Math.round((sw - w) / 2), y: Math.round((sh - h) / 2) };
}

// ---- framing segments — mirrors reel/framing.py (resolve_segments & co.); the renderer uses the Python side ----
const FR_LAYOUTS = ['single', 'stacked', 'wide'];
// A single segment can be zoomed (scale 1–3, centred at y); a wide one picks its fill. Mirrors framing.py.
const FR_BG = ['blur', 'black']; const SCALE_MAX = 3; const ZOOM_STEPS = [1, 1.5, 2];
// A text shot (reel/textshots.py marks it on the plan) becomes Fit + zoom on its text block. Mirrors framing.py.
const TEXT_RULES = ['zoom', 'fit', 'off']; const TEXT_SCALE_MAX = 2; const TEXT_MARGIN = 1.15;
function textZoom([x0, y0, x1, y1]) {
  const bw = Math.max(x1 - x0, 1e-3), bh = Math.max(y1 - y0, 1e-3); const r = (v, n) => Math.round(v * 10 ** n) / 10 ** n;
  const s = Math.min(1 / (bw * TEXT_MARGIN), 1 / (bh * TEXT_MARGIN), TEXT_SCALE_MAX);
  return [r((x0 + x1) / 2, 4), r((y0 + y1) / 2, 4), r(Math.max(s, 1), 2)];
}
// Wide, auto-zoomed: each shot under the segment is framed onto what it shows — its text block, else its picture inside
// black bars (reel/textshots.py content_box). Text and landscape pictures get Fit + zoom (textZoom: the whole box, up to
// 2×). A portrait picture cannot grow under Fit (it already fills the height), so it gets the reel's own crop centred on
// it when that keeps ≥ 85 % of its width (PORTRAIT_KEEP); otherwise, or with no box, the shot stays a plain Fit.
const PORTRAIT_KEEP = 0.85;
function shotFrameBox(sh) { return sh?.text?.box || sh?.content || null; }
function autoFrame(c, sh) {
  const box = shotFrameBox(sh); if (!box) return { layout: 'wide', scale: 1, how: 'fit' };
  const [x, y, s] = textZoom(box);
  if (!sh.text && s <= 1.02) {
    const src = frSrc(); const cwf = cropGeom(src.w, src.h, c.aspect).w / src.w; const bw = box[2] - box[0], bh = box[3] - box[1];
    if (cwf / bw >= PORTRAIT_KEEP) {
      const sc = Math.round(clamp(Math.min(1 / (bh * 1.04), cwf / (bw * PORTRAIT_KEEP)), 1, TEXT_SCALE_MAX) * 100) / 100;
      return { layout: 'single', target: 'custom', x, y, scale: sc, how: 'fill' };
    }
  }
  return s > 1.02 ? { layout: 'wide', target: 'custom', x, y, scale: s, how: 'zoom' } : { layout: 'wide', scale: 1, how: 'fit' };
}
function autoWide(c, sg) {
  const shots = (frEntry(c)?.shots || []).filter((sh) => sh.t1 > sg.t0 + 0.04 && sh.t0 < sg.t1 - 0.04);
  const n = { shots: shots.length || 1, zoom: 0, fill: 0, fit: 0 };
  if (!shots.length) { putOverride(c, sg.t0, sg.t1, { layout: 'wide', scale: 1 }); n.fit = 1; return n; }
  for (const sh of shots) { const { how, ...props } = autoFrame(c, sh); n[how]++; putOverride(c, Math.max(sg.t0, sh.t0), Math.min(sg.t1, sh.t1), props); }
  return n;
}
function textSegment(box, rule) {
  if (rule === 'fit') return { layout: 'wide', target: 'centre', x: null, text: true };
  const [x, y, s] = textZoom(box); const seg = { layout: 'wide', target: 'custom', x, text: true };
  if (s > 1) Object.assign(seg, { scale: s, y });
  return seg;
}
function zoomFields(ov) {
  const out = {}; const s = clamp(+(ov.scale ?? 1) || 1, 1, SCALE_MAX);
  if (s > 1) { out.scale = Math.round(s * 1000) / 1000; out.y = Math.round(clamp(+(ov.y ?? 0.5), 0, 1) * 1e4) / 1e4; }
  if (FR_BG.includes(ov.bg) && ov.bg !== 'blur') out.bg = ov.bg;
  return out;
}
function zoomBox(sw, sh, cw, ch, cx, scale, yf) {
  const ev = (v) => Math.floor(v / 2) * 2;
  const w = Math.max(2, ev(cw / scale)), h = Math.max(2, ev(ch / scale));
  return { w, h, x: ev(clamp(cx - w / 2, 0, sw - w)), y: ev(clamp(yf * sh - h / 2, 0, sh - h)) };
}
const SPK_COLORS = ['#5b8def', '#3ddc84', '#c084fc', '#ff8fab'];
function frSides() { return S.state.plan?.speaker_sides?.sides || {}; }
function frSeats() { return S.state.plan?.speaker_seats || {}; }
function frSrc() { return S.state.plan?.source || { w: S.state.video.width, h: S.state.video.height }; }
function frEntry(c) { const e = (S.state.plan?.candidates || {})[c.id]; return e && e.aspect === c.aspect ? e : null; }
function spkName(spk) { const n = (S.state.speaker_names || {})[spk]; return n || (spk && /^S\d+$/.test(spk) ? `Speaker ${+spk.slice(1) + 1}` : spk); }
function spkShort(spk) { const n = spkName(spk) || ''; return n.split(/\s+/).slice(-1)[0]; }
function spkColor(spk) { const k = Object.keys(frSides()).sort().indexOf(spk); return SPK_COLORS[(k < 0 ? +(spk || 'S9').slice(1) : k) % SPK_COLORS.length]; }
function frSpeakers() { return Object.keys(frSides()).sort(); }
function rulesOf(c) {
  const d = S.state.framing_defaults || { min_turn: 1.5, reactions: false, react_min: 0.5, lead: 0, motion: 'linear', spring: 'default', text_shots: 'zoom' };
  const r = { ...d, ...(c.framing_rules || {}) };
  r.min_turn = clamp(+r.min_turn, 0.3, 6); r.react_min = clamp(+r.react_min, 0.2, r.min_turn); r.lead = clamp(+r.lead, -1, 1); r.reactions = !!r.reactions;
  r.motion = r.motion === 'spring' ? 'spring' : 'linear'; r.spring = SPRINGS[r.spring] ? r.spring : 'default'; r.text_shots = TEXT_RULES.includes(r.text_shots) ? r.text_shots : 'zoom';
  return r;
}
function speakerTurns(t0, t1, rules) {
  const raw = [];
  for (const w of S.words) {
    if (w.start > t1) break; if (w.end < t0 || !w.speaker) continue;
    const l = raw[raw.length - 1]; if (l && l[2] === w.speaker) l[1] = w.end; else raw.push([w.start, w.end, w.speaker]);
  }
  const out = [];
  for (const [a, b, spk] of raw) {
    const keep = b - a >= rules.min_turn || (rules.reactions && b - a >= rules.react_min);
    const l = out[out.length - 1];
    if (l && (l[2] === spk || !keep)) { l[1] = Math.max(l[1], b); continue; }
    out.push([a, b, spk]);
  }
  return out;
}
function seatFor(spk, seats, sides, fb) {
  if (spk && seats.length >= 2 && (sides[spk] === 'L' || sides[spk] === 'R')) return sides[spk] === 'L' ? seats[0] : seats[seats.length - 1];
  if (seats.length === 1) return seats[0];
  return fb[spk || ''] ?? null;
}
function shotAt(entry, t) { return (entry?.shots || []).find((sh) => sh.t0 <= t && t < sh.t1) || null; }
function speakerX(spk, t, entry) { const seats = shotAt(entry, t)?.seats || []; return seats.length >= 2 ? seatFor(spk, seats, frSides(), frSeats()) : (frSeats()[spk] ?? null); }
function autoSegments(c) {
  const rules = rulesOf(c); const sides = frSides(); const fb = frSeats(); const entry = frEntry(c); const shots = entry?.shots || [];
  const centre = c.framing_mode === 'centre' || !entry;
  const speakerish = Object.keys(sides).length > 0 && !centre && S.words.some((w) => w.speaker);
  const turns = speakerish ? speakerTurns(c.in, c.out, rules) : []; const lead = rules.lead;
  const segs = [];
  for (const [s, e] of keptRanges(c)) {
    const inside = (x) => s + 0.2 < x && x < e - 0.2;
    const edges = new Set([s, e]);
    for (const sh of shots) for (const x of [sh.t0, sh.t1]) if (inside(x)) edges.add(x);
    for (const [a] of turns) if (inside(a - lead)) edges.add(a - lead);
    const cuts = [...edges].sort((a, b) => a - b);
    for (let i = 0; i < cuts.length - 1; i++) {
      const a = cuts[i], b = cuts[i + 1]; if (b - a < 0.04) continue; const mid = (a + b) / 2;
      const shot = shotAt(entry, mid); const seats = shot?.seats || [];
      const text = rules.text_shots !== 'off' && !centre ? shot?.text : null;
      let seg;
      if (text?.box) seg = textSegment(text.box, rules.text_shots);
      else if (centre) seg = { target: 'centre', x: null };
      else if (speakerish) {
        let spk = turns.length ? turns[0][2] : null; for (const [ta, , sp] of turns) if (ta - lead <= mid) spk = sp;
        seg = { target: spk || 'face', x: seatFor(spk, seats, sides, fb) }; if (seg.x == null) seg.target = 'face';
      } else seg = { target: 'face', x: null };
      seg = { layout: 'single', ...seg }; const prev = segs[segs.length - 1];
      if (prev && prev.t1 === a && ['target', 'x', 'layout', 'scale', 'y'].every((k) => prev[k] === seg[k])) { prev.t1 = b; continue; }
      segs.push({ t0: a, t1: b, ...seg, source: 'auto' });
    }
  }
  return segs;
}
function resolveSegmentsRaw(c) {
  let segs = autoSegments(c); const entry = frEntry(c);
  for (const ov of [...(c.framing_overrides || [])].sort((p, q) => p.t0 - q.t0)) {
    const a = +ov.t0, b = +ov.t1; if (!(b - a >= 0.04)) continue;
    const out = [];
    for (const sg of segs) {
      if (sg.t1 <= a || sg.t0 >= b) { out.push(sg); continue; }
      if (sg.t0 < a) out.push({ ...sg, t1: a });
      const { scale: _s, y: _y, bg: _b, text: _t, ...rest } = sg;   // an override owns its zoom
      const piece = { ...rest, t0: Math.max(sg.t0, a), t1: Math.min(sg.t1, b), source: 'manual' };
      if (FR_LAYOUTS.includes(ov.layout)) piece.layout = ov.layout;
      if (ov.target) {
        piece.target = ov.target;
        if (ov.target === 'custom') piece.x = clamp(+ov.x, 0, 1);
        else if (ov.target !== 'face' && ov.target !== 'centre') piece.x = speakerX(ov.target, (piece.t0 + piece.t1) / 2, entry);
      }
      if (ov.order) piece.order = ov.order.slice(0, 2);
      Object.assign(piece, zoomFields(ov));
      out.push(piece);
      if (sg.t1 > b) out.push({ ...sg, t0: b });
    }
    segs = out;
  }
  const lr = Object.keys(frSides()).sort((p, q) => frSides()[p].localeCompare(frSides()[q]));
  for (const sg of segs) if (sg.layout === 'stacked' && !sg.order) sg.order = (lr.length ? lr : ['S0', 'S1']).slice(0, 2);
  return segs;
}
function resolveSegments(c) {
  const key = JSON.stringify([c.in, c.out, c.cuts, c.aspect, c.framing_mode, c.framing_rules, c.framing_overrides, S.state.plan?.candidates?.[c.id]?.shots?.length, (S.state.plan?.candidates?.[c.id]?.shots || []).filter((sh) => sh.text).length]);
  S.frCache = S.frCache || {};
  const hit = S.frCache[c.id]; if (hit && hit.key === key) return hit.segs;
  const segs = resolveSegmentsRaw(c); S.frCache[c.id] = { key, segs }; return segs;
}
function segmentAt(segs, t) { return segs.find((sg) => sg.t0 <= t && t < sg.t1) || (segs.length && t >= segs[segs.length - 1].t1 ? segs[segs.length - 1] : segs[0]) || null; }
function panelGeom(sw, sh, ow, oh) { const r = ow / (oh / 2); const w = Math.floor(Math.min(sw * 0.5, sh * r) / 2) * 2; const h = Math.floor(w / r / 2) * 2; return { w, h, y: Math.floor((sh - h) * 0.35 / 2) * 2 }; }
function xLeft(frac, cw, sw) { return clamp(frac * sw - cw / 2, 0, sw - cw); }
function trackedX(entry, t) {
  const k = entry.keyframes; if (!k?.length) return null;
  if (t <= k[0].t) return k[0].x; if (t >= k[k.length - 1].t) return k[k.length - 1].x;
  for (let i = 0; i < k.length - 1; i++) if (t >= k[i].t && t <= k[i + 1].t) { const f = (t - k[i].t) / Math.max(1e-6, k[i + 1].t - k[i].t); return k[i].x + (k[i + 1].x - k[i].x) * f; }
  return k[0].x;
}
// Crop motion — mirrors reel/framing.py (SPRINGS, motion_runs, spring_run_x, sprung_entry): each slope change in the
// keyframe path starts its own closed-form spring, evaluated 2ζ/ω ahead so the camera does not trail the face; hard
// cuts (a keyframe pair < CUT_DT apart) split the path and no spring crosses them.
const SPRINGS = { snappy: [14, 0.9], default: [8, 0.92], heavy: [5, 0.98] }; const CUT_DT = 0.05; const MOTION_FPS = 30;
function rampResponse(t, w, z) {
  if (t <= 0) return 0; const wd = w * Math.sqrt(1 - z * z);
  return t - 2 * z / w + Math.exp(-z * w * t) * ((2 * z / w) * Math.cos(wd * t) + ((2 * z * z - 1) / wd) * Math.sin(wd * t));
}
function motionRuns(kfs) {
  const runs = [];
  for (const k of [...kfs].sort((a, b) => a.t - b.t)) {
    const last = runs.length ? runs[runs.length - 1] : null; const lk = last ? last[last.length - 1] : null;
    if (last && k.t - lk.t < CUT_DT && k.x !== lk.x) runs.push([k]); else if (last) last.push(k); else runs.push([k]);
  }
  return runs;
}
function springRunX(run, t, preset) {
  const [w, z] = SPRINGS[preset] || SPRINGS.default; const u = t + 2 * z / w;
  let x = run[0].x, prev = 0;
  for (let i = 0; i < run.length - 1; i++) { const a = run[i], b = run[i + 1]; const slope = (b.x - a.x) / Math.max(b.t - a.t, 1e-6); x += (slope - prev) * rampResponse(u - a.t, w, z); prev = slope; }
  return x - prev * rampResponse(u - run[run.length - 1].t, w, z);
}
function sprungEntry(entry, preset) {
  const kfs = entry?.keyframes || []; if (kfs.length < 2) return entry;
  const [w, z] = SPRINGS[preset] || SPRINGS.default; const settle = 2 * z / w + 5 / (z * w);
  const runs = motionRuns(kfs); const y = kfs[0].y || 0; const out = [];
  runs.forEach((run, i) => {
    const t0 = run[0].t; const end = i + 1 < runs.length ? runs[i + 1][0].t - CUT_DT / 2 : run[run.length - 1].t + settle;
    const times = []; for (let n = 0; n <= Math.floor((end - t0) * MOTION_FPS); n++) { const t = t0 + n / MOTION_FPS; if (t < end) times.push(t); }
    const pts = [...times, end].map((t) => [t, springRunX(run, t, preset)]); const keep = [pts[0]];
    for (let j = 1; j < pts.length - 1; j++) { const xa = keep[keep.length - 1][1], xb = pts[j][1], xc = pts[j + 1][1]; if (Math.max(Math.abs(xb - xa), Math.abs(xc - xb)) > 0.05) keep.push(pts[j]); }
    keep.push(pts[pts.length - 1]);
    for (const [t, x] of keep) out.push({ t: Math.round(t * 1000) / 1000, x: Math.round(x * 100) / 100, y });
  });
  return { ...entry, keyframes: out, motion: preset };
}
function motionEntry(c, entry) {
  const r = rulesOf(c); if (!entry || r.motion !== 'spring') return entry;
  S.mvCache = S.mvCache || {}; const hit = S.mvCache[c.id];
  if (hit && hit.src === entry && hit.preset === r.spring) return hit.out;
  const out = sprungEntry(entry, r.spring); S.mvCache[c.id] = { src: entry, preset: r.spring, out }; return out;
}
// What the frame shows at t: layout + crop box(es) in source px.
function frameAt(c, t) {
  const src = frSrc(); const entry = frEntry(c); const segs = resolveSegments(c); const sg = segmentAt(segs, t);
  const g = cropGeom(src.w, src.h, c.aspect); const [aw, ah] = ASPECT[c.aspect] || ASPECT['9x16'];
  const who = sg ? (sg.layout !== 'single' ? sg.layout : sg.target === 'custom' ? 'manual crop' : sg.target === 'face' ? 'face track' : sg.target === 'centre' ? 'centre' : spkShort(sg.target)) : 'centre';
  const base = { src, sg, segs, label: `${c.aspect} · ${who}${sg?.source === 'manual' ? ' · manual' : ''}` };
  if (!sg || sg.layout === 'single') {
    let x = g.x, w = g.w, h = g.h, y = g.y, tracked = false;
    if (sg?.target === 'face' && entry?.keyframes?.length) { const tx = trackedX(motionEntry(c, entry), t); if (tx != null) { x = tx; w = entry.crop.w; h = entry.crop.h; y = entry.keyframes[0].y || 0; tracked = true; } }
    else if (sg && sg.x != null && sg.target !== 'centre') x = xLeft(sg.x, g.w, src.w);
    if (sg?.scale > 1) {
      // the render's zoom_box: inside the tracked box for a face, else centred on the segment's x over the whole frame
      const yf = sg.y ?? 0.5;
      const z = tracked ? zoomBox(w, h, w, h, w / 2, sg.scale, yf) : zoomBox(src.w, src.h, g.w, g.h, sg.target === 'centre' || sg.x == null ? src.w / 2 : sg.x * src.w, sg.scale, yf);
      const box = tracked ? { x: x + z.x, y: y + z.y, w: z.w, h: z.h } : z;
      const up = (OUT_W[c.aspect] || 1080) / box.w;
      return { ...base, layout: 'single', label: `${base.label} · zoom ${sg.scale}×${up > 1.05 ? ` · upscaled ${up.toFixed(1)}×` : ''}`, boxes: [box] };
    }
    return { ...base, layout: 'single', boxes: [{ x, y, w, h }] };
  }
  if (sg.layout === 'stacked') {
    const p = panelGeom(src.w, src.h, aw * 120, ah * 120); const [spkA, spkB] = [...(sg.order || ['S0', 'S1']), 'S1'];
    const xa = speakerX(spkA, t, entry) ?? 0.25, xb = speakerX(spkB, t, entry) ?? 0.75;
    return { ...base, layout: 'stacked', boxes: [{ x: xLeft(xa, p.w, src.w), y: p.y, w: p.w, h: p.h }, { x: xLeft(xb, p.w, src.w), y: p.y, w: p.w, h: p.h }] };
  }
  if (sg.scale > 1) {   // Fit + zoom: a region of the frame's own shape, letterboxed (render.layout_filters)
    const box = zoomBox(src.w, src.h, src.w, src.h, sg.x == null ? src.w / 2 : sg.x * src.w, sg.scale, sg.y ?? 0.5);
    const up = (OUT_W[c.aspect] || 1080) / box.w;
    return { ...base, layout: 'wide', label: `${base.label} · zoom ${sg.scale}×${up > 1.05 ? ` · upscaled ${up.toFixed(1)}×` : ''}`, boxes: [box] };
  }
  return { ...base, layout: 'wide', boxes: [{ x: 0, y: 0, w: src.w, h: src.h }] };
}
function frameSummary(c) {
  const segs = resolveSegments(c); const man = segs.filter((s) => s.source === 'manual').length;
  const mode = frEntry(c)?.mode || 'centre';
  return `${mode} · ${segs.length} segment${segs.length === 1 ? '' : 's'}${man ? ` · ${man} manual` : ''}`;
}
// ---- framing edits (overrides) ----
function clipOverrides(list, t0, t1) {
  const out = [];
  for (const o of list) { if (o.t1 <= t0 || o.t0 >= t1) { out.push(o); continue; } if (o.t0 < t0) out.push({ ...o, t1: t0 }); if (o.t1 > t1) out.push({ ...o, t0: t1 }); }
  return out.filter((o) => o.t1 - o.t0 >= 0.04);
}
function segProps(sg) {
  const o = { layout: sg.layout, target: sg.target }; if (sg.target === 'custom') o.x = sg.x; if (sg.order) o.order = [...sg.order];
  if (sg.scale > 1) { o.scale = sg.scale; o.y = sg.y ?? 0.5; } if (sg.bg) o.bg = sg.bg;
  return o;
}
function putOverride(c, t0, t1, props) {
  const cur = segmentAt(resolveSegments(c), (t0 + t1) / 2);
  const o = { t0: +t0.toFixed(3), t1: +t1.toFixed(3), ...(cur ? segProps(cur) : {}), ...props };
  if (o.target !== 'custom') delete o.x;
  if (cur && props.layout && props.layout !== cur.layout && props.scale == null) { delete o.scale; delete o.y; }
  if (!(o.scale > 1)) { delete o.scale; delete o.y; }
  if (o.bg === 'blur') delete o.bg;
  c.framing_overrides = [...clipOverrides(c.framing_overrides || [], o.t0, o.t1), o].sort((p, q) => p.t0 - q.t0);
  frChanged(c);
}
function clearOverride(c, t0, t1) { c.framing_overrides = clipOverrides(c.framing_overrides || [], t0, t1); frChanged(c); }
function frChanged(c) { if (S.frCache) delete S.frCache[c.id]; markDirty(); hideExact(); drawTimelines(); if (video) { drawCrop(video.currentTime); drawPreview(); } const el = $('#fr-summary'); if (el) el.textContent = frameSummary(c); }
function segUnderPlayhead(c) { const t = video ? video.currentTime : c.in; const segs = resolveSegments(c); return t >= c.in && t <= c.out ? segmentAt(segs, t) : null; }
function frKey(action) {
  const c = sel(); if (!c) return; const sg = segUnderPlayhead(c); if (!sg) { flashLane('move the playhead inside the clip'); return; }
  const spk = frSpeakers();
  if (action === 'spk1' || action === 'spk2') { const s = spk[action === 'spk1' ? 0 : 1]; if (!s) { flashLane('no second speaker in this video'); return; } putOverride(c, sg.t0, sg.t1, { layout: 'single', target: s }); }
  else if (action === 'wide') { const r = autoWide(c, sg); flashLane(`wide · ${r.shots} shot${r.shots === 1 ? '' : 's'}: ${r.zoom} zoomed · ${r.fill} portrait filled · ${r.fit} whole frame — 1× in the zoom row for the whole frame`); }
  else if (action === 'stacked') putOverride(c, sg.t0, sg.t1, { layout: 'stacked' });
  else if (action === 'auto') clearOverride(c, sg.t0, sg.t1);
  else if (action === 'zoom') { const i = ZOOM_STEPS.findIndex((z) => z >= (sg.scale || 1) - 1e-6); const s = ZOOM_STEPS[(i + 1) % ZOOM_STEPS.length] || 1; putOverride(c, sg.t0, sg.t1, { layout: sg.layout === 'wide' ? 'wide' : 'single', scale: s, y: sg.y ?? 0.5 }); flashLane(s > 1 ? `zoom ${s}× — drag the box to place it, scroll on it to resize` : 'zoom off'); }
  else if (action === 'split') { const p = video.currentTime; if (p - sg.t0 < 0.2 || sg.t1 - p < 0.2) return; const props = segProps(sg); putOverride(c, sg.t0, p, props); putOverride(c, p, sg.t1, props); }
}
function flashLane(msg) { const el = $('#frame-tl-title'); if (!el) return; el.dataset.flash = '1'; el.textContent = msg; setTimeout(() => { delete el.dataset.flash; drawLane(); }, 1600); }

// ---- player ----
let video, previewCanvas, previewCtx;
function buildPlayer() {
  video = $('#video'); video.src = MEDIA('/proxy.mp4'); previewCanvas = $('#preview'); previewCtx = previewCanvas.getContext('2d');
  $('#btn-play').onclick = togglePlay;
  $('#btn-back').onclick = () => seek(video.currentTime - 5);
  $('#btn-fwd').onclick = () => seek(video.currentTime + 5);
  $('#btn-clipstart').onclick = () => { const c = sel(); if (c) seek(c.in); };
  $('#btn-help').onclick = () => $('#help').classList.remove('hidden');
  $('#btn-exact').onclick = exactFrame;
  $('#preview-exact').onclick = hideExact;
  bindCropDrag();
  video.addEventListener('seeking', hideExact); video.addEventListener('play', hideExact);
  $('#btn-help-close').onclick = () => $('#help').classList.add('hidden');
  $('#pb-mode').onchange = (e) => { S.mode = e.target.value; };
  video.addEventListener('play', () => { $('#btn-play').textContent = '❚❚'; });
  video.addEventListener('pause', () => { $('#btn-play').textContent = '▶'; });
  video.addEventListener('loadedmetadata', () => { drawTimelines(); });
  requestAnimationFrame(tick);
}
function togglePlay() {
  if (video.paused) { const c = sel(); if (S.mode !== 'full' && c && (video.currentTime < c.in || video.currentTime >= c.out)) video.currentTime = c.in; video.play(); }
  else video.pause();
}
function seek(t) { video.currentTime = clamp(t, 0, video.duration || t); }

let lastTick = 0;
function tick(ts) {
  requestAnimationFrame(tick);
  if (!video || S.screen !== 'tpl-review') return;
  const t = video.currentTime;
  const c = sel();
  // playback modes
  if (!video.paused && c) {
    if (S.mode === 'ascut') {
      for (const [a, b] of c.cuts || []) if (t >= a && t < b) { video.currentTime = b; break; }
      if (t >= c.out) { video.pause(); video.currentTime = c.in; }
    } else if (S.mode === 'reels') {
      for (const [a, b] of c.cuts || []) if (t >= a && t < b) { video.currentTime = b; break; }
      if (t >= c.out) { const order = S.cands.filter((x) => x.status !== 'reject'); const i = order.findIndex((x) => x.id === c.id); const n = order[(i + 1) % order.length]; select(n.id); video.currentTime = n.in; }
    }
  }
  if (ts - lastTick < 33) return; lastTick = ts;
  if (S.screen !== 'tpl-review' || !$('#time')) return;   // the review screen was swapped out while the video kept ticking
  $('#time').textContent = `${fmt2(t)} / ${fmt(video.duration || 0)}`;
  drawCrop(t);
  drawPreview();
  drawPlayhead();
  highlightWord(t);
}

function videoRect() {
  const r = video.getBoundingClientRect(); const pw = video.parentElement.getBoundingClientRect();
  const vw = video.videoWidth || 16, vh = video.videoHeight || 9;
  const scale = Math.min(r.width / vw, r.height / vh);
  const w = vw * scale, h = vh * scale;
  return { x: r.left - pw.left + (r.width - w) / 2, y: r.top - pw.top + (r.height - h) / 2, w, h, scale, vw, vh };
}
function drawCrop(t) {
  const c = sel(); const box = $('#crop-box'); const box2 = $('#crop-box2');
  if (!c || !video.videoWidth) { box.style.display = 'none'; box2.style.display = 'none'; return; }
  const fr = S.frDrag?.live || frameAt(c, t); const vr = videoRect(); const k = vr.w / fr.src.w;  // source px → css px
  const place = (el, b) => { el.style.display = 'block'; el.style.left = (vr.x + b.x * k) + 'px'; el.style.top = (vr.y + b.y * k) + 'px'; el.style.width = (b.w * k) + 'px'; el.style.height = (b.h * k) + 'px'; };
  place(box, fr.boxes[0]);
  if (fr.boxes[1]) place(box2, fr.boxes[1]); else box2.style.display = 'none';
  const inClip = t >= c.in && t <= c.out;
  const zoomed = fr.sg?.scale > 1 && (fr.layout === 'single' || fr.layout === 'wide');   // a zoomed Fit is placed like a crop
  box.classList.toggle('nodim', fr.layout !== 'single' && !zoomed);
  box.classList.toggle('drag', (fr.layout === 'single' || zoomed) && inClip);
  box.classList.toggle('zoomed', zoomed);
  box.title = fr.layout === 'single' && inClip ? 'Drag to place the crop by hand for this framing segment · scroll on it to zoom (Z cycles 1× 1.5× 2×)' : '';
  $('#crop-label').textContent = fr.label;
}
function bindCropDrag() {
  const box = $('#crop-box');
  box.addEventListener('mousedown', (e) => {
    const c = sel(); if (!c || !box.classList.contains('drag')) return; e.preventDefault();
    const sg = segUnderPlayhead(c); if (!sg) return;
    video.pause();
    const fr = frameAt(c, video.currentTime);
    S.frDrag = { c, sg, x0: e.clientX, y0: e.clientY, bx: fr.boxes[0].x, by: fr.boxes[0].y, zoomed: sg.scale > 1, fr };
  });
  window.addEventListener('mousemove', (e) => {
    const d = S.frDrag; if (!d) return; const vr = videoRect(); const k = vr.w / d.fr.src.w;
    const b = d.fr.boxes[0]; const nx = clamp(d.bx + (e.clientX - d.x0) / k, 0, d.fr.src.w - b.w);
    const ny = d.zoomed ? clamp(d.by + (e.clientY - d.y0) / k, 0, d.fr.src.h - b.h) : b.y;   // a zoomed crop moves in both axes
    d.nx = nx; d.ny = ny; d.live = { ...d.fr, boxes: [{ ...b, x: nx, y: ny }], label: `${d.c.aspect} · manual crop${d.zoomed ? ` · zoom ${d.sg.scale}×` : ''}` };
    drawCrop(video.currentTime); drawPreview();
  });
  window.addEventListener('mouseup', () => {
    const d = S.frDrag; if (!d) return; S.frDrag = null;
    if (d.nx == null) return;
    const b = d.fr.boxes[0]; const props = { layout: d.fr.layout, target: 'custom', x: +((d.nx + b.w / 2) / d.fr.src.w).toFixed(4) };
    if (d.zoomed) props.y = +((d.ny + b.h / 2) / d.fr.src.h).toFixed(4);
    putOverride(d.c, d.sg.t0, d.sg.t1, props);
  });
  // scroll on the crop box = zoom this segment in or out, the box's centre stays put
  box.addEventListener('wheel', (e) => {
    const c = sel(); if (!c || !box.classList.contains('drag')) return; e.preventDefault();
    const sg = segUnderPlayhead(c); if (!sg) return;
    const fr = frameAt(c, video.currentTime); const b = fr.boxes[0];
    const s = Math.round(clamp((sg.scale || 1) * (e.deltaY < 0 ? 1.08 : 1 / 1.08), 1, SCALE_MAX) * 100) / 100;
    const props = { layout: fr.layout, scale: s, y: +((b.y + b.h / 2) / fr.src.h).toFixed(4) };
    if (sg.target !== 'face' || fr.layout === 'wide') Object.assign(props, { target: 'custom', x: +((b.x + b.w / 2) / fr.src.w).toFixed(4) });
    putOverride(c, sg.t0, sg.t1, props);
  }, { passive: false });
}
function drawPreview() {
  const c = sel(); if (!c || !video.videoWidth) return;
  const fr = S.frDrag?.live || frameAt(c, video.currentTime);
  const [aw, ah] = ASPECT[c.aspect] || ASPECT['9x16'];
  const H = 480, W = Math.round(H * aw / ah);
  if (previewCanvas.width !== W) { previewCanvas.width = W; previewCanvas.height = H; }
  const k = video.videoWidth / fr.src.w;   // source px → proxy px
  const ctx = previewCtx;
  try {
    if (fr.layout === 'wide') {
      const b = fr.boxes[0]; const sx = b.x * k, sy = b.y * k, vw = b.w * k, vh = b.h * k; const cover = Math.max(W / vw, H / vh);
      if (fr.sg?.bg === 'black') { ctx.fillStyle = '#000'; ctx.fillRect(0, 0, W, H); }
      else { ctx.save(); ctx.filter = 'blur(10px) brightness(.8)'; ctx.drawImage(video, sx, sy, vw, vh, (W - vw * cover) / 2, (H - vh * cover) / 2, vw * cover, vh * cover); ctx.restore(); }
      const fh = W * vh / vw; ctx.drawImage(video, sx, sy, vw, vh, 0, (H - fh) / 2, W, fh);
    } else if (fr.layout === 'stacked') {
      const h1 = Math.floor(H / 2);
      fr.boxes.forEach((b, i) => ctx.drawImage(video, b.x * k, b.y * k, b.w * k, b.h * k, 0, i ? h1 : 0, W, i ? H - h1 : h1));
    } else {
      const b = fr.boxes[0]; const z = punchZoom(c, video.currentTime);   // punch-in: a smaller source box, anchored like the renderer
      const bw = b.w / z, bh = b.h / z, bx = b.x + (b.w - bw) / 2, by = b.y + (b.h - bh) * 0.38;
      ctx.drawImage(video, bx * k, by * k, bw * k, bh * k, 0, 0, W, H);
    }
  } catch { /* not ready */ }
  drawCaptions(ctx, W, H, c, video.currentTime);
  drawVisuals(ctx, W, H, c, video.currentTime);
}
async function exactFrame() {
  const c = sel(); if (!c) return; const img = $('#preview-exact'); img.classList.remove('hidden'); img.classList.add('loading');
  const body = { in: c.in, out: c.out, cuts: c.cuts, title: c.title, aspect: c.aspect, captions: c.captions || {}, framing_mode: c.framing_mode, framing_overrides: c.framing_overrides || [], framing_rules: c.framing_rules || {} };
  img.src = `${RA('/frame')}?id=${encodeURIComponent(c.id)}&t=${video.currentTime.toFixed(3)}&c=${encodeURIComponent(JSON.stringify(body))}&_=${Date.now()}`;
  img.onload = () => img.classList.remove('loading');
  img.onerror = () => { img.classList.add('hidden'); alert('Frame render failed — see the server log.'); };
}
// The cover as the render will make it: the real crop + captions at the chosen source time.
function coverSrc(c) {
  const body = { in: c.in, out: c.out, cuts: c.cuts, title: c.title, aspect: c.aspect, captions: c.captions || {}, framing_mode: c.framing_mode, framing_overrides: c.framing_overrides || [], framing_rules: c.framing_rules || {} };
  return `${RA('/frame')}?id=${encodeURIComponent(c.id)}&t=${c.cover.toFixed(3)}&c=${encodeURIComponent(JSON.stringify(body))}`;
}
function hideExact() { $('#preview-exact')?.classList.add('hidden'); }

// ---- timelines ----
let tlFull, tlClip, ctxFull, ctxClip;
function buildTimelines() {
  tlFull = $('#tl-full'); tlClip = $('#tl-clip'); ctxFull = tlFull.getContext('2d'); ctxClip = tlClip.getContext('2d');
  new ResizeObserver(drawTimelines).observe($('#stage'));
  bindFullTimeline(); bindClipTimeline(); bindLane(); bindVisLanes();
}
function fitCanvas(cv) {
  const dpr = window.devicePixelRatio || 1; const w = cv.clientWidth, h = cv.clientHeight;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const ctx = cv.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); return { w, h, ctx };
}
const dur = () => (S.state.video?.duration) || (video && video.duration) || 1;

function drawTimelines() { if (!$('#tl-full') || !$('#tl-clip')) return; drawFull(true); drawClip(); drawLane(); drawVisLanes(); }
function drawFull(withPlayhead) {
  if (!tlFull) return;
  const { w, h, ctx } = fitCanvas(tlFull); const D = dur();
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = '#161a21'; ctx.fillRect(0, 0, w, h);
  // heatmap band
  const heat = S.state.signals?.heatmap || [];
  for (const hh of heat) { const x0 = hh.start / D * w, x1 = hh.end / D * w; ctx.fillStyle = `rgba(255,214,51,${0.08 + 0.45 * hh.value})`; ctx.fillRect(x0, h - 14, Math.max(1, x1 - x0), 14); }
  // shots
  ctx.fillStyle = '#2a303b'; for (const s of S.state.shots || []) { ctx.fillRect(s.start / D * w, 0, 1, 8); }
  // chapters
  ctx.font = '10px ui-monospace, monospace'; ctx.fillStyle = '#8b93a1';
  for (const ch of S.state.video?.chapters || []) { const x = ch.start_time / D * w; const cw = (ch.end_time - ch.start_time) / D * w; ctx.fillStyle = '#3a4150'; ctx.fillRect(x, 0, 1, h); ctx.fillStyle = '#8b93a1'; let lab = ch.title; while (lab.length > 3 && ctx.measureText(lab).width > cw - 8) lab = lab.slice(0, -2); if (lab.length > 3) ctx.fillText(lab, x + 3, 10); }
  // candidates
  const prev = new Set((S.state.previous_review?.items || []).map((i) => i.id));
  for (const c of S.cands) {
    const x0 = c.in / D * w, x1 = c.out / D * w; const y = 20, hh = 22;
    ctx.fillStyle = c.added ? COLORS.added : COLORS[c.status] || COLORS.pending; ctx.globalAlpha = c.status === 'reject' ? 0.5 : 0.85;
    ctx.fillRect(x0, y, Math.max(2, x1 - x0), hh); ctx.globalAlpha = 1;
    for (const [a, b] of c.cuts || []) { ctx.fillStyle = 'rgba(0,0,0,.45)'; ctx.fillRect(a / D * w, y, Math.max(1, (b - a) / D * w), hh); }
    if (c.id === S.sel) { ctx.strokeStyle = '#ffd633'; ctx.lineWidth = 2; ctx.strokeRect(x0, y, Math.max(2, x1 - x0), hh); }
    if (prev.has(c.id) && (c.in !== c._orig.in || c.out !== c._orig.out)) { ctx.setLineDash([3, 3]); ctx.strokeStyle = '#e6e8ec'; ctx.lineWidth = 1; ctx.strokeRect(x0, y - 2, Math.max(2, x1 - x0), hh + 4); ctx.setLineDash([]); }
    ctx.fillStyle = '#0f1115'; ctx.font = 'bold 10px ui-monospace, monospace'; ctx.fillText(String(c.rank), x0 + 3, y + 15);
  }
  // add-drag ghost
  if (S.dragging?.kind === 'add') { const { t0, t1 } = S.dragging; ctx.fillStyle = 'rgba(192,132,252,.4)'; ctx.fillRect(Math.min(t0, t1) / D * w, 20, Math.abs(t1 - t0) / D * w, 22); }
  if (withPlayhead && video) { const x = video.currentTime / D * w; ctx.fillStyle = '#ffffff'; ctx.fillRect(x - 0.5, 0, 1.5, h); }
}
function drawPlayhead() {
  // Both canvases are small; a full redraw at ~30 fps is cheaper than tracking damage.
  if (!tlFull || !video) return;
  drawFull(true); drawClip(); drawLane();
}

function clipWindow(c) { const pad = Math.max(4, (c.out - c.in) * 0.15); return [Math.max(0, c.in - pad), Math.min(dur(), c.out + pad)]; }
function drawClip() {
  if (!tlClip) return; const c = sel(); const { w, h, ctx } = fitCanvas(tlClip);
  ctx.clearRect(0, 0, w, h); ctx.fillStyle = '#161a21'; ctx.fillRect(0, 0, w, h);
  if (!c) return;
  const [t0, t1] = clipWindow(c); const X = (t) => (t - t0) / (t1 - t0) * w;
  // waveform
  const wf = S.state.waveform; if (wf?.peaks?.length) {
    const ps = wf.per_second; const i0 = Math.floor(t0 * ps), i1 = Math.ceil(t1 * ps); const mid = h * 0.55, amp = h * 0.32;
    const vis = wf.peaks.slice(Math.max(0, i0), i1).filter((v) => v > 0).sort((a, b) => a - b); const norm = vis.length ? vis[Math.floor(vis.length * 0.98)] || 1 : 1;
    ctx.fillStyle = '#3a4150';
    for (let i = i0; i < i1; i++) { const v = Math.min(1, (wf.peaks[i] || 0) / norm); const x = X(i / ps); const bw = Math.max(1, w / (i1 - i0)); ctx.fillRect(x, mid - v * amp, bw, v * amp * 2 || 1); }
  }
  // outside range dim
  ctx.fillStyle = 'rgba(15,17,21,.65)'; ctx.fillRect(0, 0, X(c.in), h); ctx.fillRect(X(c.out), 0, w - X(c.out), h);
  // cuts hatched
  for (const [a, b] of c.cuts || []) { ctx.fillStyle = 'rgba(255,93,93,.25)'; ctx.fillRect(X(a), 0, X(b) - X(a), h); ctx.strokeStyle = 'rgba(255,93,93,.6)'; ctx.beginPath(); for (let x = X(a); x < X(b); x += 6) { ctx.moveTo(x, h); ctx.lineTo(x + 6, h - 6); } ctx.stroke(); }
  // word ticks
  ctx.fillStyle = '#2a303b'; for (const wd of S.words) { if (wd.start < t0) continue; if (wd.start > t1) break; ctx.fillRect(X(wd.start), h - 5, 1, 5); }
  // shots
  ctx.fillStyle = '#5b6270'; for (const s of S.state.shots || []) { if (s.start > t0 && s.start < t1) ctx.fillRect(X(s.start), 0, 1, 10); }
  // handles
  for (const [t, lab] of [[c.in, 'IN'], [c.out, 'OUT']]) { const x = X(t); ctx.fillStyle = '#ffd633'; ctx.fillRect(x - 1, 0, 2, h); ctx.fillRect(lab === 'IN' ? x : x - 26, 0, 26, 12); ctx.fillStyle = '#1a1400'; ctx.font = 'bold 9px ui-monospace, monospace'; ctx.fillText(lab, (lab === 'IN' ? x : x - 26) + 4, 9); }
  // playhead
  if (video) { const x = X(video.currentTime); if (x >= 0 && x <= w) { ctx.fillStyle = '#fff'; ctx.fillRect(x - 0.5, 0, 1.5, h); } }
  // time labels
  ctx.fillStyle = '#8b93a1'; ctx.font = '10px ui-monospace, monospace'; ctx.fillText(fmt2(c.in), X(c.in) + 4, h - 10); const ol = fmt2(c.out); ctx.fillText(ol, X(c.out) - 4 - ctx.measureText(ol).width, h - 10);
  $('#clip-tl-title').textContent = `Clip ${c.id} · ${keptDur(c).toFixed(1)}s kept` + ((c.cuts || []).length ? ` · ${c.cuts.length} cut(s)` : '');
}

// ---- framing lane: the resolved segments of the selected clip, on the clip timeline's time axis ----
function drawLane() {
  const cv = $('#tl-frame'); if (!cv) return; const c = sel(); const { w, h, ctx } = fitCanvas(cv);
  ctx.clearRect(0, 0, w, h); ctx.fillStyle = '#161a21'; ctx.fillRect(0, 0, w, h); if (!c) return;
  const [t0, t1] = clipWindow(c); const X = (t) => (t - t0) / (t1 - t0) * w;
  ctx.fillStyle = 'rgba(15,17,21,.65)'; ctx.fillRect(0, 0, X(c.in), h); ctx.fillRect(X(c.out), 0, w - X(c.out), h);
  const segs = resolveSegments(c);
  ctx.font = 'bold 10px ui-monospace, monospace'; ctx.textBaseline = 'middle';
  segs.forEach((sg, i) => {
    const x0 = X(sg.t0), x1 = X(sg.t1), sw = Math.max(1, x1 - x0);
    if (sg.layout === 'stacked') { const [a, b] = sg.order || ['S0', 'S1']; ctx.fillStyle = spkColor(a); ctx.fillRect(x0, 2, sw, h / 2 - 2); ctx.fillStyle = spkColor(b); ctx.fillRect(x0, h / 2, sw, h / 2 - 2); }
    else if (sg.layout === 'wide') { ctx.fillStyle = '#4b5563'; ctx.fillRect(x0, 2, sw, h - 4); ctx.strokeStyle = 'rgba(255,255,255,.25)'; ctx.beginPath(); for (let x = x0; x < x1; x += 5) { ctx.moveTo(x, h - 2); ctx.lineTo(x + 5, 2); } ctx.stroke(); }
    else { ctx.fillStyle = sg.target === 'custom' ? '#f59e0b' : (sg.target === 'face' || sg.target === 'centre') ? '#6b7280' : spkColor(sg.target); ctx.fillRect(x0, 2, sw, h - 4); }
    ctx.globalAlpha = 1;
    if (sg.source === 'manual') { ctx.fillStyle = '#fff'; ctx.fillRect(x0, 0, sw, 2); }
    ctx.fillStyle = '#0f1115'; ctx.fillRect(x0, 2, 1, h - 4);
    const lab = (sg.text ? 'TEXT' : sg.layout === 'wide' ? 'WIDE' : sg.layout === 'stacked' ? '2-UP' : sg.target === 'custom' ? 'MANUAL' : sg.target === 'face' ? 'FACE' : sg.target === 'centre' ? 'CENTRE' : spkShort(sg.target).toUpperCase())
      + (sg.scale > 1 && sg.layout !== 'stacked' ? ` ${sg.scale}×` : '') + (sg.layout === 'wide' && sg.bg === 'black' ? ' · BLACK' : '');
    if (ctx.measureText(lab).width < sw - 6) { ctx.fillStyle = '#0f1115'; ctx.fillText(lab, x0 + 4, h / 2); }
    if (S.frSel && S.frSel.cid === c.id && Math.abs(S.frSel.t0 - sg.t0) < 1e-3) { ctx.strokeStyle = '#ffd633'; ctx.lineWidth = 2; ctx.strokeRect(x0 + 1, 1, sw - 2, h - 2); }
  });
  for (const [a, b] of c.cuts || []) { ctx.fillStyle = 'rgba(15,17,21,.8)'; ctx.fillRect(X(a), 0, X(b) - X(a), h); }
  if (video) { const x = X(video.currentTime); if (x >= 0 && x <= w) { ctx.fillStyle = '#fff'; ctx.fillRect(x - 0.5, 0, 1.5, h); } }
  const title = $('#frame-tl-title'); if (title && !title.dataset.flash) title.textContent = `Framing · ${frameSummary(c)}`;
}
function bindLane() {
  const cv = $('#tl-frame'); if (!cv) return;
  cv.addEventListener('click', (e) => {
    const c = sel(); if (!c) return; const [t0, t1] = clipWindow(c); const t = canvasT(cv, e, t0, t1);
    if (t < c.in || t > c.out) { hideFramePop(); return; }
    const sg = segmentAt(resolveSegments(c), t); if (!sg) return;
    S.frSel = { cid: c.id, t0: sg.t0, t1: sg.t1 }; seek(Math.max(sg.t0 + 0.05, Math.min(t, sg.t1 - 0.05))); showFramePop(e.clientX, cv.getBoundingClientRect().top, c, sg); drawLane();
  });
  window.addEventListener('mousedown', (e) => { const pop = $('#frame-pop'); if (pop && !pop.classList.contains('hidden') && !pop.contains(e.target) && e.target !== cv) hideFramePop(); });
}
function hideFramePop() { $('#frame-pop')?.classList.add('hidden'); if (S.frSel) { S.frSel = null; drawLane(); } }
function showFramePop(x, yTop, c, sg) {
  const pop = $('#frame-pop'); const spk = frSpeakers(); const segs = resolveSegments(c); const i = segs.indexOf(sg); const next = segs[i + 1];
  const on = (cond) => cond ? 'on' : '';
  pop.innerHTML = `
    <div class="t">${fmt2(sg.t0)} → ${fmt2(sg.t1)} · ${(sg.t1 - sg.t0).toFixed(1)}s · ${sg.source}</div>
    <div class="row"><span class="lab">frame</span>${spk.map((s) => `<button data-a="spk" data-s="${esc(s)}" class="${on(sg.layout === 'single' && sg.target === s)}" style="border-left:3px solid ${spkColor(s)}">${esc(spkShort(s))}</button>`).join('')}
      <button data-a="face" class="${on(sg.layout === 'single' && sg.target === 'face')}" title="Follow the biggest face">face</button>
      <button data-a="centre" class="${on(sg.layout === 'single' && sg.target === 'centre')}">centre</button></div>
    <div class="row"><span class="lab">layout</span>
      <button data-a="single" class="${on(sg.layout === 'single')}">single</button>
      <button data-a="stacked" class="${on(sg.layout === 'stacked')}" title="Both people, one above the other">two-up</button>
      <button data-a="wide" class="${on(sg.layout === 'wide')}" title="The whole frame over a blurred fill, each shot auto-zoomed onto its text or its picture inside black bars (W)">wide</button>
      ${sg.layout === 'stacked' ? '<button data-a="swap" title="Swap who is on top">⇅ swap</button>' : ''}</div>
    ${sg.layout !== 'stacked' ? `<div class="row"><span class="lab">zoom</span>${[1, 1.5, 2, 2.5].map((z) => `<button data-a="zoom" data-z="${z}" class="${on(Math.abs((sg.scale || 1) - z) < 0.01)}" title="${z === 1 ? (sg.layout === 'wide' ? 'The whole frame' : 'The full-height crop') : `${z}× tighter — then drag the box on the video to place it`}">${z}×</button>`).join('')}${sg.layout === 'wide' ? '<button data-a="wideauto" title="Zoom each shot onto its text or its picture inside black bars">auto</button>' : ''}${sg.scale > 1 && ![1.5, 2, 2.5].some((z) => Math.abs(sg.scale - z) < 0.01) ? `<span class="small muted">${sg.scale}×</span>` : ''}</div>` : ''}
    ${sg.layout === 'wide' ? `<div class="row"><span class="lab">fill</span><button data-a="bg" data-bg="blur" class="${on(!sg.bg)}" title="A blurred copy of the frame above and below">blur</button><button data-a="bg" data-bg="black" class="${on(sg.bg === 'black')}" title="Plain black above and below">black</button></div>` : ''}
    <div class="row"><span class="lab">edit</span>
      <button data-a="split" title="Split this segment at the playhead (\\)">✂ split at playhead</button>
      ${next ? '<button data-a="merge" title="Make the next segment frame like this one">⤫ merge next</button>' : ''}
      ${sg.source === 'manual' ? '<button data-a="auto" title="Back to the automatic framing (G)">↺ auto</button>' : ''}</div>
    <div class="t">tip: drag the crop box on the video to place a single crop by hand</div>`;
  pop.classList.remove('hidden');
  const pw = pop.offsetWidth, ph = pop.offsetHeight;
  pop.style.left = clamp(x - pw / 2, 8, window.innerWidth - pw - 8) + 'px'; pop.style.top = Math.max(8, yTop - ph - 8) + 'px';
  $$('button', pop).forEach((b) => b.onclick = () => {
    const a = b.dataset.a; const cur = segmentAt(resolveSegments(c), (sg.t0 + sg.t1) / 2) || sg;
    if (a === 'spk') putOverride(c, sg.t0, sg.t1, { layout: 'single', target: b.dataset.s });
    else if (a === 'face' || a === 'centre') putOverride(c, sg.t0, sg.t1, { layout: 'single', target: a });
    else if (a === 'single') putOverride(c, sg.t0, sg.t1, { layout: 'single' });
    else if (a === 'stacked') putOverride(c, sg.t0, sg.t1, { layout: a });
    else if (a === 'wide' || a === 'wideauto') autoWide(c, sg);
    else if (a === 'zoom') putOverride(c, sg.t0, sg.t1, { layout: cur.layout === 'wide' ? 'wide' : 'single', scale: +b.dataset.z, y: cur.y ?? 0.5 });
    else if (a === 'bg') putOverride(c, sg.t0, sg.t1, { layout: 'wide', bg: b.dataset.bg });
    else if (a === 'swap') putOverride(c, sg.t0, sg.t1, { layout: 'stacked', order: [...(cur.order || ['S0', 'S1'])].reverse() });
    else if (a === 'split') { const p = video.currentTime; if (p - sg.t0 < 0.2 || sg.t1 - p < 0.2) { alert('Put the playhead inside this segment (at least 0.2 s from its edges) first.'); return; } const props = segProps(cur); putOverride(c, sg.t0, p, props); putOverride(c, p, sg.t1, props); }
    else if (a === 'merge' && next) putOverride(c, sg.t0, next.t1, segProps(cur));
    else if (a === 'auto') clearOverride(c, sg.t0, sg.t1);
    hideFramePop();
  });
}

function canvasT(cv, ev, t0, t1) { const r = cv.getBoundingClientRect(); return t0 + (ev.clientX - r.left) / r.width * (t1 - t0); }
function bindFullTimeline() {
  let down = null;
  tlFull.addEventListener('mousemove', (e) => { if (down) return; const t = canvasT(tlFull, e, 0, dur()); tlFull.classList.toggle('pointer', S.cands.some((c) => t >= c.in && t <= c.out)); });
  tlFull.addEventListener('mousedown', (e) => { const t = canvasT(tlFull, e, 0, dur()); const hit = S.cands.find((c) => t >= c.in && t <= c.out); down = { t, hit, x: e.clientX }; });
  window.addEventListener('mousemove', (e) => {
    if (!down) return; const t = canvasT(tlFull, e, 0, dur());
    if (!down.hit && Math.abs(e.clientX - down.x) > 6) { S.dragging = { kind: 'add', t0: down.t, t1: t }; drawFull(true); }
  });
  window.addEventListener('mouseup', (e) => {
    if (!down) return; const t = canvasT(tlFull, e, 0, dur());
    if (S.dragging?.kind === 'add') {
      const a = Math.min(S.dragging.t0, t), b = Math.max(S.dragging.t0, t); S.dragging = null;
      if (b - a >= 3) addSectionAt(a, b); else renderAll();
    } else if (Math.abs(e.clientX - down.x) <= 6) { if (down.hit && down.hit.id !== S.sel) select(down.hit.id); seek(t); }
    down = null;
  });
}
function bindClipTimeline() {
  let drag = null;
  const nearHandle = (e) => { const c = sel(); if (!c) return null; const [t0, t1] = clipWindow(c); const t = canvasT(tlClip, e, t0, t1); const px = (t1 - t0) / tlClip.clientWidth * 10; return Math.abs(t - c.in) < px ? 'in' : Math.abs(t - c.out) < px ? 'out' : null; };
  tlClip.addEventListener('mousemove', (e) => { if (!drag) tlClip.classList.toggle('grab', !!nearHandle(e)); });
  tlClip.addEventListener('mousedown', (e) => {
    const c = sel(); if (!c) return; const [t0, t1] = clipWindow(c); const t = canvasT(tlClip, e, t0, t1); const px = (t1 - t0) / tlClip.clientWidth * 10;
    if (Math.abs(t - c.in) < px) drag = 'in'; else if (Math.abs(t - c.out) < px) drag = 'out'; else { seek(t); drag = 'seek'; }
  });
  window.addEventListener('mousemove', (e) => {
    if (!drag) return; const c = sel(); const [t0, t1] = clipWindow(c); const t = canvasT(tlClip, e, t0, t1);
    if (drag === 'in') { c.in = clamp(snapIn(t, e.altKey), 0, c.out - 1); seek(c.in); }
    else if (drag === 'out') { c.out = clamp(snapOut(t, e.altKey), c.in + 1, dur()); seek(Math.max(c.in, c.out - 1.5)); }
    else if (drag === 'seek') seek(t);
    if (drag !== 'seek') { drawClip(); }
  });
  window.addEventListener('mouseup', () => { if (drag && drag !== 'seek') { const c = sel(); c.cuts = (c.cuts || []).filter(([a, b]) => a >= c.in && b <= c.out); markDirty(); renderAll(); } drag = null; });
}

// ---- transcript ----
function renderTranscript() {
  const el = $('#transcript'); const c = sel(); el.innerHTML = ''; if (!c) return;
  const [t0, t1] = [Math.max(0, c.in - 12), c.out + 12];
  const frag = document.createDocumentFragment(); let prevEnd = null; let inMarked = false, outMarked = false;
  const vis = [...(c.visuals || [])].sort((a, b) => a.t0 - b.t0); const placed = new Set();
  const selV = vis.find((v) => v.id === S.selVis);
  const wf = S.state.waveform; el.classList.toggle('wave', !!S.wave && !!wf?.peaks?.length);
  const amp = (w) => { if (!S.wave || !wf?.peaks) return null; const ps = wf.per_second || 50; let m = 0; for (let j = Math.floor(w.start * ps); j <= Math.ceil(w.end * ps); j++) m = Math.max(m, wf.peaks[j] || 0); return Math.round(Math.min(1, m) * 100); };
  S.words.forEach((w, i) => {
    if (w.end < t0 || w.start > t1) return;
    for (const v of vis) {
      if (placed.has(v.id) || w.start < v.t0 - 0.02) continue;
      placed.add(v.id);
      const m = document.createElement('button'); m.type = 'button'; m.className = `vmark k-${v.kind}${v.id === S.selVis ? ' sel' : ''}`; m.textContent = v.id;
      m.title = `${houseSpec().labels[v.kind] || v.kind} · ${fmt2(v.t0)}–${fmt2(v.t1)}`; m.onclick = (e) => { e.stopPropagation(); selVisual(v.id); };
      frag.appendChild(m);
    }
    if (!inMarked && w.start >= c.in - 0.001) { const e = document.createElement('span'); e.className = 'edge'; e.title = 'IN'; frag.appendChild(e); inMarked = true; }
    if (prevEnd !== null && w.start - prevEnd >= 0.5) { const g = document.createElement('span'); g.className = 'gap'; g.textContent = `·${(w.start - prevEnd).toFixed(1)}s·`; frag.appendChild(g); }
    const s = document.createElement('span'); s.className = 'w'; s.dataset.i = i; s.textContent = w.w;
    const inside = w.start >= c.in - 0.01 && w.end <= c.out + 0.01;
    if (inside) s.classList.add('in');
    if ((c.cuts || []).some(([a, b]) => w.start >= a - 0.01 && w.end <= b + 0.01)) s.classList.add('cut');
    if (S.selWords && i >= S.selWords[0] && i <= S.selWords[1]) s.classList.add('selq');
    if (w.edited) { s.classList.add('edited'); s.title = `was “${w.orig}” — double-click to edit`; }
    if (w.deleted) { s.classList.add('deleted'); s.textContent = w.orig; s.title = 'removed from captions — double-click to restore'; }
    if (selV && w.start >= selV.t0 - 0.02 && w.end <= selV.t1 + 0.02) s.classList.add('vspan');
    const am = amp(w); if (am != null) s.style.setProperty('--amp', am + '%');
    if ((c.word_notes || []).some((n) => n.at === 'w' + i)) { s.classList.add('noted'); s.title = (c.word_notes.filter((n) => n.at === 'w' + i).map((n) => n.text).join(' · ')); }
    frag.appendChild(s); frag.appendChild(document.createTextNode(' '));
    prevEnd = w.end;
    if (!outMarked && w.end >= c.out - 0.13) { const e = document.createElement('span'); e.className = 'edge'; e.title = 'OUT'; frag.appendChild(e); outMarked = true; }
  });
  el.appendChild(frag);
}
function bindTranscript() {
  const el = $('#transcript'); let anchor = null;
  el.addEventListener('mousedown', (e) => { const w = e.target.closest('.w'); if (!w) return; anchor = +w.dataset.i; S.selWords = null; });
  // Drag-select: extend to the word under the pointer; near the top/bottom edge the box scrolls itself.
  let lastY = 0, edgeTimer = null;
  const extendTo = (x, y) => { const w = document.elementFromPoint(x, y)?.closest?.('#transcript .w'); if (!w) return; const i = +w.dataset.i; if (i !== anchor) { S.selWords = [Math.min(anchor, i), Math.max(anchor, i)]; paintSel(); } };
  const edgeScroll = (x) => { clearInterval(edgeTimer); edgeTimer = setInterval(() => {
    if (anchor === null) { clearInterval(edgeTimer); return; }
    const er = el.getBoundingClientRect(); const d = lastY < er.top + 28 ? -1 : lastY > er.bottom - 28 ? 1 : 0;
    if (!d) { clearInterval(edgeTimer); return; }
    el.scrollTop += d * 14; extendTo(x, clamp(lastY, er.top + 4, er.bottom - 4));
  }, 30); };
  el.addEventListener('mousemove', (e) => { if (anchor === null || !(e.buttons & 1)) return; lastY = e.clientY; userScrollUntil = Date.now() + 4000; extendTo(e.clientX, e.clientY); edgeScroll(e.clientX); });
  el.addEventListener('mouseleave', (e) => { if (anchor !== null && (e.buttons & 1)) { lastY = e.clientY; edgeScroll(e.clientX); } });
  el.addEventListener('wheel', () => { userScrollUntil = Date.now() + 4000; }, { passive: true });
  el.addEventListener('mouseup', (e) => {
    clearInterval(edgeTimer);
    const w = e.target.closest('.w'); const had = S.selWords; anchor = null; if (!w) return; const i = +w.dataset.i; const wd = S.words[i]; const c = sel();
    if (had) { showWordPop(w, had[0], had[1]); return; } // drag-select finished: offer Cut
    if (e.shiftKey) { c.in = clamp(wd.start - 0.06, 0, c.out - 1); afterEdgeChange(c); seek(c.in); }
    else if (e.altKey || e.metaKey) { c.out = clamp(wd.end + 0.12, c.in + 1, dur()); afterEdgeChange(c); }
    else { seek(wd.start); showWordPop(w, i, i); }
  });
  el.addEventListener('dblclick', (e) => { const w = e.target.closest('.w'); if (w) { hideWordPop(); editWordInline(w, +w.dataset.i); } });
  el.addEventListener('scroll', hideWordPop);
  $('#tr-follow').onclick = () => { userScrollUntil = 0; lastActive = null; highlightWord(video.currentTime); };
  document.addEventListener('mousedown', (e) => { if (!e.target.closest('#word-pop') && !e.target.closest('#transcript .w')) hideWordPop(); });
}
async function saveWord(i, text) {
  try {
    const r = await api(RA('/word'), { i, w: text });
    S.words[i] = r.word; renderTranscript(); hideExact();
  } catch (e) { alert('Could not save the word: ' + e.message); }
}
function editWordInline(span, i) {
  const w = S.words[i]; const inp = document.createElement('input'); inp.className = 'wedit'; inp.value = w.deleted ? w.orig : w.w;
  inp.style.width = Math.max(60, inp.value.length * 9 + 20) + 'px';
  span.replaceWith(inp); inp.focus(); inp.select();
  let done = false;
  const finish = (save) => {
    if (done) return; done = true;
    const v = inp.value.trim();
    if (save && v !== (w.deleted ? '' : w.w)) saveWord(i, v === (w.orig ?? w.w) ? null : v); else renderTranscript();
  };
  inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); finish(true); } else if (e.key === 'Escape') finish(false); e.stopPropagation(); });
  inp.addEventListener('blur', () => finish(true));
}
function hideWordPop() { $('#word-pop')?.classList.add('hidden'); }
function showWordPop(anchorEl, i0, i1) {
  const pop = $('#word-pop'); const c = sel(); if (!pop || !c) return;
  const a = S.words[i0], b = S.words[i1]; const range = i1 > i0;
  const inCut = (c.cuts || []).some(([x, y]) => a.start >= x - 0.01 && b.end <= y + 0.01);
  pop.innerHTML = range
    ? `<span class="t">${i1 - i0 + 1} words · ${fmt2(a.start)}–${fmt2(b.end)}</span>
       <button class="primary" data-act="cut">${inCut ? 'Uncut' : 'Cut these out'}</button>
       <button data-act="in">Start here</button><button data-act="out">End here</button>
       <button data-act="add">New section from these</button>
       <button data-act="kinetic" title="Put these words on screen as a kinetic phrase">+ Kinetic phrase</button>
       <button data-act="punch" title="Punch in on the speaker over these words">+ Punch-in</button>
       <button data-act="bio" title="A name card while these words play">+ Bio card</button>
       <button data-act="note" title="Pin a note for the agent to these words">✎ Note</button>`
    : `<span class="t">${fmt2(a.start)}</span>
       <button data-act="play">▶ Play from here</button>
       <button class="primary" data-act="in">Start here</button><button class="primary" data-act="out">End here</button>
       <button data-act="edit" title="Fix the caption text for this word">✎ Fix word</button>
       <button data-act="del" title="${a.deleted ? 'Restore this word in the captions' : 'Leave this word out of the captions (timing is kept)'}">${a.deleted ? 'Restore' : 'Hide word'}</button>
       <button data-act="note" title="Pin a note for the agent to this word">✎ Note</button>`;
  pop.classList.remove('hidden');
  const r = anchorEl.getBoundingClientRect(); const pw = pop.offsetWidth;
  pop.style.left = clamp(r.left, 8, window.innerWidth - pw - 8) + 'px';
  pop.style.top = (r.top - pop.offsetHeight - 6 > 0 ? r.top - pop.offsetHeight - 6 : r.bottom + 6) + 'px';
  $$('button', pop).forEach((btn) => btn.onclick = () => {
    const act = btn.dataset.act;
    if (act === 'play') { seek(a.start); video.play(); }
    else if (act === 'in') { c.in = clamp(a.start - 0.06, 0, c.out - 1); afterEdgeChange(c); seek(c.in); }
    else if (act === 'out') { c.out = clamp(b.end + 0.12, c.in + 1, dur()); afterEdgeChange(c); }
    else if (act === 'cut') { S.selWords = [i0, i1]; toggleCut(); }
    else if (act === 'add') { S.selWords = null; addSectionAt(a.start, b.end); }
    else if (['kinetic', 'punch', 'bio'].includes(act)) { S.selWords = [i0, i1]; hideWordPop(); addVisual(act); return; }
    else if (act === 'note') { const t = prompt(`Note to the agent about “${S.words.slice(i0, i1 + 1).map((x) => x.w).join(' ')}”:`); if (t) { c.word_notes = [...(c.word_notes || []), { at: 'w' + i0, text: t, status: 'open' }]; markDirty(); renderTranscript(); renderList(); } }
    else if (act === 'edit') { hideWordPop(); editWordInline(anchorEl, i0); return; }
    else if (act === 'del') saveWord(i0, a.deleted ? null : '');
    hideWordPop();
  });
}
function paintSel() { $$('#transcript .w').forEach((s) => { const i = +s.dataset.i; s.classList.toggle('selq', !!(S.selWords && i >= S.selWords[0] && i <= S.selWords[1])); }); }
let lastActive = null;
function highlightWord(t) {
  const el = $('#transcript'); if (!el) return;
  let idx = -1; for (let i = 0; i < S.words.length; i++) { const w = S.words[i]; if (w.start <= t && t < w.end + 0.05) { idx = i; break; } if (w.start > t) break; }
  if (idx === lastActive) return; lastActive = idx;
  $$('#transcript .w.active').forEach((s) => s.classList.remove('active'));
  if (idx >= 0) { const s = el.querySelector(`.w[data-i="${idx}"]`); if (s) { s.classList.add('active'); followWord(el, s); } }
}
// Keep the playing word in view by scrolling the transcript box only (scrollIntoView also dragged the page),
// and never while the reviewer is scrolling or selecting — follow resumes 4 s after their last scroll.
let userScrollUntil = 0;
function followWord(el, s) {
  if (Date.now() < userScrollUntil || S.selWords) return;
  const r = s.getBoundingClientRect(), er = el.getBoundingClientRect();
  if (r.top < er.top + 8 || r.bottom > er.bottom - 8) el.scrollTo({ top: el.scrollTop + (r.top - er.top) - el.clientHeight / 3, behavior: 'smooth' });
}
function toggleCut() {
  const c = sel(); if (!c || !S.selWords) return;
  const a = S.words[S.selWords[0]].start, b = S.words[S.selWords[1]].end;
  const existing = (c.cuts || []).findIndex(([x, y]) => a >= x - 0.01 && b <= y + 0.01);
  if (existing >= 0) c.cuts.splice(existing, 1);
  else { c.cuts = (c.cuts || []).filter(([x, y]) => y <= a || x >= b); c.cuts.push([Math.max(c.in, a - 0.0), Math.min(c.out, b + 0.0)]); c.cuts.sort((p, q) => p[0] - q[0]); }
  S.selWords = null; markDirty(); renderAll();
}

// ---- candidate list + card ----
function select(id) { S.sel = id; S.selWords = null; S.selVis = null; lastActive = null; renderAll(); }
function renderList() {
  const el = $('#cand-list'); const home = $('#transcript-home');
  $('#script').appendChild(home); home.classList.add('hidden');   // park the word editor before the blocks are rebuilt
  el.innerHTML = '';
  $('#script-count').textContent = `${S.cands.length} clips · want ${S.state.inputs?.count || '?'}`;
  for (const c of S.cands) {
    const d = document.createElement('div'); d.className = 'block ' + c.status + (c.id === S.sel ? ' sel' : '');
    const sc = S.selfcheck?.clips?.[c.id]; const lo = sc ? Math.min(...Object.values(sc.scores).map((x) => x.score)) : null;
    const nv = (c.visuals || []).length; const nn = (c.word_notes || []).length + (c.note ? 1 : 0);
    d.innerHTML = `<div class="bh"><span class="dot ${c.added ? 'added' : c.status}" title="${c.added ? 'added · ' : ''}${esc(c.status)}"></span><span class="id">${esc(c.id)}</span><span class="t">${esc(c.title || c.hook || c.id)}</span>${lo != null ? `<span class="sc ${lo >= 8 ? 'ok' : 'warn'}" title="self-check: lowest aspect score">${lo}</span>` : ''}</div>
      <div class="bh"><span>${fmt(c.in)} → ${fmt(c.out)} · ${keptDur(c).toFixed(0)} s</span>${nv ? `<span>· ${nv} visual${nv > 1 ? 's' : ''}</span>` : ''}${nn ? `<span>· ${nn} note${nn > 1 ? 's' : ''}</span>` : ''}<span class="spacer"></span><span class="rank">#${c.rank}</span></div>`;
    if (c.id === S.sel) { d.appendChild(home); home.classList.remove('hidden'); }
    else { const pv = document.createElement('div'); pv.className = 'preview-text'; pv.textContent = clipText(c, 40); d.appendChild(pv); d.onclick = () => { select(c.id); seek(c.in); }; }
    el.appendChild(d);
  }
  const selEl = $('.block.sel', el); if (selEl && !S.listScrolled) { selEl.scrollIntoView({ block: 'nearest' }); }
}
function clipText(c, n) { return S.words.filter((w) => w.start >= c.in - 0.01 && w.end <= c.out + 0.01).slice(0, n).map((w) => w.w).join(' '); }
// ---------- visuals: kinetic phrases, bio cards, punch-ins ----------
// Mirrors reel/visuals.py: a value comes from the house defaults, then the brand kit, then "apply to all like this"
// (candidates.house_overrides), then the visual's own `set` — and the inspector says which.
const VIS_SRC = { house: ['house', 'house'], brand: ['brand kit', 'brand'], all: ['apply-all', 'all'], here: ['set here', 'here'] };
function houseSpec() { return S.state.house || { defaults: {}, brand_map: {}, labels: {}, fields: {} }; }
function resolveVisual(v) {
  const hs = houseSpec(); const vals = { ...(hs.defaults[v.kind] || {}) }; const src = Object.fromEntries(Object.keys(vals).map((k) => [k, 'house']));
  for (const [f, [a, b]] of Object.entries(hs.brand_map[v.kind] || {})) { const x = S.state.brand?.[a]?.[b]; if (x) { vals[f] = x; src[f] = 'brand'; } }
  for (const [k, x] of Object.entries((S.houseOverrides || {})[v.kind] || {})) if (k in vals) { vals[k] = x; src[k] = 'all'; }
  for (const [k, x] of Object.entries(v.set || {})) if (k in vals) { vals[k] = x; src[k] = 'here'; }
  return { vals, src };
}
function outAt(c, t) { let acc = 0; for (const [a, b] of keptRanges(c)) { if (t < a) return acc; if (t <= b) return acc + (t - a); acc += b - a; } return acc; }
function springStep(u, w, z) { if (u <= 0) return 0; const wd = w * Math.sqrt(1 - z * z); return 1 - Math.exp(-z * w * u) * (Math.cos(wd * u) + (z / Math.sqrt(1 - z * z)) * Math.sin(wd * u)); }
function visualsAt(c, t, kind) { return (c.visuals || []).filter((v) => (!kind || v.kind === kind) && t >= v.t0 && t <= v.t1); }
function nextVisualId(c, kind) { const pre = kind === 'punch' ? 'P' : 'V'; let n = 1; const ids = new Set((c.visuals || []).map((v) => v.id)); while (ids.has(`${pre}-${String(n).padStart(2, '0')}`)) n++; return `${pre}-${String(n).padStart(2, '0')}`; }
function selVisual(id) { S.selVis = id; const c = sel(); const v = (c?.visuals || []).find((x) => x.id === id); if (v && video) { video.pause(); seek(v.t0 + 0.05); } renderCard(); renderTranscript(); drawVisLanes(); }
function addVisual(kind) {
  const c = sel(); if (!c) return;
  let t0, t1, text = '';
  if (S.selWords) { const [i0, i1] = S.selWords; t0 = S.words[i0].start; t1 = S.words[i1].end; text = S.words.slice(i0, i1 + 1).map((w) => w.w).join(' '); }
  else { t0 = video ? video.currentTime : c.in; t1 = t0 + (kind === 'bio' ? 3.5 : 1.6); }
  const [a, b] = keptRanges(c).find(([x, y]) => t0 >= x - 0.05 && t0 <= y) || keptRanges(c)[0];
  t0 = clamp(t0, a, b - 0.3); t1 = clamp(t1, t0 + 0.3, b);
  const set = kind === 'kinetic' ? { text: text.replace(/[।,.!?]+$/u, '') } : kind === 'bio' ? { name: text || '[name]', role: '[role line]' } : {};
  const v = { id: nextVisualId(c, kind), kind, t0: +t0.toFixed(3), t1: +t1.toFixed(3), set };
  c.visuals = [...(c.visuals || []), v].sort((x, y) => x.t0 - y.t0);
  S.selWords = null; markDirty(); selVisual(v.id); renderList();
}
function visualCard(c, v) {
  const hs = houseSpec(); const { vals, src } = resolveVisual(v); const fields = hs.fields[v.kind] || {};
  const count = (k) => Object.values(src).filter((x) => x === k).length;
  const row = (k) => {
    const f = fields[k]; if (!f) return ''; const val = vals[k]; const [lab, cls] = VIS_SRC[src[k]] || VIS_SRC.house;
    let input;
    if (f.type === 'enum') input = `<select data-vk="${k}">${f.options.map((o) => `<option ${o === val ? 'selected' : ''}>${esc(o)}</option>`).join('')}</select>`;
    else if (f.type === 'bool') input = `<input type="checkbox" data-vk="${k}" ${val ? 'checked' : ''} style="width:auto">`;
    else if (f.type === 'float') input = `<input type="number" data-vk="${k}" step="0.01" min="${f.min}" max="${f.max}" value="${val}">`;
    else if (f.type === 'hex') input = `<span style="display:flex;gap:6px;align-items:center"><input type="color" data-vk="${k}" value="${esc(val)}" style="width:36px;padding:0;height:28px"><span class="mono tiny">${esc(val)}</span></span>`;
    else input = `<input data-vk="${k}" value="${esc(val ?? '')}">`;
    return `<div class="vrow"><span class="tiny muted">${esc(k)}</span>${input}<span class="src ${cls}" title="${src[k] === 'here' ? 'click to reset to the inherited value' : 'inherited'}" data-reset="${src[k] === 'here' ? k : ''}">${lab}</span></div>`;
  };
  const groups = v.kind === 'punch' ? [['FRAME', ['zoom', 'in', 'out', 'anchor_y']], ['LOOK', ['spring', 'shake', 'shake_speed']]]
    : v.kind === 'bio' ? [['SUBJECT', ['name', 'role']], ['FRAME', ['corner']], ['LOOK', ['face', 'plate', 'accent', 'color']]]
      : [['SUBJECT', ['text']], ['FRAME', ['y', 'stagger']], ['LOOK', ['face', 'color', 'highlight', 'underline', 'spring', 'shake']]];
  const notes = (c.word_notes || []).filter((n) => n.at === v.id);
  return `<div class="vhead"><button class="small ghost" id="v-back" title="Back to the clip">←</button><span class="id">${esc(v.id)}</span><b>${esc(hs.labels[v.kind] || v.kind)}</b></div>
    <div class="tiny muted" style="margin-top:4px">${fmt2(v.t0)} → ${fmt2(v.t1)} · ${(v.t1 - v.t0).toFixed(1)} s · output ${outAt(c, v.t0).toFixed(1)} s</div>
    <div class="srcrow"><span class="src here">${count('here')} set here</span><span class="src brand">${count('brand')} from brand kit</span><span class="src all">${count('all')} from apply-all</span><span class="src house">${count('house')} house</span></div>
    ${groups.map(([g, ks]) => `<div class="grp">${g}</div>${ks.map(row).join('')}`).join('')}
    <div class="grp">TIMING</div>
    <div class="actions" style="justify-content:flex-start"><button class="small" id="v-start">Start at playhead</button><button class="small" id="v-end">End at playhead</button></div>
    <div class="grp">NOTES ON ${esc(v.id)}</div>
    ${notes.map((n) => `<div class="tiny" style="padding:4px 0">${esc(n.text)} <span class="src ${n.status === 'done' ? 'brand' : 'here'}">${esc(n.status)}</span></div>`).join('') || '<div class="tiny muted">none yet</div>'}
    <div class="actions" style="justify-content:flex-start"><button class="small" id="v-note">+ Note to agent</button><button class="small" id="v-all" title="Every ${esc(v.kind)} in this run takes the values set here">Apply to all like this</button><button class="small danger" id="v-del">Remove</button></div>`;
}
function bindVisualCard(el, c, v) {
  $('#v-back', el).onclick = () => { S.selVis = null; renderCard(); renderTranscript(); drawVisLanes(); };
  $$('[data-vk]', el).forEach((inp) => inp.addEventListener('change', () => {
    const k = inp.dataset.vk; const f = houseSpec().fields[v.kind][k];
    let x = f.type === 'bool' ? inp.checked : f.type === 'float' ? clamp(+inp.value, f.min, f.max) : f.type === 'hex' ? inp.value.toUpperCase() : inp.value;
    v.set = { ...(v.set || {}), [k]: x }; markDirty(); renderCard(); drawVisLanes(); drawPreview();
  }));
  $$('[data-reset]', el).forEach((b) => { if (b.dataset.reset) b.onclick = () => { const k = b.dataset.reset; const st = { ...(v.set || {}) }; delete st[k]; v.set = st; markDirty(); renderCard(); drawPreview(); }; });
  $('#v-start', el).onclick = () => { v.t0 = +clamp(video.currentTime, c.in, v.t1 - 0.2).toFixed(3); markDirty(); renderCard(); drawVisLanes(); renderTranscript(); };
  $('#v-end', el).onclick = () => { v.t1 = +clamp(video.currentTime, v.t0 + 0.2, c.out).toFixed(3); markDirty(); renderCard(); drawVisLanes(); renderTranscript(); };
  $('#v-del', el).onclick = () => { if (!confirm(`Remove ${v.id}?`)) return; c.visuals = c.visuals.filter((x) => x !== v); S.selVis = null; markDirty(); renderAll(); };
  $('#v-all', el).onclick = () => { S.houseOverrides = { ...(S.houseOverrides || {}), [v.kind]: { ...((S.houseOverrides || {})[v.kind] || {}), ...Object.fromEntries(Object.entries(v.set || {}).filter(([k]) => !['text', 'name', 'role'].includes(k))) } }; markDirty(); renderCard(); drawPreview(); };
  $('#v-note', el).onclick = () => { const t = prompt(`Note to the agent about ${v.id}:`); if (!t) return; c.word_notes = [...(c.word_notes || []), { at: v.id, text: t, status: 'open' }]; markDirty(); renderCard(); renderList(); };
}
// Lanes under the framing lane, on the same source-time axis as the clip timeline: overlays · motion · sound.
function laneBlocks(c) {
  const ov = c.overlay || {}; const cfg = capCfg(c); const blocks = [];
  if (c.title && cfg.title !== false) blocks.push({ row: 0, a: c.in, b: sourceAt(c, 2.6), label: ov.title === 'spring' ? 'title · spring' : 'title', kind: 'title', id: 'T-1' });
  for (const v of c.visuals || []) blocks.push({ row: v.kind === 'punch' ? 1 : 0, a: v.t0, b: v.t1, label: `${v.id} ${v.kind === 'punch' ? 'punch' + (resolveVisual(v).vals.shake > 0 ? '+shake' : '') : v.kind}`, kind: v.kind, id: v.id });
  if (ov.sfx) {
    if (c.title && cfg.title !== false) blocks.push({ row: 2, a: c.in + 0.12, b: c.in + 0.6, label: 'pop', kind: 'sfx' });
    for (const [a] of keptRanges(c).slice(1)) blocks.push({ row: 2, a: a - 0.45, b: a + 0.2, label: 'whoosh', kind: 'sfx' });
    for (const v of c.visuals || []) { if (v.kind !== 'punch') blocks.push({ row: 2, a: v.t0, b: v.t0 + 0.4, label: 'pop', kind: 'sfx' }); else if (resolveVisual(v).vals.shake > 0) blocks.push({ row: 2, a: v.t0, b: v.t0 + 0.5, label: 'thump', kind: 'sfx' }); }
  }
  return blocks;
}
const LANE_COL = { title: ['#2a2512', '#b39700', '#ffd24a'], kinetic: ['#2a2512', '#b39700', '#ffd24a'], bio: ['#2a2512', '#b39700', '#ffd24a'], punch: ['#1f2a22', '#2c5a45', '#48d597'], sfx: ['#2e2014', '#5a4426', '#f0a742'] };
function drawVisLanes() {
  const cv = $('#tl-lanes'); if (!cv) return; const c = sel(); const { w, h, ctx } = fitCanvas(cv);
  ctx.clearRect(0, 0, w, h); ctx.fillStyle = '#161a21'; ctx.fillRect(0, 0, w, h); if (!c) return;
  const [t0, t1] = clipWindow(c); const X = (t) => (t - t0) / (t1 - t0) * w; const rh = h / 3;
  ctx.fillStyle = 'rgba(15,17,21,.65)'; ctx.fillRect(0, 0, X(c.in), h); ctx.fillRect(X(c.out), 0, w - X(c.out), h);
  ctx.font = '10px ui-monospace, monospace'; ctx.textBaseline = 'middle';
  ['overlays', 'motion', 'sound'].forEach((n, i) => { ctx.fillStyle = '#3a4150'; ctx.fillText(n, 4, i * rh + rh / 2); });
  S.laneHits = [];
  for (const b of laneBlocks(c)) {
    const x0 = X(b.a), x1 = Math.max(X(b.b), x0 + 6), y = b.row * rh + 3; const [bg, bd, fg] = LANE_COL[b.kind];
    const on = b.id && b.id === S.selVis;
    ctx.fillStyle = on ? bd : bg; ctx.fillRect(x0, y, x1 - x0, rh - 6); ctx.strokeStyle = bd; ctx.strokeRect(x0 + .5, y + .5, x1 - x0 - 1, rh - 7);
    ctx.fillStyle = on ? '#1a1400' : fg; ctx.save(); ctx.beginPath(); ctx.rect(x0, y, x1 - x0, rh - 6); ctx.clip(); ctx.fillText(b.label, x0 + 4, y + (rh - 6) / 2); ctx.restore();
    if (b.id) S.laneHits.push({ x0, x1, y0: y, y1: y + rh - 6, id: b.id, kind: b.kind });
  }
  if (video) { const px = X(video.currentTime); ctx.fillStyle = '#ff7a7a'; ctx.fillRect(px, 0, 1, h); }
}
function bindVisLanes() {
  const cv = $('#tl-lanes'); if (!cv) return;
  cv.addEventListener('click', (e) => {
    const r = cv.getBoundingClientRect(); const x = e.clientX - r.left, y = e.clientY - r.top;
    const hit = (S.laneHits || []).find((b) => x >= b.x0 && x <= b.x1 && y >= b.y0 && y <= b.y1);
    if (hit?.kind === 'title') { S.selVis = null; S.capsOpen = true; renderCard(); return; }
    if (hit) { selVisual(hit.id); return; }
    const c = sel(); if (!c) return; const [t0, t1] = clipWindow(c); seek(t0 + x / r.width * (t1 - t0));
  });
}
// Preview: punch-in zoom on the crop, kinetic phrases and bio cards drawn over the frame (the renderer's twins).
function punchZoom(c, t) {
  let z = 1;
  for (const v of visualsAt(c, t, 'punch')) {
    const { vals } = resolveVisual(v); const [w, zz] = SPRINGS[vals.spring] || SPRINGS.default;
    const up = springStep(t - v.t0, w, zz); const down = springStep(t - Math.max(v.t0, v.t1 - vals.out), w, zz);
    z += (vals.zoom - 1) * up * (1 - down);
  }
  return z;
}
function drawVisuals(ctx, W, H, c, t) {
  for (const v of visualsAt(c, t)) {
    if (v.kind === 'punch') continue;
    const { vals } = resolveVisual(v); const u = t - v.t0; const left = v.t1 - t; const fade = Math.min(1, left / 0.25);
    ctx.save(); ctx.globalAlpha = Math.max(0, fade);
    if (v.kind === 'kinetic') {
      const words = (vals.text || '').split(/\s+/).filter(Boolean); const px = H * 0.048; const [w, z] = SPRINGS[vals.spring] || SPRINGS.snappy;
      ctx.font = `800 ${px}px "${vals.face}", "Noto Sans Devanagari", sans-serif`; ctx.textBaseline = 'alphabetic';
      const gap = px * 0.3; const widths = words.map((x) => ctx.measureText(x).width); const total = widths.reduce((s, x) => s + x, 0) + gap * Math.max(0, words.length - 1);
      let x = (W - total) / 2; const y = H * vals.y + px;
      words.forEach((word, i) => {
        const a = u - i * vals.stagger > 0 ? Math.min(1, (u - i * vals.stagger) / 0.1) : 0;
        ctx.globalAlpha = a * Math.max(0, fade); const dy = (1 - Math.min(1.2, springStep(u - i * vals.stagger, w, z))) * px * 0.6;
        ctx.lineWidth = px / 7; ctx.strokeStyle = '#000'; ctx.strokeText(word, x, y + dy);
        ctx.fillStyle = i === words.length - 1 ? vals.highlight : vals.color; ctx.fillText(word, x, y + dy); x += widths[i] + gap;
      });
      if (vals.underline) { const k = springStep(u - words.length * vals.stagger, w, z); ctx.globalAlpha = Math.max(0, fade); ctx.fillStyle = vals.highlight; ctx.fillRect(W * 0.15, y + px * 0.28, W * 0.7 * Math.max(0, Math.min(1, k)), Math.max(2, px * 0.08)); }
    } else if (v.kind === 'bio') {
      const px = H * 0.030; const k = springStep(u, 12, 0.8); const left0 = vals.corner !== 'lower-right';
      ctx.font = `800 ${px}px "${vals.face}", "Noto Sans Devanagari", sans-serif`; const nw = ctx.measureText(vals.name || '').width;
      ctx.font = `${px * 0.62}px "${vals.face}", sans-serif`; const rw = ctx.measureText(vals.role || '').width;
      const bw = Math.max(nw, rw) + px * 1.6, bh = px * 2.2; const top = H * (vals.corner === 'upper-left' ? 0.14 : 0.47);
      const x0 = (left0 ? W * 0.06 : W - W * 0.06 - bw) + (1 - k) * (left0 ? -W * 0.2 : W * 0.2);
      ctx.globalAlpha = Math.min(1, u / 0.12) * Math.max(0, Math.min(1, left / 0.3));
      ctx.fillStyle = vals.plate; ctx.fillRect(x0, top, bw, bh); ctx.fillStyle = vals.accent; ctx.fillRect(left0 ? x0 : x0 + bw - px * 0.22, top, px * 0.22, bh);
      ctx.fillStyle = vals.color; ctx.textBaseline = 'top'; ctx.font = `800 ${px}px "${vals.face}", "Noto Sans Devanagari", sans-serif`; ctx.fillText(vals.name || '', x0 + px * 0.8, top + px * 0.3);
      ctx.font = `${px * 0.62}px "${vals.face}", sans-serif`; ctx.globalAlpha *= 0.8; ctx.fillText(vals.role || '', x0 + px * 0.8, top + px * 1.4);
    }
    ctx.restore();
  }
}
// Top bar: self-check warnings for every clip, and the version.
function topActions(st) {
  const sc = S.selfcheck?.clips || {}; const warns = [];
  for (const [cid, r] of Object.entries(sc)) for (const [asp, a] of Object.entries(r.scores || {})) if (a.score < 8) for (const e of a.evidence || []) warns.push({ cid, asp, ot: e.ot, note: e.note });
  S.warns = warns;
  return `<span class="topbadge ${warns.length ? '' : 'ok'}" id="warn-badge" title="Self-check findings below 8">⚠ ${warns.length}</span><span class="pill">v${st.review_version || 1}</span><span class="pill reel">${esc(st.phase)}${st.running ? ' · ' + esc(st.running) : ''}</span>`;
}
function toggleWarnPop() {
  let pop = $('#warn-pop'); if (pop) { pop.remove(); return; }
  pop = document.createElement('div'); pop.id = 'warn-pop';
  pop.innerHTML = `<span class="tiny muted">From the self-check · click to jump</span>${(S.warns || []).map((w, i) => `<div class="wr" data-i="${i}"><span class="mono">${esc(w.cid)}</span><span class="mono">${(+w.ot).toFixed(1)}s</span><span>${esc(w.note)}</span></div>`).join('') || '<span class="tiny">No findings below 8.</span>'}`;
  document.body.appendChild(pop);
  $$('.wr', pop).forEach((r) => r.onclick = () => { const w = S.warns[+r.dataset.i]; select(w.cid); const c = sel(); seek(sourceAt(c, +w.ot)); pop.remove(); });
}

// ---------- export for the editor's NLE ----------
function exportPanel(c) {
  const st = S.state; const ex = st.export; const busy = st.running === 'export';
  const last = (S.lastLog || '');
  const mine = ex && ex.clip === c.id;
  const vok = mine ? (ex.verify || {}).ok : null;
  return `<div class="export-box">
    <div class="actions" style="justify-content:flex-start;margin:8px 0 0">
      <button class="small" id="c-export" ${busy ? 'disabled' : ''} title="Approves this clip and writes a timeline package for DaVinci Resolve (FCPXML) and Premiere Pro (XML): the framed picture, graphics as clips, SFX, captions as SRT, punch-ins as keyframes, markers">${busy ? 'Exporting…' : '⇪ Export for the editor'}</button>
      ${busy ? `<span class="tiny muted">${esc(last)}</span>` : ''}
    </div>
    ${mine ? `<div class="tiny" style="margin-top:6px;line-height:1.5">
      <b>Package ready</b> — ${ex.graphics} graphic${ex.graphics === 1 ? '' : 's'} · ${ex.sfx} SFX · ${ex.captions} captions · ${ex.markers} markers<br>
      <span class="mono">${esc(ex.package.split('/').slice(-3).join('/'))}</span><br>
      <span class="src ${vok ? 'brand' : 'here'}">${vok ? 'read back frame-exact by 2 independent readers' : 'check verify.json'}</span>
      <span class="src house">not yet opened in an NLE</span>
      <div class="actions" style="justify-content:flex-start;margin-top:6px"><button class="small" id="c-reveal">Open folder</button></div>
    </div>` : ''}
    ${st.error && !busy && S.exportTried ? `<div class="tiny" style="color:var(--bad);margin-top:6px">${esc(st.error)}</div>` : ''}
  </div>`;
}
function bindExportPanel(el, c) {
  const b = $('#c-export', el); if (b) b.onclick = async () => {
    if (!confirm(`Approve ${c.id} and export it for the editor?\n\nThe framed picture is rendered once; the title, kinetic phrases and bio cards become separate clips with transparency; captions, SFX and punch-ins stay editable in Resolve or Premiere.`)) return;
    S.exportTried = true;
    try { await api(RA('/export'), { clip: c.id, review: reviewObject(false) }); toast('Exporting — this takes about a minute'); } catch (e) { alert('Export failed: ' + e.message); }
    refresh();
  };
  const r = $('#c-reveal', el); if (r) r.onclick = () => api(RA('/reveal'), { path: S.state.export.package }).catch(() => {});
}

function renderCard() {
  const el = $('#card'); const c = sel(); if (!c) { el.innerHTML = '<p class="muted">No candidate selected.</p>'; return; }
  const sv = (c.visuals || []).find((v) => v.id === S.selVis);
  if (sv) { el.innerHTML = visualCard(c, sv); bindVisualCard(el, c, sv); return; }
  const capSrc = (() => { const own = Object.keys(c.captions || {}).length; const kit = S.state.brand ? Object.keys(S.state.caption_defaults || {}).length - own : 0; return { own, kit: Math.max(0, kit) }; })();
  const prevItem = (S.state.previous_review?.items || []).find((i) => i.id === c.id);
  const changed = prevItem ? [['in', prevItem.in, c.in], ['out', prevItem.out, c.out], ['title', prevItem.title, c.title], ['visuals', (prevItem.visuals || []).length, (c.visuals || []).length]].filter(([, a, b]) => JSON.stringify(a) !== JSON.stringify(b)) : [];
  const notes = (c.word_notes || []);
  el.innerHTML = `
    <h3>${esc(c.id)} · rank ${c.rank}</h3>
    <div class="meta">${fmt2(c.in)} → ${fmt2(c.out)} · ${keptDur(c).toFixed(1)}s${(c.cuts || []).length ? ` · ${c.cuts.length} internal cut(s)` : ''}${c.snap_note ? ` · ${esc(c.snap_note)}` : ''}</div>
    <div class="seg">
      <button class="approve ${c.status === 'approve' ? 'on' : ''}" data-st="approve" title="A">Approve</button>
      <button class="maybe ${c.status === 'maybe' ? 'on' : ''}" data-st="maybe" title="M">Maybe</button>
      <button class="reject ${c.status === 'reject' ? 'on' : ''}" data-st="reject" title="R">Reject</button>
    </div>
    <label>On-screen title <input id="c-title" value="${esc(c.title)}" placeholder="max ~6 words"></label>
    <div class="row2">
      <label>Aspect <select id="c-aspect">${Object.keys(ASPECT).map((a) => `<option ${a === c.aspect ? 'selected' : ''}>${a}</option>`).join('')}</select></label>
      <label>Framing <select id="c-framing"><option value="auto" ${c.framing_mode !== 'centre' ? 'selected' : ''}>auto (${Object.keys(frSides()).length ? 'follow speaker' : 'face track'})</option><option value="centre" ${c.framing_mode === 'centre' ? 'selected' : ''}>centre crop</option></select></label>
    </div>
    ${exportPanel(c)}
    ${changed.length ? `<div class="tiny muted" style="margin-top:6px">Changed since v${(S.state.review_version || 2) - 1}: ${changed.map(([k, a, b]) => `${k} ${esc(String(typeof a === 'number' && k !== 'visuals' ? fmt2(a) : a))} → ${esc(String(typeof b === 'number' && k !== 'visuals' ? fmt2(b) : b))}`).join(' · ')}</div>` : ''}
    ${selfcheckPanel(c)}
    <div class="grp">VISUALS</div>
    <div class="vlist">${(c.visuals || []).map((v) => `<button class="small vbtn" data-vis="${esc(v.id)}"><span class="mono">${esc(v.id)}</span> ${esc(houseSpec().labels[v.kind] || v.kind)} · ${fmt2(v.t0)}</button>`).join('') || '<span class="tiny muted">none — select words in the script, then + Kinetic phrase / + Punch-in / + Bio card, or ask the agent in a note</span>'}</div>
    <div class="actions" style="justify-content:flex-start"><button class="small" data-addv="kinetic">+ Kinetic</button><button class="small" data-addv="punch">+ Punch-in</button><button class="small" data-addv="bio">+ Bio card</button></div>
    <div class="grp">FRAME</div>
    ${framingPanel(c)}
    <div class="grp">SUBJECT</div>
    <div class="trim">
      <span class="lab" title="◀ ▶ move one word at a time">Start</span>
      <div class="ctls"><button data-e="in" data-d="-1" title="One word earlier (extends the clip)">◀</button><button data-e="in" data-d="1" title="One word later (trims)">▶</button><button data-e="in" data-d="0" title="Move the start to where the playhead is (I)">⌖ playhead</button><span class="tc">${fmt2(c.in)}</span></div>
      <span class="lab">End</span>
      <div class="ctls"><button data-e="out" data-d="-1" title="One word earlier (trims)">◀</button><button data-e="out" data-d="1" title="One word later (extends the clip)">▶</button><button data-e="out" data-d="0" title="Move the end to where the playhead is (O)">⌖ playhead</button><span class="tc">${fmt2(c.out)}</span></div>
    </div>
    <div class="cover">
      <span class="lab">Cover</span>
      <div class="pic">${c.cover != null ? `<img id="c-cover-img" alt="cover frame" src="${coverSrc(c)}">` : '<span class="tiny muted">auto<br>first frame</span>'}</div>
      <div class="ctls">
        <button id="c-cover-set" title="Use the frame under the playhead as this reel's thumbnail">⌖ Use playhead</button>
        ${c.cover != null ? `<button id="c-cover-go" title="Jump to the cover frame">${fmt2(c.cover)}</button><button id="c-cover-auto" title="Go back to the automatic cover">Auto</button>` : ''}
      </div>
    </div>
    <div class="thumbs">
      <span>Start point</span><button class="up ${c.ratings.start === 1 ? 'on' : ''}" data-r="start" data-v="1">👍</button><button class="down ${c.ratings.start === -1 ? 'on' : ''}" data-r="start" data-v="-1">👎</button>
      <span>End point</span><button class="up ${c.ratings.end === 1 ? 'on' : ''}" data-r="end" data-v="1">👍</button><button class="down ${c.ratings.end === -1 ? 'on' : ''}" data-r="end" data-v="-1">👎</button>
      <span>Framing</span><button class="up ${c.ratings.framing === 1 ? 'on' : ''}" data-r="framing" data-v="1">👍</button><button class="down ${c.ratings.framing === -1 ? 'on' : ''}" data-r="framing" data-v="-1">👎</button>
    </div>
    <div class="grp">LOOK <span class="src here">${capSrc.own} set here</span>${S.state.brand ? `<span class="src brand">brand kit</span>` : ''}</div>
    ${captionPanel(c)}
    <div class="grp">NOTES · ${notes.length}</div>
    ${notes.map((n) => `<div class="tiny" style="padding:3px 0"><span class="mono">${esc(n.at.startsWith('w') ? '“' + (S.words[+n.at.slice(1)]?.w || '') + '”' : n.at)}</span> ${esc(n.text)} <span class="src ${n.status === 'done' ? 'brand' : 'here'}">${esc(n.status)}</span></div>`).join('') || '<div class="tiny muted">Select words in the script → ✎ Note, to pin a note where it applies.</div>'}
    <div class="grp">WHY</div>
    ${c.hook ? `<div class="why"><b>Hook</b> “${esc(c.hook)}”</div>` : ''}
    ${c.why ? `<div class="why"><b>Why</b> ${esc(c.why)}</div>` : ''}
    <div class="signals">${(c.signals || []).map((s) => `<span>${esc(s)}</span>`).join('')}</div>
    <label>Note for the agent <textarea id="c-note" placeholder="e.g. end after the laugh, start on the question">${esc(c.note || '')}</textarea></label>
    <div class="actions" style="justify-content:flex-start"><button class="small" id="c-reset">Reset to proposed</button><button class="small" id="c-goto">Play clip</button>${c.added ? '<button class="small danger" id="c-delete">Delete section</button>' : '<button class="small danger" id="c-delete" title="Approve or reject each clip; notes go to the engine">Reject</button>'}</div>
    <div class="links">${S.state.video?.webpage_url ? `<a target="_blank" href="${esc(S.state.video.webpage_url)}&t=${Math.floor(c.in)}s">open on YouTube ↗</a>` : ''}</div>`;
  $$('.seg button', el).forEach((b) => b.onclick = () => setStatus(b.dataset.st));
  bindCaptionPanel(el, c);
  bindFramingPanel(el, c);
  bindSelfcheckPanel(el, c);
  $$('[data-vis]', el).forEach((b) => b.onclick = () => selVisual(b.dataset.vis));
  bindExportPanel(el, c);
  $$('[data-addv]', el).forEach((b) => b.onclick = () => addVisual(b.dataset.addv));
  $('#c-title').oninput = (e) => { c.title = e.target.value; markDirty(); renderList(); };
  $('#c-aspect').onchange = (e) => { c.aspect = e.target.value; markDirty(); renderAll(); };
  $('#c-framing').onchange = (e) => { c.framing_mode = e.target.value; if (S.frCache) delete S.frCache[c.id]; markDirty(); renderAll(); };
  $$('.thumbs button', el).forEach((b) => b.onclick = () => { const k = b.dataset.r, v = +b.dataset.v; c.ratings[k] = c.ratings[k] === v ? 0 : v; markDirty(); renderCard(); });
  $('#c-note').oninput = (e) => { c.note = e.target.value; markDirty(); };
  $('#c-cover-set').onclick = () => {
    const t = video.currentTime;
    if (t < c.in || t > c.out || (c.cuts || []).some(([a, b]) => t >= a && t <= b)) { alert('Move the playhead inside the kept part of this clip first.'); return; }
    c.cover = +t.toFixed(3); markDirty(); renderCard(); drawTimelines();
  };
  if ($('#c-cover-go')) $('#c-cover-go').onclick = () => { video.pause(); seek(c.cover); };
  if ($('#c-cover-auto')) $('#c-cover-auto').onclick = () => { delete c.cover; markDirty(); renderCard(); drawTimelines(); };
  $('#c-reset').onclick = () => { c.in = c._orig.in; c.out = c._orig.out; c.cuts = c._orig.cuts.map((x) => [...x]); markDirty(); renderAll(); };
  $('#c-goto').onclick = () => { seek(c.in); S.mode = 'ascut'; $('#pb-mode').value = 'ascut'; video.play(); };
  $('#c-delete').onclick = () => { if (c.added) { if (confirm('Delete this section?')) deleteSection(c.id); } else setStatus('reject'); };
  $$('.trim button', el).forEach((b) => b.onclick = () => {
    const d = +b.dataset.d;
    if (b.dataset.e === 'in') { if (d === 0) c.in = clamp(snapIn(video.currentTime), 0, c.out - 1); else stepIn(c, d); afterEdgeChange(c); seek(c.in); }
    else { if (d === 0) c.out = clamp(snapOut(video.currentTime), c.in + 1, dur()); else stepOut(c, d); afterEdgeChange(c); seek(Math.max(c.in, c.out - 1.5)); }
  });
}
const SC_ASPECTS = [['hook_frame', 'Hook frame'], ['caption_legibility', 'Caption legibility'], ['framing', 'Framing'], ['safe_zones', 'Safe zones'], ['cut_points', 'Cut points']];
function selfcheckPanel(c) {
  const sc = S.selfcheck; const r = sc?.clips?.[c.id]; if (!r) return '';
  const prev = sc.previous?.[c.id]?.scores || {};
  const rows = SC_ASPECTS.map(([k, label]) => {
    const s = r.scores[k] || {}; const was = prev[k]?.score; const ok = s.score >= 8;
    const ev = (s.evidence || []).map((e) => `<button class="tc sc-ev" data-ot="${e.ot}" title="${esc(e.note)}">${(+e.ot).toFixed(1)} s</button> ${esc(e.note)}`).join('<br>');
    return `<div class="sc-row"><span>${label}</span><span class="num ${ok ? 'ok' : 'warn'}">${was != null ? `<span class="dim">${was} → </span>` : ''}${s.score ?? '–'}</span><div class="tiny muted">${ev}</div></div>`;
  }).join('');
  const fixes = (r.fixes || []).map((f) => `<span class="pill reel">${esc(f.type)}${f.why ? ' · ' + esc(f.why) : ''}</span>`).join(' ');
  return `<details class="caps selfcheck" ${S.scOpen ? 'open' : ''}>
    <summary>Self-check <span class="pill ${r.passed ? 'ok' : 'warn'}">round ${sc.round} · ${r.passed ? 'all ≥ 8' : 'below 8'}</span></summary>
    <img class="sc-sheet" alt="contact sheet: exact frames of this clip" src="${sc.sheets?.[c.id] || ''}?r=${sc.round}">
    ${rows}
    ${fixes ? `<div class="tiny muted" style="margin-top:6px">${sc.applied ? 'Fixes applied' : 'Suggested fixes (not applied)'}: ${fixes}</div>` : ''}
    ${r.summary ? `<div class="tiny muted" style="margin-top:4px">${esc(r.summary)}</div>` : ''}
    <div class="tiny dim" style="margin-top:6px">Stills from the exact-frame path. The self-check never renders and never approves — Approve &amp; cut is yours.</div>
  </details>`;
}
function bindSelfcheckPanel(el, c) {
  const d = $('details.selfcheck', el); if (!d) return;
  d.addEventListener('toggle', () => { S.scOpen = d.open; });
  $$('.sc-ev', d).forEach((b) => b.onclick = () => { S.mode = 'ascut'; $('#pb-mode').value = 'ascut'; video.pause(); seek(sourceAt(c, +b.dataset.ot)); });
}
function sourceAt(c, ot) {   // output seconds → source seconds (inverse of the kept ranges)
  let acc = 0; const rs = keptRanges(c);
  for (const [s, e] of rs) { if (ot <= acc + (e - s)) return s + (ot - acc); acc += e - s; }
  return rs[rs.length - 1][1];
}
function framingPanel(c) {
  const r = rulesOf(c); const sides = frSides(); const spk = frSpeakers(); const man = (c.framing_overrides || []).length;
  const who = spk.length ? spk.map((s) => `<span style="color:${spkColor(s)}">■</span> ${esc(spkName(s))} (${sides[s] === 'L' ? 'left' : 'right'})`).join(' · ') : 'one speaker — the frame follows the biggest face';
  return `<details class="caps framing" ${S.frOpen ? 'open' : ''}>
    <summary>Framing <span class="muted tiny" id="fr-summary">${esc(frameSummary(c))}</span></summary>
    <div class="tiny muted" style="margin-top:6px">${who}${spk.length ? ' · learned from mouth movement' : ''}</div>
    ${spk.length ? `<div class="grid">
      <label>Min turn before a cut <span class="tiny muted" data-v="min_turn">${r.min_turn.toFixed(1)} s</span><input type="range" min="0.3" max="4" step="0.1" value="${r.min_turn}" data-fr="min_turn"></label>
      <label>Cut lead <span class="tiny muted" data-v="lead">${r.lead >= 0 ? '+' : ''}${r.lead.toFixed(2)} s</span><input type="range" min="-0.5" max="0.5" step="0.05" value="${r.lead}" data-fr="lead" title="Positive: cut to the next speaker slightly before they start"></label>
      <label class="chk wide"><input type="checkbox" data-fr="reactions" ${r.reactions ? 'checked' : ''}> Reaction shots — show the listener during short replies ("yeah", "exactly")</label>
    </div>` : ''}
    <label class="tiny muted" style="display:flex;gap:8px;align-items:center;margin-top:8px" title="Shots that are mostly text (documents, title cards), found by OCR">Text shots <select id="fr-text" style="width:auto">${[['zoom', 'Fit + zoom on the text'], ['fit', 'Fit (whole frame)'], ['off', 'frame like the rest']].map(([v, l]) => `<option value="${v}" ${v === r.text_shots ? 'selected' : ''}>${l}</option>`).join('')}</select><span>${textShotCount(c)}</span></label>
    <label class="tiny muted" style="display:flex;gap:8px;align-items:center;margin-top:8px">Crop motion <select id="fr-motion" style="width:auto">${[['linear', 'linear'], ['spring:snappy', 'spring · snappy'], ['spring:default', 'spring · default'], ['spring:heavy', 'spring · heavy']].map(([v, l]) => `<option value="${v}" ${v === (r.motion === 'spring' ? `spring:${r.spring}` : 'linear') ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
    <div class="actions">${spk.length ? '<button class="small" id="fr-all" title="Copy these rules to every clip">Apply rules to all clips</button>' : ''}<button class="small" id="fr-clear" ${man ? '' : 'disabled'}>Clear manual framing (${man})</button></div>
  </details>`;
}
function textShotCount(c) {
  const shots = frEntry(c)?.shots || []; if (!shots.length) return '';
  const n = shots.filter((sh) => sh.text && sh.t1 > c.in && sh.t0 < c.out).length;
  return n ? `${n} in this clip` : (frEntry(c)?.text_read ? 'none in this clip' : 'not read yet — reel.py textshots');
}
function bindFramingPanel(el, c) {
  const d = $('details.framing', el); if (!d) return;
  d.addEventListener('toggle', () => { S.frOpen = d.open; });
  $$('[data-fr]', d).forEach((inp) => inp.addEventListener('input', () => {
    const k = inp.dataset.fr; const v = inp.type === 'checkbox' ? inp.checked : +inp.value;
    c.framing_rules = { ...(c.framing_rules || {}), [k]: v };
    const lab = $(`[data-v="${k}"]`, d); if (lab) lab.textContent = k === 'lead' ? `${v >= 0 ? '+' : ''}${(+v).toFixed(2)} s` : `${(+v).toFixed(1)} s`;
    frChanged(c);
  }));
  $('#fr-text', d).onchange = (e) => { c.framing_rules = { ...(c.framing_rules || {}), text_shots: e.target.value }; frChanged(c); };
  $('#fr-motion', d).onchange = (e) => { const [motion, spring] = e.target.value.split(':'); c.framing_rules = { ...(c.framing_rules || {}), motion, ...(spring ? { spring } : {}) }; frChanged(c); };
  if ($('#fr-all', d)) $('#fr-all', d).onclick = () => { for (const x of S.cands) { x.framing_rules = { ...(c.framing_rules || {}) }; if (S.frCache) delete S.frCache[x.id]; } markDirty(); drawTimelines(); };
  $('#fr-clear', d).onclick = () => { if (!confirm('Remove every manual framing change on this clip?')) return; c.framing_overrides = []; frChanged(c); renderCard(); };
}
function captionPanel(c) {
  const cfg = capCfg(c); const fonts = S.state.fonts || ['Helvetica'];
  const opt = (v, cur, label) => `<option value="${v}" ${v === cur ? 'selected' : ''}>${label || v}</option>`;
  const fontOpts = [...new Set([...fonts, cfg.font])].map((f) => opt(f, cfg.font)).join('');
  return `<details class="caps" ${S.capsOpen ? 'open' : ''}>
    <summary>Captions <span class="muted tiny">${cfg.enabled ? `${cfg.style} · ${cfg.position} · ${cfg.font}` : 'off'}</span></summary>
    <div class="grid">
      <label class="chk wide"><input type="checkbox" data-k="enabled" ${cfg.enabled ? 'checked' : ''}> Burn captions into this clip</label>
      <label>Style <select data-k="style">${opt('highlight', cfg.style, 'word highlight')}${opt('plain', cfg.style, 'plain outline')}${opt('box', cfg.style, 'dark box')}</select></label>
      <label>Placement <select data-k="position">${opt('bottom', cfg.position, 'bottom (safe zone)')}${opt('middle', cfg.position, 'middle')}${opt('top', cfg.position, 'top')}</select></label>
      <label>Font <select data-k="font">${fontOpts}</select></label>
      <label>Size <select data-k="size">${opt('s', cfg.size, 'small')}${opt('m', cfg.size, 'medium')}${opt('l', cfg.size, 'large')}</select></label>
      <label>Text colour <input type="color" data-k="color" value="${esc(cfg.color)}"></label>
      <label>Highlight <input type="color" data-k="highlight" value="${esc(cfg.highlight)}"></label>
      <label>Words per cue <select data-k="words_per_cue">${[1, 2, 3, 4].map((n) => opt(String(n), String(cfg.words_per_cue))).join('')}</select></label>
      <label class="chk"><input type="checkbox" data-k="uppercase" ${cfg.uppercase ? 'checked' : ''}> UPPERCASE</label>
      <label class="chk wide"><input type="checkbox" data-k="title" ${cfg.title !== false ? 'checked' : ''}> Title card for the first 2.6 s</label>
      <label>Title motion <select id="ov-title"><option value="fade" ${c.overlay?.title !== 'spring' ? 'selected' : ''}>fade (ffmpeg)</option><option value="spring" ${c.overlay?.title === 'spring' ? 'selected' : ''}>spring-in (HyperFrames)</option></select></label>
      <label class="chk wide"><input type="checkbox" id="ov-sfx" ${c.overlay?.sfx ? 'checked' : ''}> Sound effects — a pop on the title, a whoosh on each jump cut</label>
      <div class="tiny muted wide" id="ov-route">${c.overlay?.title === 'spring' || c.overlay?.sfx ? 'Renders through the overlay pass: ffmpeg cuts the reel, HyperFrames draws the title, the effects are mixed in (≈ 3× the plain render time).' : 'Plain ffmpeg render.'}</div>
    </div>
    <div class="actions"><button class="small" id="caps-all" title="Copy these caption settings to every clip">Apply to all clips</button><button class="small" id="caps-reset">Reset</button></div>
  </details>`;
}
function bindCaptionPanel(el, c) {
  const d = $('details.caps:not(.framing):not(.selfcheck)', el); if (!d) return;
  d.addEventListener('toggle', () => { S.capsOpen = d.open; });
  $$('[data-k]', d).forEach((inp) => inp.addEventListener('input', () => {
    const k = inp.dataset.k; const v = inp.type === 'checkbox' ? inp.checked : (k === 'words_per_cue' ? +inp.value : inp.value);
    c.captions = { ...capCfg(c), [k]: v }; markDirty(); hideExact();
    $('summary .muted', d).textContent = c.captions.enabled ? `${c.captions.style} · ${c.captions.position} · ${c.captions.font}` : 'off';
  }));
  $('#caps-all', d).onclick = () => { const cfg = capCfg(c); for (const x of S.cands) x.captions = { ...cfg }; markDirty(); renderList(); };
  $('#caps-reset', d).onclick = () => { delete c.captions; markDirty(); hideExact(); renderCard(); };
  const ov = () => { c.overlay = { title: $('#ov-title', d).value, sfx: $('#ov-sfx', d).checked }; markDirty(); $('#ov-route', d).textContent = c.overlay.title === 'spring' || c.overlay.sfx ? 'Renders through the overlay pass: ffmpeg cuts the reel, HyperFrames draws the title, the effects are mixed in (≈ 3× the plain render time).' : 'Plain ffmpeg render.'; };
  $('#ov-title', d).onchange = ov; $('#ov-sfx', d).onchange = ov;
}
function setStatus(st) { const c = sel(); if (!c) return; c.status = st; markDirty(); renderAll(); }
function renderFooter() {
  const n = S.cands.filter((c) => c.status === 'approve').length; const target = S.state.inputs?.count || 0;
  let extra = '';
  if (S.state.scribe && S.state.scribe_estimate) extra = ` · captions via ElevenLabs ≈ $${S.state.scribe_estimate.usd}`;
  $('#foot-count').textContent = `${n} approved / ${target} wanted${extra}`;
  $('#btn-approve').disabled = n === 0; $('#btn-approve').textContent = n ? `Approve & cut ${n} clip${n > 1 ? 's' : ''}` : 'Approve & cut';
}
function renderAll() { renderList(); renderCard(); renderTranscript(); bindTranscriptOnce(); drawTimelines(); renderFooter(); }
let transcriptBound = false; function bindTranscriptOnce() { if (!transcriptBound) { bindTranscript(); transcriptBound = true; } }

// ---- keys ----
function bindReviewKeys() {
  window.onkeydown = (e) => {
    if (S.screen !== 'tpl-review') return;
    const tag = e.target.tagName; if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') { if (e.key === 'Escape') e.target.blur(); return; }
    const c = sel(); const k = e.key.toLowerCase();
    if (e.code === 'Space') { e.preventDefault(); togglePlay(); }
    else if (k === 'j' || k === 'k') { const i = S.cands.findIndex((x) => x.id === S.sel); const n = S.cands[clamp(i + (k === 'j' ? -1 : 1), 0, S.cands.length - 1)]; if (n) { select(n.id); seek(n.in); } }
    else if (k === 'a') setStatus('approve'); else if (k === 'r') setStatus('reject'); else if (k === 'm') setStatus('maybe');
    else if (k === 'i' && c) { c.in = clamp(snapIn(video.currentTime, e.altKey), 0, c.out - 1); afterEdgeChange(c); }
    else if (k === 'o' && c) { c.out = clamp(snapOut(video.currentTime, e.altKey), c.in + 1, dur()); afterEdgeChange(c); }
    else if (e.key === '?') $('#help').classList.toggle('hidden');
    else if (k === 'p') { const m = ['full', 'reels', 'ascut']; S.mode = m[(m.indexOf(S.mode) + 1) % 3]; $('#pb-mode').value = S.mode; }
    else if (k === 'x') toggleCut();
    else if (k === '1') frKey('spk1'); else if (k === '2') frKey('spk2');
    else if (k === 'w') frKey('wide'); else if (k === 't') frKey('stacked'); else if (k === 'g') frKey('auto'); else if (k === 'z') frKey('zoom');
    else if (e.key === '\\') frKey('split');
    else if (k === 'escape') { S.selWords = null; paintSel(); hideWordPop(); hideFramePop(); $('#help').classList.add('hidden'); }
    else if (e.key === 'ArrowLeft') seek(video.currentTime - (e.shiftKey ? 1 : 0.1));
    else if (e.key === 'ArrowRight') seek(video.currentTime + (e.shiftKey ? 1 : 0.1));
  };
}

// ---- review object + submit ----
function reviewObject(final) {
  return {
    final: !!final, global_note: $('#global-note')?.value || '', quality: 'final', house_overrides: S.houseOverrides || {},
    items: S.cands.filter((c) => !c.added).map((c) => ({ id: c.id, status: c.status, in: c.in, out: c.out, cuts: c.cuts || [], title: c.title, ratings: c.ratings, aspect: c.aspect, framing_mode: c.framing_mode || 'auto', framing_overrides: c.framing_overrides || [], framing_rules: c.framing_rules || null, note: c.note || '', captions: c.captions || null, overlay: c.overlay || null, visuals: c.visuals || [], word_notes: c.word_notes || [], cover: c.cover ?? null })),
    added: S.cands.filter((c) => c.added).map((c) => ({ id: c.id, in: c.in, out: c.out, title: c.title, status: c.status, note: c.note || '', aspect: c.aspect, captions: c.captions || null, overlay: c.overlay || null, cover: c.cover ?? null })),
  };
}
const saveDraft = debounce(async () => { try { await api(RA('/review'), reviewObject(false)); S.dirty = false; } catch { /* retry on next change */ } }, 700);
function markDirty() { S.dirty = true; saveDraft(); }
async function submit(final) {
  const n = S.cands.filter((c) => c.status === 'approve').length;
  if (final && !confirm(`Cut ${n} clip${n > 1 ? 's' : ''} now? Nothing else will be rendered.`)) return;
  if (!final && !S.cands.some((c) => c.note) && !$('#global-note').value.trim() && !confirm('No notes written. Send anyway? The agent will just re-check the current in/out points.')) return;
  $('#btn-notes').disabled = $('#btn-approve').disabled = true;
  try {
    video.pause();
    const r = await api(RA('/submit'), reviewObject(final));
    if (r.rendering) { S.logSeen = 0; showProgress('render', { live: true, n, copy: 'Cutting the clips on this computer…', sub: 'crop tracked · captions burned in · audio normalised' }); }
    else showProgress('notes', { round: (S.state?.review_round || 1) + 1, copy: 'Your agent is reading your notes…', sub: 'it revises the cuts and reopens this page' });
  } catch (e) { alert('Submit failed: ' + e.message); $('#btn-notes').disabled = $('#btn-approve').disabled = false; }
}

// ---------- done ----------
function showDone(st) {
  if (S.screen === 'tpl-done') return;
  mount('tpl-done');
  const results = st.results || []; const byId = Object.fromEntries((st.candidates?.candidates || []).map((c) => [c.id, c]));
  const nOk = results.filter((r) => r.file).length; $('#done-sub').textContent = `${nOk} clip${nOk === 1 ? '' : 's'} rendered on this computer. Download them here, or press Finish to list them on the video page.`;
  const el = $('#results');
  for (const r of results) {
    const c = byId[r.id] || {}; const d = document.createElement('div'); d.className = 'r';
    if (r.error) { d.innerHTML = `<div class="n">${esc(c.title || r.id)}</div><div class="m bad">failed: ${esc(r.error)}</div>`; }
    else d.innerHTML = `<video crossorigin="anonymous" src="${MEDIA('/output/' + encodeURIComponent(r.file))}" controls preload="metadata" poster="${MEDIA('/output/' + encodeURIComponent(r.thumb))}"></video><div class="n">${esc(c.title || r.id)}</div><div class="m">${r.duration}s · ${r.aspect} · ${r.framing} · ${r.size_mb} MB${r.warning ? ' · ⚠ ' + esc(r.warning) : ''}</div><a href="${MEDIA('/output/' + encodeURIComponent(r.file))}" download>download</a> · <a href="${MEDIA('/output/' + encodeURIComponent(r.text))}" target="_blank">post text</a>`;
    el.appendChild(d);
  }
  $('#btn-reopen').onclick = async () => { await api(RA('/reopen'), {}); S.screen = null; refresh(); };
  $('#btn-finish').onclick = async () => { await api(RA('/finish'), {}); $('#done-sub').textContent = 'Done — the clips are saved on this computer and listed on the video page.'; $('#btn-finish').disabled = true; $('#btn-finish').textContent = 'Finished'; };
  $('#btn-back-video').onclick = () => { location.hash = '#/video/' + S.vid; };
}
