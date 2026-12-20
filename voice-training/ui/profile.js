// The tool page, shared by the voice coach and the writing helper: start screen → in-progress / analysing / judging
// → profile + roadmap + history.

import { api, daysBetween, every, go, h, levelDots, prettyDate, today, toast } from './lib.js';

const COPY = {
  writing: {
    title: 'How do you write today?', eyebrow: 'Writing helper',
    lede: 'Six timed writing tests, about 24 minutes. You get a profile of eight skills, each backed by lines you wrote, and a two-week plan for the two weakest.',
    rules: [['The rules', ['Type everything yourself. Paste is turned off during the tests.',
      'Each test has a timer and a word limit. Going over is recorded, not blocked.',
      'Test 6 uses a random note from your vault that you haven’t used before.']],
    ['How you’re judged', ['Voice is measured against your own earlier writing, not polished AI prose. Words typical of AI writing count against you.',
      'Indian English isn’t an error. “Prepone” gets a note about your audience, not a mechanics penalty.',
      'Checklists over vibes: the judge scores against key points, runs three times on judgement calls, and shows how much its scores varied.']]],
    practice: '#/writing/practice', unit: (t) => `${Math.round(t.seconds / 60)} min`,
  },
  speaking: {
    title: 'How do you sound today?', eyebrow: 'Voice coach',
    lede: 'Seven short speaking tests, about 11 minutes. You get a profile of eight skills, with lines from your own recording as evidence, and a two-week plan for the two weakest.',
    rules: [['Before you start', ['A quiet room. Keep the mic at the same distance every time: test 1 calibrates your loudness to it.',
      'The camera is only shown for test 6, the reel pitch. Nothing from it is recorded.',
      'No live feedback during the tests. It would change how you speak.']],
    ['How you’re judged', ['Clarity, never accent. How Indian your English sounds is not scored.',
      'Hindi is fine. Hindi words are left out of clarity. “matlab” and “na” are counted separately from English fillers.',
      'Against yourself: pitch and loudness are measured against your own range from test 1.']]],
    practice: '#/speaking/practice', unit: (t) => `${Math.floor((t.prep + t.seconds * (t.parts || 1)) / 60)}:${String((t.prep + t.seconds * (t.parts || 1)) % 60).padStart(2, '0')}`,
  },
};

export async function toolPage(main, tool) {
  const s = await api(`tools/${tool}`);
  const c = COPY[tool];
  const open = s.open;
  if (open && open.status === 'in_progress') return main.replaceChildren(resumeView(s, c, tool));
  if (open && (open.status === 'analysing' || open.status === 'judging')) {
    main.replaceChildren(await waitingView(open.id, tool));
    every(3000, async () => {
      const a = await api(`attempts/${open.id}`);
      if (a.status === 'done') go(`#/${tool}`);
      else main.replaceChildren(await waitingView(open.id, tool, a));
    });
    return;
  }
  if (!s.latest) return main.replaceChildren(startView(s, c, tool));
  main.replaceChildren(profileView(s, c, tool));
}

function testList(s, c, done = []) {
  return h('ol', { class: 'testlist' }, s.battery.map((t, i) => h('li', { class: done.includes(t.id) ? 'done' : '' },
    h('span', { class: 'n' }, i + 1),
    h('span', {}, h('div', { class: 'name' }, t.name), h('div', { class: 'what' }, t.what)),
    h('span', { class: 'small muted' }, t.skills.map((k) => s.labels[k].toLowerCase()).join(' · ')),
    h('span', { class: 'dur' }, c.unit(t)))));
}

function stockNote(s) {
  const empty = Object.entries(s.bank).filter(([, n]) => n === 0).map(([t]) => t);
  if (!empty.length) return null;
  return h('div', { class: 'card soft small' }, h('b', {}, 'Claude Code is writing your tests. '),
    `Still empty: ${empty.join(', ')}. Start is enabled once every test has a form. Keep `, h('code', {}, './coach ui'),
    ' running in Claude Code.');
}

