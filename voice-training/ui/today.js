// The front page: one ten-minute session. The server decides which step comes next; this file draws it.
// It runs without Claude Code, and it never suggests a word.

import { api, every, fmtTime, getMic, h, levelBars, onLeave, Recorder, toast } from './lib.js';

const STAGES = { cold: 'Speak', write: 'Write', second: 'Again', third: 'Once more', listen: 'Listen', practise: 'Practise' };
const UNSEEN = { unseen: 'Speak', listen: 'Listen', practise: 'Practise' };
const STEP = { cold: 'First take', second: 'Second take', third: 'Last take', unseen: 'Unseen take' };
const draftKey = (s) => `session-${s.id}-${s.started_at}`;

export async function todayPage(main) {
  let data = await api('today');
  let rec = null, stream = null, busy = false, alive = true, again = false;
  const release = () => { stream?.getTracks().forEach((t) => t.stop()); stream = null; };
  onLeave(() => { alive = false; rec?.stop(); rec = null; release(); });

  const send = async (path, body, btn) => {
    if (btn) btn.disabled = true;
    try { data = await api(path, { body }); draw(); return true; }
    catch (e) { toast(e.message, 'bad'); if (btn) btn.disabled = false; return false; }
  };
  const act = (op, body, btn) => send(`session/${data.session.id}/${op}`, body, btn);
  const show = (...kids) => main.replaceChildren(h('div', { class: 'stack session' }, ...kids));

  function draw() {
    if (!alive) return;
    const s = data.session;
    if (!s) return data.done_today && !again ? finishedView() : startView();
    const stages = s.kind === 'unseen' ? UNSEEN : STAGES;
    const keys = Object.keys(stages), at = keys.indexOf(s.stage);
    show(
      h('ol', { class: 'stagebar', 'aria-label': `Step ${at + 1} of ${keys.length}` },
        keys.map((k, i) => h('li', { class: i < at ? 'on' : i === at ? 'now' : '', 'aria-current': i === at ? 'step' : null }, stages[k]))),
      h('div', { class: 'small muted' }, s.reader ? `${s.topic} · for ${s.reader}` : s.topic),
      ...({ write: writeView, listen: listenView, practise: practiseView }[s.stage] || speakView)(s),
      h('div', {}, h('button', { class: 'btn quiet', onclick: (e) => {
        if (!rec && !busy && confirm('Drop this session? Its recordings are kept.')) act('discard', {}, e.currentTarget);
      } }, 'Drop this session')));
  }

  function startView() {
    const topic = h('input', { class: 'field', id: 'topic', maxlength: 200, placeholder: 'One real thing from today' });
    const reader = h('input', { class: 'field', id: 'reader', maxlength: 200, placeholder: 'A shop owner, a new engineer, an interviewer' });
    const form = h('form', { class: 'stack', onsubmit: (e) => { e.preventDefault(); send('session', { kind: 'core', topic: topic.value, reader: reader.value }, go); } },
      h('label', { for: 'topic' }, 'What will you talk about?'), topic,
      h('label', { for: 'reader' }, 'Who needs to hear it?'), reader);
    const go = h('button', { class: 'btn primary big' }, 'Start');
    form.append(h('div', {}, go));
    show(h('h1', { class: 'display' }, 'Ten minutes, one topic'),
      h('p', { class: 'lede' }, 'Say it cold. Write it down. Say it twice more. The last take should come easier than the first.'),
      data.unseen_due ? h('section', { class: 'card stack' }, h('h2', { style: { margin: 0, fontSize: '17px' } }, 'Your weekly check is due'),
        h('p', { style: { margin: 0 } }, 'Ninety seconds on a topic you haven’t prepared. It shows whether practice carries over.'),
        h('div', {}, h('button', { class: 'btn', onclick: (e) => send('session', { kind: 'unseen' }, e.currentTarget) }, 'Take the check'))) : null,
      form, history());
  }

  function finishedView() {
    const last = data.history[0];
    show(h('h1', { class: 'display' }, 'Done for today'),
      h('p', { class: 'lede' }, 'Tomorrow, pick a different topic.'),
      last.kind === 'core' ? compare(last) : single(last), noted(last),
      h('div', {}, h('button', { class: 'btn', onclick: () => { again = true; draw(); } }, 'Do another session')), history(1));
  }

  // ------------------------------------------------------------ speaking

  function speakView(s) {
    const goal = s.stage === 'unseen' ? 90 : 60;
    const clock = h('span', { class: 'timer' }, '0:00');
    const bars = levelBars(40);
    const live = h('div', { class: 'row card dark', hidden: true }, bars, clock);
    const btn = h('button', { class: 'btn big primary' }, 'Record');
    const upload = async (blob) => {
      try {
        data = await api(`session/${s.id}/take?step=${s.stage}`, { raw: blob, type: blob.type });
        busy = false; draw();
      } catch (e) {
        toast(e.message, 'bad');
        busy = false; btn.disabled = false;
        if (/doesn’t count|doesn't count/.test(e.message)) { live.hidden = true; btn.className = 'btn big primary'; btn.textContent = 'Record again'; btn.onclick = record; return; }
        btn.textContent = 'Try saving again';              // keep the recording; the same button retries
        btn.onclick = () => { busy = true; btn.disabled = true; upload(blob); };
      }
    };
    async function record() {
      if (busy) return;
      busy = true; btn.disabled = true;
      if (!rec) {
        try { stream = await getMic(); } catch (e) { toast('Can’t use the microphone: ' + e.message, 'bad'); }
        busy = false; btn.disabled = false;
        if (!stream) return;
        if (!alive) return release();
        rec = new Recorder(stream, (m) => { bars.push(m.db); if (rec) clock.textContent = fmtTime(rec.elapsed()); });
        rec.start();
        live.hidden = false; btn.textContent = 'Stop'; btn.className = 'btn big hot';
        return;
      }
      btn.textContent = 'Saving…';
      const blob = await rec.stop();
      rec = null; release();
      await upload(blob);
    }
    btn.onclick = record;
    const head = { cold: 'Say it without notes', second: 'Now say it from your keywords', third: 'Once more', unseen: s.topic }[s.stage];
    const help = { cold: `About a minute. It will be messy, and that’s the point.`, second: 'About a minute. Don’t read; talk.',
      third: 'Same words or new ones. Keep the meaning.', unseen: 'About 90 seconds, starting now. Don’t plan it.' }[s.stage];
    return [h('h1', { class: 'display' }, head), h('p', { class: 'lede' }, help),
      s.lines && s.stage !== 'unseen' ? h('ul', { class: 'keys' }, s.lines.map((l) => h('li', {}, l.word))) : null,
      live, h('div', { class: 'row' }, btn, h('span', { class: 'small muted' }, `Aim for ${fmtTime(goal)}. A take needs ${data.min_speech_s} seconds of speech to count.`))];
  }

  // ------------------------------------------------------------ writing

  function writeView(s) {
    const key = draftKey(s);
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(key)) || {}; } catch { /* a broken draft is an empty one */ }
    const clock = h('span', { class: 'timer' }, '0:00');
    const t0 = Date.now();
    const id = setInterval(() => { if (!clock.isConnected) return clearInterval(id); clock.textContent = fmtTime((Date.now() - t0) / 1000); }, 500);
    const fields = data.lines.map((l) => {
      const text = h('input', { class: 'field', id: `l-${l.key}`, maxlength: 400, value: saved[l.key]?.text || '' });
      const word = h('input', { class: 'field', maxlength: 60, placeholder: 'Keyword', 'aria-label': `Keyword for ${l.label}`, value: saved[l.key]?.word || '' });
      const row = h('div', { class: 'line' }, h('label', { for: `l-${l.key}` }, `${l.label}. `, h('span', {}, l.ask)), text, word);
      return { key: l.key, text, word, row };
    });
    const values = () => fields.map((f) => ({ key: f.key, text: f.text.value, word: f.word.value }));
    const go = h('button', { class: 'btn primary big' }, 'Use these keywords');
    const form = h('form', { class: 'stack', oninput: () => localStorage.setItem(key, JSON.stringify(Object.fromEntries(values().map((v) => [v.key, v])))),
      onsubmit: async (e) => { e.preventDefault(); if (await act('lines', { lines: values() }, go)) localStorage.removeItem(key); } },
      fields.map((f) => f.row), h('div', { class: 'row' }, go));
    return [h('div', { class: 'spread' }, h('h1', { class: 'display' }, 'Write what you meant'), clock),
      h('p', { class: 'lede' }, `Two minutes. Short lines are fine, and ${data.min_lines} are enough. Give each line a keyword: it’s all you’ll see next.`), form];
  }

  // ------------------------------------------------------------ listening

  function listenView(s) {
    const t = s.takes[s.takes.length - 1];
    const note = h('input', { class: 'field', id: 'note', maxlength: 400, disabled: true });
    const go = h('button', { class: 'btn primary big', disabled: true }, 'Save what I heard');
    const audio = player(t);
    audio.addEventListener('ended', () => { note.disabled = go.disabled = false; note.focus(); });
    const boxes = s.kind === 'unseen' ? data.checks.map((c) => ({ key: c.key, el: h('input', { type: 'checkbox' }), label: c.label })) : [];
    const restarts = s.kind === 'unseen' ? h('input', { class: 'field', id: 'restarts', type: 'number', min: 0, max: 99, style: { maxWidth: '120px' } }) : null;
    return [h('h1', { class: 'display' }, s.target), h('p', { class: 'lede' }, 'Listen to the whole take for this one thing.'), audio,
      h('form', { class: 'stack', onsubmit: (e) => { e.preventDefault();
        act('listen', { note: note.value, checks: { ...Object.fromEntries(boxes.map((b) => [b.key, b.el.checked])), restarts: restarts?.value } }, go); } },
        restarts ? [h('label', { for: 'restarts' }, 'Restarts you counted'), restarts] : null,
        boxes.map((b) => h('label', { class: 'row' }, b.el, b.label)),
        h('label', { for: 'note' }, 'What did you hear?'), note,
        h('div', { class: 'row' }, go, h('span', { class: 'small muted' }, 'Opens when the recording ends.')))];
  }

  // ------------------------------------------------------------ words and sentences

  function practiseView(s) {
    const text = h('input', { class: 'field', id: 'item', maxlength: 300 });
    const tryIt = (body) => h('div', { class: 'row' },
      h('button', { class: 'btn', onclick: (e) => act('item', { ...body(), ok: true }, e.currentTarget) }, 'Got it'),
      h('button', { class: 'btn', onclick: (e) => act('item', { ...body(), ok: false }, e.currentTarget) }, 'Not yet'));
    return [h('h1', { class: 'display' }, 'Fix one thing'),
      h('p', { class: 'lede' }, 'Say the whole sentence out loud three times. “Not yet” brings it back next session.'),
      data.due.map((i) => h('div', { class: 'card stack' }, h('div', { style: { fontFamily: 'var(--read)', fontSize: '20px' } }, i.text), tryIt(() => ({ id: i.id })))),
      h('div', { class: 'card stack' }, h('label', { for: 'item' }, 'A word or sentence you stumbled on'), text, tryIt(() => ({ text: text.value }))),
      s.practised.length ? h('p', { class: 'small muted' }, 'Practised: ' + s.practised.map((p) => `${p.text} (${p.ok ? 'got it' : 'not yet'})`).join('; ')) : null,
      h('div', {}, h('button', { class: 'btn primary big', onclick: (e) => { again = false; act('finish', {}, e.currentTarget); } }, s.practised.length ? 'Finish' : 'Nothing today, finish'))];
  }

  function history(skip = 0) {
    const past = data.history.slice(skip);
    if (!past.length) return null;
    return h('section', { style: { marginTop: '18px' } }, h('h2', { style: { fontSize: '17px' } }, `Earlier sessions (${data.finished} finished)`),
      past.map((s) => h('details', {}, h('summary', {}, `${when(s.finished_at)}: ${s.topic}${s.kind === 'unseen' ? ' (weekly check)' : ''}`),
        h('div', { class: 'stack', style: { paddingTop: '12px' } }, s.kind === 'core' ? compare(s) : single(s), noted(s)))));
  }

  draw();
  // Measurements arrive a few seconds after a take. Redraw only a page that shows them, and never over typing or playback.
  every(2500, async () => {
    const shown = data.session ? [] : data.history.flatMap((s) => s.takes);
    if (!shown.some((t) => t.analysis === 'pending')) return;
    const next = await api('today').catch(() => null);
    const quiet = ![...main.querySelectorAll('audio')].some((a) => !a.paused) && !main.contains(document.activeElement);
    if (next && quiet && !data.session && JSON.stringify(next) !== JSON.stringify(data)) { data = next; draw(); }
  });
}

