// Writing helper: the test runner (W1–W6) and the practice editor (Clarity / Correctness / Technical).

import { api, countWords, every, fmtTime, go, h, onLeave, toast } from './lib.js';

// ---------------------------------------------------------------- the runner

export async function writingTest(main) {
  const s = await api('tools/writing');
  if (!s.open || s.open.status !== 'in_progress') return go('#/writing');
  const a = await api(`attempts/${s.open.id}`);
  const idx = a.tests.findIndex((t) => !t.done_parts.includes(0));
  if (idx < 0) {
    try { await api(`attempts/${a.id}/finish`, { body: {} }); } catch (e) { toast(e.message, 'bad'); }
    return go('#/writing');
  }
  const t = a.tests[idx];
  const t0 = Date.now();
  const timer = h('span', { class: 'timer', 'aria-live': 'off' }, fmtTime(t.seconds));
  every(500, () => {
    const left = t.seconds - (Date.now() - t0) / 1000;
    timer.textContent = left >= 0 ? fmtTime(left) : `+${fmtTime(-left)}`;
    timer.classList.toggle('over', left < 0);
  });
  const noPaste = (el) => {
    el.addEventListener('paste', (e) => { e.preventDefault(); toast('Paste is off during the test. Type it yourself.'); });
    el.addEventListener('drop', (e) => e.preventDefault());
    return el;
  };
  const ui = build(t, a, noPaste);
  const submit = h('button', { class: 'btn primary', onclick: async () => {
    const payload = ui.value();
    if (!payload.ok) return toast(payload.why, 'bad');
    submit.disabled = true;
    try {
      await api(`attempts/${a.id}/responses`, { body: { test: t.id, text: payload.text, answer: { ...payload.answer, elapsed_s: Math.round((Date.now() - t0) / 1000) } } });
      render();
    } catch (e) { toast(e.message, 'bad'); submit.disabled = false; }
  } }, idx === a.tests.length - 1 ? 'Submit and finish' : 'Submit, next test');
  const render = () => go('#/writing/test');
  main.replaceChildren(h('div', { class: 'stack', style: { maxWidth: '1180px' } },
    h('div', { class: 'progress' },
      h('span', { class: 'small muted' }, `Test ${idx + 1} of ${a.tests.length}`),
      h('div', { class: 'bar', style: { gridTemplateColumns: `repeat(${a.tests.length}, 1fr)` } },
        a.tests.map((x, i) => h('span', { class: i < idx ? 'done' : i === idx ? 'now' : '' }))),
      timer),
    h('div', {}, h('h1', { class: 'display', style: { fontSize: '40px' } }, t.name), h('p', { class: 'muted', style: { margin: '6px 0 0' } }, ui.instructions)),
    ui.el,
    h('div', { class: 'spread', style: { alignItems: 'center' } },
      h('span', { class: 'small muted' }, 'No hints during the test. Paste is off. Going over time or length is recorded, not blocked.'),
      submit)));
  ui.focus && ui.focus();
}

function counter(el, limit, unit = 'words') {
  const c = h('span', { class: 'counter' });
  const upd = () => {
    const n = unit === 'chars' ? el.value.length : countWords(el.value);
    c.textContent = `${n}${limit ? ` / ${limit}` : ''} ${unit === 'chars' ? 'characters' : 'words'}`;
    c.classList.toggle('over', !!limit && n > limit);
  };
  el.addEventListener('input', upd);
  upd();
  return c;
}