async function start(tool) {
  try { await api('attempts', { body: { tool } }); go(`#/${tool}/test`); } catch (e) { toast(e.message, 'bad'); }
}

function startView(s, c, tool) {
  const ready = Object.values(s.bank).every((n) => n > 0);
  return h('div', { class: 'grid2' },
    h('section', {},
      h('div', { class: 'eyebrow' }, `${c.eyebrow} · first run`),
      h('h1', { class: 'display' }, c.title),
      h('p', { class: 'lede' }, c.lede),
      testList(s, c)),
    h('aside', { class: 'stack', style: { paddingTop: '34px' } },
      c.rules.map(([title, lines], i) => h('div', { class: 'card' + (i ? ' soft' : '') }, h('h3', {}, title),
        lines.map((l) => h('p', { class: 'small', style: { margin: '0 0 8px', lineHeight: 1.5 } }, l)))),
      stockNote(s),
      h('div', { class: 'row' },
        h('button', { class: 'btn primary big', disabled: !ready, onclick: () => start(tool) }, 'Start test 1'),
        h('span', { class: 'small muted' }, 'Last taken: never · retake every 4–6 weeks'),
        h('a', { href: c.practice, class: 'small' }, 'or go straight to practice'))));
}

function resumeView(s, c, tool) {
  const a = s.open;
  return h('div', { class: 'stack', style: { maxWidth: '760px' } },
    h('div', { class: 'eyebrow' }, c.eyebrow),
    h('h1', { class: 'display' }, 'You have an assessment in progress'),
    h('p', { class: 'lede' }, 'Pick up where you left off. The tests you’ve already answered are kept.'),
    h('div', { class: 'row' },
      h('a', { class: 'btn primary big', href: `#/${tool}/test` }, 'Continue'),
      h('button', { class: 'btn quiet', onclick: async () => {
        if (!confirm('Discard this attempt? Its answers are kept but it won’t be judged.')) return;
        await api(`attempts/${a.id}/discard`, { body: {} }); go(`#/${tool}`);
      } }, 'Discard it')));
}

async function waitingView(aid, tool, a) {
  a = a || await api(`attempts/${aid}`);
  const st = await api('status');
  const audio = a.responses.filter((r) => r.analysis !== 'none');
  const doneN = audio.filter((r) => r.analysis === 'done' || r.analysis === 'failed').length;
  const failed = audio.filter((r) => r.analysis === 'failed');
  const judging = a.status === 'judging';
  return h('div', { class: 'stack', style: { maxWidth: '760px' } },
    h('div', { class: 'eyebrow' }, `${COPY[tool].eyebrow} · attempt ${aid}`),
    h('h1', { class: 'display' }, judging ? 'Claude Code is judging your answers' : 'Listening to your recordings'),
    tool === 'speaking' ? h('div', { class: 'card' },
      h('h3', {}, `Transcribing and measuring · ${doneN} of ${audio.length}`),
      h('div', { class: 'meter' }, h('span', { style: { width: `${audio.length ? (100 * doneN) / audio.length : 100}%` } })),
      failed.length ? h('p', { class: 'small', style: { color: 'var(--accent)' } },
        `${failed.length} recording(s) could not be analysed: ${failed.map((r) => `${r.test}: ${r.error}`).join('; ')}`) : null) : null,
    h('div', { class: 'card soft' },
      judging ? h('p', { style: { margin: 0, lineHeight: 1.55 } },
        st.agent_connected ? 'Claude Code has picked this up. A full profile takes a few minutes: it judges each skill with evidence, three times for the judgement calls.'
          : ['Waiting for Claude Code. In a Claude Code session in this repo, run ', h('code', {}, './coach ui'), ' (or say “open the coach”).'])
        : h('p', { style: { margin: 0 } }, 'Each recording goes to Sarvam for a verbatim transcript, then pitch, pauses and pace are measured from the audio.')));
}

// ---------------------------------------------------------------- the profile

