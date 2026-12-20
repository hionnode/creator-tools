// Routes, the status panel in the rail, and the overview page. The front page is today.js.

import { api, h, levelDots, route, render } from './lib.js';
import { toolPage } from './profile.js';
import { writingPractice, writingTest } from './writing.js';
import { todayPage } from './today.js';
import { speakingPractice, speakingTest, takePage } from './speaking.js';

route('/', todayPage);
route('/overview', home);
route('/writing', (m) => toolPage(m, 'writing'));
route('/writing/plan', (m) => toolPage(m, 'writing'));
route('/writing/test', writingTest);
route('/writing/practice', (m) => writingPractice(m));
route('/writing/practice/(\\w+)', (m, id) => writingPractice(m, id));
route('/speaking', (m) => toolPage(m, 'speaking'));
route('/speaking/plan', (m) => toolPage(m, 'speaking'));
route('/speaking/test', speakingTest);
route('/speaking/practice', speakingPractice);
route('/speaking/take/(\\d+)', takePage);

window.addEventListener('hashchange', render);
window.addEventListener('routed', (e) => {
  for (const a of document.querySelectorAll('.rail .nav')) a.classList.toggle('active', new RegExp(a.dataset.match).test(e.detail));
});

async function status() {
  const el = document.getElementById('status');
  try {
    const s = await api('status');
    const waiting = s.agent_jobs.filter((j) => j.status === 'pending').length;
    const working = s.agent_jobs.length - waiting;
    el.replaceChildren(...[
      h('div', { class: 'pill' }, h('span', { class: 'led' + (s.agent_connected ? ' on' : '') }), s.agent_connected ? 'Claude Code connected' : 'Claude Code not running'),
      working ? h('div', {}, `Claude is working on ${working} job${working > 1 ? 's' : ''}`) : null,
      waiting ? h('div', {}, `${waiting} job${waiting > 1 ? 's' : ''} waiting for Claude`) : null,
      !s.agent_connected && waiting ? h('div', {}, 'Run ', h('code', {}, './coach ui'), ' in Claude Code') : null,
      s.server_jobs ? h('div', {}, `${s.server_jobs} recording(s) in analysis`) : null,
      s.sarvam_key ? null : h('div', { style: { color: 'var(--accent)' } }, 'SARVAM_API_KEY missing')].filter(Boolean));
  } catch (e) {
    el.textContent = 'Server not reachable';
  }
}
status();
setInterval(status, 4000);
render();

async function home(main) {
  const [w, s] = await Promise.all([api('tools/writing'), api('tools/speaking')]);
  const card = (x, tool, title, href) => {
    const L = x.latest;
    let body;
    if (x.open && x.open.status === 'in_progress') body = [h('p', {}, 'An assessment is in progress.'), h('a', { class: 'btn primary', href: `#/${tool}/test` }, 'Continue')];
    else if (x.open) body = [h('p', {}, x.open.status === 'judging' ? 'Claude Code is judging your latest assessment.' : 'Your recordings are being analysed.'), h('a', { class: 'btn', href: `#/${tool}` }, 'See progress')];
    else if (!L) body = [h('p', { class: 'muted' }, 'No assessment yet. It takes about ' + (tool === 'writing' ? '24' : '11') + ' minutes.'), h('a', { class: 'btn primary', href: `#/${tool}` }, 'Take the assessment')];
    else {
      const p = L.profile;
      const d = x.next_day ?? 13;
      const day = tool === 'writing' ? p.roadmap.days[d] : { title: 'Today’s 10-minute session', steps: [{ text: `${x.sessions} finished so far` }] };
      body = [h('p', { style: { fontFamily: 'var(--serif)', fontSize: '24px', lineHeight: 1.2, margin: '4px 0 10px' } }, p.headline),
        h('div', { class: 'stack', style: { gap: '6px' } }, x.dims.map((k) => h('div', { class: 'spread small', style: { alignItems: 'center' } },
          h('span', {}, x.labels[k]), levelDots(p.dimensions[k].level, { weak: p.focus.includes(k), provisional: p.dimensions[k].provisional })))),
        h('div', { class: 'card soft', style: { marginTop: '12px' } }, h('div', { class: 'eyebrow' }, tool === 'speaking' ? 'Next' : x.next_day == null ? 'Plan finished' : `Next · day ${d + 1} of ${p.roadmap.days.length}`), h('b', {}, day.title),
          h('div', { class: 'small muted' }, day.steps.map((st) => st.text).join(' · '))),
        h('div', { class: 'row', style: { marginTop: '12px' } }, h('a', { class: 'btn primary', href: tool === 'speaking' ? '#/' : `#/${tool}/plan` }, tool === 'speaking' ? 'Open today' : 'Next drill'), h('a', { class: 'btn', href }, 'Practice'))];
    }
    return h('section', { class: 'card', style: { padding: '26px 28px' } }, h('div', { class: 'eyebrow' }, title), ...body);
  };
  main.replaceChildren(h('div', { class: 'stack', style: { maxWidth: '1100px' } },
    h('h1', { class: 'display' }, 'Practice speaking and writing, every day'),
    h('p', { class: 'lede' }, 'Two coaches that measure where you are, point at what to work on, and never write or speak for you.'),
    h('div', { class: 'grid2', style: { gridTemplateColumns: '1fr 1fr', gap: '18px', marginTop: '12px' } },
      card(s, 'speaking', 'Voice coach', '#/speaking/practice'),
      card(w, 'writing', 'Writing helper', '#/writing/practice'))));
}