function build(t, a, noPaste) {
  const f = t.form || {};
  const area = (cls = '') => noPaste(h('textarea', { class: 'answer ' + cls, spellcheck: 'true', 'aria-label': 'Your answer' }));
  if (t.id === 'W1') {
    const ta = area();
    ta.value = f.passage || '';
    const target = Math.round(countWords(f.passage || '') * 0.6);
    return {
      instructions: 'Cut this to about 60% of its length without losing a single fact. It also hides 4 errors (2 grammar, 2 technical). Fix them as you go. Your version starts as a copy of the original.',
      el: h('div', { class: 'grid2', style: { gridTemplateColumns: '1fr 1fr', gap: '18px' } },
        h('div', { class: 'stack' }, h('span', { class: 'eyebrow' }, `Original · ${countWords(f.passage || '')} words`), h('div', { class: 'material' }, f.passage)),
        h('div', { class: 'stack' }, h('label', { class: 'eyebrow' }, 'Your version'), ta,
          h('span', {}, counter(ta), h('span', { class: 'small muted' }, ` · aim for about ${target}`)))),
      value: () => ({ ok: true, text: ta.value }), focus: () => ta.focus(),
    };
  }
  if (t.id === 'W2') {
    const ta = area();
    return {
      instructions: `Explain ${f.concept} to ${f.reader}. 150 words or fewer.`,
      el: h('div', { class: 'stack' }, h('div', { class: 'card soft' }, h('div', { class: 'eyebrow' }, 'Your reader'), h('h2', { class: 'display', style: { fontSize: '28px', marginTop: '6px' } }, `${f.reader} asks: “what is ${f.concept}?”`)), ta, counter(ta, 150)),
      value: () => (ta.value.trim() ? { ok: true, text: ta.value } : { ok: false, why: 'Write your explanation first.' }), focus: () => ta.focus(),
    };
  }
  if (t.id === 'W3') {
    let order = [...(f.shuffled || f.paragraphs.map((_, i) => i))];
    const list = h('ol', { class: 'paras' });
    const draw = () => list.replaceChildren(...order.map((pi, pos) => h('li', {},
      h('span', {}, f.paragraphs[pi]),
      h('span', { class: 'moves' },
        h('button', { 'aria-label': 'Move up', disabled: pos === 0, onclick: () => { [order[pos - 1], order[pos]] = [order[pos], order[pos - 1]]; draw(); } }, '↑'),
        h('button', { 'aria-label': 'Move down', disabled: pos === order.length - 1, onclick: () => { [order[pos + 1], order[pos]] = [order[pos], order[pos + 1]]; draw(); } }, '↓')))));
    draw();
    const ta = area('short');
    return {
      instructions: 'Put the six paragraphs in order with the arrows, then write a TL;DR of 40 words or fewer.',
      el: h('div', { class: 'stack' }, h('h2', { class: 'display', style: { fontSize: '26px' } }, f.title), list,
        h('label', { class: 'eyebrow' }, 'TL;DR'), ta, counter(ta, 40)),
      value: () => (ta.value.trim() ? { ok: true, text: '', answer: { order: [...order], tldr: ta.value } } : { ok: false, why: 'Write the TL;DR too.' }),
    };
  }
  if (t.id === 'W4') {
    const ta = area();
    return {
      instructions: 'Write the Slack message to your lead recommending one option. 200 words or fewer.',
      el: h('div', { class: 'grid2', style: { gridTemplateColumns: '1fr 1.2fr', gap: '18px' } },
        h('div', { class: 'stack' }, h('div', { class: 'material', style: { fontSize: '16px' } }, f.scenario),
          (f.options || []).map((o) => h('div', { class: 'card' }, h('b', {}, o.name), h('p', { class: 'small', style: { margin: '6px 0 0' } }, o.summary)))),
        h('div', { class: 'stack' }, ta, counter(ta, 200))),
      value: () => (ta.value.trim() ? { ok: true, text: ta.value } : { ok: false, why: 'Write your message first.' }), focus: () => ta.focus(),
    };
  }
  if (t.id === 'W5') {
    const tas = [0, 1, 2].map(() => area('short'));
    return {
      instructions: 'Write three different opening tweets for the same thread. 280 characters each.',
      el: h('div', { class: 'stack' },
        h('div', { class: 'card soft' }, h('div', { class: 'eyebrow' }, 'Topic'), h('p', { style: { fontSize: '18px', margin: '6px 0' } }, f.topic),
          h('div', { class: 'eyebrow' }, 'A fact you can use'), h('p', { style: { margin: '6px 0 0' } }, f.fact)),
        tas.map((ta, i) => h('div', { class: 'stack', style: { gap: '6px' } }, h('label', { class: 'eyebrow' }, `Hook ${i + 1}`), ta, counter(ta, 280, 'chars')))),
      value: () => (tas.every((x) => x.value.trim()) ? { ok: true, text: '', answer: { hooks: tas.map((x) => x.value) } } : { ok: false, why: 'Write all three hooks.' }),
      focus: () => tas[0].focus(),
    };
  }
  // W6
  const ta = area();
  return {
    instructions: 'Turn this note from your vault into a LinkedIn post in your own voice. 180 words or fewer. Only say what the note supports.',
    el: h('div', { class: 'grid2', style: { gridTemplateColumns: '1fr 1fr', gap: '18px' } },
      h('div', { class: 'stack' }, h('span', { class: 'eyebrow mono' }, f.path || 'vault note'), h('div', { class: 'material scroll' }, f.note)),
      h('div', { class: 'stack' }, h('label', { class: 'eyebrow' }, 'Your post'), ta,
        h('span', {}, counter(ta, 180), h('span', { class: 'small muted' }, ' · the first ~210 characters show before “see more”')))),
    value: () => (ta.value.trim() ? { ok: true, text: ta.value } : { ok: false, why: 'Write your post first.' }), focus: () => ta.focus(),
  };
}