const player = (t) => h('audio', { controls: true, preload: 'none', src: `/api/takes/${t.id}/audio`, 'aria-label': STEP[t.step] });
const when = (ts) => new Date(ts * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
const of = (s, step) => s.takes.find((t) => t.step === step);

function compare(s) {
  const a = of(s, 'cold'), b = of(s, 'third');
  return h('section', { class: 'card stack' },
    h('div', { class: 'pair' }, [a, b].map((t) => h('div', { class: 'stack' }, h('b', {}, STEP[t.step]), player(t)))), measures([a, b]));
}

const single = (s) => h('section', { class: 'card stack' }, player(of(s, 'unseen')), measures([of(s, 'unseen')]));

function noted(s) {
  const c = s.checks || {};
  return h('div', { class: 'small' }, h('div', {}, h('b', {}, s.target), ' ', s.note),
    s.kind === 'unseen' ? h('div', { class: 'muted' }, `${c.restarts ?? 'No'} restarts counted · ${c.fix ? 'reached' : 'missed'} the answer · ending ${c.ending ? 'clean' : 'trailed off'}`) : null);
}

function measures(takes) {
  if (takes.some((t) => t.analysis === 'pending')) return h('p', { class: 'small muted' }, 'Measuring…');
  const rows = [['Length', 'duration_s', ' s'], ['Pace', 'wpm', ' wpm'], ['Fillers per 100 words', 'fillers_per_100', ''], ['Pitch movement', 'f0_sd_st', ' st']]
    .filter(([, k]) => takes.some((t) => t.metrics?.[k] != null));
  if (!rows.length) return h('p', { class: 'small muted' }, 'This take couldn’t be measured. The recording is saved.');
  return h('table', {}, takes.length > 1 ? h('thead', {}, h('tr', {}, h('td', {}), takes.map((t) => h('th', { scope: 'col' }, STEP[t.step])))) : null,
    h('tbody', {}, rows.map(([name, k, unit]) => h('tr', {}, h('th', { scope: 'row' }, name),
      takes.map((t) => h('td', { class: 'mono' }, t.metrics?.[k] == null ? '–' : `${k === 'duration_s' ? Math.round(t.metrics[k]) : t.metrics[k]}${unit}`))))));
}