function profileView(s, c, tool) {
  const a = s.latest;
  const p = a.profile;
  const focus = new Set(p.focus);
  const levels = s.dims.map((d) => p.dimensions[d].level);
  const best = Math.max(...levels);
  const prev = s.history.length > 1 ? s.history[s.history.length - 2] : null;
  const tabs = h('div', { class: 'seg', role: 'group', 'aria-label': 'View' });
  const body = h('div', {});
  const show = (which) => {
    [...tabs.children].forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.v === which)));
    body.replaceChildren(which === 'plan' ? roadmapView(s, a, tool) : which === 'history' ? historyView(s) : dimsView(s, p, focus, best, prev));
  };
  const views = [['profile', 'Profile'], ...(tool === 'writing' ? [['plan', 'Two-week plan']] : []), ['history', 'History']];
  for (const [v, label] of views) {
    tabs.append(h('button', { 'data-v': v, onclick: () => show(v) }, label));
  }
  // Speaking: worth repeating after ten sessions. Writing: after the date set when it was judged.
  const speaking = tool === 'speaking';
  const retakeIn = speaking ? Math.max(0, 10 - s.sessions) : daysBetween(today(), p.retake_on);
  const due = speaking ? `after ${retakeIn} more session${retakeIn === 1 ? '' : 's'}` : prettyDate(p.retake_on);
  const page = h('div', { class: 'stack' },
    h('div', { class: 'spread' },
      h('div', {},
        h('div', { class: 'eyebrow' }, `${c.eyebrow} · profile · attempt ${a.id} · judged by ${p.judged_by}`),
        h('h1', { class: 'display', style: { maxWidth: '980px', fontSize: '42px' } }, p.headline)),
      h('div', { class: 'row' },
        h('a', { class: 'btn', href: c.practice }, 'Practice'),
        h('button', { class: 'btn primary', onclick: () => {
          if (retakeIn > 0 && !confirm(`Your retake is due ${due}. Retaking sooner mostly measures practice on the test itself. Start anyway?`)) return;
          start(tool);
        } }, retakeIn > 0 ? `Retake (due ${due})` : 'Retake now'))),
    tabs, body);
  show(tool === 'writing' && location.hash.endsWith('plan') ? 'plan' : 'profile');
  return page;
}

function dimsView(s, p, focus, best, prev) {
  const head = h('div', { class: 'dim', style: { background: 'transparent', border: 0, padding: '0 18px', fontSize: '11px', letterSpacing: '.06em', textTransform: 'uppercase', color: 'var(--muted)' } },
    h('span', {}, 'Skill'), h('span', {}, 'Level 1–4'), h('span', {}, 'Measured'), h('span', {}, 'Evidence'));
  return h('div', { class: 'dims' }, head, s.dims.map((d) => {
    const v = { ...p.dimensions[d] };
    if (s.tool === 'speaking' && (d === 'fluency' || d === 'variety')) v.provisional = true;   // word times are estimated
    const weak = focus.has(d);
    const strong = !weak && v.level === best && v.level >= 3 && !v.provisional;
    const delta = prev && prev.levels[d] != null ? v.level - prev.levels[d] : null;
    return h('div', { class: 'dim' + (weak ? ' weak' : '') },
      h('div', {}, h('div', { class: 'name' }, s.labels[d]),
        weak ? h('div', { class: 'tag weak' }, 'Focus') : strong ? h('div', { class: 'tag strong' }, 'A strength') : null,
        v.provisional ? h('div', { class: 'tag prov' }, 'Provisional') : null),
      h('div', {}, levelDots(v.level, { weak, provisional: v.provisional }),
        v.spread ? h('div', { class: 'small muted', style: { marginTop: '6px' } }, `judges: ${v.spread.join(' · ')}`) : null,
        delta ? h('div', { class: 'small', style: { color: delta > 0 ? 'var(--good)' : 'var(--accent)' } }, `${delta > 0 ? '+' : ''}${delta} since last`) : null),
      h('div', {}, h('div', { class: 'value' }, v.value), h('div', { class: 'band' }, v.band)),
      h('div', {}, v.evidence.map((e) => h('p', { class: 'ev' }, h('span', { class: 't' }, e.test), h('q', {}, e.quote), ' — ', e.note))));
  }));
}