// ---------------------------------------------------------------- practice editor

const MODES = [['clarity', 'Clarity'], ['correctness', 'Correctness'], ['technical', 'Technical']];
const LEGEND = {
  clarity: [['very_hard', 'var(--hl-vhard)', 'very hard sentences'], ['hard', 'var(--hl-hard)', 'hard sentences'],
    ['passive', 'var(--hl-passive)', 'passive voice'], ['adverb', 'var(--hl-adverb)', 'adverbs'], ['hedge', 'var(--hl-hedge)', 'hedges and padding']],
};

export async function writingPractice(main, docId) {
  const docs = await api('docs');
  if (!docId && docs.length) return go(`#/writing/practice/${docs[0].id}`);
  if (docId === 'new') docId = null;
  let doc = docId ? await api(`docs/${docId}`) : { id: null, title: 'Untitled', body: '', typed_chars: 0, pasted_chars: 0, reviews: [] };
  let mode = sessionStorage.getItem('wmode') || 'clarity';
  let allNits = false;
  let flags = [], summary = {}, claude = null, selected = null;
  let typed = 0, pasted = 0, lastLen = doc.body.length, saveT = null, checkT = null;

  const title = h('input', { class: 'titlebox', value: doc.title, 'aria-label': 'Title' });
  const ta = h('textarea', { spellcheck: 'true', 'aria-label': 'Draft' });
  ta.value = doc.body;
  const back = h('div', { class: 'hl-back', 'aria-hidden': 'true' });
  const wrap = h('div', { class: 'hl-wrap' }, back, ta);
  const side = h('aside', { class: 'side' });
  const seg = h('div', { class: 'seg', role: 'group', 'aria-label': 'Mode' },
    MODES.map(([m, label]) => h('button', { 'aria-pressed': String(m === mode), onclick: () => { mode = m; sessionStorage.setItem('wmode', m); [...seg.children].forEach((b, i) => b.setAttribute('aria-pressed', String(MODES[i][0] === m))); claude = latestReview(); check(); } }, label)));

  const latestReview = () => {
    const r = (doc.reviews || []).find((x) => x.mode === mode);
    return r || null;
  };
  claude = latestReview();

  const visible = () => {
    let fs = flags.filter((f) => mode !== 'technical' || allNits || f.severity !== 'nit');
    if (claude && claude.status === 'done' && claude.result) {
      for (const f of claude.result.flags) {
        const s = ta.value.indexOf(f.quote);
        if (s >= 0) fs.push({ ...f, start: s, end: s + f.quote.length, kind: 'claude' });
      }
    }
    return fs.sort((x, y) => x.start - y.start);
  };

  const paint = () => {
    const text = ta.value;
    const fs = visible();
    const nodes = [];
    let pos = 0;
    // non-overlapping pass: sentence-level marks first, then inner marks are skipped if they overlap
    const taken = [];
    for (const f of fs) {
      if (taken.some(([a, b]) => f.start < b && f.end > a)) continue;
      taken.push([f.start, f.end, f]);
    }
    taken.sort((x, y) => x[0] - y[0]);
    for (const [s, e, f] of taken) {
      if (s < pos) continue;
      nodes.push(text.slice(pos, s));
      const cls = mode === 'clarity' && f.kind !== 'claude' ? f.kind : f.kind === 'claude' ? 'claude' : f.severity;
      nodes.push(h('mark', { class: cls + (selected === f ? ' sel' : '') }, text.slice(s, e)));
      pos = e;
    }
    nodes.push(text.slice(pos) + '\n');
    back.replaceChildren(...nodes);
    back.scrollTop = ta.scrollTop;
    drawSide(fs);
  };

  const drawSide = (fs) => {
    const tw = doc.typed_chars + typed, pw = doc.pasted_chars + pasted;
    const yours = tw + pw ? Math.round((100 * tw) / (tw + pw)) : 100;
    const blocks = [];
    if (mode === 'clarity') {
      blocks.push(h('div', {}, h('div', { class: 'small muted' }, 'Readability'),
        h('div', { class: 'row', style: { alignItems: 'baseline' } }, h('span', { style: { fontFamily: 'var(--serif)', fontSize: '44px' } }, `Grade ${Math.round(summary.grade || 0)}`), h('span', { class: 'small muted' }, 'aim ≤ 8 for posts')),
        h('div', { class: 'small muted' }, `${summary.words || 0} words · ${summary.reading_min || 1} min read`)));
      blocks.push(h('div', { class: 'legend' }, LEGEND.clarity.map(([k, bg, label]) => h('div', { style: { background: bg } },
        h('b', { class: 'mono' }, summary[k] || 0), ' ', label))));
    } else if (mode === 'technical') {
      blocks.push(h('div', {}, h('div', { class: 'small muted' }, 'Checked against'), h('b', {}, 'Google technical writing + developer style guide'),
        h('div', { class: 'small muted' }, `${summary.violations || 0} clear violations · ${summary.nits || 0} nits${allNits ? '' : ' hidden'}`)),
      h('div', { class: 'seg' }, h('button', { 'aria-pressed': String(!allNits), onclick: () => { allNits = false; paint(); } }, 'Clear violations only'),
        h('button', { 'aria-pressed': String(allNits), onclick: () => { allNits = true; paint(); } }, 'Everything')));
    } else {
      blocks.push(h('div', {}, h('div', { class: 'small muted' }, 'Correctness'), h('b', {}, `${summary.issues || 0} issues`),
        h('div', { class: 'small muted' }, 'Basic checks run as you type. Ask Claude Code for a deeper pass.')));
    }
    const sel = selected ? h('div', { class: 'card', style: { borderColor: 'var(--blue)', borderWidth: '2px' } },
      h('div', { class: 'eyebrow', style: { color: 'var(--blue)' } }, selected.rule || selected.kind.replace('_', ' ')),
      h('p', { class: 'small', style: { lineHeight: 1.55, margin: '6px 0' } }, selected.note),
      h('div', { class: 'small muted' }, 'No rewrite offered. You write the fix.')) : null;
    const list = h('div', { class: 'flaglist' }, fs.filter((f) => mode !== 'clarity' || f.kind === 'claude' || ['very_hard', 'passive'].includes(f.kind)).slice(0, 40).map((f) =>
      h('button', { class: 'flag' + (selected === f ? ' on' : ''), onclick: () => { selected = f; ta.focus(); ta.setSelectionRange(f.start, f.end); paint(); } },
        h('span', { class: 'r' }, (f.kind === 'claude' ? 'Claude · ' : '') + (f.rule || f.kind.replace('_', ' '))), `“${f.quote.slice(0, 70)}${f.quote.length > 70 ? '…' : ''}”`)));
    const pendingReview = claude && claude.status === 'pending';
    const ask = h('button', { class: 'btn', disabled: pendingReview || !doc.id, onclick: async () => {
      try { claude = await api(`docs/${doc.id}/review`, { body: { mode } }); toast('Asked Claude Code for a review'); pollReview(); drawSide(visible()); } catch (e) { toast(e.message, 'bad'); }
    } }, pendingReview ? 'Claude Code is reviewing…' : `Ask Claude Code (${mode})`);
    side.replaceChildren(...[...blocks, sel, list, ask,
      claude && claude.status === 'done' && claude.result && claude.result.summary ? h('p', { class: 'small', style: { lineHeight: 1.5 } }, h('b', {}, 'Claude: '), claude.result.summary) : null,
      h('div', { style: { marginTop: 'auto' }, class: 'stack' },
        h('div', { class: 'spread small' }, h('span', {}, 'Your words'), h('b', {}, `${yours}%`)),
        h('div', { class: 'meter' }, h('span', { style: { width: `${yours}%` } })),
        h('span', { class: 'small muted', style: { lineHeight: 1.45 } }, 'Share of this draft you typed. It drops when you paste in text from anywhere else.'))].filter(Boolean));
  };

  const check = async () => {
    const r = await api('check', { body: { text: ta.value, mode } });
    flags = r.flags; summary = r.summary;
    if (selected) selected = flags.find((f) => f.start === selected.start && f.kind === selected.kind) || null;
    paint();
  };
  const save = async () => {
    const d = await api('docs', { body: { id: doc.id, title: title.value, body: ta.value, typed, pasted } });
    typed = 0; pasted = 0;
    const fresh = !doc.id;
    doc = { ...doc, ...d };
    if (fresh) history.replaceState(null, '', `#/writing/practice/${d.id}`);
    listEl.replaceChildren(...docLinks(await api('docs'), d.id));
  };
  const pollReview = () => {
    const id = setInterval(async () => {
      if (!claude || claude.status !== 'pending') return clearInterval(id);
      const r = await api(`reviews/${claude.id}`);
      if (r.status !== 'pending') { claude = r; doc.reviews = [r, ...(doc.reviews || [])]; clearInterval(id); paint(); toast(r.status === 'done' ? 'Claude Code’s review is in' : 'The review failed', r.status === 'done' ? '' : 'bad'); }
    }, 3000);
    onLeave(() => clearInterval(id));
  };
  if (claude && claude.status === 'pending') pollReview();

  ta.addEventListener('input', (e) => {
    const delta = ta.value.length - lastLen;
    if (e.inputType === 'insertFromPaste' || e.inputType === 'insertFromDrop') pasted += Math.max(0, delta);
    else if (delta > 0) typed += delta;
    lastLen = ta.value.length;
    selected = null;
    paint();
    clearTimeout(checkT); checkT = setTimeout(check, 350);
    clearTimeout(saveT); saveT = setTimeout(save, 900);
  });
  title.addEventListener('input', () => { clearTimeout(saveT); saveT = setTimeout(save, 900); });
  ta.addEventListener('scroll', () => (back.scrollTop = ta.scrollTop));
  const pick = () => {
    const c = ta.selectionStart;
    const hit = visible().find((f) => c >= f.start && c <= f.end);
    if (hit !== selected) { selected = hit || null; paint(); }
  };
  ta.addEventListener('click', pick);
  ta.addEventListener('keyup', (e) => e.key.startsWith('Arrow') && pick());
  onLeave(() => { clearTimeout(saveT); if (typed || pasted) save(); });

  const docLinks = (ds, cur) => [
    h('a', { href: '#/writing/practice/new', class: !cur ? 'active' : '' }, '+ New draft'),
    ...ds.map((d) => h('a', { href: `#/writing/practice/${d.id}`, class: d.id === cur ? 'active' : '' }, d.title || 'Untitled', h('small', {}, (d.preview || '').slice(0, 60)))),
  ];
  const listEl = h('nav', { class: 'doclist', 'aria-label': 'Drafts' }, docLinks(docs, doc.id));

  main.replaceChildren(h('div', { class: 'editor-shell' }, listEl,
    h('section', { class: 'editor-main' },
      h('div', { class: 'spread', style: { alignItems: 'center' } }, seg,
        h('span', { class: 'small muted' }, 'Points at problems. Never rewrites.')),
      title, wrap),
    side));
  await check();
  ta.focus();
}
