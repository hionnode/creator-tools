// Voice coach: the speaking test runner (S1–S7), the practice recorder with live meters, and a take's report.

import { api, every, fmtTime, getMic, go, h, levelBars, onLeave, Recorder, toast } from './lib.js';

let micStream = null;
async function mic() {
  if (micStream && micStream.getAudioTracks().some((t) => t.readyState === 'live')) return micStream;
  micStream = await getMic();
  return micStream;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------------------------------------------------------------- the runner

export async function speakingTest(main) {
  const s = await api('tools/speaking');
  if (!s.open || s.open.status !== 'in_progress') return go('#/speaking');
  let a = await api(`attempts/${s.open.id}`);
  let alive = true;
  onLeave(() => { alive = false; });

  const stepsOf = (x) => x.tests.flatMap((t) => Array.from({ length: t.parts || 1 }, (_, p) => ({ t, part: p })));
  const next = (steps) => steps.findIndex(({ t, part }) => !t.done_parts.includes(part));

  const gate = h('div', { class: 'stack', style: { maxWidth: '640px' } },
    h('h1', { class: 'display' }, 'Microphone check'),
    h('p', { class: 'lede' }, 'The browser will ask for your microphone. Use the same mic and distance you’ll use for retakes.'),
    h('div', {}, h('button', { class: 'btn primary big', onclick: async () => {
      try { await mic(); loop(); } catch (e) { toast('No microphone: ' + e.message, 'bad'); }
    } }, 'Allow microphone')));
  if (micStream) loop(); else main.replaceChildren(gate);

  async function loop() {
    while (alive) {
      const steps = stepsOf(a);
      const i = next(steps);
      if (i < 0) {
        main.replaceChildren(h('div', { class: 'loading' }, 'Sending your recordings for analysis…'));
        try { await api(`attempts/${a.id}/finish`, { body: {} }); } catch (e) { toast(e.message, 'bad'); }
        return go('#/speaking');
      }
      const ok = await runStep(main, a, steps, i, () => alive);
      if (!alive) return;
      if (ok) a = await api(`attempts/${a.id}`);
    }
  }
}

function header(a, steps, i, t) {
  return h('div', { class: 'progress' },
    h('span', { class: 'small muted' }, `Test ${a.tests.indexOf(t) + 1} of ${a.tests.length}`),
    h('div', { class: 'bar', style: { gridTemplateColumns: `repeat(${steps.length}, 1fr)` } },
      steps.map((_, k) => h('span', { class: k < i ? 'done' : k === i ? 'now' : '' }))),
    h('a', { href: '#/speaking', class: 'small muted' }, 'Pause'));
}

function material(t, part, a) {
  const f = t.form || {};
  if (t.id === 'S1') {
    return h('div', { class: 'stack' },
      h('div', { class: 'prompt' }, 'Three things, in one 30-second recording:'),
      h('ol', { style: { fontSize: '20px', lineHeight: 1.8, margin: 0 } },
        h('li', {}, 'Hold “aah” for about 5 seconds.'),
        h('li', {}, 'Glide from your lowest comfortable note to your highest, and back.'),
        h('li', {}, 'Count from 1 to 10 at the volume you’d use across a meeting room.')));
  }
  if (t.id === 'S2') {
    return h('div', { class: 'stack' },
      h('div', { class: 'eyebrow' }, part === 0 ? 'Part 1 of 2 · a standard passage' : 'Part 2 of 2 · a technical paragraph'),
      h('div', { class: 'material', style: { fontSize: '21px', background: 'transparent', padding: 0 } }, part === 0 ? a.rainbow : f.paragraph),
      h('p', { class: 'muted small' }, 'Read it naturally, as if narrating a video.'));
  }
  if (t.id === 'S3') {
    const ws = (f.sentence || '').split(' ');
    const target = (f.targets || [])[part];
    return h('div', { class: 'stack' },
      h('div', { class: 'eyebrow' }, `Reading ${part + 1} of 3 · stress the underlined word`),
      h('div', { class: 'prompt' }, ws.map((w, k) => [k ? ' ' : '', k === target ? h('span', { class: 'stress-word' }, w) : w])),
      h('p', { class: 'muted small' }, 'Say the sentence once, so the stressed word changes what it means.'));
  }
  if (t.id === 'S5') return diagram(f);
  const text = f.prompt || f.scenario || '';
  return h('div', { class: 'stack' },
    t.id === 'S7' ? h('div', { class: 'eyebrow' }, 'Your manager asks') : null,
    h('div', { class: 'prompt' }, text),
    h('p', { class: 'muted small' }, t.id === 'S6' ? 'Hook us in the first 3 seconds, then make one point.' :
      t.id === 'S7' ? 'Answer bottom line first.' : 'There’s no right answer. Talk it through.'));
}

export function diagram(f) {
  const nodes = f.nodes || [];
  const pos = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 100 100');
  svg.setAttribute('preserveAspectRatio', 'none');
  const labels = [];
  for (const e of f.edges || []) {
    const A = pos[e.from], B = pos[e.to];
    if (!A || !B) continue;
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    Object.entries({ x1: A.x, y1: A.y, x2: B.x, y2: B.y, stroke: '#8C877B', 'stroke-width': 2, 'vector-effect': 'non-scaling-stroke' })
      .forEach(([k, v]) => line.setAttribute(k, v));
    svg.append(line);
    if (e.label) labels.push(h('span', { class: 'mono small muted', style: { position: 'absolute', left: `${(A.x + B.x) / 2}%`, top: `${(A.y + B.y) / 2}%`, transform: 'translate(-50%, -130%)', background: 'var(--panel)', padding: '0 6px', whiteSpace: 'nowrap' } }, e.label));
  }
  return h('div', { class: 'stack' },
    h('div', { class: 'row' }, h('span', { class: 'prompt', style: { fontSize: '28px' } }, 'Explain this to a smart non-engineer'), h('span', { class: 'chip' }, f.title)),
    h('div', { class: 'diagram' }, svg, labels,
      nodes.map((n) => h('div', { class: 'node', style: { left: `${n.x}%`, top: `${n.y}%` } }, h('b', {}, n.label), n.sub ? h('span', {}, n.sub) : null))));
}

async function runStep(main, a, steps, i, alive) {
  const { t, part } = steps[i];
  const camera = t.camera ? h('video', { class: 'camera', autoplay: true, muted: true, playsinline: true }) : null;
  let camStream = null;
  if (camera) {
    try { camStream = await navigator.mediaDevices.getUserMedia({ video: true }); camera.srcObject = camStream; } catch (e) { /* optional */ }
  }
  const stopCam = () => camStream && camStream.getTracks().forEach((x) => x.stop());
  onLeave(stopCam);
  const bars = levelBars(60);
  const clock = h('span', { class: 'timer', style: { color: '#fff' } }, fmtTime(t.seconds));
  const led = h('span', { class: 'led idle' });
  const state = h('span', { class: 'mono' }, 'Ready');
  const action = h('button', { class: 'btn hot' }, t.prep ? `Start ${t.prep} s to think` : 'Start recording');
  const done = h('button', { class: 'btn', style: { display: 'none' } }, 'I’m done');
  main.replaceChildren(h('div', { class: 'stack', style: { maxWidth: '1180px' } },
    header(a, steps, i, t),
    h('div', {}, h('h1', { class: 'display', style: { fontSize: '40px' } }, t.name), h('p', { class: 'muted', style: { margin: '6px 0 0' } }, t.what)),
    h('div', { class: 'stage' }, h('div', { class: 'row', style: { alignItems: 'flex-start', gap: '28px', flexWrap: 'nowrap' } },
      h('div', { style: { flexGrow: 1 } }, material(t, part, a)), camera)),
    h('div', { class: 'recbar' }, led, state, bars, clock, action, done)));

  await new Promise((res) => (action.onclick = res));
  action.style.display = 'none';
  if (t.prep) {
    state.textContent = 'Think';
    for (let k = t.prep; k > 0 && alive(); k--) { clock.textContent = fmtTime(k); await sleep(1000); }
  }
  if (!alive()) { stopCam(); return false; }
  const stream = await mic();
  const rec = new Recorder(stream, (m) => bars.push(m.db));
  rec.start();
  led.className = 'led';
  state.textContent = 'Recording';
  done.style.display = '';
  let stopEarly = false;
  done.onclick = () => (stopEarly = true);
  while (alive() && !stopEarly && rec.elapsed() < t.seconds) {
    clock.textContent = fmtTime(t.seconds - rec.elapsed());
    await sleep(200);
  }
  const blob = await rec.stop();
  stopCam();
  if (!alive()) return false;
  state.textContent = 'Uploading';
  done.style.display = 'none';
  try {
    await api(`attempts/${a.id}/audio?test=${t.id}&part=${part}`, { raw: blob, type: blob.type });
    return true;
  } catch (e) {
    toast(e.message, 'bad');
    return false;
  }
}

// ---------------------------------------------------------------- practice

export async function speakingPractice(main) {
  const takes = await api('takes');
  let script = localStorage.getItem('prompter') || '';
  let beat = 0;
  const beats = () => script.split(/\n\s*\n/).map((b) => b.trim()).filter(Boolean);
  const prompter = h('div', { class: 'prompter', 'aria-live': 'polite' });
  const drawPrompter = () => {
    const bs = beats();
    if (!bs.length) return prompter.replaceChildren(h('div', { class: 'prev' }, 'Free talk. Or paste a script below (a blank line between beats) to get a teleprompter.'));
    beat = Math.max(0, Math.min(beat, bs.length - 1));
    prompter.replaceChildren(h('div', { class: 'prev' }, bs[beat - 1] || ''), h('div', { class: 'cur' }, bs[beat]),
      h('div', { class: 'next' }, bs[beat + 1] || ''), h('div', { class: 'small', style: { color: '#9F9B91' } }, `Beat ${beat + 1} of ${bs.length}`));
  };
  drawPrompter();
  const scriptBox = h('textarea', { class: 'answer short', placeholder: 'Paste or write a script. Blank lines split it into beats.', 'aria-label': 'Script' });
  scriptBox.value = script;
  scriptBox.addEventListener('input', () => { script = scriptBox.value; localStorage.setItem('prompter', script); drawPrompter(); });

  const pace = h('span', { class: 'big' }, '–');
  const paceMark = h('span', { class: 'mark', style: { left: '0%' } });
  const pauseNow = h('span', { class: 'big' }, '0');
  const pauseNote = h('div', { class: 'small muted' }, 'pauses this take');
  const pitchNow = h('span', { class: 'big' }, '–');
  const pitchNote = h('div', { class: 'small muted' }, 'variation shows after a few seconds');
  const lvl = h('span', { class: 'mark', style: { left: '0%', background: 'var(--ink)' } });
  const meters = h('aside', { class: 'meters', style: { width: '320px', flexShrink: 0 } },
    h('div', { class: 'spread' }, h('b', {}, 'Live'), h('span', { class: 'small muted' }, 'Meters only. Notes come after the take.')),
    h('div', { class: 'card' }, h('div', { class: 'spread' }, h('span', { class: 'small muted' }, 'Pace (approximate)'), h('span', {}, pace, h('span', { class: 'small' }, ' wpm'))),
      h('div', { class: 'gauge' }, h('span', { class: 'band', style: { left: '30%', width: '20%' } }), paceMark),
      h('div', { class: 'spread small muted' }, h('span', {}, '70'), h('span', {}, 'band 130–160'), h('span', {}, '270'))),
    h('div', { class: 'card' }, h('div', { class: 'spread' }, h('span', { class: 'small muted' }, 'Pauses'), pauseNow), pauseNote),
    h('div', { class: 'card' }, h('div', { class: 'spread' }, h('span', { class: 'small muted' }, 'Pitch'), pitchNow), pitchNote),
    h('div', { class: 'card' }, h('div', { class: 'spread' }, h('span', { class: 'small muted' }, 'Volume')), h('div', { class: 'gauge' }, h('span', { class: 'band', style: { left: '45%', width: '35%' } }), lvl)),
    h('p', { class: 'small muted', style: { lineHeight: 1.5 } }, 'Fillers and exact pace come from the transcript after the take.'));

  let rec = null, t0 = 0;
  const clock = h('span', { class: 'timer' }, '0:00');
  const btn = h('button', { class: 'btn primary big' }, 'Record a take');
  const onMeter = (m) => {
    const wpm = Math.round((m.syllRate * 60) / 1.45);
    pace.textContent = m.voiced || wpm ? wpm : pace.textContent;
    paceMark.style.left = `${Math.max(0, Math.min(100, ((wpm - 70) / 200) * 100))}%`;
    paceMark.style.background = wpm > 160 || (wpm && wpm < 130) ? 'var(--accent)' : 'var(--good)';
    pauseNow.textContent = m.pauses;
    pauseNote.textContent = m.silence > 0.25 ? `pausing · ${m.silence.toFixed(1)} s` : 'pauses this take';
    if (m.pitch) pitchNow.textContent = `${Math.round(m.pitch)} Hz`;
    if (m.pitchSd != null) pitchNote.textContent = m.pitchSd < 1.5 ? `Flat · ${m.pitchSd.toFixed(1)} st variation` : `Moving · ${m.pitchSd.toFixed(1)} st variation`;
    lvl.style.left = `${Math.max(0, Math.min(100, ((m.db + 70) / 70) * 100))}%`;
    clock.textContent = fmtTime(rec ? rec.elapsed() : 0);
  };
  btn.onclick = async () => {
    if (!rec) {
      try { rec = new Recorder(await mic(), onMeter); } catch (e) { return toast('No microphone: ' + e.message, 'bad'); }
      rec.start(); t0 = Date.now();
      btn.textContent = 'Stop take'; btn.classList.add('hot');
      return;
    }
    btn.disabled = true; btn.textContent = 'Uploading…';
    const blob = await rec.stop();
    rec = null;
    try {
      const r = await api('takes', { raw: blob, type: blob.type, headers: { 'X-Script': encodeURIComponent(beats()[beat] || '') } });
      go(`#/speaking/take/${r.take}`);
    } catch (e) { toast(e.message, 'bad'); btn.disabled = false; btn.textContent = 'Record a take'; }
  };
  onLeave(() => rec && rec.stop());

  const nav = h('div', { class: 'row' },
    h('button', { class: 'btn', onclick: () => { beat--; drawPrompter(); } }, '← Beat'),
    h('button', { class: 'btn', onclick: () => { beat++; drawPrompter(); } }, 'Beat →'));
  main.replaceChildren(h('div', { class: 'stack' },
    h('div', { class: 'spread' }, h('div', {}, h('div', { class: 'eyebrow' }, 'Voice coach · practice'), h('h1', { class: 'display', style: { fontSize: '40px' } }, 'Practice out loud')),
      h('a', { href: '#/speaking', class: 'small' }, 'Your profile and plan →')),
    h('div', { class: 'row', style: { alignItems: 'flex-start', gap: '20px', flexWrap: 'nowrap' } },
      h('section', { class: 'stack', style: { flexGrow: 1, minWidth: 0 } }, prompter, h('div', { class: 'row' }, btn, clock, nav), scriptBox),
      meters),
    h('h2', { class: 'display', style: { fontSize: '26px', marginTop: '10px' } }, 'Your takes'),
    takes.length ? h('div', { class: 'stack', style: { gap: '6px' } }, takes.map((t) => h('a', { class: 'card row', href: `#/speaking/take/${t.id}`, style: { textDecoration: 'none', color: 'inherit', padding: '12px 18px' } },
      h('span', { class: 'mono small' }, new Date(t.created_at * 1000).toLocaleString()),
      h('span', { class: 'small' }, t.duration_s ? `${Math.round(t.duration_s)} s` : ''),
      t.metrics && t.metrics.wpm ? h('span', { class: 'small' }, `${t.metrics.wpm} wpm · ${t.metrics.fillers_per_100} fillers/100`) : null,
      h('span', { class: 'chip' + (t.reviewed ? ' good' : '') }, t.reviewed ? 'reviewed' : t.analysis)))) : h('p', { class: 'muted' }, 'No takes yet.')));
}

// ---------------------------------------------------------------- one take

const FILLER_RE = /^(um+|uh+|erm|er|ah|hmm|basically|actually|literally|matlab|yaani|toh|accha|acha)[,.!?]?$/i;

export async function takePage(main, id) {
  const draw = async () => {
    const t = await api(`takes/${id}`);
    const m = t.metrics || {};
    const tr = t.transcript || {};
    const words = tr.words || [];
    const runs = tr.runs || [];
    const tx = h('p', { class: 'transcript' });
    let lastRun = -1;
    for (const w of words) {
      if (w.run !== lastRun) {
        if (lastRun >= 0 && runs[w.run] && runs[lastRun]) {
          const gap = runs[w.run][0] - runs[lastRun][1];
          if (gap >= 1) tx.append(' ', h('span', { class: 'pause' }, `‖ ${gap.toFixed(1)} s`), ' ');
        }
        tx.append(' ', h('span', { class: 'ts' }, fmtTime(w.start)));
        lastRun = w.run;
      }
      tx.append(' ', FILLER_RE.test(w.w) ? h('span', { class: 'filler' }, w.w) : w.w);
    }
    const tl = m.pace_timeline || [];
    const bars = h('div', { class: 'bars' },
      h('span', { class: 'bandline', style: { bottom: `${(140 / 260) * 100}%`, height: `${(20 / 260) * 100}%` } }),
      tl.map((x) => h('span', { class: 'b' + (x.wpm > 160 ? ' hot' : ''), style: { height: `${Math.min(100, (x.wpm / 260) * 100)}%` }, title: `${x.t}s · ${x.wpm} wpm` })));
    const rv = t.review;
    const notes = rv ? h('div', { class: 'card stack' }, h('h3', {}, 'Three things from this take'),
      rv.notes.map((n) => h('div', { class: 'row', style: { alignItems: 'flex-start', flexWrap: 'nowrap' } },
        h('span', { class: 'mono small', style: { color: n.kind === 'keep' ? 'var(--good)' : 'var(--accent)', minWidth: '44px' } }, fmtTime(n.t)),
        h('div', { class: 'small', style: { lineHeight: 1.55 } }, h('q', { style: { fontFamily: 'var(--read)', fontStyle: 'italic' } }, n.quote), ' — ', n.note))),
      h('h3', { style: { marginTop: '8px' } }, 'Drills'),
      rv.drills.map((d) => h('div', { class: 'spread small' }, h('span', {}, d.text), h('span', { class: 'muted' }, `${d.minutes} min`))))
      : h('div', { class: 'card soft' }, t.analysis === 'failed' ? `Analysis failed: ${t.error}` :
        t.analysis !== 'done' ? 'Transcribing with Sarvam and measuring…' : 'Waiting for Claude Code’s notes. Keep ./coach ui running in Claude Code.');
    const stat = (label, v, sub) => h('div', { class: 'card' }, h('div', { class: 'small muted' }, label), h('div', { class: 'mono', style: { fontSize: '22px' } }, v ?? '–'), sub ? h('div', { class: 'small muted' }, sub) : null);
    main.replaceChildren(h('div', { class: 'stack' },
      h('div', { class: 'spread' },
        h('div', {}, h('div', { class: 'eyebrow' }, `Practice take ${id}`), h('h1', { class: 'display', style: { fontSize: '40px' } }, rv && rv.summary ? rv.summary : `${Math.round(t.duration_s || 0)} seconds`)),
        h('a', { class: 'btn primary', href: '#/speaking/practice' }, 'Record another take')),
      h('div', { class: 'grid3', style: { gridTemplateColumns: 'repeat(5, minmax(0,1fr))' } },
        stat('Pace', m.wpm && `${m.wpm} wpm`, 'band 130–160 explaining'),
        stat('Fillers', m.fillers_per_100 != null ? `${m.fillers_per_100}/100` : null, m.fillers ? Object.entries(m.fillers.en || {}).map(([k, v]) => `${k} ×${v}`).join(', ') : ''),
        stat('Pauses', m.pauses, m.long_pauses != null ? `${m.long_pauses} longer than a second` : ''),
        stat('Pitch variation', m.f0_sd_st != null ? `${m.f0_sd_st} st` : null, 'semitones, higher = livelier'),
        stat('Sentence ends', m.end_drop_db == null ? null : m.end_drop_db >= 3 ? `fade ${m.end_drop_db} dB` : 'hold',
          m.end_drop_db == null ? '' : m.end_drop_db >= 3 ? 'last words get quieter' : `within ${Math.abs(m.end_drop_db)} dB of the rest`)),
      h('div', { class: 'grid2', style: { gridTemplateColumns: '1.2fr 1fr' } },
        h('div', { class: 'stack' }, h('div', { class: 'card' }, h('h3', {}, 'What you said'), words.length ? tx : h('p', { class: 'muted' }, tr.text || '…')),
          tl.length ? h('div', { class: 'card' }, h('h3', {}, 'Pace, every 4 seconds'), bars, h('div', { class: 'small muted' }, 'Shaded band: 140–160 wpm')) : null),
        notes)));
    return t;
  };
  const t = await draw();
  if (!t.review && t.analysis !== 'failed') {
    const id = every(3000, async () => { const x = await draw(); if (x.review || x.analysis === 'failed') clearInterval(id); });
  }
}
