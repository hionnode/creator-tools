/* Channel Desk: the shell (rail, header, activity drawer), the router and every screen except the reel review.
 * Loaded after app.js and shares its globals ($, $$, api, esc, fmt, mount, setConn, setCrumbs, S, Loaders).
 * The reel review page is app.js; this file mounts it at #/reel/<id> via window.reelPage.
 */
'use strict';

const CS = {
  screen: null, app: null, channel: null, videos: [], video: null, titles: {},
  view: 'new', kind: 'video', q: '', timer: null, vidTimer: null, actTech: false, openCards: {},
};
const ANALYST_TITLES = { packaging: 'Packaging', hook: 'Hook', script: 'Script & structure', tone: 'Tone & delivery', audience: 'Audience' };
const ANALYST_SHORT = { packaging: 'Packaging', hook: 'Hook', script: 'Script', tone: 'Tone', audience: 'Audience' };
const ACTION_LABELS = { edit_title: 'Title', edit_thumbnail: 'Thumbnail', edit_description: 'Description', add_chapters: 'Chapters', trim_intro: 'Trim intro', rewrite_open: 'Cold open', reorder_open: 'Reorder open', restructure: 'Restructure', cut_section: 'Cut', add_payoff: 'Payoff', tighten_ending: 'Ending', pace_note: 'Pace', energy_note: 'Energy', register_note: 'Register', retake_moment: 'Retake', next_video_topic: 'Next video', pin_comment: 'Pin comment', clarify: 'Clarify', cut_reel: 'Cut reel', channel: 'Channel', idea: 'Idea' };
const ACTION_GROUPS = [
  ['Packaging', 'in YouTube Studio, today', ['edit_title', 'edit_thumbnail', 'edit_description', 'add_chapters', 'pin_comment']],
  ['Edit', 'in the next cut', ['trim_intro', 'rewrite_open', 'reorder_open', 'restructure', 'cut_section', 'add_payoff', 'tighten_ending', 'retake_moment', 'cut_reel']],
  ['Delivery', 'on the next shoot', ['pace_note', 'energy_note', 'register_note', 'clarify']],
  ['Next videos', 'ideas and requests', ['next_video_topic', 'idea', 'channel']],
];
const ROLLUP_TITLES = { patterns: 'What works on this channel', brief: 'Next video brief', brand: 'Brand consistency' };