function roadmapView(s, a, tool) {
  const p = a.profile, R = p.roadmap;
  const finished = s.next_day == null;
  const dayIdx = finished ? R.days.length - 1 : s.next_day;   // moves when you practise, not with the calendar
  const doneSet = new Set(s.drills.filter((d) => d.done_at).map((d) => `${d.day}:${d.idx}`));
  const todayDay = R.days[dayIdx];
  const chipFor = (f) => f === 'light' ? h('span', { class: 'chip' }, 'Light') :
    h('span', { class: 'chip ' + (f === p.focus[0] ? 'warn' : 'blue') }, s.labels[f]);
  return h('div', { class: 'grid2', style: { gridTemplateColumns: '380px minmax(0,1fr)', marginTop: '6px' } },
    h('section', { class: 'card dark today-card stack' },
      h('div', { class: 'eyebrow', style: { color: '#BDB9AF' } },
        finished ? 'Plan finished' : `Next · day ${dayIdx + 1} of ${R.days.length}`),
      h('h2', { class: 'display', style: { color: '#fff' } }, todayDay.title),
      h('div', {}, todayDay.steps.map((st, i) => {
        const key = `${dayIdx}:${i}`;
        const cb = h('input', { type: 'checkbox', 'aria-label': 'Done', checked: doneSet.has(key), onchange: async (e) => {
          await api(`attempts/${a.id}/drills`, { body: { day: dayIdx, idx: i, done: e.target.checked } });
        } });
        return h('label', { class: 'step' }, cb, h('span', {}, st.text), h('span', { class: 'mono small', style: { color: '#BDB9AF' } }, `${st.minutes} min`));
      })),
      h('a', { class: 'btn hot', href: COPY[tool].practice, style: { justifyContent: 'center', marginTop: 'auto' } }, 'Open practice')),
    h('section', { class: 'stack' },
      h('h2', { class: 'display', style: { fontSize: '28px' } }, `Two weeks on ${p.focus.map((f) => s.labels[f].toLowerCase()).join(' and ')}`),
      h('div', { class: 'days' }, R.days.map((d, i) => {
        const allDone = d.steps.every((_, j) => doneSet.has(`${i}:${j}`));
        return h('div', { class: 'day' + (i === dayIdx && !finished ? ' today' : '') + (allDone ? ' done' : '') },
          h('span', { class: 'd' }, `Day ${i + 1}` + (allDone ? ' ✓' : '')),
          chipFor(d.focus), h('span', { class: 'ti' }, d.title));
      })),
      h('div', { class: 'grid3' },
        h('div', { class: 'card' }, h('h3', {}, 'Why these two'), h('p', { class: 'small', style: { lineHeight: 1.5, margin: 0 } }, R.why)),
        h('div', { class: 'card' }, h('h3', {}, 'Not the goal'), h('p', { class: 'small', style: { lineHeight: 1.5, margin: 0 } }, R.not_the_goal)),
        h('div', { class: 'card soft' }, h('h3', {}, `Retake on ${prettyDate(p.retake_on)}`),
          h('p', { class: 'small', style: { lineHeight: 1.5, margin: 0 } }, 'Same tests, new material. Each test is compared only with itself.'),
          R.next && R.next.length ? h('p', { class: 'small muted', style: { margin: '8px 0 0' } }, `Next in line: ${R.next.map((n) => s.labels[n].toLowerCase()).join(', then ')}.`) : null))));
}

function historyView(s) {
  if (s.history.length < 2) {
    return h('div', { class: 'card soft', style: { maxWidth: '640px', marginTop: '6px' } },
      'One attempt so far: this is your baseline. The trend appears after your first retake.');
  }
  return h('table', { class: 'history', style: { marginTop: '6px' } },
    h('thead', {}, h('tr', {}, h('th', {}, 'Skill'), s.history.map((x) => h('th', {}, x.date)))),
    h('tbody', {}, s.dims.map((d) => h('tr', {}, h('td', {}, s.labels[d]), s.history.map((x) => h('td', { class: 'mono' }, x.levels[d] ?? '–'))))));
}