const nfmt = (n) => (n == null ? '—' : n >= 1e6 ? (n / 1e6).toFixed(1).replace(/\.0$/, '') + 'M' : n >= 1e3 ? (n / 1e3).toFixed(n >= 1e5 ? 0 : 1).replace(/\.0$/, '') + 'K' : String(n));
const mult = (rp) => (rp == null ? null : Math.exp(rp));
const multTxt = (rp) => (rp == null ? '' : mult(rp).toFixed(2) + '×');
const qcls = (q) => (q === 1 ? 'q1' : q === 2 ? 'q2' : q === 3 ? 'q3' : q === 4 ? 'q4' : '');
const ago = (iso) => { if (!iso) return ''; const s = (Date.now() - Date.parse(iso)) / 1000; if (s < 90) return 'just now'; if (s < 3600) return Math.round(s / 60) + ' min ago'; if (s < 86400) return Math.round(s / 3600) + ' h ago'; return Math.round(s / 86400) + ' d ago'; };
const dateTxt = (d) => { if (!d) return ''; const t = Date.parse(d); if (Number.isNaN(t)) return d; return new Date(t).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: new Date(t).getFullYear() === new Date().getFullYear() ? undefined : 'numeric' }); };
const initials = (s) => String(s || '?').replace(/^@/, '').split(/\s+/).map((w) => w[0]).join('').slice(0, 2).toUpperCase();
const isActive = (j) => j.status === 'running' || j.status === 'queued';
function md(text) {
  const lines = String(text || '').split('\n'); const out = []; let list = false;
  // escaped first; a link is kept only for http(s) or an in-app #/ route
  const inline = (s) => esc(s).replace(/\[([^\]]+)\]\(((?:https?:\/\/|#\/)[^\s)]*)\)/g, (m, t, u) => `<a href="${u}"${u[0] === '#' ? '' : ' target="_blank" rel="noopener"'}>${t}</a>`)
    .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/`(.+?)`/g, '<code>$1</code>');
  for (const l of lines) {
    const t = l.trim();
    if (/^[-*] /.test(t)) { if (!list) { out.push('<ul>'); list = true; } out.push('<li>' + inline(t.slice(2)) + '</li>'); continue; }
    if (list) { out.push('</ul>'); list = false; }
    if (!t) continue;
    if (/^#{1,4} /.test(t)) { out.push('<h4>' + inline(t.replace(/^#+ /, '')) + '</h4>'); continue; }
    out.push('<p>' + inline(t) + '</p>');
  }
  if (list) out.push('</ul>');
  return out.join('');
}
const skel = (n, h) => Array.from({ length: n }, () => `<div class="skeleton" style="height:${h}px"></div>`).join('');
let toastTimer = null;
function toast(msg, ms = 3200) { let t = $('#toast'); if (!t) { t = document.createElement('div'); t.id = 'toast'; document.body.appendChild(t); } t.textContent = msg; t.classList.add('show'); clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), ms); }

// ---------- state helpers ----------
const agentLive = (st = CS.app) => !!st?.agent?.live;
function titleOf(id) { return CS.titles[id] || (CS.video?.id === id ? CS.video.title : null) || id; }
function humanError(e) {
  const s = String(e || '');
  if (/HTTP Error 429|rate.?limit/i.test(s)) return 'YouTube is rate-limiting this computer. Try again in a few minutes.';
  if (/no captions|no transcript/i.test(s)) return 'This video has no captions; the transcript step needs the video file (Cut reels does that).';
  if (/yt-dlp|HTTP Error 4|Sign in to confirm/i.test(s)) return 'YouTube would not give yt-dlp this video (age gate, private, or a bot wall). Try again later.';
  return s.length > 200 ? s.slice(0, 200) + '…' : s;
}
const JOB_LABELS = {
  list_channel: () => `Listing ${CS.app?.channel?.handle || 'the channel'}`, fetch: (j) => `Fetching details for “${titleOf(j.target_id)}”`,
  analyse: (j) => { const a = (j.payload || j.params)?.analysts; const names = Array.isArray(a) && a.length && a.length < 5 ? a.map((n) => ANALYST_SHORT[n] || n).join(', ') : 'Five analysts'; return `${names} on “${titleOf(j.target_id)}”`; },
  channel_rollup: (j) => { const pl = j.payload || j.params || {}; return `Writing: ${ROLLUP_TITLES[pl.rollup] || pl.rollup || 'a synthesis'}`; },
  ingest_reel: (j) => `Preparing “${titleOf(j.target_id)}” for reels`, reel_select: (j) => `Choosing candidates for “${titleOf(j.target_id)}”`,
  reel_plan: (j) => `Framing the clips of “${titleOf(j.target_id)}”`, reel_review: (j) => `Reading your notes on “${titleOf(j.target_id)}”`,
  shoot_add: () => 'Scanning and syncing a shoot', shoot_prep: (j) => `Prepping shoot ${j.target_id}`, shoot_export: (j) => `Exporting shoot ${j.target_id} for the editor`,
  render: (j) => `Cutting the clips of “${titleOf(j.target_id)}”`, reel_done: (j) => `Saving the clips of “${titleOf(j.target_id)}”`,
  explainer_gate: (j) => { const pl = j.params || {}; return `${pl.decision === 'approved' ? 'Approved' : 'Changes asked'}: ${pl.run || j.target_id} · ${pl.step || ''}`; },
};
const jobLabel = (j) => (JOB_LABELS[j.kind] ? JOB_LABELS[j.kind](j) : `${j.kind} ${titleOf(j.target_id || '')}`);
const JOB_SCENE = { list_channel: 'listing', fetch: 'fetch', analyse: 'analysts', channel_rollup: 'rollup', ingest_reel: 'ingest', reel_select: 'choose', reel_plan: 'plan', reel_review: 'notes', render: 'render' };
/** `[download] 62%` → {stage, pct}; the server's progress tags. */
function stageOf(j) {
  const p = j?.progress; const msg = p ? (p.msg || p.message || (typeof p === 'string' ? p : '')) : ''; const step = p?.step || (msg.match(/^\[(\w+)\]/) || [])[1] || '';
  const pct = (msg.match(/(\d{1,3})(?:\.\d+)?%/) || [])[1];
  return { stage: step, pct: pct != null ? +pct : null, msg: msg.replace(/^\[\w+\]\s*/, '') };
}

// ---------- router ----------
function parseHash() {
  const h = (location.hash || '#/').slice(1);
  const [path, qs] = h.split('?');
  return { parts: path.split('/').filter(Boolean), params: Object.fromEntries(new URLSearchParams(qs || '')) };
}
function setNav(key) { $$('[data-nav]').forEach((a) => a.classList.toggle('on', a.dataset.nav === key)); }
function setShell(mode) { document.body.classList.toggle('bare', mode === 'bare'); document.body.classList.toggle('focus', mode === 'focus'); }
async function router() {
  const { parts, params } = parseHash();
  const top = parts[0] || '';
  if (top === 'channel') { location.replace('#/' + (params.tab === 'inbox' ? 'inbox' : params.tab === 'insights' ? 'insights' : 'library')); return; }
  if (top === 'jobs' || top === 'activity') { history.replaceState(null, '', location.hash.replace(/#\/(jobs|activity)/, '#/library')); await router(); openActivity(); return; }
  if (top !== 'reel') { window.reelPage.stop(); }
  stopChannelTimers();
  setTopActions('');
  // route on the cached state when there is one (the api is a few hundred ms away); refresh it in the background
  let st = CS.app;
  if (st) pollApp(); else st = await pollApp();
  if (!st) return;
  if (top === 'reel' && parts[1]) { CS.screen = 'reel'; setShell('focus'); setNav(''); window.reelPage.start(parts[1]); return; }
  setShell('shell');
  if (top === 'video' && parts[1]) { setNav('library'); return showVideo(parts[1]); }
  if (top === 'setup') return showSetup();
  if (top === 'search') { setNav(''); return showSearch(params.q || ''); }
  if (top === 'inbox') { setNav('inbox'); return showInbox(); }
  if (top === 'reels') { setNav('reels'); return showReels(); }
  if (top === 'shoots') { setNav('shoots'); return parts[1] ? showShoot(parts[1]) : showShoots(); }
  if (top === 'explainers') { setNav('explainers'); let run = ''; try { run = decodeURIComponent(parts.slice(1).join('/')); } catch { run = parts.slice(1).join('/'); } return run ? showExplainerRun(run) : showExplainers(); }
  if (top === 'insights') { setNav('insights'); return showInsights(); }
  if (top === 'settings') { setNav('settings'); return showSettings(params.tab || 'channels'); }
  if (!st.channel) return showSetup();
  setNav('library'); return showLibrary();
}
window.addEventListener('hashchange', router);
function stopChannelTimers() { if (CS.timer) clearInterval(CS.timer); CS.timer = null; if (CS.vidTimer) clearInterval(CS.vidTimer); CS.vidTimer = null; }

// ---------- state polling → the rail ----------
async function pollApp() {
  try {
    const st = await api('/api/state');
    CS.app = st;
    if (!S.online) { setConn(true, 'connected'); hideReconnect(); }
    renderRail(st);
    if (!$('#activity').classList.contains('hidden')) renderActivity();
    return st;
  } catch (e) {
    if (S.online || CS.app === null) { setConn(false, 'server away'); showReconnect(); }
    return null;
  }
}
setInterval(pollApp, 4000);
function renderRail(st) {
  const ch = st.channel;
  $('#rail-title').textContent = ch?.title || 'No channel yet';
  $('#rail-sub').textContent = ch ? `YouTube · ${ch.video_count ? nfmt(ch.video_count) + ' videos' : (ch.handle || '')}` : 'set one up';
  const av = $('#rail-avatar'); av.innerHTML = ch?.thumbnail_url ? `<img src="${esc(ch.thumbnail_url)}" alt="">` : esc(initials(ch?.title));
  const inbox = st.open_actions || 0; for (const id of ['#nav-inbox', '#tab-inbox']) { const el = $(id); el.textContent = inbox || ''; el.classList.toggle('hidden', !inbox); }
  const gates = st.gates_pending || 0; const ge = $('#nav-explainers'); if (ge) { ge.textContent = gates || ''; ge.classList.toggle('hidden', !gates); }
  const local = (st.jobs || []).filter((j) => j.owner === 'server' && isActive(j));
  $('#st-computer-dot').className = 'dot ok' + (local.length ? ' live' : '');
  $('#st-computer-sub').textContent = local.length ? jobLabel(local[0]) : 'idle';
  const waiting = st.agent_pending || 0; const live = agentLive(st);
  $('#st-engine-dot').className = 'dot ' + (live ? (waiting ? 'reel live' : 'ok') : waiting ? 'warn' : '');
  $('#st-engine-sub').textContent = live ? `${st.agent.holder || 'connected'}${waiting ? ` · ${waiting} waiting` : ''}` : waiting ? `${waiting} waiting · not connected` : 'not connected';
}
$('#st-computer').onclick = $('#st-engine').onclick = () => openActivity();
$('#nav-search').addEventListener('submit', (e) => { e.preventDefault(); const q = new FormData(e.target).get('q').trim(); if (q) location.hash = '#/search?q=' + encodeURIComponent(q); });
$('#switch').onclick = (e) => { e.stopPropagation(); const m = $('#switch-menu'); if (!m.classList.contains('hidden')) { m.classList.add('hidden'); return; } const st = CS.app || {}; const chs = st.channels || (st.channel ? [st.channel] : []);
  m.innerHTML = chs.map((c) => `<a href="#" data-ch="${esc(c.id)}" class="${c.id === st.channel?.id ? 'on' : ''}"><span class="avatar">${c.thumbnail_url ? `<img src="${esc(c.thumbnail_url)}" alt="">` : esc(initials(c.title))}</span><span class="who"><b>${esc(c.title || c.id)}</b><span class="sub">YouTube${c.kind && c.kind !== 'own' ? ' · ' + esc(c.kind) : ''}</span></span></a>`).join('') + `<a href="#/setup" class="sub">+ Add a channel</a>`;
  m.classList.remove('hidden');
  $$('[data-ch]', m).forEach((a) => { a.onclick = async (ev) => { ev.preventDefault(); m.classList.add('hidden'); await api('/api/channel/select', { id: a.dataset.ch }); CS.app = null; location.hash = '#/library'; router(); }; });
};
document.addEventListener('click', () => $('#switch-menu').classList.add('hidden'));

// ---------- activity drawer ----------
function openActivity() { $('#activity').classList.remove('hidden'); $('#scrim').classList.remove('hidden'); renderActivity(); }
function closeActivity() { $('#activity').classList.add('hidden'); $('#scrim').classList.add('hidden'); }
$('#act-close').onclick = closeActivity; $('#scrim').onclick = closeActivity;
$('#act-tech').onchange = (e) => { CS.actTech = e.target.checked; renderActivity(); };
function jobRow(j) {
  const s = stageOf(j); const running = j.status === 'running'; const active = isActive(j);
  const dot = j.status === 'failed' ? 'warn' : active ? (j.owner === 'agent' ? 'reel' : 'ok') + (running ? ' live' : '') : '';
  const started = j.started_at || j.created_at; const secs = running && started ? Math.max(0, (Date.now() - Date.parse(started)) / 1000) : null;
  const sub = j.status === 'failed' ? `<div class="sub err">${esc(humanError(j.error))}</div>` : j.status === 'queued' ? `<div class="sub">${j.owner === 'server' ? 'queued on this computer' : agentLive() ? 'queued for your agent' : 'waiting for your agent: run reel.py ui, or ask it to continue'}</div>` : running ? `<div class="sub">${esc(s.msg || 'working…')}</div>` : j.status === 'done' ? `<div class="sub">${esc(ago(j.finished_at))}</div>` : `<div class="sub">${esc(j.status)}</div>`;
  const bar = running && s.pct != null ? `<div class="bar"><i style="width:${s.pct}%"></i></div>` : '';
  const tech = CS.actTech ? `<div class="tech">#${j.id} ${esc(j.kind)} · ${esc(j.owner)} · ${esc(j.status)}${j.target_id ? ' · ' + esc(j.target_id) : ''}${j.error ? '\n' + esc(j.error).slice(0, 400) : ''}${(j.log || []).map((l) => `\n[${esc(l.step || '')}] ${esc(l.msg || '')}`).join('')}</div>` : '';
  const cancel = active ? `<button class="ghost small" data-cancel="${j.id}" title="Cancel">✕</button>` : '';
  return `<div class="job ${j.status}"><div class="h"><span class="dot ${dot}"></span><b>${esc(jobLabel(j))}</b><span class="t">${secs != null ? fmt(secs) : ''}</span>${cancel}</div>${sub}${bar}${tech}</div>`;
}
function renderActivity() {
  const jobs = CS.app?.jobs || []; const active = jobs.filter(isActive); const local = active.filter((j) => j.owner === 'server'); const eng = active.filter((j) => j.owner !== 'server');
  const done = jobs.filter((j) => !isActive(j)).slice(0, 12);
  $('#act-sub').textContent = `${active.filter((j) => j.status === 'running').length} running · ${active.filter((j) => j.status === 'queued').length} queued`;
  $('#act-body').innerHTML = `
    <div class="lab" style="margin:0">On this computer</div>
    ${local.length ? local.map(jobRow).join('') : '<div class="small muted">Nothing running here.</div>'}
    <div class="lab">Your agent ${agentLive() ? `<span class="pill ok">${esc(CS.app.agent.holder || 'connected')}</span>` : '<span class="pill warn">not connected</span>'}</div>
    ${eng.length ? eng.map(jobRow).join('') : '<div class="small muted">Idle.</div>'}
    <div class="lab">Recent</div>
    ${done.length ? done.map(jobRow).join('') : '<div class="small muted">Nothing yet.</div>'}`;
  $$('[data-cancel]', $('#act-body')).forEach((b) => { b.onclick = async () => { await api('/api/jobs/' + b.dataset.cancel + '/cancel', {}); await pollApp(); renderActivity(); }; });
}
function activityButton() { const n = (CS.app?.jobs || []).filter(isActive).length; return `<button class="ghost small" id="btn-activity">Activity${n ? ` <span class="pill acc">${n}</span>` : ''}</button>`; }

// ---------- first run ----------
function showSetup() {
  CS.screen = 'setup'; setShell('bare'); mount('tpl-setup');
  const ch = CS.app?.channel;
  $('#onb-steps').innerHTML = [['Your channel', 'a link, and a few sentences every analyst reads'], ['Pick a video', 'analyse it, or cut reels from it'], ['Your agent', 'keep reel.py ui running in Claude Code; it takes the judgement jobs']]
    .map(([t, s], i) => `<div class="step ${i ? '' : 'on'}"><b>${i + 1}</b><span class="who"><span style="font-weight:600;color:var(--fg);font-size:14px">${esc(t)}</span><span>${esc(s)}</span></span></div>`).join('');
  const note = $('#setup-note'); const form = $('#setup-form'); const ld = $('#setup-loader'); const btn = $('#setup-write');
  if (ch) { const back = $('#setup-back'); back.classList.remove('hidden'); }
  let job = null;
  form.addEventListener('submit', async (e) => {
    e.preventDefault(); const f = new FormData(form); btn.disabled = true; note.textContent = '';
    try { job = (await api('/api/channel', { url: f.get('url').trim(), profile: f.get('description') })).job; ld.classList.remove('hidden'); Loaders.mount(ld, 'listing', { live: true }); }
    catch (err) { btn.disabled = false; note.textContent = 'Could not add the channel: ' + humanError(err.message); }
  });
  CS.timer = setInterval(async () => {
    if (!job) return;
    let r; try { r = await api('/api/jobs?limit=50'); } catch { return; }
    const j = r.jobs.find((x) => x.id === job); if (!j || isActive(j) || CS.screen !== 'setup') return;
    job = null; Loaders.unmount(ld); ld.classList.add('hidden'); btn.disabled = false;
    if (j.status === 'failed') { note.textContent = 'Could not list the channel: ' + humanError(j.error); return; }
    CS.app = null; location.hash = '#/library';
  }, 1500);
}

// ---------- library ----------
function videoCard(v, opts = {}) {
  CS.titles[v.id] = v.title;
  const rp = v.relperf == null ? '' : `<span class="pill ${qcls(v.relperf_quartile)}" title="rel-perf: views vs the ±5 neighbouring uploads">${multTxt(v.relperf)}</span>`;
  const badges = [];
  if (v.analysts_done) badges.push(`<span class="pill ok">${v.analysts_done}/5 analysed${v.score != null ? ' · ' + v.score : ''}</span>`); else badges.push('<span class="pill none">not analysed</span>');
  if (v.open_actions) badges.push(`<span class="pill acc">${v.open_actions} to do</span>`);
  if (v.reel_phase) badges.push(`<span class="pill reel">reels · ${v.reel_phase === 'done' ? (v.rendered_count || 0) + ' cut' : v.reel_phase}</span>`);
  const cta = opts.cta ? `<span class="btn primary small" style="margin-top:4px">${esc(opts.cta)}</span>` : '';
  return `<a class="vcard" href="${opts.href || '#/video/' + v.id}" data-id="${v.id}">
    <div class="th">${v.thumbnail_url ? `<img loading="lazy" src="${esc(v.thumbnail_url)}" alt="">` : ''}${v.duration_s ? `<span class="dur">${fmt(v.duration_s)}</span>` : ''}${rp}</div>
    <div class="body"><span class="t">${esc(v.title)}</span><span class="meta">${dateTxt(v.upload_date)} · ${nfmt(v.view_count)} views${v.like_count != null ? ' · ' + nfmt(v.like_count) + ' likes' : ''}</span><div class="b">${badges.join('')}</div>${cta}</div></a>`;
}
async function showLibrary() {
  if (CS.screen !== 'library') { CS.screen = 'library'; mount('tpl-library'); bindLibrary(); }
  const ch = CS.app?.channel; setCrumbs([['Library'], ch ? { sub: `${ch.video_count ? nfmt(ch.video_count) + ' videos' : ''}` } : null]);
  setTopActions(`${activityButton()}<button class="small" id="lib-refresh" title="Re-list the channel and take a stats snapshot">Refresh listing</button><button class="primary small" id="lib-analyse-new" title="Queue the analysts for videos without analyses">Analyse new</button>`);
  $('#btn-activity').onclick = openActivity;
  $('#lib-refresh').onclick = async () => { await api('/api/channel/refresh', {}); toast('Re-listing the channel…'); };
  $('#lib-analyse-new').onclick = async () => { try { const r = await api('/api/analyse', { video_ids: [], analysts: 'all', new_only: true }); toast(r.queued.length ? `${r.queued.length} video(s) queued for your agent` : 'Nothing to queue'); } catch (e) { toast(humanError(e.message), 6000); } };
  await loadGrid();
  CS.timer = setInterval(async () => { if ((CS.app?.jobs || []).some((j) => j.status === 'running' && j.owner === 'server')) loadGrid(true); }, 4000);
}
function bindLibrary() {
  $$('#lib-toolbar [data-view]').forEach((c) => { c.onclick = () => { CS.view = c.dataset.view; loadGrid(); }; });
  $$('#lib-toolbar [data-kind]').forEach((c) => { c.onclick = () => { CS.kind = c.dataset.kind; loadGrid(); }; });
}
async function loadGrid(quiet) {
  $$('#lib-toolbar [data-view]').forEach((c) => c.classList.toggle('on', c.dataset.view === CS.view));
  $$('#lib-toolbar [data-kind]').forEach((c) => c.classList.toggle('on', c.dataset.kind === CS.kind));
  const view = { new: 'sort=date', best: 'sort=relperf', under: 'sort=date&quartile=4', todo: 'sort=date&needs=analysis' }[CS.view] || 'sort=date';
  const grid = $('#lib-grid');
  if (!quiet && !grid.children.length) grid.innerHTML = Array.from({ length: 8 }, () => '<div class="skeleton" style="aspect-ratio:16/13"></div>').join('');
  let r; try { r = await api(`/api/videos?${view}&kind=${CS.kind}`); } catch { return; }
  if (CS.screen !== 'library' || !$('#lib-count')) return;
  CS.videos = r.videos; r.videos.forEach((v) => { CS.titles[v.id] = v.title; });
  $('#lib-count').textContent = `${r.videos.length} video${r.videos.length === 1 ? '' : 's'}`;
  if (!r.videos.length) {
    const listing = (CS.app?.jobs || []).find((j) => j.kind === 'list_channel' && isActive(j));
    grid.innerHTML = listing ? `<div class="empty" style="grid-column:1/-1"><b>Listing the channel…</b><br>seconds for a few hundred videos</div>` : '<div class="empty" style="grid-column:1/-1">No videos match. <span class="muted">Try another filter, or refresh the listing.</span></div>'; return;
  }
  grid.innerHTML = r.videos.map((v) => videoCard(v)).join('');
}

// ---------- inbox ----------
function actionRow(a, opts = {}) {
  const via = a.video_title && !opts.noVideo ? `<div class="via"><a href="#/video/${a.video_id}">${esc(a.video_title)}</a> · ${esc(a.analyst || '')}</div>` : a.analyst ? `<div class="via">${a.video_id ? '' : 'channel · '}${esc(a.analyst)}</div>` : '';
  return `<div class="action ${a.status}" data-id="${a.id}"><span class="type">${esc(ACTION_LABELS[a.type] || a.type)}</span><div class="txt">${esc(a.text)}${via}</div>
    <div class="btns">${a.status === 'open' ? '<button class="small" data-st="done">Done</button><button class="ghost small" data-st="dismissed">Skip</button>' : '<button class="ghost small" data-st="open">Reopen</button>'}</div></div>`;
}
function groupedActions(acts, opts = {}) {
  if (!acts.length) return '';
  const rest = new Set(acts.map((a) => a.id));
  const groups = ACTION_GROUPS.map(([name, hint, types]) => { const rows = acts.filter((a) => types.includes(a.type)); rows.forEach((a) => rest.delete(a.id)); return [name, hint, rows]; }).filter((g) => g[2].length);
  const other = acts.filter((a) => rest.has(a.id)); if (other.length) groups.push(['Other', '', other]);
  return `<div class="card inbox">${groups.map(([name, hint, rows]) => `<div class="grp"><span class="pill acc">${esc(name)}</span><span>${rows.length} · ${esc(hint)}</span></div>${rows.map((a) => actionRow(a, opts)).join('')}`).join('')}</div>`;
}
function bindActionButtons(root, after) {
  $$('.action button', root).forEach((b) => { b.onclick = async () => { const row = b.closest('.action'); await api('/api/actions/' + row.dataset.id, { status: b.dataset.st }); row.classList.add('fade'); setTimeout(after, 250); }; });
}
async function showInbox() {
  CS.screen = 'inbox'; mount('tpl-inbox'); $('#inbox-list').innerHTML = skel(3, 90); setCrumbs([['Inbox']]); setTopActions(activityButton()); $('#btn-activity').onclick = openActivity;
  const load = async () => {
    let r; try { r = await api('/api/channel'); } catch { return; }
    if (CS.screen !== 'inbox') return;
    const acts = r.actions || []; $('#inbox-sub').textContent = `${acts.length} open · grouped by where you'd do it`;
    $('#inbox-list').innerHTML = acts.length ? groupedActions(acts) : '<div class="empty card"><b>Nothing open.</b><br>Analyse a video and the changes it suggests land here.</div>';
    bindActionButtons($('#inbox-list'), load);
  };
  await load();
}

// ---------- reels ----------
async function showReels() {
  CS.screen = 'reels'; mount('tpl-reels'); $('#reels-page').innerHTML = skel(2, 70); setCrumbs([['Reels']]); setTopActions(activityButton()); $('#btn-activity').onclick = openActivity;
  const load = async () => {
    let r; try { r = await api('/api/videos?kind=all&sort=date'); } catch { return; }
    if (CS.screen !== 'reels') return;
    r.videos.forEach((v) => { CS.titles[v.id] = v.title; });
    const runs = r.videos.filter((v) => v.reel_phase);
    const groups = [['Waiting for you', 'proposals to review', runs.filter((v) => ['planned', 'approved'].includes(v.reel_phase))], ['In progress', 'on this computer or with your agent', runs.filter((v) => ['ingesting', 'ingested', 'rendering', 'new'].includes(v.reel_phase))], ['Cut', 'clips on this computer', runs.filter((v) => v.reel_phase === 'done')]].filter((g) => g[2].length);
    const card = (v) => `<a class="card rcard" href="#/reel/${v.id}"><span class="th"><img loading="lazy" src="${esc(v.thumbnail_url || '')}" alt=""></span><span class="who"><b>${esc(v.title)}</b><span class="small muted">${v.reel_phase === 'done' ? `${v.rendered_count || 0} clip${v.rendered_count === 1 ? '' : 's'} rendered` : v.reel_phase}</span></span></a>`;
    $('#reels-page').innerHTML = `<h2>Reels <span class="small">${runs.length} video${runs.length === 1 ? '' : 's'} with a reel run</span></h2>` +
      (groups.length ? groups.map(([n, h, vs]) => `<div class="lab">${n} <span class="dim" style="text-transform:none;letter-spacing:0">· ${h}</span></div><div class="rlist">${vs.map(card).join('')}</div>`).join('') : '<div class="empty card"><b>No reel runs yet.</b><br>Open a video and press <b>Cut reels</b>: your agent proposes the moments, you approve, this computer renders.</div>');
  };
  await load(); CS.timer = setInterval(load, 5000);
}

// ---------- shoots ----------
const SHOOT_STEPS = [['speech', 'Speech', 'transcribe, drop retakes and false starts, tighten pauses'], ['pictures', 'Pictures', 'shots, a frame and a proxy per b-roll clip'],
  ['angles', 'Angles', 'who is talking, from the mics → the camera cut'], ['mezzanines', 'CFR copies', 'constant-frame-rate copies of phone clips (Resolve drifts on VFR)']];
const fmtT = (t) => { const s = Math.max(0, +t || 0); return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}.${Math.floor((s % 1) * 10)}`; };
async function showShoots() {
  CS.screen = 'shoots'; mount('tpl-shoots'); $('#shoots-page').innerHTML = skel(2, 70); setCrumbs([['Shoots']]); setTopActions(activityButton()); $('#btn-activity').onclick = openActivity;
  const load = async () => {
    let r; try { r = await api('/api/shoots'); } catch { return; }
    if (CS.screen !== 'shoots' || !$('#shoots-page')) return;
    const card = (x) => `<a class="card rcard" href="#/shoots/${esc(x.id)}"><span class="who"><b>${esc(x.name || x.id)}</b><span class="small muted">${esc(x.kind || '')} · ${x.sources} files · ${esc(x.devices.join(', '))}</span><span class="small dim">${x.prepped.length ? 'prepped: ' + esc(x.prepped.join(', ')) : 'not prepped yet'}${x.exports ? ` · ${x.exports} export${x.exports === 1 ? '' : 's'}` : ''}</span></span></a>`;
    const adding = (r.adding || []).map((j) => `<div class="small muted">⏳ ${esc(j.target_id)} — ${esc(stageOf(j).msg || j.status)}</div>`).join('');
    const keep = $('#sh-folder')?.value || '';
    $('#shoots-page').innerHTML = `<h2>Shoots <span class="small">raw footage → prepped timelines for Resolve or Premiere</span></h2>
      <form class="card pad" id="sh-add"><div class="lab">Add a shoot</div><div class="shbar"><input id="sh-folder" placeholder="/Volumes/CARD/DCIM or ~/Footage/2026-09-20" style="flex:1;min-width:240px" value="${esc(keep)}"><input id="sh-name" placeholder="name (optional)" style="width:180px"><button class="primary">Scan &amp; sync</button></div>
      <div class="small muted" style="margin-top:6px">A folder on this computer, any mix of cameras, phones, recorders, GoPro, drone, 360. Nothing is copied or changed; the desk reads the files where they are.</div>${adding}</form>
      ${r.shoots.length ? `<div class="rlist">${r.shoots.map(card).join('')}</div>` : '<div class="empty card"><b>No shoots yet.</b><br>Point the desk at a card or a folder of footage above.</div>'}`;
    $('#sh-add').onsubmit = async (e) => { e.preventDefault(); try { await api('/api/shoots', { folder: $('#sh-folder').value.trim(), name: $('#sh-name').value.trim() }); $('#sh-folder').value = ''; toast('Scanning — probing, sorting devices, syncing by sound'); load(); } catch (err) { toast(humanError(err.message), 6000); } };
  };
  await load(); CS.timer = setInterval(() => { if (!document.activeElement || !['sh-folder', 'sh-name'].includes(document.activeElement.id)) load(); }, 4000);
}
async function showShoot(id) {
  CS.screen = 'shoot'; mount('tpl-shoots'); $('#shoots-page').innerHTML = skel(3, 120); setTopActions(activityButton()); $('#btn-activity').onclick = openActivity;
  const load = async () => {
    let x; try { x = await api('/api/shoots/' + encodeURIComponent(id)); } catch (e) { $('#shoots-page').innerHTML = `<div class="empty card">${esc(humanError(e.message))}</div>`; return; }
    if (CS.screen !== 'shoot' || !$('#shoots-page')) return;
    setCrumbs([['Shoots', '#/shoots'], [x.name || x.id]]);
    const job = (x.jobs || []).find((j) => isActive(j)); const last = (x.jobs || [])[0];
    const sp = x.speech; const an = x.angles; const pics = x.pictures || {};
    const names = Object.fromEntries(x.sources.map((s) => [s.id, s.name]));
    const src = x.sources.map((s) => `<tr><td>${esc(s.name)}</td><td>${esc(s.device)}</td><td>${esc(s.role)}</td><td>${s.start == null ? '—' : (s.start >= 0 ? '+' : '') + s.start.toFixed(2) + ' s'}</td><td>${esc(s.sync || 'not placed')}</td><td class="small muted">${esc((s.notes || []).join('; ') || '')}</td></tr>`).join('');
    const removed = sp ? sp.removed.filter((r) => r.kind !== 'pause') : [];
    const pauses = sp ? sp.removed.filter((r) => r.kind === 'pause').length : 0;
    const shots = Object.entries(pics).flatMap(([sid, p]) => p.shots.map((sh) => ({ sid, ...sh })));
    const steps = SHOOT_STEPS.map(([k, n, h]) => `<label class="small" title="${esc(h)}"><input type="checkbox" data-step="${k}" ${k !== 'mezzanines' ? 'checked' : ''}> ${n}</label>`).join(' ');
    const vfr = x.sources.some((s) => s.vfr);
    $('#shoots-page').innerHTML = `
      <div class="sec-head"><h2>${esc(x.name || x.id)} <span class="small">${esc(x.kind || '')} · ${x.sources.length} files · ${x.fps[0]}/${x.fps[1]} fps</span></h2><span class="spacer"></span><button class="small ghost" id="sh-reveal">Open folder</button></div>
      <div class="card pad"><div class="shbar"><b>1 · Prep</b>${steps}<button id="sh-prep" ${job ? 'disabled' : ''}>Prep</button>
        <span class="spacer"></span><b>2 · Export</b>${vfr ? '<label class="small"><input type="checkbox" id="sh-mz"> link CFR copies</label>' : ''}<button class="primary" id="sh-export" ${job ? 'disabled' : ''}>⇪ Export for the editor</button></div>
        ${job ? `<div class="small" style="margin-top:8px">⏳ ${esc(jobLabel(job))} — ${esc(stageOf(job).msg || job.status)}</div>` : last && last.status === 'failed' ? `<div class="small" style="margin-top:8px;color:var(--bad)">${esc(jobLabel(last))} failed: ${esc(humanError(last.error || ''))}</div>` : ''}
        ${(x.exports || []).map((e, i) => `<div class="shbar small" style="margin-top:8px"><span class="pill ${e.ok ? 'ok' : 'bad'}">${e.ok ? '✓ read back frame-exact' : '✗ a reader disagreed — see verify.json'}</span><span class="muted">${esc(e.stamp)}${i ? '' : ' · latest'}</span><button class="small ghost" data-reveal="${esc(e.package)}">Open</button></div>`).join('')}</div>
      ${sp ? `<div class="card pad"><h3>Speech <span class="small muted">${sp.words} words · ${sp.kept.reduce((a, [s, e]) => a + e - s, 0).toFixed(1)} s kept · ${pauses} pause(s) tightened</span></h3>
        ${removed.length ? `<ul class="facts">${removed.map((r) => `<li><span class="dim">${fmtT(r.a)}</span> <s>${esc(r.text)}</s> <span class="small muted">${esc(r.kind)} — the take at ${fmtT(r.kept_at)} stays</span></li>`).join('')}</ul>` : '<div class="small muted">No retakes or false starts found.</div>'}
        <div class="small muted">${sp.chapters?.length ? 'Chapters: ' + sp.chapters.map((c) => `${fmtT(c.at)} ${esc(c.title)}`).join(' · ') : 'No chapters yet — the agent writes them from <code>reel.py shoot pack ' + esc(x.id) + '</code>.'}</div></div>` : ''}
      ${an && an.turns?.length ? `<div class="card pad"><h3>Angles <span class="small muted">${an.turns.length} turns from ${an.mics.length} mics${an.guessed ? ' · <span class="pill warn">map guessed — check</span>' : ''}</span></h3><div class="small">${an.mics.map((m) => `${esc(m.name)} → ${esc(names[an.map[m.id]] || '?')}`).join(' · ')}</div><div class="small muted">Set it with <code>reel.py shoot angles ${esc(x.id)} --map mic=source,…</code></div></div>` : ''}
      ${shots.length ? `<div class="card pad"><h3>Pictures <span class="small muted">${shots.length} shots</span></h3><div class="shots">${shots.map((s) => `<figure><img loading="lazy" src="/media/shoot/${encodeURIComponent(x.id)}/pictures/${encodeURIComponent(s.frame.split('/').pop())}" alt=""><figcaption class="small"><b>${esc(names[s.sid] || s.sid)}</b> ${fmtT(s.start)}–${fmtT(s.end)}${s.desc ? `<br>${esc(s.desc)}` : ''}${s.tags?.length ? `<br><span class="dim">${s.tags.map((t) => '#' + esc(t)).join(' ')}</span>` : ''}</figcaption></figure>`).join('')}</div></div>` : ''}
      <div class="card pad"><h3>Sources</h3><div style="overflow-x:auto"><table class="tbl"><thead><tr><th>file</th><th>device</th><th>role</th><th>starts</th><th>synced by</th><th>needs</th></tr></thead><tbody>${src}</tbody></table></div></div>`;
    const steps_ = () => $$('[data-step]').filter((b) => b.checked).map((b) => b.dataset.step);
    $('#sh-prep').onclick = async () => { try { await api(`/api/shoots/${encodeURIComponent(id)}/prep`, { steps: steps_() }); toast('Prep queued'); load(); } catch (e) { toast(humanError(e.message), 6000); } };
    $('#sh-export').onclick = async () => { try { await api(`/api/shoots/${encodeURIComponent(id)}/export`, { mezzanine: !!$('#sh-mz')?.checked }); toast('Exporting — writing and checking the timelines'); load(); } catch (e) { toast(humanError(e.message), 6000); } };
    $('#sh-reveal').onclick = () => api(`/api/shoots/${encodeURIComponent(id)}/reveal`, {}).catch((e) => toast(humanError(e.message)));
    $$('[data-reveal]').forEach((b) => { b.onclick = () => api(`/api/shoots/${encodeURIComponent(id)}/reveal`, { path: b.dataset.reveal }).catch((e) => toast(humanError(e.message))); });
  };
  await load(); CS.timer = setInterval(load, 4000);
}

// ---------- approval gates for longer agent runs, such as an explainer video (reel/gates.py) ----------
const GATE_STATUS = { pending: ['warn', 'waiting for you'], approved: ['ok', 'approved'], changes: ['bad', 'changes asked'], cancelled: ['', 'cancelled'] };
const TEXT_KINDS = ['text', 'json', 'markdown'];
const TEXT_MAX = 300 * 1024;
const gateChip = (s) => `<span class="pill gchip ${GATE_STATUS[s.status]?.[0] || ''}" title="${esc(s.step)}: ${esc(GATE_STATUS[s.status]?.[1] || s.status)}">${esc(s.step)}</span>`;
const runHref = (run) => '#/explainers/' + encodeURIComponent(run);
async function showExplainers() {
  CS.screen = 'explainers'; mount('tpl-explainers'); $('#explainers-page').innerHTML = skel(2, 70); setCrumbs([['Approvals']]); setTopActions(activityButton()); $('#btn-activity').onclick = openActivity;
  let last = '';
  const load = async () => {
    let r; try { r = await api('/api/gates'); } catch { return; }
    if (CS.screen !== 'explainers' || !$('#explainers-page')) return;
    const sig = JSON.stringify(r.runs); if (sig === last) return; last = sig;
    const card = (x) => `<a class="card rcard xrun" href="${runHref(x.run)}"><span class="who"><b>${esc(x.run)}</b><span class="gchips">${x.steps.map(gateChip).join('')}</span><span class="small dim">${x.pending ? `<span class="warn">${x.pending} waiting for you</span> · ` : ''}${esc(ago(x.updated_at))}</span></span></a>`;
    $('#explainers-page').innerHTML = `<h2>Approvals <span class="small">approve each step of a longer agent run</span></h2>
      ${r.runs.length ? `<div class="rlist">${r.runs.map(card).join('')}</div>` : '<div class="empty card"><b>No runs yet.</b><br>When your agent finishes a step it opens a gate here (<code>reel.py gate open …</code>) and waits for your decision.</div>'}`;
  };
  await load(); CS.timer = setInterval(load, 4000);
}
function artifactHtml(g, a, i) {
  const url = `/api/gates/${g.id}/artifact/${i}`;
  const open = `<a href="${url}" target="_blank" rel="noopener" class="small">open</a>`;
  const head = `<div class="xart-h"><b>${esc(a.label)}</b><span class="pill">${esc(a.kind)}</span><span class="spacer"></span>${open}</div>`;
  let body = `<div class="small muted mono">${esc(a.path)}</div>`;
  if (a.kind === 'image') body = `<img loading="lazy" src="${url}" alt="${esc(a.label)}">`;
  else if (a.kind === 'video') body = `<video controls preload="metadata" src="${url}"></video>`;
  else if (a.kind === 'audio') body = `<audio controls preload="metadata" src="${url}"></audio>`;
  else if (TEXT_KINDS.includes(a.kind)) body = `<pre class="xtext" data-src="${url}" data-kind="${esc(a.kind)}">loading…</pre>`;
  else if (a.kind === 'html') body = `<iframe sandbox src="${url}" title="${esc(a.label)}"></iframe>`;
  return `<div class="xart">${head}${body}</div>`;
}
/** The first 300 KB of a text artifact through a Range request; the total from Content-Range says whether it was cut. */
async function fillText(pre) {
  try {
    const r = await fetch(pre.dataset.src, { headers: { Range: `bytes=0-${TEXT_MAX - 1}` } });
    if (!r.ok) { pre.textContent = `could not load (${r.status})`; return; }
    let text = await r.text();
    const total = +((r.headers.get('Content-Range') || '').split('/')[1] || 0);
    const cut = total > TEXT_MAX;
    if (pre.dataset.kind === 'json' && !cut) { try { text = JSON.stringify(JSON.parse(text), null, 2); } catch { /* jsonl or invalid: as is */ } }
    pre.textContent = text;
    if (cut) pre.insertAdjacentHTML('afterend', `<div class="small muted">showing the first 300 KB of ${Math.round(total / 1024)} KB — <a href="${pre.dataset.src}" target="_blank" rel="noopener">open the whole file</a></div>`);
  } catch (e) { pre.textContent = 'could not load: ' + e.message; }
}
function gateCard(g) {
  const [cls, label] = GATE_STATUS[g.status] || ['', g.status];
  const arts = (g.artifacts || []).map((a, i) => artifactHtml(g, a, i)).join('');
  const meta = `<span class="pill acc">${esc(g.step)}</span><h3>${esc(g.title)}</h3><span class="spacer"></span><span class="small dim">#${g.id} · ${esc(ago(g.created_at))}</span>`;
  if (g.status !== 'pending') {
    return `<details class="card pad xgate"><summary class="sec-head">${meta}<span class="pill ${cls}">${esc(label)}</span></summary>
      ${g.note ? `<div class="xnote"><span class="lab">your note</span>${esc(g.note)}</div>` : ''}
      ${g.summary ? `<div class="mdb">${md(g.summary)}</div>` : ''}${arts ? `<div class="xarts">${arts}</div>` : ''}
      <div class="small dim">decided ${esc(ago(g.decided_at))}</div></details>`;
  }
  return `<div class="card pad xgate pending" data-gate="${g.id}"><div class="sec-head">${meta}<span class="pill ${cls}">${esc(label)}</span></div>
    ${g.summary ? `<div class="mdb">${md(g.summary)}</div>` : ''}
    ${arts ? `<div class="xarts">${arts}</div>` : '<div class="small muted">No artifacts attached.</div>'}
    <label class="l">Note <span class="dim">(needed to request changes)</span><textarea rows="3" data-note="${g.id}" placeholder="What should change, or anything to keep in mind for the next step"></textarea></label>
    <div class="shbar"><button class="primary" data-decide="approved" data-id="${g.id}">Approve</button><button data-decide="changes" data-id="${g.id}">Request changes</button></div></div>`;
}
async function showExplainerRun(run) {
  CS.screen = 'explainer'; mount('tpl-explainers'); $('#explainers-page').innerHTML = skel(2, 160); setCrumbs([['Approvals', '#/explainers'], [run]]); setTopActions(activityButton()); $('#btn-activity').onclick = openActivity;
  let last = '';
  const load = async () => {
    let r; try { r = await api('/api/gates?run=' + encodeURIComponent(run)); } catch (e) { $('#explainers-page').innerHTML = `<div class="empty card">${esc(humanError(e.message))}</div>`; return; }
    if (CS.screen !== 'explainer' || !$('#explainers-page')) return;
    // re-render only when a gate changed: a playing video and a half-written note survive the 4 s poll
    const sig = JSON.stringify(r.gates.map((g) => [g.id, g.status, g.decided_at])); if (sig === last) return; last = sig;
    const notes = Object.fromEntries($$('[data-note]').map((t) => [t.dataset.note, t.value]));
    const pending = r.gates.filter((g) => g.status === 'pending'); const decided = r.gates.filter((g) => g.status !== 'pending');
    $('#explainers-page').innerHTML = `<h2>${esc(run)} <span class="small">${pending.length ? `${pending.length} waiting for you` : 'nothing waiting'} · ${decided.length} decided</span></h2>
      ${pending.length ? pending.map(gateCard).join('') : '<div class="empty card"><b>Nothing to approve right now.</b><br>The next gate appears here when your agent opens it.</div>'}
      ${decided.length ? `<div class="lab">Decided</div>${decided.map(gateCard).join('')}` : ''}`;
    $$('[data-note]').forEach((t) => { if (notes[t.dataset.note]) t.value = notes[t.dataset.note]; });
    $$('pre.xtext[data-src]').forEach((pre) => { if (!pre.closest('details') || pre.closest('details').open) fillText(pre); else pre.closest('details').addEventListener('toggle', () => fillText(pre), { once: true }); });
    $$('[data-decide]').forEach((b) => { b.onclick = async () => {
      const id = b.dataset.id; const decision = b.dataset.decide; const note = ($(`[data-note="${id}"]`)?.value || '').trim();
      if (decision === 'changes' && !note) { toast('Say what should change in the note first'); $(`[data-note="${id}"]`)?.focus(); return; }
      $$(`[data-id="${id}"]`).forEach((x) => { x.disabled = true; });
      try { await api(`/api/gates/${id}/decide`, { decision, note }); toast(decision === 'approved' ? 'Approved — your agent carries on' : 'Sent back with your note'); last = ''; load(); pollApp(); }
      catch (e) { $$(`[data-id="${id}"]`).forEach((x) => { x.disabled = false; }); toast(humanError(e.message), 6000); }
    }; });
  };
  await load(); CS.timer = setInterval(load, 4000);
}

// ---------- insights ----------
async function showInsights() {
  CS.screen = 'insights'; mount('tpl-insights'); $('#insights-page').innerHTML = skel(4, 160); setCrumbs([['Insights']]); setTopActions(activityButton()); $('#btn-activity').onclick = openActivity;
  const load = async () => {
    let r; try { r = await api('/api/channel'); } catch { return; }
    if (CS.screen !== 'insights') return;
    if (!r.channel) { location.hash = '#/setup'; return; }
    const f = r.facts || {}; const roll = r.rollups || [];
    let dg = null; try { dg = await api('/api/digest?days=7'); } catch { /* optional */ }
    if (CS.screen !== 'insights' || !$('#insights-page')) return;
    const gained = (dg?.gained || []).filter((x) => x.gained > 0).slice(0, 8);
    const facts = (f.facts || []).map((x) => `<li>${esc(x.text)} <span class="conf ${x.confidence}">${x.confidence}</span></li>`).join('');
    $('#insights-page').innerHTML = `
      <div class="card"><h3>What performs <span class="small muted">n=${f.n || 0}</span></h3>
        ${facts ? `<ul class="facts">${facts}</ul>` : `<p class="small muted">${(f.n || 0) < 8 ? 'Needs more videos with view counts to say anything honest.' : 'No length / day / title pattern differs by more than 25% yet.'}</p>`}
        ${f.groups ? `<details class="more"><summary class="small">All groups</summary>${Object.values(f.groups).map((g) => `<div class="grp2"><b>${esc(g.label)}</b> ${g.rows.map((x) => `${esc(x.key)} <span class="m">${x.multiplier}×</span> <span class="dim">n=${x.n}</span>`).join(' · ')}</div>`).join('')}</details>` : ''}</div>
      <div class="card"><h3>Last 7 days</h3>
        ${dg && dg.videos_with_baseline ? `<div class="small muted">+${nfmt(dg.total_gained)} views across ${dg.videos_with_baseline} videos with a week-old snapshot · ${dg.videos_analysed} analysed · ${dg.actions_done} actions done · ${dg.new_videos.length} new upload(s)</div>${gained.length ? `<ul class="facts">${gained.map((x) => `<li><a href="#/video/${x.id}">${esc(x.title)}</a> <span class="m">+${nfmt(x.gained)}</span></li>`).join('')}</ul>` : ''}` : '<div class="small muted">Needs a snapshot at least a week old — the server takes one a day while it runs; “Refresh listing” takes one now.</div>'}
        ${dg?.requests?.length ? `<div class="lab">Viewers keep asking for</div><ul class="facts">${dg.requests.map((x) => `<li>${esc(x.text)} <span class="dim">← <a href="#/video/${x.id}">${esc(x.title).slice(0, 50)}</a></span></li>`).join('')}</ul>` : ''}</div>
      <div class="card wide"><div class="sec-head"><h3>Syntheses</h3><span class="small">your agent reads across the analysed videos</span><span class="spacer"></span>${Object.entries(ROLLUP_TITLES).map(([k, t]) => `<button class="small" data-rollup="${k}">Write: ${t}</button>`).join('')}</div>
        <div id="ins-loader" class="hidden"></div>
        ${roll.length ? roll.map((x) => `<div class="card pad"><h3>${esc(ROLLUP_TITLES[x.analyst] || x.analyst)} <span class="small muted">v${x.version} · ${x.videos_covered} videos · ${ago(x.created_at)}</span></h3><div class="mdb">${md(x.summary_md)}</div></div>`).join('') : `<div class="empty">No syntheses yet.</div>`}</div>
      <div class="card wide"><h3>Stats over time</h3><canvas class="spark" id="ch-spark" width="900" height="90"></canvas><div class="small muted">total views of listed videos per snapshot · ${(r.stats || []).length} snapshot(s)</div></div>`;
    const running = (CS.app?.jobs || []).find((j) => j.kind === 'channel_rollup' && isActive(j));
    if (running) { const ld = $('#ins-loader'); ld.classList.remove('hidden'); Loaders.mount(ld, 'rollup', { sub: jobLabel(running) }); }
    $$('[data-rollup]').forEach((b) => { b.onclick = async () => { try { await api('/api/rollup', { name: b.dataset.rollup }); toast('Queued for your agent'); await pollApp(); load(); } catch (e) { toast(humanError(e.message), 6000); } }; });
    drawSpark($('#ch-spark'), (r.stats || []).map((s) => ({ t: s.captured_at, v: s.total_views })));
  };
  await load(); CS.timer = setInterval(load, 8000);
}
function drawSpark(cv, pts) {
  if (!cv) return; const ctx = cv.getContext('2d'); const W = cv.width, H = cv.height; ctx.clearRect(0, 0, W, H);
  const vals = pts.map((p) => p.v).filter((v) => v != null); if (vals.length < 2) { ctx.fillStyle = '#6f6f75'; ctx.font = '12px Instrument Sans, sans-serif'; ctx.fillText('Two or more snapshots needed — refresh the listing on another day.', 10, H / 2 + 4); return; }
  const lo = Math.min(...vals), hi = Math.max(...vals); const t0 = Date.parse(pts[0].t), t1 = Date.parse(pts[pts.length - 1].t) || t0 + 1;
  ctx.strokeStyle = '#8fb8ff'; ctx.lineWidth = 2; ctx.beginPath();
  pts.forEach((p, i) => { const x = 8 + (W - 16) * ((Date.parse(p.t) - t0) / Math.max(1, t1 - t0)); const y = H - 14 - (H - 28) * ((p.v - lo) / Math.max(1, hi - lo)); if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y); });
  ctx.stroke();
  ctx.fillStyle = '#a3a39f'; ctx.font = '10px JetBrains Mono, monospace'; ctx.fillText(nfmt(lo), 8, H - 2); ctx.textAlign = 'right'; ctx.fillText(nfmt(hi), W - 8, 12); ctx.textAlign = 'left';
}

// ---------- settings ----------
async function showSettings(tab) {
  CS.screen = 'settings'; mount('tpl-settings'); $('#set-panes').innerHTML = skel(2, 120); setCrumbs([['Settings']]); setTopActions('');
  $$('#set-nav a').forEach((a) => a.classList.toggle('on', a.dataset.tab === tab));
  const st = CS.app || {}; const ch = st.channel; let r = null; try { r = await api('/api/channel'); } catch { /* fine */ }
  if (CS.screen !== 'settings' || !$('#set-panes')) return;
  const panes = {
    channels: `<section><div class="sec-head"><h2>Channels</h2><span class="small">one desk, several sources — switch from the top of the sidebar</span></div>
      <div class="card">${(st.channels || []).map((c) => `<div class="row"><span class="avatar">${c.thumbnail_url ? `<img src="${esc(c.thumbnail_url)}" alt="">` : esc(initials(c.title))}</span><span class="who"><b>${esc(c.title || c.id)}</b><span>YouTube · ${esc(c.handle || c.id)}${c.video_count ? ' · ' + nfmt(c.video_count) + ' videos' : ''}${c.last_listed_at ? ' · listed ' + ago(c.last_listed_at) : ''}</span></span><span class="spacer"></span>${c.id === ch?.id ? '<span class="pill ok">active</span>' : `<button class="ghost small" data-ch="${esc(c.id)}">Make active</button>`}</div>`).join('') || '<div class="row small muted">No channel yet.</div>'}
        <div class="row"><a class="btn small" href="#/setup">Add a YouTube channel</a></div></div></section>`,
    brief: `<section><div class="sec-head"><h2>Brief &amp; defaults</h2><span class="small">every analyst and the reel selector read this</span></div>
      <div class="card pad"><textarea id="set-profile" rows="12" placeholder="Who watches, what the channel is about, the voice, what you are trying to grow.">${esc(r?.channel?.profile_md || '')}</textarea><div class="actions"><button class="primary" id="set-profile-save">Save the brief</button></div></div></section>`,
    brand: (() => { const b = r?.brand || {}; const k = b.kit; const cd = b.caption_defaults || {};
      const sw = (role, label) => `<div class="bk-sw"><span style="background:${esc(k.palette[role])}"></span><b>${label}</b><span class="mono">${esc(k.palette[role])}</span></div>`;
      return `<section><div class="sec-head"><h2>Brand kit</h2><span class="small">the look every clip starts from — captions, title, crop motion. A clip's own settings still win.</span></div>
      ${k ? `<div class="card pad bk">
        <div class="bk-row">${sw('text', 'Caption text')}${sw('highlight', 'Highlight')}${sw('accent', 'Accent')}${sw('bg', 'Card background')}</div>
        <div class="bk-meta small"><span>Caption font <b>${esc(k.fonts?.caption || '')}</b></span><span>Title font <b>${esc(k.fonts?.title || '')}</b></span>
          <span>Captions <b>${esc(cd.style)} · ${esc(cd.position)} · ${esc(cd.size)} · ${cd.words_per_cue} per cue${cd.uppercase ? ' · UPPERCASE' : ''}</b></span>
          <span>Crop motion <b>${k.motion?.motion === 'spring' ? 'spring · ' + esc(k.motion.spring || 'default') : 'linear'}</b></span>
          <span>Read from <b>${esc(k.source?.kind || '—')}</b> · saved ${ago(k.saved_at)}</span></div>
        <div class="bk-prev" style="--hl:${esc(k.palette.highlight)};--tx:${esc(k.palette.text)};--bg:${esc(k.palette.bg)}"><span class="bk-title" style="font-family:'${esc(k.fonts?.title || '')}'">[Title card]</span><span class="bk-cap" style="font-family:'${esc(k.fonts?.caption || '')}';${cd.uppercase ? 'text-transform:uppercase' : ''}">the <em>real</em> story</span></div>
        ${b.guide ? `<details class="bk-guide"><summary>style_guide.md</summary><div class="small">${md(b.guide)}</div></details>` : ''}
      </div>` : `<div class="card pad small muted">No brand kit yet. Ask your agent: <b>“make a brand kit from my thumbnails”</b> — it runs <span class="mono">reel.py brand pack</span>, looks at them, and saves a kit whose contrast is checked before it is used.</div>`}</section>`; })(),
  };
  $('#set-panes').innerHTML = panes[tab] || panes.channels;
  $$('[data-ch]', $('#set-panes')).forEach((b) => { b.onclick = async () => { await api('/api/channel/select', { id: b.dataset.ch }); CS.app = null; await pollApp(); showSettings('channels'); }; });
  const sv = $('#set-profile-save'); if (sv) sv.onclick = async () => { await api('/api/channel/profile', { profile_md: $('#set-profile').value }); toast('Brief saved'); };
}

// ---------- video ----------
async function showVideo(vid) {
  CS.screen = 'video'; CS.vid = vid; mount('tpl-video'); $('#v-main').innerHTML = skel(3, 140); $('#v-side').innerHTML = skel(2, 120);
  await loadVideo();
  CS.vidTimer = setInterval(async () => { const v = CS.video; if (!v) return; if ((v.jobs || []).some(isActive)) loadVideo(); }, 3000);
}
function analystState(v, byName) {
  const jobs = (v.jobs || []).filter((j) => j.kind === 'analyse' && isActive(j));
  const out = {};
  for (const n of Object.keys(ANALYST_TITLES)) {
    const j = jobs.find((x) => { const a = (x.payload || x.params || {}).analysts; return !Array.isArray(a) || a.includes(n); });
    out[n] = j ? { status: j.status === 'running' ? 'running' : 'queued' } : byName[n] ? { status: 'done', score: byName[n].overall_score } : { status: 'none' };
  }
  return out;
}
async function loadVideo() {
  let v; try { v = await api('/api/video/' + CS.vid); } catch (e) { if ($('#v-main')) $('#v-main').innerHTML = `<div class="empty">${esc(humanError(e.message))}</div>`; return; }
  if (CS.screen !== 'video' || !$('#v-main')) return;
  CS.video = v; CS.titles[v.id] = v.title;
  setCrumbs([['Library', '#/library'], [v.title]]);
  setTopActions(`${activityButton()}<a class="btn ghost small" href="${esc(v.url)}" target="_blank" rel="noopener">Open on YouTube ↗</a>`); $('#btn-activity').onclick = openActivity;
  const anal = v.analyses || []; const byName = Object.fromEntries(anal.map((a) => [a.analyst, a]));
  const m = v.metrics || {};
  const jobs = v.jobs || []; const active = jobs.filter(isActive); const fetching = active.find((j) => j.kind === 'fetch'); const analysing = active.find((j) => j.kind === 'analyse');
  const failed = jobs.filter((j) => j.status === 'failed' && j.finished_at && Date.now() - Date.parse(j.finished_at) < 86400000 && !active.some((a) => a.kind === j.kind))[0];
  const states = analystState(v, byName);
  const remaining = Object.keys(ANALYST_TITLES).filter((n) => !byName[n]);
  const btnLabel = remaining.length === 5 ? 'Analyse' : remaining.length ? `Run the ${remaining.length} remaining` : 'Re-run all five';
  const chips = [dateTxt(v.upload_date), m.wpm ? `${m.wpm} wpm` : '', m.pause_pct != null ? `${m.pause_pct}% pauses` : '', m.slowest_3min ? `slowest ${m.slowest_3min.start_min}–${m.slowest_3min.end_min} min @ ${m.slowest_3min.wpm}` : '', m.words ? `${nfmt(m.words)} words${v.transcript?.caption_kind ? ' · ' + v.transcript.caption_kind + ' captions' : ''}` : '', m.chapter_count != null ? `${m.chapter_count} chapters` : ''].filter(Boolean);
  $('#v-main').innerHTML = `
    <div class="hero">
      <div class="thumb">${v.media?.thumb ? `<img src="/media/video/${v.id}/thumb.jpg?${v.detailed_at || ''}" alt="">` : v.thumbnail_url ? `<img src="${esc(v.thumbnail_url)}" alt="">` : ''}${v.duration_s ? `<span class="dur">${fmt(v.duration_s)}</span>` : ''}</div>
      <div class="facts"><div class="title">${esc(v.title)}</div>
        <div class="nums">${v.relperf != null ? `<span><span class="num big ${qcls(v.relperf_quartile)}" style="color:${v.relperf_quartile <= 2 ? 'var(--ok)' : v.relperf_quartile === 3 ? 'var(--warn)' : 'var(--bad)'}">${multTxt(v.relperf)}</span> <span class="small">vs your median · quartile ${v.relperf_quartile}</span></span>` : ''}<span><span class="num">${nfmt(v.view_count)}</span> <span class="small">views</span></span><span><span class="num">${nfmt(v.like_count)}</span> <span class="small">likes</span></span><span><span class="num">${nfmt(v.comment_count)}</span> <span class="small">comments</span></span></div>
        <div class="chips">${chips.map((c) => `<span class="pill">${esc(c)}</span>`).join('')}</div></div>
    </div>
    <section style="display:flex;flex-direction:column;gap:10px">
      <div class="sec-head"><h2>Analysts</h2><span class="small">${anal.length ? `${anal.length} of 5 scored · ${esc((anal[0].model || '').replace(/^.*\//, ''))} · ${ago(anal[0].created_at)}` : 'not run yet'}</span><span class="spacer"></span>
        <details class="more" id="v-pick" style="font-size:12px"><summary>choose analysts</summary><div class="checks card pad" style="position:absolute;z-index:5;margin-top:6px">${Object.entries(ANALYST_TITLES).map(([n, t]) => `<label><input type="checkbox" name="an" value="${n}" ${remaining.length ? (remaining.includes(n) ? 'checked' : '') : 'checked'}> ${t}${byName[n] ? ` <span class="dim">v${byName[n].version}</span>` : ''}</label>`).join('')}</div></details>
        <button class="primary" id="v-analyse" ${analysing || fetching ? 'disabled' : ''}>${esc(btnLabel)}</button></div>
      <div id="v-loader" class="hidden"></div>
      <div class="strip">${Object.keys(ANALYST_TITLES).map((n) => analystCard(n, byName[n], v, states[n])).join('')}</div>
      ${failed ? `<div class="banner"><span class="dot warn"></span><span>${esc(humanError(failed.error))}</span><span class="spacer"></span><button class="ghost small" id="v-act">Details</button></div>` : ''}
    </section>
    ${(v.actions || []).length ? `<section style="display:flex;flex-direction:column;gap:10px"><div class="sec-head"><h2>What to change</h2><span class="small">${v.actions.filter((a) => a.status === 'open').length} open · grouped by where you'd do it</span></div>${groupedActions(v.actions, { noVideo: true })}</section>` : ''}
    ${(v.comments || []).length ? `<section><div class="sec-head" style="margin-bottom:8px"><h2>Top comments</h2></div><div class="comments">${v.comments.slice(0, 12).map((c) => `<div class="cm"><span class="likes">${nfmt(c.like_count)}</span><div>${c.author_is_uploader ? '<b class="own">owner</b> ' : ''}${esc(c.text).slice(0, 400)}${c.timestamps?.length ? `<div class="small muted">mentions ${c.timestamps.join(', ')}</div>` : ''}</div></div>`).join('')}</div></section>` : ''}
    ${v.description ? `<details class="desc"><summary>Description</summary><pre>${esc(v.description)}</pre></details>` : ''}`;
  // background work → a scene
  const ld = $('#v-loader');
  if (fetching) { ld.classList.remove('hidden'); const s = stageOf(fetching); if (!ld._loader || ld._loader.name !== 'fetch') Loaders.mount(ld, 'fetch', { live: true }); Loaders.update(ld, { stage: s.stage, msg: s.msg, sub: fetching.status === 'queued' ? 'queued on this computer' : (s.msg || 'metadata · thumbnail · captions · comments') }); }
  else if (analysing) { ld.classList.remove('hidden'); if (!ld._loader || ld._loader.name !== 'analysts') Loaders.mount(ld, 'analysts', { live: true }); Loaders.update(ld, { analysts: states, sub: `${anal.length} of 5 scored · ${analysing.status === 'running' ? 'your agent is on it' : 'waiting for your agent'}` }); }
  else { Loaders.unmount(ld); ld.classList.add('hidden'); }
  bindActionButtons($('#v-main'), loadVideo);
  $$('.strip details').forEach((d) => { const k = v.id + ':' + d.dataset.n; d.addEventListener('toggle', () => { CS.openCards[k] = d.open; }); if (CS.openCards[k]) d.open = true; });
  const va = $('#v-act'); if (va) va.onclick = openActivity;
  $('#v-analyse').onclick = async () => {
    const names = $$('#v-pick input[name=an]:checked').map((i) => i.value); if (!names.length) return toast('Pick at least one analyst');
    try { const r = await api('/api/analyse', { video_ids: [v.id], analysts: names.join(',') }); toast(r.queued.length ? 'Queued: details first, then your agent' : (r.skipped?.[0]?.why === 'up to date' ? 'Already up to date for those analysts' : 'Nothing queued'), 5000); } catch (e) { toast(humanError(e.message), 6000); }
    CS.app = null; setTimeout(loadVideo, 600);
  };
  // side
  const tr = v.transcript; const reel = v.reel;
  $('#v-side').innerHTML = `
    <div class="card reels"><div class="sec-head"><h3>Reels</h3><span class="pill reel">${reel ? esc(reel.phase) : 'none yet'}</span></div>
      <p class="small muted" style="margin:0">${reel ? `${reel.candidates_count} candidates · ${reel.rendered_count} rendered` : 'Downloads the video here, finds the moments, and opens a review with a live vertical preview. Nothing renders until you approve.'}</p>
      <a class="btn primary big" href="#/reel/${v.id}" id="v-reels">${reel ? 'Open the review' : 'Cut reels'}</a>
      ${reel?.clips?.length ? `<ul class="clips">${reel.clips.map((c) => `<li><span class="m">${fmt(c.in_s)}–${fmt(c.out_s)}</span> ${esc(c.title || c.clip_id)} <span class="st ${esc(c.status)}">${esc(c.status)}</span></li>`).join('')}</ul>` : ''}</div>
    <div class="card"><h3>Transcript</h3>
      <span class="small muted">${tr ? `${esc(tr.provider)} ${esc(tr.caption_kind || '')} · ${esc(tr.language || '?')}${tr.translated ? ' · auto-translated' : ''} · ${nfmt(tr.word_count)} words` : (v.caption_langs?.auto?.length || v.caption_langs?.manual?.length ? 'captions exist — fetch details to read them' : v.detail_level >= 2 ? 'no YouTube captions' : 'unknown until details are fetched')}</span>
      <div class="links">${v.has_packed ? `<a href="/api/video/${v.id}/packed" target="_blank">Read the pack</a>` : ''}${!tr && v.detail_level >= 2 ? '<a href="#" id="v-whisper">Transcribe the audio</a>' : ''}</div></div>
    <div class="card"><h3>Details</h3>
      <span class="small muted">${v.detail_level >= 2 ? `Fetched ${ago(v.detailed_at)}: metadata, thumbnail, captions, ${nfmt((v.comments || []).length)} comments.` : 'Not fetched yet — Analyse does it first.'}</span>
      <div class="links"><a href="#" id="v-fetch">${v.detail_level >= 2 ? 'Refresh' : 'Fetch details'}</a></div></div>
    ${(v.chapters || []).length ? `<div class="card"><h3>Chapters</h3><ul class="chapters">${v.chapters.map((c) => `<li><span class="m">${fmt(c.start_time)}</span> ${esc(c.title)}</li>`).join('')}</ul></div>` : ''}
    ${(v.tags || []).length ? `<div class="tags">${v.tags.map((t) => `<span class="pill">${esc(t)}</span>`).join('')}</div>` : ''}`;
  $('#v-fetch').onclick = async (e) => { e.preventDefault(); try { await api('/api/fetch', { video_id: v.id, tier: 1, force: v.detail_level >= 2 }); toast('Fetching details…'); } catch (err) { toast(humanError(err.message), 6000); } setTimeout(loadVideo, 800); };
  const wb = $('#v-whisper'); if (wb) wb.onclick = async (e) => { e.preventDefault(); try { await api('/api/fetch', { video_id: v.id, tier: 2 }); toast('Audio download + transcription queued'); } catch (err) { toast(humanError(err.message), 6000); } setTimeout(loadVideo, 800); };
}
function analystCard(name, a, v, st) {
  const title = ANALYST_TITLES[name];
  if (!a) {
    const running = st?.status === 'running', queued = st?.status === 'queued';
    return `<details class="acard empty ${running ? 'running' : ''}" data-n="${name}"><summary><span class="an">${title}</span><span class="score">${running ? 'reading…' : queued ? 'queued' : '—'}</span><span class="when">${running || queued ? 'with your agent' : 'not run yet'}</span></summary></details>`;
  }
  const scores = Object.entries(a.scores || {});
  const bars = scores.map(([k, s]) => `<div class="bar" title="${esc(s.note || '')}"><span class="k">${esc(k.replace(/_/g, ' '))}</span><i style="width:${(s.score / 10) * 100}%"></i><b>${s.score}</b></div>`).join('');
  const ev = (a.evidence || []).map((e) => `<li>${e.t != null ? `<a class="t" href="${esc(v.url)}&t=${Math.floor(e.t)}s" target="_blank" rel="noopener">${fmt(e.t)}</a> ` : `<span class="src">${esc(e.source || '')}</span> `}“${esc(e.quote)}”${e.note ? ` <span class="muted">— ${esc(e.note)}</span>` : ''}</li>`).join('');
  const acts = (a.actions || []).map((x) => `<li><span class="type">${esc(ACTION_LABELS[x.type] || x.type)}</span> ${esc(x.text)}</li>`).join('');
  const top = scores.slice(0, 3).map(([k, s]) => `${k.replace(/_/g, ' ').slice(0, 10)} ${s.score}`).join(' · ');
  return `<details class="acard" data-n="${name}"><summary><span class="an">${title}</span><span class="score">${a.overall_score}</span><span class="when">${st?.status === 'running' ? 'updating…' : esc(top) || `v${a.version} · ${ago(a.created_at)}`}</span></summary>
    <div class="detail"><div class="bars">${bars}</div><div class="mdb">${md(a.summary_md)}</div>
    ${ev ? `<div class="lab">Evidence</div><ul class="ev">${ev}</ul>` : ''}${acts ? `<div class="lab">Actions</div><ul class="acts">${acts}</ul>` : ''}${detailsHtml(name, a.details || {})}
    <div class="small dim" style="margin-top:8px">v${a.version} · ${ago(a.created_at)}${a.model ? ' · ' + esc(a.model) : ''}</div></div></details>`;
}
function detailsHtml(name, d) {
  const out = [];
  if (d.title_options?.length) out.push(`<div class="lab">Title options</div><ul class="opts">${d.title_options.map((t) => `<li><b>${esc(t.title)}</b>${t.why ? ` <span class="muted">— ${esc(t.why)}</span>` : ''}</li>`).join('')}</ul>`);
  if (d.rewrites?.length) out.push(`<div class="lab">Cold-open rewrites</div><ul class="opts">${d.rewrites.map((t) => `<li>${esc(typeof t === 'string' ? t : t.text || JSON.stringify(t))}</li>`).join('')}</ul>`);
  if (d.requests?.length) out.push(`<div class="lab">Requests (idea backlog)</div><ul class="opts">${d.requests.map((r) => `<li><b>${esc(r.topic)}</b> <span class="m">×${r.count}</span>${r.quotes?.length ? ` <span class="muted">“${esc(r.quotes[0]).slice(0, 120)}”</span>` : ''}</li>`).join('')}</ul>`);
  if (d.outline?.length) out.push(`<div class="lab">Outline</div><ul class="opts">${d.outline.map((o) => `<li><span class="m">${fmt(o.start_s || 0)}–${fmt(o.end_s || 0)}</span> ${esc(o.title || '')} <span class="st ${esc(o.keep || o.action || '')}">${esc(o.keep || o.action || '')}</span></li>`).join('')}</ul>`);
  if (d.chapters?.length) out.push(`<div class="lab">Suggested chapters</div><ul class="opts">${d.chapters.map((c) => `<li><span class="m">${esc(typeof c === 'string' ? c : (c.t != null ? fmt(c.t) + ' ' : '') + (c.title || ''))}</span></li>`).join('')}</ul>`);
  if (d.confusions?.length) out.push(`<div class="lab">Confusions</div><ul class="opts">${d.confusions.map((c) => `<li>${c.t != null ? `<span class="m">${fmt(c.t)}</span> ` : ''}${esc(c.what || '')} <span class="m">×${c.count || 1}</span></li>`).join('')}</ul>`);
  return out.join('');
}

// ---------- search ----------
async function showSearch(q) {
  CS.screen = 'search'; mount('tpl-search'); setCrumbs([['Search']]); setTopActions('');
  $('#nav-search input').value = q;
  let r; try { r = await api('/api/search?q=' + encodeURIComponent(q)); } catch (e) { $('#search-sub').textContent = humanError(e.message); return; }
  if (CS.screen !== 'search') return;
  const n = (r.videos?.length || 0) + (r.segments?.length || 0) + (r.comments?.length || 0);
  $('#search-sub').textContent = `“${q}” · ${n} hit${n === 1 ? '' : 's'}`;
  const vurl = (id) => CS.videos.find((v) => v.id === id)?.url || `https://www.youtube.com/watch?v=${id}`;
  $('#search-results').innerHTML = `
    ${r.videos?.length ? `<h3>Titles & descriptions</h3><ul class="hits">${r.videos.map((x) => `<li><a href="#/video/${x.id}">${esc(x.title)}</a> <span class="muted">${x.hit}</span></li>`).join('')}</ul>` : ''}
    ${r.segments?.length ? `<h3>Transcripts</h3><ul class="hits">${r.segments.map((x) => `<li><a class="m" href="${vurl(x.id)}&t=${Math.floor(x.start_s)}s" target="_blank" rel="noopener">${fmt(x.start_s)}</a> <a href="#/video/${x.id}">${esc(x.title)}</a><br><span class="muted">${x.hit}</span></li>`).join('')}</ul>` : ''}
    ${r.comments?.length ? `<h3>Comments</h3><ul class="hits">${r.comments.map((x) => `<li><a href="#/video/${x.id}">${esc(x.title)}</a> <span class="dim">${esc(x.author || '')} · ${x.like_count} likes</span><br><span class="muted">${x.hit}</span></li>`).join('')}</ul>` : ''}
    ${n ? '' : '<div class="empty card">Nothing found. Transcripts and comments are searchable once a video\'s details are fetched.</div>'}`;
}

router();
